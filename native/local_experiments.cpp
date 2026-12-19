// Event-driven client-only experiment playback. Owned requests retain the
// game's original network path. No inventory, research, or save APIs are used.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <Unreal/Hooks/Hooks.hpp>
#include <Unreal/UObject.hpp>
#include <Unreal/UObjectArray.hpp>
#include <Unreal/UObjectGlobals.hpp>
#include <Unreal/CoreUObject/UObject/Class.hpp>
#include <Unreal/CoreUObject/UObject/UnrealType.hpp>
#include <Unreal/Property/FEnumProperty.hpp>
#include <Unreal/NameTypes.hpp>
#include <Unreal/UEnum.hpp>
#include <UE4SSRuntime.hpp>
#include <array>
#include <algorithm>
#include <vector>
#include <string>
#include <cstring>
#include <cstdio>
#include <cmath>
#include <cwchar>
#include <stdexcept>

namespace U=RC::Unreal;
namespace H=RC::Unreal::Hook;
using Ptr=uintptr_t;
static std::wstring directory;
static DWORD game_thread;
static H::GlobalCallbackId pre_id{};
static unsigned log_count;
static bool internal_call;
struct Identity {Ptr pointer{};int32_t index{},serial{};};
static bool readable(Ptr p,size_t n) {
    MEMORY_BASIC_INFORMATION region{};
    return p&&n&&p+n>=p&&VirtualQuery(reinterpret_cast<void*>(p),&region,sizeof(region))
        &&region.State==MEM_COMMIT&&!(region.Protect&(PAGE_GUARD|PAGE_NOACCESS))
        &&p+n<=reinterpret_cast<Ptr>(region.BaseAddress)+region.RegionSize;
}
template<class T>static T read(Ptr p){T v{};if(readable(p,sizeof(v)))std::memcpy(&v,reinterpret_cast<void*>(p),sizeof(v));return v;}
template<class T>static void write(Ptr p,T value){if(!readable(p,sizeof(T)))throw std::runtime_error("invalid_local_field");std::memcpy(reinterpret_cast<void*>(p),&value,sizeof(T));}
static Identity identify(Ptr p) {
    if(!readable(p,40)||(read<uint32_t>(p+8)&0x18010u))return {}; // destruction or CDO
    auto* obj=reinterpret_cast<U::UObject*>(p);auto index=obj->GetInternalIndex();
    if(index<0||index>=U::FUObjectArray::GetNumElements())return {};
    auto* item=U::FUObjectArray::IndexToObject(index);
    if(!item||item->GetUObject()!=obj)return {};
    return {p,index,item->GetSerialNumber()};
}
static bool live(Identity id){auto now=identify(id.pointer);return now.pointer&&now.index==id.index&&now.serial==id.serial;}
static bool object(Ptr p){return identify(p).pointer!=0;}
static U::UObject* obj(Ptr p){return reinterpret_cast<U::UObject*>(p);}
static U::UStruct* type(Ptr p){return reinterpret_cast<U::UStruct*>(obj(p)->GetClassPrivate());}
static void log(const char* text) {
    if(log_count++>=256)return;
    FILE* f{};auto path=directory+L"\\local-experiments.log";
    if(!_wfopen_s(&f,path.c_str(),L"ab")){std::fprintf(f,"%s\r\n",text);std::fclose(f);}
}
static void log_card(const char* stage,int32_t card){char line[192]{};std::snprintf(line,sizeof(line),"%s card=%d pid=%lu",stage,card,GetCurrentProcessId());log(line);}
static void status(bool ready,const char* message) {
    FILE* f{};auto path=directory+L"\\local-experiments-status.txt";
    if(!_wfopen_s(&f,path.c_str(),L"wb")){std::fprintf(f,"FD_LOCAL_EXP_1 %lu %u %s\n",GetCurrentProcessId(),ready?1u:0u,message);std::fclose(f);}
}
static U::FProperty* property(U::UStruct* owner,const wchar_t* name) {
    if(!owner)return nullptr;
    for(auto* p:owner->ForEachPropertyInChain())if(p&&!_wcsicmp(p->GetName().c_str(),name))return p;
    return nullptr;
}
template<class T>static U::FProperty* field(U::UStruct* owner,const wchar_t* name,int size) {
    auto* p=property(owner,name);
    if(!p||!p->IsA(T::StaticClass())||p->GetArrayDim()!=1||p->GetElementSize()!=size
        ||p->GetOffset_Internal()<0||p->GetOffset_Internal()+size>owner->GetPropertiesSize())return nullptr;
    return p;
}
static Ptr at(Ptr container,U::FProperty* p){return container+static_cast<uint32_t>(p->GetOffset_Internal());}
static Ptr reference(Ptr container,const wchar_t* name) {
    if(!object(container))return 0;
    auto* p=field<U::FObjectProperty>(type(container),name,8);
    return p?read<Ptr>(at(container,p)):0;
}
static U::UFunction* function(const wchar_t* path) {
    return U::UObjectGlobals::StaticFindObject<U::UFunction*>(nullptr,nullptr,path);
}
static bool parameters(U::UFunction* f,std::initializer_list<std::pair<int,int>> wanted) {
    if(!f)return false;auto it=wanted.begin();
    for(auto* p:f->ForEachProperty()) {
        if(it==wanted.end()||!p||p->GetArrayDim()!=1||p->GetOffset_Internal()!=it->first||p->GetElementSize()!=it->second)return false;
        ++it;
    }
    return it==wanted.end();
}
static void invoke(Ptr receiver,U::UFunction* fn,void* args=nullptr){obj(receiver)->ProcessEvent(fn,args);}
struct Source {uint32_t size{sizeof(Source)},abi{};Ptr proxy{},getter{};int32_t ready{},canonical{};};
using SourceFn=int(*)(int32_t,Source*);
static SourceFn source_fn;
using FemalesFn=int(*)(int32_t*,uint32_t);
static FemalesFn female_ids_fn;
static U::UFunction *refuse_reply{},*notify_state{},*change_speed{},*change_blend{},*set_no533{};
static U::UFunction *play_request{},*get_owner{},*get_controller{},*get_instance{},*state_event{},*state_request{};
static U::UObject* gameplay;
static uint32_t original_owned_offset;
static int32_t back_state=-1,out_state=-1,max_sex_state=16;
static int32_t experiment_behavior=-1;
static U::UClass* behavior_class;
static U::UFunction* get_behavior_subsystem;
static U::UObject* subsystem_library;
static bool source_offset(Ptr getter) {
    if(original_owned_offset)return true;
    // Original GetPlayerOwnedCards copies its third output member (OwnedCards,
    // +0x60) from this source LEA. Derive the private offset from that unique
    // copy operation; do not equate the AllCards map with playable cards.
    if(!readable(getter,192))return false;
    unsigned found{};uint32_t offset{};
    for(size_t i=32;i+16<192;i++) {
        if(read<uint8_t>(getter+i)!=0x48||read<uint8_t>(getter+i+1)!=0x8d||read<uint8_t>(getter+i+2)!=0x95)continue;
        const unsigned char tail[]={0x49,0x8d,0x4e,0x60,0xe8};
        if(std::memcmp(reinterpret_cast<void*>(getter+i+7),tail,sizeof(tail)))continue;
        offset=read<uint32_t>(getter+i+3);++found;
    }
    if(found!=1||offset<0x28||offset>65520)return false;
    original_owned_offset=offset;return true;
}
struct Array {Ptr data;int32_t num,max;};
static bool bounded(Array a,size_t size,int limit=100000) {
    return a.num>=0&&a.num<=limit&&a.max>=a.num&&a.max<=100000
        &&(!a.num||readable(a.data,static_cast<size_t>(a.num)*size));
}
static bool proxy_belongs_to(Ptr proxy,Ptr instance) {
    for(unsigned i=0;i<12&&object(proxy);i++) {
        if(proxy==instance)return true;
        proxy=reinterpret_cast<Ptr>(obj(proxy)->GetOuterPrivate());
    }
    return false;
}
// -1: unavailable, 0: not genuinely playable, 1: genuinely playable.
static int owned(int32_t card,Ptr owner) {
    Source source{};
    if(!source_fn||!source_fn(card,&source)||source.abi!=1||!source.ready||!source.canonical
        ||!object(source.proxy)||obj(source.proxy)->GetClassPrivate()->GetName()!=L"CardPackSystemProxy"
        ||!source_offset(source.getter))return -1;
    struct InstanceArgs{Ptr context,result;} args{owner,0};invoke(reinterpret_cast<Ptr>(gameplay),get_instance,&args);
    if(!object(args.result)||!proxy_belongs_to(source.proxy,args.result)
        ||original_owned_offset+16>static_cast<uint32_t>(type(source.proxy)->GetPropertiesSize()))return -1;
    auto a=read<Array>(source.proxy+original_owned_offset);
    if(!bounded(a,4))return -1;
    for(int i=0;i<a.num;i++)if(read<int32_t>(a.data+i*4)==card)return 1;
    return 0;
}
struct Binding {
    struct BehaviorRecipient{Identity receiver;U::UFunction* function;};
    Identity net,owner,state,performer,controller,quit_receiver;
    U::FProperty *player_action{},*action_type{},*action_roles{},*card_data{},*card_characters{},*card_data_id{};
    U::UFunction *action_rep{},*action_notice{},*playing_notification{};
    U::FProperty *card{},*transform{},*males{},*speed{},*blend{},*rpc_speed{},*rpc_blend{},*anim_state{},*controller_state{},*no533_reserved{};
    U::UFunction *rep{},*end_play{},*client_state{},*escape{},*quit_notification{},*no533_rep{},*c2s_male{},*s2c_male{};
    U::FStructProperty *male_param{};
    std::vector<U::UFunction*> server_calls;
    std::vector<U::UFunction*> performer_server_calls;
    std::vector<BehaviorRecipient> behavior_recipients;
};
static Binding bound;
static bool active,ending;
static int32_t local_card=-1;
static int32_t old_anim_state;
static std::array<unsigned char,96> old_transform;
static void* old_males;
static bool resolving;
static const char* binding_issue="unresolved";
static uint64_t generation,pending_end_generation;
static H::GlobalCallbackId pending_end;
static void *old_action{},*local_action{},*request_males{};
static std::array<unsigned char,96> request_transform;
static bool response_pending,action_reply_observed,awaiting_action_reply;
static H::GlobalCallbackId pending_response;
static bool equal_action(Ptr left,Ptr right) {
    if(!readable(left,24)||!readable(right,24))return false;
    if(read<uint8_t>(at(left,bound.action_type))!=read<uint8_t>(at(right,bound.action_type)))return false;
    auto a=read<Array>(at(left,bound.action_roles)),b=read<Array>(at(right,bound.action_roles));
    return bounded(a,4,64)&&bounded(b,4,64)&&a.num==b.num
        &&(!a.num||!std::memcmp(reinterpret_cast<void*>(a.data),reinterpret_cast<void*>(b.data),a.num*4));
}
#include "local_stats.h"
static void discard() {
    stats_finish();
    if(old_males&&bound.males)bound.males->DestroyAndFreeValue(old_males);
    if(request_males&&bound.males)bound.males->DestroyAndFreeValue(request_males);
    if(old_action&&bound.player_action)bound.player_action->DestroyAndFreeValue(old_action);
    if(local_action&&bound.player_action)bound.player_action->DestroyAndFreeValue(local_action);
    old_males=request_males=old_action=local_action=nullptr;
    active=ending=response_pending=awaiting_action_reply=false;local_card=-1;++generation;pending_end_generation=0;
}
struct InternalScope {bool previous{internal_call};InternalScope(){internal_call=true;}~InternalScope(){internal_call=previous;}};
static bool local_owner(Ptr net,Ptr& owner) {
    if(!object(net))return false;
    owner=0;invoke(net,get_owner,&owner);if(!object(owner))return false;
    struct ControllerArgs{Ptr context;int32_t index;uint32_t pad;Ptr result;} args{owner,0,0,0};
    invoke(reinterpret_cast<Ptr>(gameplay),get_controller,&args);
    return args.result==owner;
}
static bool behavior_recipients(Ptr owner,Binding& next) {
    struct Args{Ptr context,cls,result;} args{owner,reinterpret_cast<Ptr>(behavior_class),0};
    invoke(reinterpret_cast<Ptr>(subsystem_library),get_behavior_subsystem,&args);
    if(!object(args.result)){binding_issue="behavior_subsystem_missing";return false;}
    auto* delegates=field<U::FMulticastInlineDelegateProperty>(type(args.result),L"OnLocalPlayerBehaviorChanged",16);
    if(!delegates){binding_issue="behavior_delegate_layout";return false;}
    auto list=read<Array>(at(args.result,delegates));
    if(!bounded(list,16,32)){binding_issue="behavior_delegate_array";return false;}
    // An empty multicast is valid (observed in a single-player room). There
    // are no behavior recipients to isolate; it is not a missing capability.
    if(!list.num){log("BEHAVIOR_BINDINGS empty_valid");return true;}
    for(int32_t i=0;i<list.num;i++) {
        auto entry=list.data+16*i;auto index=read<int32_t>(entry),serial=read<int32_t>(entry+4);
        if(index<0||index>=U::FUObjectArray::GetNumElements())return false;
        auto* item=U::FUObjectArray::IndexToObject(index);
        if(!item||item->GetSerialNumber()!=serial)return false;
        auto receiver=reinterpret_cast<Ptr>(item->GetUObject());auto id=identify(receiver);
        if(!id.pointer)return false;
        auto name=read<U::FName>(entry+8).ToString();
        auto* fn=obj(receiver)->GetFunctionByNameInChain(name.c_str());
        if(!parameters(fn,{{0,1}}))return false;
        next.behavior_recipients.push_back({id,fn});
    }
    return true;
}
static bool exit_controller(Binding& next) {
    // Follow only the performer's existing subscriptions, once at deployment.
    // ExeExit is not reflected; its original reflected ESC entry reaches it
    // from the prepared state, and EventExeExit identifies completion.
    auto performer=next.performer.pointer;
    auto* playing=field<U::FMulticastInlineDelegateProperty>(type(performer),L"EventOnPlaying",16);
    if(!playing)return false;
    auto listeners=read<Array>(at(performer,playing));if(!bounded(listeners,16,32))return false;
    for(int32_t i=0;i<listeners.num;i++) {
        auto entry=listeners.data+i*16;int32_t index=read<int32_t>(entry),serial=read<int32_t>(entry+4);
        if(index<0||index>=U::FUObjectArray::GetNumElements())continue;
        auto* item=U::FUObjectArray::IndexToObject(index);if(!item||item->GetSerialNumber()!=serial)continue;
        auto controller=reinterpret_cast<Ptr>(item->GetUObject());
        if(!object(controller)||read<U::FName>(entry+8).ToString()!=L"OnHPerformerPlaying"
            ||reference(controller,L"MyHPerformer")!=performer)continue;
        auto* escape=obj(controller)->GetFunctionByNameInChain(L"HandleEscKeyDown");
        auto* current=field<U::FIntProperty>(type(controller),L"CurrAnimState",4);
        auto* done=field<U::FMulticastInlineDelegateProperty>(type(controller),L"EventExeExit",16);
        if(!parameters(escape,{})||!current||!done)continue;
        auto completion=read<Array>(at(controller,done));if(!bounded(completion,16,32))continue;
        for(int32_t j=0;j<completion.num;j++) {
            auto endpoint=completion.data+j*16;int32_t n=read<int32_t>(endpoint),s=read<int32_t>(endpoint+4);
            if(n<0||n>=U::FUObjectArray::GetNumElements())continue;
            auto* target=U::FUObjectArray::IndexToObject(n);if(!target||target->GetSerialNumber()!=s)continue;
            auto receiver=reinterpret_cast<Ptr>(target->GetUObject());
            if(!object(receiver)||read<U::FName>(endpoint+8).ToString()!=L"OnQuitHState")continue;
            auto* notification=obj(receiver)->GetFunctionByNameInChain(L"OnQuitHState");
            if(!parameters(notification,{}))continue;
            next.playing_notification=obj(controller)->GetFunctionByNameInChain(L"OnHPerformerPlaying");
            if(!parameters(next.playing_notification,{{0,8}}))continue;
            next.controller=identify(controller);next.controller_state=current;next.escape=escape;
            next.quit_receiver=identify(receiver);next.quit_notification=notification;return true;
        }
    }
    return false;
}
static bool resolve(Ptr net,Ptr owner) {
    binding_issue="player_state_or_performer";
    auto state=reference(owner,L"CachePlayerState");if(!object(state))state=reference(owner,L"PlayerState");
    auto performer=reference(state,L"HPerformer");
    if(!object(state)||!object(performer))return false;
    if(live(bound.net)&&bound.net.pointer==net&&live(bound.performer)&&bound.performer.pointer==performer
        &&live(bound.controller)&&live(bound.quit_receiver)) {
        // The behavior delegate is read only when a new experiment is started,
        // so bindings added since a previous session are included as well.
        if(active)return true;
        binding_issue="behavior_bindings";bound.behavior_recipients.clear();return behavior_recipients(owner,bound);
    }
    if(active)return false;
    Binding next;next.net=identify(net);next.owner=identify(owner);next.state=identify(state);next.performer=identify(performer);
    binding_issue="local_response_action_interface";
    next.player_action=field<U::FStructProperty>(type(state),L"PlayerAction",24);
    auto* action_struct=next.player_action?static_cast<U::FStructProperty*>(next.player_action)->GetStruct().Get():nullptr;
    if(!action_struct||action_struct->GetName()!=L"PlayerActionInfo")return false;
    next.action_type=field<U::FByteProperty>(action_struct,L"Type",1);
    next.action_roles=field<U::FArrayProperty>(action_struct,L"Roles",16);
    if(!next.action_type||!next.action_roles||next.action_type->GetOffset_Internal()!=0||next.action_roles->GetOffset_Internal()!=8)return false;
    auto* inner=static_cast<U::FArrayProperty*>(next.action_roles)->GetInner();
    if(!inner||!inner->IsA(U::FIntProperty::StaticClass())||inner->GetElementSize()!=4)return false;
    next.action_rep=obj(state)->GetFunctionByNameInChain(L"OnRep_PlayerAction");
    next.action_notice=obj(owner)->GetFunctionByNameInChain(L"OnLocalPlayerActionChanged");
    if(!parameters(next.action_rep,{{0,24}})||!parameters(next.action_notice,{{0,4},{4,1},{5,1},{8,16}}))return false;
    auto* old=field<U::FStructProperty>(next.action_rep,L"OldPlayerAction",24);
    if(!old||static_cast<U::FStructProperty*>(old)->GetStruct().Get()!=action_struct)return false;
    next.card_data=field<U::FStructProperty>(type(performer),L"CardData",280);
    auto* card_struct=next.card_data?static_cast<U::FStructProperty*>(next.card_data)->GetStruct().Get():nullptr;
    if(!card_struct||card_struct->GetName()!=L"HM_DataAnimCard")return false;
    next.card_characters=field<U::FArrayProperty>(card_struct,L"Character",16);
    next.card_data_id=field<U::FIntProperty>(card_struct,L"ID",4);
    if(!next.card_characters||!next.card_data_id)return false;
    inner=static_cast<U::FArrayProperty*>(next.card_characters)->GetInner();
    if(!inner||!inner->IsA(U::FEnumProperty::StaticClass())||inner->GetElementSize()!=1)return false;
    auto* cls=type(performer);
    binding_issue="local_performer_ownership";
    auto* mine=field<U::FBoolProperty>(cls,L"IsMyHPerformer",1);
    if(!mine||!static_cast<U::FBoolProperty*>(mine)->IsNativeBool()||read<uint8_t>(at(performer,mine))!=1)return false;
    next.card=field<U::FIntProperty>(cls,L"CardId",4);
    next.transform=field<U::FStructProperty>(cls,L"HSpawnTransform",96);
    next.males=field<U::FArrayProperty>(cls,L"MaleAppearance",16);
    next.speed=field<U::FDoubleProperty>(cls,L"AnimSpeed",8);
    next.blend=field<U::FDoubleProperty>(cls,L"AnimBlend",8);
    next.rpc_speed=field<U::FDoubleProperty>(cls,L"RPCTargetSpeed",8);
    next.rpc_blend=field<U::FDoubleProperty>(cls,L"RPCTargetBlend",8);
    next.no533_reserved=field<U::FBoolProperty>(cls,L"bNo533SceneReserved",1);
    next.anim_state=field<U::FIntProperty>(cls,L"AnimState",4);
    next.rep=obj(performer)->GetFunctionByNameInChain(L"OnRep_CardID");
    next.end_play=obj(performer)->GetFunctionByNameInChain(L"ReceiveEndPlay");
    next.client_state=obj(performer)->GetFunctionByNameInChain(L"ClientChangeState");
    next.no533_rep=obj(performer)->GetFunctionByNameInChain(L"OnRep_No533SceneReservation");
    if(!parameters(next.no533_rep,{}))next.no533_rep=nullptr;
    next.c2s_male=obj(performer)->GetFunctionByNameInChain(L"C2S_SetMaleAppearance");
    next.s2c_male=obj(performer)->GetFunctionByNameInChain(L"S2C_SetMaleAppearance");
    if(next.c2s_male&&next.s2c_male) {
        auto* p1=property(next.c2s_male,L"Data");
        auto* p2=property(next.s2c_male,L"Data");
        if(p1&&p2&&p1->IsA(U::FStructProperty::StaticClass())&&p2->IsA(U::FStructProperty::StaticClass())
           &&static_cast<U::FStructProperty*>(p1)->GetStruct()==static_cast<U::FStructProperty*>(p2)->GetStruct()
           &&p1->GetOffset_Internal()==0&&p2->GetOffset_Internal()==0)
            next.male_param=static_cast<U::FStructProperty*>(p1);
        else {next.c2s_male=next.s2c_male=nullptr;}
    } else {next.c2s_male=next.s2c_male=nullptr;}
    binding_issue="performer_fields_or_state_bridge";
    if(!next.card||!next.transform||!next.males||!next.speed||!next.blend||!next.anim_state
        ||!parameters(next.rep,{})||!parameters(next.client_state,{{0,1},{1,1}}))return false;
    auto* source_males=field<U::FArrayProperty>(play_request,L"Males",16);
    auto* source_transform=field<U::FStructProperty>(play_request,L"position",96);
    auto* dest_element=static_cast<U::FArrayProperty*>(next.males)->GetInner();
    auto* source_element=source_males?static_cast<U::FArrayProperty*>(source_males)->GetInner():nullptr;
    binding_issue="request_transform_or_male_type";
    if(!source_transform||static_cast<U::FStructProperty*>(next.transform)->GetStruct()!=static_cast<U::FStructProperty*>(source_transform)->GetStruct()
        ||!dest_element||!source_element||!dest_element->IsA(U::FStructProperty::StaticClass())||!source_element->IsA(U::FStructProperty::StaticClass())
        ||static_cast<U::FStructProperty*>(dest_element)->GetStruct()!=static_cast<U::FStructProperty*>(source_element)->GetStruct())return false;
    // Enumerate only this known class's reflected functions, once per local
    // context. No actor/object discovery occurs in the playback path.
    auto* cls_net=type(net);
    while(cls_net&&cls_net->GetName()!=L"ActorComponent") {
        for(auto* fn:cls_net->ForEachFunction())if(fn&&(fn->GetFunctionFlags()&U::FUNC_NetServer))next.server_calls.push_back(fn);
        cls_net=cls_net->GetSuperStruct();
    }
    auto* cls_performer=cls;
    while(cls_performer&&cls_performer->GetName()!=L"Actor") {
        for(auto* fn:cls_performer->ForEachFunction())if(fn&&(fn->GetFunctionFlags()&U::FUNC_NetServer))next.performer_server_calls.push_back(fn);
        cls_performer=cls_performer->GetSuperStruct();
    }
    binding_issue="network_isolation_functions";
    if(std::find(next.server_calls.begin(),next.server_calls.end(),state_request)==next.server_calls.end()
        ||std::find(next.server_calls.begin(),next.server_calls.end(),play_request)==next.server_calls.end())return false;
    binding_issue="behavior_bindings";
    if(!behavior_recipients(owner,next))return false;
    binding_issue="local_exit_controller_unavailable";
    if(!exit_controller(next))return false;
    bound=std::move(next);return true;
}
static void restore_action_reply() {
    if(!old_action||!local_action||!live(bound.state))return;
    auto current=at(bound.state.pointer,bound.player_action);
    if(!equal_action(current,reinterpret_cast<Ptr>(local_action)))return;
    bound.player_action->CopyCompleteValue(reinterpret_cast<void*>(current),old_action);
    invoke(bound.state.pointer,bound.action_rep,local_action);
    log_card("LOCAL_REPLY player_action_restored",local_card);
}
static void end_local(const char* reason,bool restore_action=true) {
    if(!active||ending)return;
    ending=true;stats_finish();log_card(reason,local_card);
    try {
        InternalScope scope;
        // Emulate only this local session's replicated stop. A genuine new
        // server card or action takes precedence over our old snapshot.
        if(!response_pending&&live(bound.performer)&&read<int32_t>(at(bound.performer.pointer,bound.card))==local_card) {
            write<int32_t>(at(bound.performer.pointer,bound.card),-1);
            invoke(bound.performer.pointer,bound.rep);
            if(live(bound.performer)&&read<int32_t>(at(bound.performer.pointer,bound.card))==-1) {
                write<int32_t>(at(bound.performer.pointer,bound.anim_state),old_anim_state);
                std::memcpy(reinterpret_cast<void*>(at(bound.performer.pointer,bound.transform)),old_transform.data(),96);
                if(old_males)bound.males->CopyCompleteValue(reinterpret_cast<void*>(at(bound.performer.pointer,bound.males)),old_males);
            }
        }
        if(restore_action)restore_action_reply();
    } catch(const std::exception& error) {log("LOCAL_CLEANUP_FAILED");log(error.what());}
    discard();
}
static void complete_exit_on_tick(H::TCallbackIterationData<void>&,U::UEngine*,float,bool) {
    pending_end=0;
    if(GetCurrentThreadId()==game_thread&&active&&pending_end_generation==generation)
        end_local("LOCAL_REPLY stop");
}
static void schedule_end() {
    pending_end_generation=generation;
    if(pending_end)return;
    // Back's original stack executes ExeExit before this one-shot reply.
    pending_end=H::RegisterEngineTickPostCallback(complete_exit_on_tick,
        {true,false,L"FDLocalExperiments",L"local_stop_reply"});
    if(!pending_end)log("LOCAL_END_SCHEDULER_UNAVAILABLE");
}
static void local_state(void* args) {
    if(!readable(reinterpret_cast<Ptr>(args),1)||!live(bound.performer)||response_pending||ending)return;
    auto state=read<uint8_t>(reinterpret_cast<Ptr>(args));
    if(state==back_state){log_card("LOCAL_EXIT_REQUEST",local_card);schedule_end();return;}
    if(static_cast<int32_t>(state)>max_sex_state)return;
    if(state>=8&&state<=10&&read<int32_t>(at(bound.performer.pointer,bound.anim_state))==state+5)return;
    auto expected=generation;
    auto queued=H::RegisterEngineTickPostCallback([state,expected](H::TCallbackIterationData<void>&,U::UEngine*,float,bool){
        if(GetCurrentThreadId()!=game_thread||!active||ending||generation!=expected||!live(bound.performer))return;
        // Original Out receives its original exit-animation response. A
        // subsequent Back follows original ExeExit; no forced controller state.
        unsigned char target=(stats_climax_flags[state]&1)?stats_climax_target():0;
        unsigned char response[2]{state,target};InternalScope scope;
        stats_climax_reply(state,target);
        invoke(bound.performer.pointer,bound.client_state,response);
        log_card("LOCAL_REPLY animation_state",local_card);
    },{true,false,L"FDLocalExperiments",L"local_animation_reply"});
    if(!queued)log("LOCAL_STATE_REPLY_SCHEDULER_UNAVAILABLE");
}
static bool valid_transform(Ptr p) {
    if(!readable(p,96))return false;
    double norm{};
    for(int i=0;i<4;i++){auto q=read<double>(p+i*8);if(!std::isfinite(q))return false;norm+=q*q;}
    if(std::abs(norm-1)>0.01)return false;
    for(int i=0;i<3;i++)if(!std::isfinite(read<double>(p+32+i*8))||std::abs(read<double>(p+32+i*8))>1e8
        ||!std::isfinite(read<double>(p+64+i*8))||read<double>(p+64+i*8)<=0)return false;
    return true;
}
static bool deliver_action_reply() {
    if(!awaiting_action_reply||!active||!live(bound.performer)||!live(bound.state))return false;
    auto definition=at(bound.performer.pointer,bound.card_data);
    if(read<int32_t>(at(definition,bound.card_data_id))!=local_card)return false;
    if(!equal_action(at(bound.state.pointer,bound.player_action),reinterpret_cast<Ptr>(old_action)))
        throw std::runtime_error("reply_action_context_changed");
    InternalScope scope;
    auto card=at(bound.performer.pointer,bound.card_data);
        auto characters=read<Array>(at(card,bound.card_characters));
    if(!bounded(characters,1,64)||!characters.num)throw std::runtime_error("reply_characters_unavailable");
    std::array<int32_t,64> females{};int count=female_ids_fn(females.data(),64);
    if(count<1||count>64)throw std::runtime_error("reply_female_catalogue_unavailable");
    std::vector<int32_t> roles;
    for(int i=0;i<characters.num;i++) {
        int32_t role=read<uint8_t>(characters.data+i);
        if(std::find(females.begin(),females.begin()+count,role)!=females.begin()+count
           &&std::find(roles.begin(),roles.end(),role)==roles.end())roles.push_back(role);
    }
    if(!stats_prepare(roles))log_card("LOCAL_STATS unavailable_layout; playback_retained",local_card);
    local_action=bound.player_action->AllocateAndInitializeValue();
    if(!local_action)throw std::runtime_error("reply_action_allocation_failed");
    write<uint8_t>(at(reinterpret_cast<Ptr>(local_action),bound.action_type),2);
    Array role_list{reinterpret_cast<Ptr>(roles.data()),static_cast<int32_t>(roles.size()),static_cast<int32_t>(roles.size())};
    bound.action_roles->CopyCompleteValue(reinterpret_cast<void*>(at(reinterpret_cast<Ptr>(local_action),bound.action_roles)),&role_list);
    bound.player_action->CopyCompleteValue(reinterpret_cast<void*>(at(bound.state.pointer,bound.player_action)),local_action);
    awaiting_action_reply=false;action_reply_observed=false;
    invoke(bound.state.pointer,bound.action_rep,old_action);
    if(!action_reply_observed)throw std::runtime_error("reply_action_notification_not_observed");
    log_card("LOCAL_REPLY deployment_success action_notification_observed",local_card);
    return true;
}
static void deliver_start(H::TCallbackIterationData<void>&,U::UEngine*,float,bool) {
    pending_response=0;
    if(GetCurrentThreadId()!=game_thread||!active||!response_pending)return;
    if(!live(bound.net)||!live(bound.owner)||!live(bound.state)||!live(bound.performer)
       ||read<int32_t>(at(bound.performer.pointer,bound.card))!=-1
       ||!equal_action(at(bound.state.pointer,bound.player_action),reinterpret_cast<Ptr>(old_action))) {
        log_card("LOCAL_REPLY cancelled_context_changed",local_card);discard();return;
    }
    try {
        InternalScope scope;
        bound.males->CopyCompleteValue(reinterpret_cast<void*>(at(bound.performer.pointer,bound.males)),request_males);
        std::memcpy(reinterpret_cast<void*>(at(bound.performer.pointer,bound.transform)),request_transform.data(),96);
        write<int32_t>(at(bound.performer.pointer,bound.anim_state),1);
        write<int32_t>(at(bound.performer.pointer,bound.card),local_card);
        response_pending=false;awaiting_action_reply=true;
        invoke(bound.performer.pointer,bound.rep);
        if(!active||!live(bound.performer))return;
        if(awaiting_action_reply&&!deliver_action_reply())log_card("LOCAL_REPLY waiting_for_original_resource_event",local_card);
        bound.males->DestroyAndFreeValue(request_males);request_males=nullptr;
    } catch(const std::exception& error) {
        log(error.what());end_local("LOCAL_REPLY rollback");
    }
}
static bool start_local(Ptr net,Ptr owner,void* parameters) {
    if(active)end_local("LOCAL_REPLACE");
    if(!resolve(net,owner))return false;
    binding_issue="request_payload";
    auto p=reinterpret_cast<Ptr>(parameters);auto card=read<int32_t>(p);
    auto* element=static_cast<U::FArrayProperty*>(bound.males)->GetInner();
    if(!valid_transform(p+16)||!bounded(read<Array>(p+112),element->GetElementSize(),16))return false;
    binding_issue="local_reply_context_busy";
    if(read<int32_t>(at(bound.performer.pointer,bound.card))!=-1
       ||read<uint8_t>(at(at(bound.state.pointer,bound.player_action),bound.action_type))!=0)return false;
    std::array<int32_t,64> females{};
    binding_issue="local_reply_female_catalogue";
    if(female_ids_fn(females.data(),64)<1)return false;
    old_anim_state=read<int32_t>(at(bound.performer.pointer,bound.anim_state));
    std::memcpy(old_transform.data(),reinterpret_cast<void*>(at(bound.performer.pointer,bound.transform)),96);
    std::memcpy(request_transform.data(),reinterpret_cast<void*>(p+16),96);
    binding_issue="local_reply_value_copy";
    try {
        old_males=bound.males->AllocateAndInitializeValue();
        request_males=bound.males->AllocateAndInitializeValue();
        old_action=bound.player_action->AllocateAndInitializeValue();
        if(!old_males||!request_males||!old_action)throw std::runtime_error("reply_snapshot_allocation_failed");
        bound.males->CopyCompleteValue(old_males,reinterpret_cast<void*>(at(bound.performer.pointer,bound.males)));
        bound.males->CopyCompleteValue(request_males,reinterpret_cast<void*>(p+112));
        bound.player_action->CopyCompleteValue(old_action,reinterpret_cast<void*>(at(bound.state.pointer,bound.player_action)));
        active=response_pending=true;local_card=card;++generation;
        // Model a received network result after the submit stack unwinds.
        // Snapshot nontrivial values now; never retain the RPC parameter buffer.
        auto expected=generation;
        pending_response=H::RegisterEngineTickPostCallback([expected](H::TCallbackIterationData<void>& event,U::UEngine* engine,float delta,bool idle){
            if(generation==expected)deliver_start(event,engine,delta,idle);
        },{true,false,L"FDLocalExperiments",L"local_deployment_reply"});
        if(!pending_response)throw std::runtime_error("reply_scheduler_unavailable");
        log_card("LOCAL_REQUEST intercepted reply_queued",card);return true;
    } catch(const std::exception& error) {log(error.what());discard();return false;}
}
static void pre(H::TCallbackIterationData<void>& event,U::UObject* receiver,U::UFunction* f,void* args) {
    // Idle events have no playback work or object/property validation.
    if(!active&&f!=play_request)return;
    if(GetCurrentThreadId()!=game_thread)return;
    auto context=reinterpret_cast<Ptr>(receiver);
    if(active&&internal_call&&context==bound.owner.pointer&&f==bound.action_notice
       &&readable(reinterpret_cast<Ptr>(args),6)&&read<uint8_t>(reinterpret_cast<Ptr>(args)+5)==2)action_reply_observed=true;
    if(active&&awaiting_action_reply&&context==bound.controller.pointer&&f==bound.playing_notification) {
        try {if(!deliver_action_reply())log_card("LOCAL_REPLY definition_unavailable_at_resource_event",local_card);}
        catch(const std::exception& error) {log(error.what());schedule_end();}
    }
    if(active&&!internal_call&&context==bound.state.pointer&&f==bound.action_rep) {
        end_local("LOCAL_RELINQUISH replicated_action",false);return;
    }
    if(active) {
        for(const auto& recipient:bound.behavior_recipients)if(context==recipient.receiver.pointer&&f==recipient.function&&live(recipient.receiver)
            &&readable(reinterpret_cast<Ptr>(args),1)&&read<uint8_t>(reinterpret_cast<Ptr>(args))==experiment_behavior) {
            event.PreventOriginalFunctionCall();return;
        }
    }
    if(active&&context==bound.net.pointer) {
        if(!live(bound.net)||!live(bound.owner)||!live(bound.state)||!live(bound.performer)){discard();return;}
        for(auto* server:bound.server_calls)if(f==server&&f!=play_request) {
            event.PreventOriginalFunctionCall();
            if(f==state_request&&!internal_call)local_state(args);
            else if(f==notify_state&&!internal_call&&!response_pending&&readable(reinterpret_cast<Ptr>(args),4)) {
                auto state=read<int32_t>(reinterpret_cast<Ptr>(args));
                if(state>=0&&state<=32)write<int32_t>(at(bound.performer.pointer,bound.anim_state),state);
            } else if(change_speed&&f==change_speed&&!internal_call&&!response_pending&&readable(reinterpret_cast<Ptr>(args),8)) {
                double speed=read<double>(reinterpret_cast<Ptr>(args));
                if(std::isfinite(speed)&&speed>=0.0&&speed<=10.0) {
                    write<double>(at(bound.performer.pointer,bound.speed),speed);
                    if(bound.rpc_speed)write<double>(at(bound.performer.pointer,bound.rpc_speed),speed);
                }
            } else if(change_blend&&f==change_blend&&!internal_call&&!response_pending&&readable(reinterpret_cast<Ptr>(args),8)) {
                double blend=read<double>(reinterpret_cast<Ptr>(args));
                if(std::isfinite(blend)&&blend>=-10.0&&blend<=10.0) {
                    write<double>(at(bound.performer.pointer,bound.blend),blend);
                    if(bound.rpc_blend)write<double>(at(bound.performer.pointer,bound.rpc_blend),blend);
                }
            } else if(set_no533&&f==set_no533&&!internal_call&&!response_pending&&bound.no533_reserved&&readable(reinterpret_cast<Ptr>(args),1)) {
                uint8_t flag=read<uint8_t>(reinterpret_cast<Ptr>(args))?1:0;
                write<uint8_t>(at(bound.performer.pointer,bound.no533_reserved),flag);
                if(bound.no533_rep){InternalScope scope;invoke(bound.performer.pointer,bound.no533_rep);}
            }
            return;
        }
    }
    if(active&&context==bound.performer.pointer) {
        if(!live(bound.performer)){discard();return;}
        for(auto* server:bound.performer_server_calls)if(f==server) {
            event.PreventOriginalFunctionCall();
            if(bound.c2s_male&&bound.s2c_male&&bound.male_param&&f==bound.c2s_male&&!internal_call&&!response_pending&&args) {
                void* copy=bound.male_param->AllocateAndInitializeValue();
                if(copy) {
                    bound.male_param->CopyCompleteValue(copy,args);
                    InternalScope scope;
                    invoke(bound.performer.pointer,bound.s2c_male,copy);
                    bound.male_param->DestroyAndFreeValue(copy);
                }
            }
            return;
        }
    }
    if(internal_call||resolving)return;
    if(active&&context==bound.performer.pointer&&f==bound.rep) {
        // Genuine incoming replicated state has priority over local overlays.
        log_card("LOCAL_RELINQUISH replicated_card",local_card);
        {InternalScope scope;restore_action_reply();}discard();return;
    }
    if(active&&context==bound.performer.pointer&&f==bound.end_play){log_card("LOCAL_TEARDOWN",local_card);discard();return;}
    if(f!=play_request)return;
    if(!readable(reinterpret_cast<Ptr>(args),128))return;
    if(active&&(!live(bound.net)||!live(bound.owner)||!live(bound.state)||!live(bound.performer)))discard();
    struct ResolveScope{ResolveScope(){resolving=true;}~ResolveScope(){resolving=false;}} scope;
    Ptr owner{};if(!local_owner(context,owner))return;
    auto card=read<int32_t>(reinterpret_cast<Ptr>(args));int real=owned(card,owner);
    if(real==1){if(active)end_local("LOCAL_END owned_request");log_card("OWNED_FORWARD",card);return;}
    if(real<0){if(active)end_local("LOCAL_END ownership_unavailable");log_card("UNAVAILABLE original_ownership_or_context",card);return;}
    event.PreventOriginalFunctionCall();
    if(!start_local(context,owner,args)) {
        log_card(binding_issue,card);
        if(object(context)) {InternalScope internal;invoke(context,refuse_reply,&card);}
    }
}
extern "C" __declspec(dllexport) int luaopen_fd_local_experiments(void*) {
    if(pre_id){status(true,"ready");return 0;}
    HMODULE module{};GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
        reinterpret_cast<LPCWSTR>(&luaopen_fd_local_experiments),&module);
    wchar_t path[32768]{};GetModuleFileNameW(module,path,32768);directory=path;directory.resize(directory.find_last_of(L'\\'));
    try {
        if(!RC::UE4SSRuntime::IsEngineTickAvailable()||!RC::UE4SSRuntime::IsProcessEventAvailable())throw std::runtime_error("playback_or_exit_hook_unavailable");
        HMODULE pose=GetModuleHandleW(L"fd_pose_unlock_v04.dll");
        if(!pose)throw std::runtime_error("pose_module_not_loaded");
        GetModuleFileNameW(pose,path,32768);
        auto expected=directory+L"\\fd_pose_unlock_v04.dll";
        if(_wcsicmp(path,expected.c_str()))throw std::runtime_error("pose_module_path_mismatch");
        source_fn=reinterpret_cast<SourceFn>(GetProcAddress(pose,"fd_pose_playback_source"));
        female_ids_fn=reinterpret_cast<FemalesFn>(GetProcAddress(pose,"fd_pose_playback_females"));
        play_request=function(L"/Script/Angelscript.U_RoomHNetCom:Server_PlayHCard");
        get_owner=function(L"/Script/Engine.ActorComponent:GetOwner");
        get_controller=function(L"/Script/Engine.GameplayStatics:GetPlayerController");
        get_instance=function(L"/Script/Engine.GameplayStatics:GetGameInstance");
        state_event=function(L"/Script/Angelscript.A_ClientHController:EventStateChange");
        state_request=function(L"/Script/Angelscript.U_RoomHNetCom:Server_HStateChange");
        refuse_reply=function(L"/Script/Angelscript.U_RoomHNetCom:Client_RefusePlayHCard");
        notify_state=function(L"/Script/Angelscript.U_RoomHNetCom:Server_NotifyHStateChanged");
        change_speed=function(L"/Script/Angelscript.U_RoomHNetCom:Server_ChangeHSpeed");
        if(!parameters(change_speed,{{0,8}}))change_speed=nullptr;
        change_blend=function(L"/Script/Angelscript.U_RoomHNetCom:Server_ChangeHBlend");
        if(!parameters(change_blend,{{0,8}}))change_blend=nullptr;
        set_no533=function(L"/Script/Angelscript.U_RoomHNetCom:Server_SetNo533PreviewScene");
        if(!parameters(set_no533,{{0,1}}))set_no533=nullptr;
        gameplay=U::UObjectGlobals::StaticFindObject(nullptr,nullptr,L"/Script/Engine.Default__GameplayStatics");
        behavior_class=U::UObjectGlobals::StaticFindObject<U::UClass*>(nullptr,nullptr,L"/Script/Paralogue.PlayerBehaviorSubsystem");
        subsystem_library=U::UObjectGlobals::StaticFindObject(nullptr,nullptr,L"/Script/Engine.Default__SubsystemBlueprintLibrary");
        auto* behavior_update=function(L"/Script/Paralogue.PlayerBehaviorSubsystem:UpdatePlayerBehavior");
        if(!source_fn||!female_ids_fn||!parameters(play_request,{{0,4},{16,96},{112,16}})||!parameters(get_owner,{{0,8}})
            ||!parameters(get_controller,{{0,8},{8,4},{16,8}})||!parameters(get_instance,{{0,8},{8,8}})
            ||!gameplay||!parameters(state_event,{{0,1}})||!parameters(state_request,{{0,1}})||!parameters(refuse_reply,{{0,4}})||!parameters(notify_state,{{0,4}}))throw std::runtime_error("playback_interface_unavailable");
        if(!behavior_class||!subsystem_library||!parameters(behavior_update,{{0,1}}))throw std::runtime_error("behavior_interface_unavailable");
        for(auto* parent=behavior_class->GetSuperStruct();parent;parent=parent->GetSuperStruct()) {
            if(parent->GetName()==L"GameInstanceSubsystem") {get_behavior_subsystem=function(L"/Script/Engine.SubsystemBlueprintLibrary:GetGameInstanceSubsystem");break;}
            if(parent->GetName()==L"WorldSubsystem") {get_behavior_subsystem=function(L"/Script/Engine.SubsystemBlueprintLibrary:GetWorldSubsystem");break;}
        }
        if(!parameters(get_behavior_subsystem,{{0,8},{8,8},{16,8}}))throw std::runtime_error("behavior_subsystem_unavailable");
        for(auto* value:behavior_update->ForEachProperty())if(value&&value->IsA(U::FEnumProperty::StaticClass())) {
            auto* values=static_cast<U::FEnumProperty*>(value)->GetEnum().Get();
            if(!values)break;
            for(int64_t n=0;n<256;n++) {auto name=values->GetNameByValue(n).ToString();if(name==L"E_H"||name.ends_with(L"::E_H")){experiment_behavior=static_cast<int32_t>(n);break;}}
            break;
        }
        if(experiment_behavior<0)throw std::runtime_error("experiment_behavior_enum_unavailable");
        // The enum value is resolved below before hooks may change playback.
        auto* state=field<U::FEnumProperty>(state_event,L"In_State",1);
        if(!state)throw std::runtime_error("exit_state_enum_unavailable");
        auto* values=static_cast<U::FEnumProperty*>(state)->GetEnum().Get();
        if(!values)throw std::runtime_error("exit_state_enum_unavailable");
        max_sex_state=12;
        for(int64_t n=0;n<256;n++) {
            auto name=values->GetNameByValue(n).ToString();
            if(name.empty()||name==L"None"||name.ends_with(L"_MAX"))continue;
            if(n>max_sex_state&&n<64)max_sex_state=static_cast<int32_t>(n);
            if(name.find(L"ClimaxF")!=std::wstring::npos)stats_climax_flags[n]|=1;
            if(name.find(L"ClimaxT")!=std::wstring::npos)stats_climax_flags[n]|=2;
            if(name==L"Back"||name.ends_with(L"::Back"))back_state=static_cast<int32_t>(n);
            if(name==L"Out"||name.ends_with(L"::Out"))out_state=static_cast<int32_t>(n);
        }
        if(back_state<0||out_state<0)throw std::runtime_error("exit_request_states_unavailable");
        game_thread=GetCurrentThreadId();
        pre_id=H::RegisterProcessEventPreCallback(pre,{false,false,L"FDLocalExperiments",L"owned_or_local"});
        if(!pre_id)throw std::runtime_error("playback_callback_unavailable");
        log("READY event_only; genuine_owned_forwarded; unowned_client_only; simulated_replication_reply; temporary_local_stats; session_frame_math_only; no_timer; pending_game_verification");
        status(true,"ready");
    } catch(const std::exception& error) {
        if(pre_id)H::UnregisterCallback(pre_id);pre_id=0;
        log(error.what());
        status(false,error.what());
    }
    return 0;
}
