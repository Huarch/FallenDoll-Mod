// Exact Playtest candidate. UE4SS's shared ProcessEvent callbacks avoid detouring
// AS functions with Func=0 and do not overlap the existing unlock Mod's detours.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#ifdef FD_SCENE_TEST
#include "fixture_sdk.h"
#else
#include <Unreal/Hooks/Hooks.hpp>
#include <Unreal/UObject.hpp>
#include <Unreal/UObjectArray.hpp>
#include <Unreal/CoreUObject/UObject/Class.hpp>
#include <Unreal/CoreUObject/UObject/UnrealType.hpp>
#include <Unreal/Property/FEnumProperty.hpp>
#include <MinHook.h>
extern "C" const char *FDMinHookAllocatorMode(void);
extern "C" DWORD FDMinHookVirtualAlloc2Error(void);
extern "C" BOOL FDMinHookReserveEarly(void* origin);
extern "C" BOOL FDMinHookHasEarlyReserve(void);
#endif
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <stdexcept>
#include <initializer_list>
#include <algorithm>
#include <vector>
#include <cwchar>

namespace U=RC::Unreal;
namespace H=RC::Unreal::Hook;
static HMODULE module;
static std::wstring folder;
static uintptr_t image;
static H::GlobalCallbackId pre_id{},post_id{};
static bool ready;
static unsigned long long scoped_count{},move_count{};
static unsigned long long selection_count{};
static unsigned long long visual_count{};
static const char* error="not_initialized";
static uint64_t creation;
enum Slot { ManagerClass,GroupClass,Manager,Camera,Pawn,Kismet,Tick,Click,VRLeft,VRRight,GetPawnLocation,GetCameraRotation,SetLocation,Trace,TargetLocation,PoseClass,ImageClass,GetWidgetParent,GetVisibility,SetVisibility,PoseWidgetClass,HitResultClass,EnableSelectFunction,Count };
static std::array<uintptr_t,Count> slots{};
#ifdef FD_SCENE_TEST
static uintptr_t fixture_table;
static uintptr_t fixture_selection_code;
static uintptr_t object_table() {return fixture_table;}
#endif

static bool readable(uintptr_t p,size_t size) {
    MEMORY_BASIC_INFORMATION m{};
    if(!p || !size || !VirtualQuery(reinterpret_cast<void*>(p),&m,sizeof(m)) || m.State!=MEM_COMMIT || (m.Protect&(PAGE_GUARD|PAGE_NOACCESS)))return false;
    return p+size>=p && p+size<=reinterpret_cast<uintptr_t>(m.BaseAddress)+m.RegionSize;
}
template<class T> static T load(uintptr_t p) { T v{};if(readable(p,sizeof(v)))std::memcpy(&v,reinterpret_cast<void*>(p),sizeof(v));return v; }
// Exact executable GUObjectArray layout, confirmed with read-only inspection.
// Record identity includes the serial so recycled addresses are never restored.
struct Identity { uintptr_t pointer{}; int32_t index{},serial{}; };
static Identity identity(uintptr_t p) {
    if(!readable(p,40))return {};
    if(load<uint32_t>(p+8)&0x18000u)return {}; // RF_BeginDestroyed | RF_FinishDestroyed
#ifdef FD_SCENE_TEST
    int32_t index=load<int32_t>(p+12),count=load<int32_t>(object_table()+20);
    if(index<0 || index>=count || count>2000000)return {};
    uintptr_t chunks=load<uintptr_t>(object_table()),chunk=load<uintptr_t>(chunks+(index/65536)*8);
    uintptr_t item=chunk+(index%65536)*24;
    if(load<uintptr_t>(item+8)!=p)return {};
    return {p,index,load<int32_t>(item+16)};
#else
    auto* candidate=reinterpret_cast<U::UObject*>(p);
    int32_t index=candidate->GetInternalIndex(),count=U::FUObjectArray::GetNumElements();
    if(index<0 || index>=count || count>2000000)return {};
    auto* item=U::FUObjectArray::IndexToObject(index);
    if(!item || reinterpret_cast<uintptr_t>(item->GetUObject())!=p)return {};
    return {p,index,item->GetSerialNumber()};
#endif
}
static bool live(Identity id) {auto now=identity(id.pointer);return now.pointer && now.index==id.index && now.serial==id.serial;}
static bool object(uintptr_t p) {return identity(p).pointer!=0;}
struct Layout {
    uint32_t preview{},card_data{},location{},lock_position{},snapping_item{},snapping_wall{};
    uint32_t target{},characters{},card_id{},rooms{},is_lock{},is_experience{},is_no_own{},lock_group{},img_lock{};
    // These two AngelScript-private fields require separate script-layout
    // evidence; absent evidence disables deployment mutation, not card display.
    uint32_t can_select{},current_color{},manager_card_id{};
};
static Layout layout;
static bool placement_ready;
#include "scene_layout.h"
static std::array<Identity,3> actors{};
struct SelectionCard {Identity card,lock,mask;};
static std::vector<SelectionCard> selection_cards;
static DWORD binding_thread;
static bool derives(uintptr_t p,uintptr_t cls) {
    if(!object(p) || !cls)return false;
    uintptr_t type=load<uintptr_t>(p+16);
    for(unsigned i=0;i<32&&object(type);i++){if(type==cls)return true;type=load<uintptr_t>(type+0x40);}
    return false;
}
static bool scene_owned_card(uintptr_t p) {
    if(!ready || !derives(p,slots[PoseClass]) || !readable(p,layout.is_no_own+1) || (load<uint32_t>(p+8)&0x10u))return false;
    auto id=load<int32_t>(p+layout.card_id);
    if(id<0 || id>1000000 || load<unsigned char>(p+layout.is_no_own)!=0 || load<unsigned char>(p+layout.is_experience)!=0 || load<unsigned char>(p+layout.is_lock)>1)return false;
    struct RoomArray{uintptr_t data;int32_t num,max;};auto rooms=load<RoomArray>(p+layout.rooms);
    if(rooms.num<=0 || rooms.num>128 || rooms.max<rooms.num || !readable(rooms.data,rooms.num))return false;
    for(int i=0;i<rooms.num;i++)if(load<unsigned char>(rooms.data+i)==1)return false; // All-scenes cards have no scene lock.
    return true;
}
static bool unlock_scene_card(uintptr_t p,int32_t original_result) {
    if(!scene_owned_card(p) || original_result!=load<int32_t>(p+layout.card_id) || load<unsigned char>(p+layout.is_lock)!=1)return false;
    *reinterpret_cast<unsigned char*>(p+layout.is_lock)=0;
    ++selection_count;return true;
}
static void invoke(uintptr_t object,uintptr_t function,void* params);
static thread_local bool changing_visual;
struct Appearance {Identity card,group,lock,mask;int32_t card_id;unsigned char lock_visibility,mask_visibility;};
static std::vector<Appearance> appearances;
struct VisualScope {VisualScope(){changing_visual=true;}~VisualScope(){changing_visual=false;}};
static bool visual_functions() {return object(slots[GetWidgetParent])&&object(slots[GetVisibility])&&object(slots[SetVisibility]);}
static uintptr_t parent_of(uintptr_t p) {uintptr_t parent{};invoke(p,slots[GetWidgetParent],&parent);return parent;}
static unsigned char visibility_of(uintptr_t p) {unsigned char value=255;invoke(p,slots[GetVisibility],&value);return value;}
static void visibility_to(uintptr_t p,unsigned char value) {invoke(p,slots[SetVisibility],&value);}
static void restore_appearance(const Appearance& a) {
    // Identity and parent checks prevent writes into recycled objects or a new tree.
    if(!visual_functions() || !live(a.card) || !live(a.group))return;
    if(live(a.lock)&&parent_of(a.lock.pointer)==a.group.pointer&&visibility_of(a.lock.pointer)==2)visibility_to(a.lock.pointer,a.lock_visibility);
    if(live(a.mask)&&parent_of(a.mask.pointer)==a.group.pointer&&visibility_of(a.mask.pointer)==2)visibility_to(a.mask.pointer,a.mask_visibility);
}
static void restore_card_visual(uintptr_t p) {
    if(changing_visual)return;
    VisualScope scope;
    for(auto it=appearances.begin();it!=appearances.end();) {
        if(it->card.pointer==p){restore_appearance(*it);it=appearances.erase(it);}else ++it;
    }
}
static void restore_all_visuals() {
    if(changing_visual)return;
    VisualScope scope;
    for(const auto& a:appearances)restore_appearance(a);
    appearances.clear();
}
static void maintain_card_visual(const SelectionCard& entry) {
    if(changing_visual)return;
    VisualScope scope;
    uintptr_t p=entry.card.pointer,group{};
    bool eligible=visual_functions()&&live(entry.card)&&scene_owned_card(p);
    if(eligible) {
        group=load<uintptr_t>(p+layout.lock_group);
        eligible=object(group)&&live(entry.lock)&&live(entry.mask)&&entry.lock.pointer!=entry.mask.pointer
            &&load<uintptr_t>(p+layout.img_lock)==entry.lock.pointer
            &&derives(entry.lock.pointer,slots[ImageClass])&&derives(entry.mask.pointer,slots[ImageClass])
            &&parent_of(entry.lock.pointer)==group&&parent_of(entry.mask.pointer)==group&&visibility_of(group)==0;
    }
    auto found=std::find_if(appearances.begin(),appearances.end(),[p](const Appearance& a){return a.card.pointer==p;});
    if(found!=appearances.end() && (!eligible || !live(found->card) || !live(found->group) || !live(found->lock) || !live(found->mask) || found->card.serial!=entry.card.serial
        || found->card_id!=load<int32_t>(p+layout.card_id) || found->group.pointer!=group
        || found->lock.pointer!=entry.lock.pointer || found->lock.serial!=entry.lock.serial
        || found->mask.pointer!=entry.mask.pointer || found->mask.serial!=entry.mask.serial)) {
        restore_appearance(*found);appearances.erase(found);found=appearances.end();
    }
    if(!eligible)return;
    unsigned char lock=visibility_of(entry.lock.pointer),mask=visibility_of(entry.mask.pointer);
    if(lock>4 || mask>4)return;
    if(found==appearances.end()) {
        if(lock==2&&mask==2)return;
        appearances.push_back({entry.card,identity(group),entry.lock,entry.mask,load<int32_t>(p+layout.card_id),lock,mask});
        ++visual_count;
    }
    // Keep the group, scene text, and original scene icons visible.
    if(lock!=2)visibility_to(entry.lock.pointer,2);
    if(mask!=2)visibility_to(entry.mask.pointer,2);
}
enum class HookInstallResult { Installed, Retryable, Failed };
using SetLockFn=int32_t(__fastcall*)(void*,bool,bool);
static SetLockFn original_set_lock;
static uintptr_t selection_target;
static char selection_error[96];
static HookInstallResult selection_failure(const char* stage,int code,bool retryable=false) {
    std::snprintf(selection_error,sizeof(selection_error),"selection_%s_%u",stage,static_cast<unsigned>(code));
    return retryable?HookInstallResult::Retryable:HookInstallResult::Failed;
}
static int32_t __fastcall set_lock(void* self,bool no_owned,bool experience) {
    if(GetCurrentThreadId()!=binding_thread)return original_set_lock(self,no_owned,experience);
    restore_card_visual(reinterpret_cast<uintptr_t>(self));
    int32_t result=original_set_lock(self,no_owned,experience);
    uintptr_t p=reinterpret_cast<uintptr_t>(self);
    bool unlocked=!no_owned&&!experience&&unlock_scene_card(p,result);
    if(ready&&!changing_visual)for(const auto& entry:selection_cards)if(entry.card.pointer==p){maintain_card_visual(entry);break;}
    if(unlocked)return -1;
    return result;
}
static HookInstallResult install_selection() {
    if(selection_target)return HookInstallResult::Installed;
#ifdef FD_SCENE_TEST
    uintptr_t target=fixture_selection_code;
#else
    // Match the audited SetLock implementation using reflected flag offsets.
    // A moved game function is accepted; an ambiguous or changed body is not.
    uintptr_t target{};
    auto* dos=reinterpret_cast<IMAGE_DOS_HEADER*>(image);
    if(!readable(image,sizeof(*dos)) || dos->e_magic!=IMAGE_DOS_SIGNATURE)return selection_failure("pe",0);
    auto* nt=reinterpret_cast<IMAGE_NT_HEADERS64*>(image+dos->e_lfanew);
    if(!readable(reinterpret_cast<uintptr_t>(nt),sizeof(*nt)) || nt->Signature!=IMAGE_NT_SIGNATURE || nt->FileHeader.Machine!=IMAGE_FILE_MACHINE_AMD64)return selection_failure("pe",0);
    std::array<unsigned char,32> pattern={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x70,0x88,0x91,0,0,0,0,0x48,0x8b,0xf1,0x44,0x88,0x81,0,0,0,0,0x84};
    std::memcpy(pattern.data()+17,&layout.is_no_own,4);std::memcpy(pattern.data()+27,&layout.is_experience,4);
    auto* sections=IMAGE_FIRST_SECTION(nt);unsigned matches{};
    for(unsigned i=0;i<nt->FileHeader.NumberOfSections;i++) {
        const auto& section=sections[i];
        if(!(section.Characteristics&IMAGE_SCN_MEM_EXECUTE) || section.Misc.VirtualSize<pattern.size())continue;
        uintptr_t first=image+section.VirtualAddress;size_t size=section.Misc.VirtualSize;
        if(section.VirtualAddress>nt->OptionalHeader.SizeOfImage || size>nt->OptionalHeader.SizeOfImage-section.VirtualAddress)continue;
        for(uintptr_t cursor=first;cursor<first+size;) {
            MEMORY_BASIC_INFORMATION region{};
            if(!VirtualQuery(reinterpret_cast<void*>(cursor),&region,sizeof(region)))break;
            uintptr_t end=std::min(first+size,reinterpret_cast<uintptr_t>(region.BaseAddress)+region.RegionSize);
            if(end<=cursor)break;
            if(region.State==MEM_COMMIT && !(region.Protect&(PAGE_GUARD|PAGE_NOACCESS)))
                for(uintptr_t at=cursor;at+pattern.size()<=end;at++)if(!std::memcmp(reinterpret_cast<void*>(at),pattern.data(),pattern.size())){target=at;++matches;}
            cursor=end;
        }
    }
    if(matches!=1)return selection_failure("candidate_count",static_cast<int>(matches));
#endif
#ifdef FD_SCENE_TEST
    static constexpr unsigned char fingerprint[]={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x70,0x88,0x91,0xf2,0x04,0x00,0x00,0x48,0x8b,0xf1,0x44,0x88,0x81,0xf1,0x04,0x00,0x00,0x84};
    if(!readable(target,sizeof(fingerprint)) || std::memcmp(reinterpret_cast<void*>(target),fingerprint,sizeof(fingerprint)))return selection_failure("fingerprint",0);
#else
    // Confirm the owned/experience/scene branches still address this layout.
    auto has_reference=[&](std::initializer_list<unsigned char> opcode,uint32_t offset) {
        std::vector<unsigned char> reference(opcode);const auto* raw=reinterpret_cast<const unsigned char*>(&offset);reference.insert(reference.end(),raw,raw+4);
        if(!readable(target,0x300))return false;
        const auto* first=reinterpret_cast<const unsigned char*>(target);
        return std::search(first,first+0x300,reference.begin(),reference.end())!=first+0x300;
    };
    if(!has_reference({0xc6,0x81},layout.is_lock) || !has_reference({0x48,0x8b,0x86},layout.rooms)
      ||!has_reference({0x8b,0x86},layout.card_id))return selection_failure("field_references",0);
#endif
    auto init=MH_Initialize();if(init!=MH_OK&&init!=MH_ERROR_ALREADY_INITIALIZED)return selection_failure("initialize",init);
    auto created=MH_CreateHook(reinterpret_cast<void*>(target),reinterpret_cast<void*>(&set_lock),reinterpret_cast<void**>(&original_set_lock));
    if(created!=MH_OK)return selection_failure("create",created,created==MH_ERROR_MEMORY_ALLOC||created==MH_ERROR_MEMORY_PROTECT);
    auto enabled=MH_EnableHook(reinterpret_cast<void*>(target));
    if(enabled!=MH_OK){MH_RemoveHook(reinterpret_cast<void*>(target));original_set_lock=nullptr;return selection_failure("enable",enabled,enabled==MH_ERROR_MEMORY_ALLOC||enabled==MH_ERROR_MEMORY_PROTECT);}
    selection_target=target;return HookInstallResult::Installed;
}
static void clear_card_context(uintptr_t context) {
    if(changing_visual)return;
    auto found=std::lower_bound(selection_cards.begin(),selection_cards.end(),context,[](const SelectionCard& entry,uintptr_t p){return entry.card.pointer<p;});
    if(found==selection_cards.end() || found->card.pointer!=context)return;
    if(!live(found->card)){restore_card_visual(context);return;}
    if(!readable(context+layout.is_lock,3))return;
    unsigned char flags[3]{};std::memcpy(flags,reinterpret_cast<void*>(context+layout.is_lock),3);
    if(flags[0]==1&&flags[1]==0&&flags[2]==0)unlock_scene_card(context,load<int32_t>(context+layout.card_id));
    maintain_card_visual(*found);
}
static bool parameter_layout(uintptr_t fn,std::initializer_list<std::pair<uint32_t,uint32_t>> expected) {
#ifdef FD_SCENE_TEST
    uintptr_t field=load<uintptr_t>(fn+0x50);
    for(auto [offset,size]:expected){
        if(!readable(field,0x4c) || load<uint32_t>(field+0x30)!=1 || load<uint32_t>(field+0x34)!=size || load<uint32_t>(field+0x48)!=offset)return false;
        field=load<uintptr_t>(field+0x18);
    }
    return field==0;
#else
    if(!object(fn))return false;
    auto remaining=expected.begin();
    for(auto* field:reinterpret_cast<U::UStruct*>(fn)->ForEachProperty()) {
        if(remaining==expected.end() || !field || field->GetArrayDim()!=1
          ||field->GetElementSize()!=static_cast<int32_t>(remaining->second)
          ||field->GetOffset_Internal()!=static_cast<int32_t>(remaining->first))return false;
        ++remaining;
    }
    return remaining==expected.end();
#endif
}
static void log(const char* text) {
    FILE* f=nullptr;auto path=folder+L"\\scene-native.log";
    if(_wfopen_s(&f,path.c_str(),L"ab")!=0)return;
    std::fprintf(f,"%s\r\n",text);std::fclose(f);
}
// Bounded deployment diagnostics: observe original RPC parameters only.
// No timer, object enumeration, request replay, or state changes.
static Identity diagnostic_net;
static uintptr_t diagnostic_request{},diagnostic_refusal{};
static unsigned diagnostic_events;
struct DeploymentFields {
    uint32_t card_id{},item_id{},snapped_actor{},target_actor{},root{},relative_location{},attach_parent{};
    bool valid{};
};
static DeploymentFields diagnostic_fields;
static void prepare_deployment_diagnostics() {
#ifndef FD_SCENE_TEST
    auto previous_net=diagnostic_net;
    diagnostic_net={};diagnostic_request=diagnostic_refusal=0;
    diagnostic_fields={};
    uint32_t controller_offset{},net_offset{};
    if(!scene_offset<U::FObjectProperty>(load<uintptr_t>(slots[Pawn]+16),L"Controller",8,controller_offset))return;
    uintptr_t controller=load<uintptr_t>(slots[Pawn]+controller_offset);
    if(!object(controller)||!scene_offset<U::FObjectProperty>(load<uintptr_t>(controller+16),L"HNetCom",8,net_offset))return;
    uintptr_t net=load<uintptr_t>(controller+net_offset);
    if(!object(net))return;
    auto* component=reinterpret_cast<U::UObject*>(net);
    auto owner_function=reinterpret_cast<uintptr_t>(component->GetFunctionByNameInChain(L"GetOwner"));
    if(!parameter_layout(owner_function,{{0,8}}))return;
    uintptr_t owner{};component->ProcessEvent(reinterpret_cast<U::UFunction*>(owner_function),&owner);
    if(owner!=controller)return;
    auto request=reinterpret_cast<uintptr_t>(component->GetFunctionByNameInChain(L"Server_PlayHCard"));
    auto refusal=reinterpret_cast<uintptr_t>(component->GetFunctionByNameInChain(L"Client_RefusePlayHCard"));
    if(!parameter_layout(request,{{0,4},{16,96},{112,16}})||!parameter_layout(refusal,{{0,4}}))return;
    auto* position=scene_property(request,L"position");
    auto* card=scene_property(request,L"CardId");
    auto* males=scene_property(request,L"Males");
    if(!card||!card->IsA(U::FIntProperty::StaticClass())||!position||!position->IsA(U::FStructProperty::StaticClass())
        ||!males||!males->IsA(U::FArrayProperty::StaticClass()))return;
    auto* transform=static_cast<U::FStructProperty*>(position)->GetStruct().Get();
    if(!transform||transform->GetName()!=L"Transform"||transform->GetPropertiesSize()!=96)return;
    diagnostic_net=identity(net);diagnostic_request=request;diagnostic_refusal=refusal;
    DeploymentFields fields{};uint32_t card_offset{};
    auto card_type=scene_struct(slots[ManagerClass],L"CardData",card_offset);
    auto pawn_class=load<uintptr_t>(slots[Pawn]+16);
    if(card_type&&card_offset==layout.card_data
        &&scene_offset<U::FIntProperty>(card_type,L"ID",4,fields.card_id)
        &&scene_offset<U::FIntProperty>(card_type,L"ItemId",4,fields.item_id)
        &&scene_offset<U::FObjectProperty>(slots[ManagerClass],L"snappingItemOBJ",8,fields.snapped_actor)
        &&scene_offset<U::FObjectProperty>(slots[ManagerClass],L"targetItem",8,fields.target_actor)
        &&scene_offset<U::FObjectProperty>(pawn_class,L"RootComponent",8,fields.root)) {
        auto root=load<uintptr_t>(slots[Pawn]+fields.root);
        auto cls=object(root)?load<uintptr_t>(root+16):0;
        fields.valid=cls&&scene_offset<U::FStructProperty>(cls,L"RelativeLocation",24,fields.relative_location)
            &&scene_offset<U::FObjectProperty>(cls,L"AttachParent",8,fields.attach_parent);
        if(fields.valid)diagnostic_fields=fields;
    }
    if(previous_net.pointer!=diagnostic_net.pointer||previous_net.serial!=diagnostic_net.serial)
        log("DEPLOY_DIAGNOSTIC armed-v2; event-only input/movement/request snapshots; 64-event limit; no gameplay changes");
#endif
}
// Read only cached local objects at a deployment event. In particular, do not
// call game methods, walk the object table, or sample at Tick frequency.
static void deployment_preview_diagnostic(const char* stage) {
    if(diagnostic_events>=64||!diagnostic_fields.valid||!live(actors[0])||!placement_ready)return;
    auto manager=slots[Manager];auto& fields=diagnostic_fields;
    auto group=load<uintptr_t>(manager+layout.preview);
    uintptr_t first{},root{},parent{};double x{},y{},z{};int color=-1,select=-1;
    if(object(group)) {
        color=load<unsigned char>(group+layout.current_color);select=load<unsigned char>(group+layout.can_select);
        struct Array{uintptr_t data;int32_t num,max;};auto list=load<Array>(group+layout.characters);
        if(list.num>=1&&list.num<=32&&list.max>=list.num&&list.max<=10000)first=load<uintptr_t>(list.data);
    }
    if(object(first))root=load<uintptr_t>(first+fields.root);
    if(object(root)) {
        parent=load<uintptr_t>(root+fields.attach_parent);
        x=load<double>(root+fields.relative_location);y=load<double>(root+fields.relative_location+8);z=load<double>(root+fields.relative_location+16);
    }
    char line[768]{};
    std::snprintf(line,sizeof(line),"DEPLOY_DIAGNOSTIC state pid=%lu stage=%s card=%d item=%d location=%u locked=%u snap_item=%u snap_wall=%u snapped=%llx target=%llx group=%llx first=%llx first_relative=(%.9g,%.9g,%.9g) attached=%llx color=%d select=%d moves=%llu",
        GetCurrentProcessId(),stage,load<int32_t>(manager+layout.card_data+fields.card_id),load<int32_t>(manager+layout.card_data+fields.item_id),
        unsigned(load<unsigned char>(manager+layout.location)),unsigned(load<unsigned char>(manager+layout.lock_position)),
        unsigned(load<unsigned char>(manager+layout.snapping_item)),unsigned(load<unsigned char>(manager+layout.snapping_wall)),
        static_cast<unsigned long long>(load<uintptr_t>(manager+fields.snapped_actor)),static_cast<unsigned long long>(load<uintptr_t>(manager+fields.target_actor)),
        static_cast<unsigned long long>(group),static_cast<unsigned long long>(first),x,y,z,static_cast<unsigned long long>(parent),color,select,move_count);
    ++diagnostic_events;log(line);
}
static void deployment_diagnostic(uintptr_t context,uintptr_t function,void* params) {
    if(diagnostic_events>=64||context!=diagnostic_net.pointer||!live(diagnostic_net))return;
    uintptr_t data=reinterpret_cast<uintptr_t>(params);
    char line[512]{};
    if(function==diagnostic_request&&readable(data,128)) {
        auto card=load<int32_t>(data),males=load<int32_t>(data+120);
        auto x=load<double>(data+48),y=load<double>(data+56),z=load<double>(data+64);
        auto sx=load<double>(data+80),sy=load<double>(data+88),sz=load<double>(data+96);
        auto qx=load<double>(data+16),qy=load<double>(data+24),qz=load<double>(data+32),qw=load<double>(data+40);
        std::snprintf(line,sizeof(line),"DEPLOY_DIAGNOSTIC request pid=%lu card=%d position=(%.9g,%.9g,%.9g) scale=(%.9g,%.9g,%.9g) rotation=(%.9g,%.9g,%.9g,%.9g) males=%d",GetCurrentProcessId(),card,x,y,z,sx,sy,sz,qx,qy,qz,qw,males);
        deployment_preview_diagnostic("request");
    } else if(function==diagnostic_refusal&&readable(data,4)) {
        std::snprintf(line,sizeof(line),"DEPLOY_DIAGNOSTIC refusal pid=%lu card=%d",GetCurrentProcessId(),load<int32_t>(data));
    }
    if(line[0]){++diagnostic_events;log(line);}
}
static void status() {
    FILE* f=nullptr;auto path=folder+L"\\scene-status.txt";
    if(_wfopen_s(&f,path.c_str(),L"wb")!=0)return;
    std::fprintf(f,"FD_SCENE_1 %lu %llx %u %llu %llu %s\n",GetCurrentProcessId(),creation,ready?1u:0u,scoped_count,move_count,error);std::fclose(f);
}
static uintptr_t preview(uintptr_t manager) {
    // Playtest VR derives A_VR_HPreviewManager and A_VR_PreviewGroup from
    // these exact base classes; their inherited fields retain the same layout.
    if(!live(actors[0]) || !derives(manager,slots[ManagerClass]))return 0;
    uintptr_t p=load<uintptr_t>(manager+layout.preview);
    return derives(p,slots[GroupClass]) && (!placement_ready || (readable(p+layout.can_select,1)&&readable(p+layout.current_color,1)))?p:0;
}
struct Frame {
    uintptr_t context,function;Identity manager,preview;
    int32_t card_id;unsigned char color,location,lock_position;
};
static thread_local std::vector<Frame> frames;
#include "confirmation.h"
static thread_local bool moving;
static void move_free(uintptr_t manager,bool force=false);
static void pre(H::TCallbackIterationData<void>&,U::UObject* context,U::UFunction* fn,void* params) {
    if(GetCurrentThreadId()!=binding_thread)return;
    uintptr_t f=reinterpret_cast<uintptr_t>(fn),c=reinterpret_cast<uintptr_t>(context);
    deployment_diagnostic(c,f,params);
    if(!ready)return;
    clear_card_context(c); // Exact cached pose widgets only; retain ownership and visual widgets.
    if(f!=slots[Click] && f!=slots[VRLeft] && f!=slots[VRRight])return;
    if(c!=slots[Manager] || !placement_ready)return;
    deployment_preview_diagnostic("before_move");
    move_free(c,true); // GetPosition submits CharacterList[0], so synchronize before confirmation.
    deployment_preview_diagnostic("after_move");
    uintptr_t p=preview(c);
    if(!p)return;
    auto id=identity(p);auto color=load<unsigned char>(p+layout.current_color);
    if(color>1 || load<unsigned char>(p+layout.can_select)>1)return;
    auto location=load<unsigned char>(c+layout.location),locked=load<unsigned char>(c+layout.lock_position);
    if(location>2 || locked>1)return;
    int32_t card_id=load<int32_t>(c+layout.manager_card_id);
    frames.push_back({c,f,identity(c),id,card_id,color,location,locked});
    // OnInputPlace recalculates validity before consuming current_color. Scope
    // the card's placement constraints to this synchronous confirmation only.
    // CanSelectPos remains the original resource-loading delay; VR UI hit
    // checks and the original network request retain their own guards.
    *reinterpret_cast<unsigned char*>(c+layout.location)=0;
    *reinterpret_cast<unsigned char*>(c+layout.lock_position)=0;
    *reinterpret_cast<unsigned char*>(p+layout.current_color)=0;
    ++scoped_count;
}
static void invoke(uintptr_t object,uintptr_t function,void* params) {
    reinterpret_cast<U::UObject*>(object)->ProcessEvent(reinterpret_cast<U::UFunction*>(function),params);
}
struct Vec {double x,y,z;};
static bool finite(Vec v){return std::isfinite(v.x)&&std::isfinite(v.y)&&std::isfinite(v.z)&&std::abs(v.x)<1e8&&std::abs(v.y)<1e8&&std::abs(v.z)<1e8;}
static void put(unsigned char* buf,size_t at,const void* p,size_t n){std::memcpy(buf+at,p,n);}
static void move_free(uintptr_t manager,bool force) {
    if(moving || !placement_ready)return;
    uintptr_t p=preview(manager);if(!p)return;
    // The 3 m camera-facing fallback is for the exact Desktop pair only.
    // VR subclasses already move CharacterList to VRPosition (or Target when
    // snapped); GetPosition submits that visible character transform. Preserve
    // those coordinates on Tick and confirmation rather than re-anchoring them.
    if(load<uintptr_t>(manager+16)!=slots[ManagerClass] || load<uintptr_t>(p+16)!=slots[GroupClass])return;
    unsigned char location=load<unsigned char>(manager+layout.location),locked=load<unsigned char>(manager+layout.lock_position);
    if(location>2 || locked>1 || (location==0 && !locked))return;
    if(!locked && (load<unsigned char>(manager+layout.snapping_item)||load<unsigned char>(manager+layout.snapping_wall)))return;
    if(!live(actors[2]) || !live(actors[1]) || !object(slots[Kismet]))return;
    struct Members {uintptr_t data;int32_t num,max;};
    Members members=load<Members>(p+layout.characters);
    if(members.num<1 || members.num>32 || members.max<members.num || members.max>10000 || !readable(members.data,members.num*8))return;
    static uint64_t last;static Identity last_preview;static double ground_z;static bool ground;
    auto current=identity(p);
    if(current.pointer!=last_preview.pointer || current.serial!=last_preview.serial){last_preview=current;ground=false;last=0;}
    moving=true;
    struct FinishMove{~FinishMove(){moving=false;}} finish;
    Vec origin{},rot{};invoke(slots[Pawn],slots[GetPawnLocation],&origin);invoke(slots[Camera],slots[GetCameraRotation],&rot);
    if(!finite(origin)||!finite(rot))return;
    const double yaw=rot.y*3.14159265358979323846/180.0;
    Vec start{origin.x+300*std::cos(yaw),origin.y+300*std::sin(yaw),origin.z+100};
    Vec end{start.x,start.y,origin.z-600};
    // Reflected parameter offsets and HitResult.ImpactPoint verified in the current game.
    uint64_t now=GetTickCount64();
    if(force || !last || now-last>=50){
        alignas(16) unsigned char trace[400]{};std::array<uintptr_t,34> ignored{slots[Pawn],p};
        int32_t num=2;
        for(int32_t i=0;i<members.num;i++){auto actor=load<uintptr_t>(members.data+i*8);if(object(actor))ignored[num++]=actor;}
        struct Array{uintptr_t data;int32_t num,max;} arr{reinterpret_cast<uintptr_t>(ignored.data()),num,num};
        put(trace,0,&p,8);put(trace,8,&start,24);put(trace,32,&end,24);put(trace,64,&arr,16);trace[344]=1;
        invoke(slots[Kismet],slots[Trace],trace);last=now;
        if(!trace[384]){ground=false;return;} // No floor: retain the existing preview.
        Vec hit{};std::memcpy(&hit,trace+88+0x28,24);
        if(!finite(hit)){ground=false;return;}ground_z=hit.z;ground=true;
    }
    if(!ground)return;
    Vec point{start.x,start.y,ground_z};
    if(!finite(point) || preview(manager)!=p)return;
    alignas(16) unsigned char args[304]{};put(args,0,&point,24);args[288]=1;
    invoke(p,slots[SetLocation],args);if(!args[289])return;
    uintptr_t target=load<uintptr_t>(p+layout.target);
    if(!object(target))return;
    Vec target_point{};invoke(target,slots[TargetLocation],&target_point);if(!finite(target_point))return;
    for(int32_t i=0;i<members.num;i++){
        auto actor=load<uintptr_t>(members.data+i*8);if(!object(actor))continue;
        std::memset(args,0,sizeof(args));put(args,0,&target_point,24);args[288]=1;invoke(actor,slots[SetLocation],args);
    }
    ++move_count;
}
static void post(H::TCallbackIterationData<void>&,U::UObject* context,U::UFunction* fn,void*) {
    if(!ready || GetCurrentThreadId()!=binding_thread)return;
    uintptr_t c=reinterpret_cast<uintptr_t>(context),f=reinterpret_cast<uintptr_t>(fn);
    clear_card_context(c);
    if(!frames.empty() && frames.back().context==c && frames.back().function==f){
        Frame frame=frames.back();frames.pop_back();
        // A successful confirmation may replace the preview or its selected
        // card. Restore only the same live manager/card and preview identities.
        if(live(frame.manager) && load<int32_t>(frame.context+layout.manager_card_id)==frame.card_id) {
            *reinterpret_cast<unsigned char*>(frame.context+layout.location)=frame.location;
            *reinterpret_cast<unsigned char*>(frame.context+layout.lock_position)=frame.lock_position;
        }
        if(live(frame.preview))*reinterpret_cast<unsigned char*>(frame.preview.pointer+layout.current_color)=frame.color;
    }
    if(f==slots[Tick] && c==slots[Manager])move_free(c);
}
#ifndef FD_SCENE_TEST
static unsigned reserve_attempts;
static bool try_reserve_early(const char* stage) {
    if(FDMinHookHasEarlyReserve())return true;
    auto* dos=reinterpret_cast<IMAGE_DOS_HEADER*>(image);
    if(!readable(image,sizeof(*dos)) || dos->e_magic!=IMAGE_DOS_SIGNATURE)return false;
    auto* nt=reinterpret_cast<IMAGE_NT_HEADERS64*>(image+dos->e_lfanew);
    if(!readable(reinterpret_cast<uintptr_t>(nt),sizeof(*nt)) || nt->Signature!=IMAGE_NT_SIGNATURE)return false;
    ++reserve_attempts;
    bool reserved=FDMinHookReserveEarly(reinterpret_cast<void*>(image+nt->OptionalHeader.SizeOfImage/2));
    if(reserved || reserve_attempts==1 || reserve_attempts==8) {
        char line[224];
        std::snprintf(line,sizeof(line),"startup trampoline reserve=%s stage=%s attempt=%u allocator=%s allocation_error=%lu",
            reserved?"ready":"failed",stage,reserve_attempts,FDMinHookAllocatorMode(),static_cast<unsigned long>(FDMinHookVirtualAlloc2Error()));
        log(line);
    }
    return reserved;
}
#endif
static unsigned confirm_attempts;
static constexpr unsigned max_confirm_attempts=12;
static bool selection_permanent_fail;
static unsigned selection_attempts;
static bool selection_fallback_logged;
extern "C" __declspec(dllexport) int scene_init(void*) {
    if(module){status();return 0;}
    HMODULE pin{};GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,reinterpret_cast<LPCWSTR>(&scene_init),&pin);module=pin;
    wchar_t file[32768]{};GetModuleFileNameW(module,file,32768);folder=file;folder.resize(folder.find_last_of(L'\\'));
    FILETIME a{},b{},d{},e{};GetProcessTimes(GetCurrentProcess(),&a,&b,&d,&e);creation=(uint64_t(a.dwHighDateTime)<<32)|a.dwLowDateTime;
    GetModuleFileNameW(nullptr,file,32768);image=reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr));
    const wchar_t* name=std::wcsrchr(file,L'\\');
    if(!name || _wcsicmp(name+1,L"Paralogue-Win64-Shipping.exe")){error="unsupported_executable_name";status();return 0;}
    if(!GetModuleHandleW(L"UE4SS.dll")){error="unsupported_ue4ss_api";status();return 0;}
#ifndef FD_SCENE_TEST
    // Reserve before loading a room. Scene hooks still wait for a verified
    // local binding. This call only pins one small trampoline page.
    try_reserve_early("init");
#endif
    error="waiting_for_bind";status();return 0;
}
extern "C" __declspec(dllexport) int scene_bind(void*) {
    if(!module || !std::strncmp(error,"unsupported_",12))return 0;
    FILE* file=nullptr;auto path=folder+L"\\scene-bind.txt";
    if(_wfopen_s(&file,path.c_str(),L"rb")!=0){restore_all_visuals();selection_cards.clear();ready=false;error="invalid_bind";status();return 0;}
    char magic[32]{};unsigned long pid{};unsigned long long stamp{};unsigned count{};
    std::array<uintptr_t,Count> next{};bool ok=std::fscanf(file,"%31s %lu %llx %u",magic,&pid,&stamp,&count)==4 && !std::strcmp(magic,"FD_SCENE_2")&&pid==GetCurrentProcessId()&&stamp==creation&&count==Count;
    if(ok)for(auto& p:next){unsigned long long value{};if(std::fscanf(file,"%llx",&value)!=1){ok=false;break;}p=static_cast<uintptr_t>(value);}
    std::fclose(file);
    if(ok)for(unsigned i=0;i<Count;i++){if(i==Manager||i==Camera||i==Pawn)continue;if((i==Click||i==VRLeft||i==VRRight)&&next[i]==0)continue;if(!object(next[i])){ok=false;break;}}
    if(ok && !next[Click]&&!next[VRLeft]&&!next[VRRight])ok=false;
    if(!ok){restore_all_visuals();selection_cards.clear();ready=false;error="invalid_bind";status();return 0;}
    if(!parameter_layout(next[GetPawnLocation],{{0,24}}) || !parameter_layout(next[GetCameraRotation],{{0,24}}) || !parameter_layout(next[TargetLocation],{{0,24}})
        || !parameter_layout(next[SetLocation],{{0,24},{24,1},{32,256},{288,1},{289,1}})
        || !parameter_layout(next[Trace],{{0,8},{8,24},{32,24},{56,1},{57,1},{64,16},{80,1},{88,256},{344,1},{348,16},{364,16},{380,4},{384,1}})
        || !parameter_layout(next[GetWidgetParent],{{0,8}}) || !parameter_layout(next[GetVisibility],{{0,1}}) || !parameter_layout(next[SetVisibility],{{0,1}})){
        restore_all_visuals();selection_cards.clear();ready=false;error="unsupported_layout";status();return 0;
    }
    if(slots!=next){restore_all_visuals();selection_cards.clear();confirm_attempts=0;selection_attempts=0;}
    slots=next;
    if(!resolve_layout()){ready=false;error="unsupported_scene_fields";status();return 0;}
    actors={identity(slots[Manager]),identity(slots[Camera]),identity(slots[Pawn])};
    // Login/loading worlds must never enable a global hook without a local scene.
    if(!live(actors[0]) || !live(actors[1]) || !live(actors[2]) || !derives(slots[Manager],slots[ManagerClass])){
        restore_all_visuals();ready=false;selection_cards.clear();confirm_attempts=0;selection_attempts=0;error="idle";status();return 0;
    }
    binding_thread=GetCurrentThreadId();
    bool layout_placement_ready=placement_ready;
    bool placement_retry_pending=false;
    if(placement_ready){
        auto confirm_result=install_confirmation();
        if(confirm_result==HookInstallResult::Retryable && confirm_attempts<max_confirm_attempts){
            ++confirm_attempts;
            placement_ready=false;
            placement_retry_pending=true;
            if(confirm_attempts==1)log("confirmation collision hook allocation retry pending; card unlock active while retrying");
        }else if(confirm_result!=HookInstallResult::Installed){
            placement_ready=false;
            log("confirmation collision capability unavailable; original deployment checks retained");
        }else{
            confirm_attempts=0;
        }
    }
    prepare_deployment_diagnostics();
    if(!selection_target && !selection_permanent_fail && selection_attempts<max_confirm_attempts){
        ++selection_attempts;
        auto sel=install_selection();
        if(sel==HookInstallResult::Installed){
            if(selection_fallback_logged)log("native selection detour installed after retry");
        }else if(sel==HookInstallResult::Failed){
            selection_permanent_fail=true;
            log(selection_error);
            log("native selection detour unavailable; using exact local pose-widget state guard");
        }else if(!selection_fallback_logged){
            selection_fallback_logged=true;
            log(selection_error);
            log("native selection detour retry pending; using exact local pose-widget state guard");
        }
    }
    if(!pre_id){
        try{
            pre_id=H::RegisterProcessEventPreCallback(pre,{false,false,L"FDExperimentAnywhere",L"confirm_scope"});
            post_id=H::RegisterProcessEventPostCallback(post,{false,false,L"FDExperimentAnywhere",L"restore_and_position"});
            if(!pre_id||!post_id)throw std::runtime_error("callback_registration_failed");
        }catch(...){if(pre_id)H::UnregisterCallback(pre_id);if(post_id)H::UnregisterCallback(post_id);pre_id=post_id=0;error="callback_registration_failed";status();return 0;}
        log("shared ProcessEvent callbacks registered; original signed cache and visual path retained");
    }
    ready=true;
    if(placement_ready)error="ready";
    else if(placement_retry_pending)error="ready_placement_retry";
    else if(layout_placement_ready)error="ready_confirmation_unavailable";
    else error="ready_cards_only";
    status();return 0;
}
extern "C" __declspec(dllexport) int scene_probe(void*) {
#ifndef FD_SCENE_TEST
    if(module && !FDMinHookHasEarlyReserve() && reserve_attempts<8 && std::strncmp(error,"unsupported_",12)!=0)
        try_reserve_early("probe");
#endif
    status();return 0;
}
extern "C" __declspec(dllexport) int scene_refresh(void*) {
    if(!ready || GetCurrentThreadId()!=binding_thread)return 0;
    FILE* f=nullptr;auto path=folder+L"\\scene-selection.txt";
    if(_wfopen_s(&f,path.c_str(),L"rb")!=0){restore_all_visuals();selection_cards.clear();return 0;}
    char magic[32]{};unsigned long pid{};unsigned long long stamp{};unsigned count{};
    bool ok=std::fscanf(f,"%31s %lu %llx %u",magic,&pid,&stamp,&count)==4&&!std::strcmp(magic,"FD_SCENE_2")&&pid==GetCurrentProcessId()&&stamp==creation&&count<=2048;
    std::vector<SelectionCard> cards;
    if(ok)for(unsigned i=0;i<count;i++){
        unsigned long long p{},lock{},mask{};
        if(std::fscanf(f,"%llx %llx %llx",&p,&lock,&mask)!=3){ok=false;break;}
        if(derives(static_cast<uintptr_t>(p),slots[PoseClass]))cards.push_back({identity(static_cast<uintptr_t>(p)),identity(static_cast<uintptr_t>(lock)),identity(static_cast<uintptr_t>(mask))});
    }
    std::fclose(f);
    if(!ok){restore_all_visuals();selection_cards.clear();return 0;}
    // Restore departed widgets while their original identities are still available.
    for(auto it=appearances.begin();it!=appearances.end();) {
        bool present=std::any_of(cards.begin(),cards.end(),[&](const SelectionCard& entry){return entry.card.pointer==it->card.pointer&&entry.card.serial==it->card.serial;});
        if(!present){VisualScope scope;restore_appearance(*it);it=appearances.erase(it);}else ++it;
    }
    selection_cards=std::move(cards);
    std::sort(selection_cards.begin(),selection_cards.end(),[](const SelectionCard& a,const SelectionCard& b){return a.card.pointer<b.card.pointer;});
    selection_cards.erase(std::unique(selection_cards.begin(),selection_cards.end(),[](const SelectionCard& a,const SelectionCard& b){return a.card.pointer==b.card.pointer;}),selection_cards.end());
    for(const auto& entry:selection_cards){auto p=entry.card.pointer;unlock_scene_card(p,load<int32_t>(p+layout.card_id));maintain_card_visual(entry);}
    // Sparse diagnostic I/O, never per-tick and without account/card identifiers.
    path=folder+L"\\scene-selection-count.txt";
    if(_wfopen_s(&f,path.c_str(),L"wb")==0){std::fprintf(f,"FD_SCENE_1 %lu %llx %llu\n",GetCurrentProcessId(),creation,selection_count);std::fclose(f);}
    path=folder+L"\\scene-visual-count.txt";
    if(_wfopen_s(&f,path.c_str(),L"wb")==0){std::fprintf(f,"FD_SCENE_1 %lu %llx %llu\n",GetCurrentProcessId(),creation,visual_count);std::fclose(f);}
    return 0;
}
