#define FD_SCENE_TEST 1
#include "scene.cpp"
#include <cassert>
#include <unordered_map>
#include <thread>
static unsigned checks,traces;
static bool floor_hit=true;
static uintptr_t fixture_group;
static std::unordered_map<uintptr_t,Vec> positions;
struct FixtureWidget {uintptr_t parent{};unsigned char visibility{};};
static std::unordered_map<uintptr_t,FixtureWidget> widgets;
static uintptr_t fixture_mask;
static bool fixture_room_compatible;
static void __fastcall fake_evaluate(void*,void* manager){
    auto group=preview(reinterpret_cast<uintptr_t>(manager));
    if(group)*reinterpret_cast<unsigned char*>(group+layout.current_color)=1;
}
static Vec pawn_pos{10,20,100},camera_rot{0,0,0};
static int32_t __fastcall fake_set_lock(void* self,bool no_owned,bool experience){
    ++fixture_set_lock_calls;
    auto p=reinterpret_cast<uintptr_t>(self);
    *reinterpret_cast<unsigned char*>(p+0x4f2)=no_owned;
    *reinterpret_cast<unsigned char*>(p+0x4f1)=experience;
    bool unlocked=!no_owned&&(experience||fixture_room_compatible);
    *reinterpret_cast<unsigned char*>(p+0x4f0)=unlocked?0:1;
    // A separate fixture byte represents the original scene hint panel.
    *reinterpret_cast<unsigned char*>(p+0x600)=1;
    auto group=load<uintptr_t>(p+0x338),lock=load<uintptr_t>(p+0x630);
    if(group)widgets[group].visibility=unlocked?2:0;
    if(lock)widgets[lock].visibility=0;
    if(fixture_mask)widgets[fixture_mask].visibility=0;
    return unlocked?-1:load<int32_t>(p+0x368);
}
static void check(bool ok){if(!ok){std::fprintf(stderr,"native check %u failed\n",checks+1);std::abort();}++checks;}
void U::UObject::ProcessEvent(U::UFunction* fn,void* params){
    auto f=reinterpret_cast<uintptr_t>(fn),actor=reinterpret_cast<uintptr_t>(this);
    auto b=static_cast<unsigned char*>(params);
    if(f==slots[GetPawnLocation])std::memcpy(params,&pawn_pos,24);
    else if(f==slots[GetCameraRotation])std::memcpy(params,&camera_rot,24);
    else if(f==slots[Trace]){++traces;b[384]=floor_hit?1:0;Vec hit{0,0,12};std::memcpy(b+88+0x28,&hit,24);}
    else if(f==slots[SetLocation]){Vec v{};std::memcpy(&v,params,24);positions[actor]=v;b[289]=1;}
    else if(f==slots[TargetLocation]){auto p=positions[fixture_group];std::memcpy(params,&p,24);}
    else if(f==slots[GetWidgetParent]){++fixture_parent_reads;auto parent=widgets[actor].parent;std::memcpy(params,&parent,8);}
    else if(f==slots[GetVisibility])b[0]=widgets[actor].visibility;
    else if(f==slots[SetVisibility]){++fixture_visibility_writes;widgets[actor].visibility=b[0];}
}
int main(){
    check(resolve_layout());
    std::array<std::array<unsigned char,4096>,36> objects{};
    std::array<unsigned char,36*24> items{};
    std::array<unsigned char,32> table{};uintptr_t chunk=reinterpret_cast<uintptr_t>(items.data()),chunks=reinterpret_cast<uintptr_t>(&chunk);
    put(table.data(),0,&chunks,8);int32_t count=36;put(table.data(),20,&count,4);fixture_table=reinterpret_cast<uintptr_t>(table.data());
    for(int32_t i=0;i<count;i++){auto p=reinterpret_cast<uintptr_t>(objects[i].data());put(objects[i].data(),12,&i,4);put(items.data(),i*24+8,&p,8);int32_t serial=100+i;put(items.data(),i*24+16,&serial,4);}
    for(unsigned i=0;i<Count;i++)slots[i]=reinterpret_cast<uintptr_t>(objects[i].data());
    std::array<unsigned char,128> field{};uintptr_t field_ptr=reinterpret_cast<uintptr_t>(field.data());
    put(reinterpret_cast<unsigned char*>(slots[GetPawnLocation]),0x50,&field_ptr,8);
    uint32_t one=1,size=24;put(field.data(),0x30,&one,4);put(field.data(),0x34,&size,4);
    check(parameter_layout(slots[GetPawnLocation],{{0,24}}));
    size=12;put(field.data(),0x34,&size,4);check(!parameter_layout(slots[GetPawnLocation],{{0,24}}));
    check(!parameter_layout(slots[Trace],{{0,8}}));
    uintptr_t manager=slots[Manager],group{};
    // Choose independent group/member/target fixture objects, never engine objects.
    group=reinterpret_cast<uintptr_t>(objects[20].data());auto member1=reinterpret_cast<uintptr_t>(objects[21].data()),member2=reinterpret_cast<uintptr_t>(objects[22].data()),target=reinterpret_cast<uintptr_t>(objects[23].data());
    fixture_group=group;
    put(reinterpret_cast<unsigned char*>(manager),16,&slots[ManagerClass],8);put(reinterpret_cast<unsigned char*>(group),16,&slots[GroupClass],8);put(reinterpret_cast<unsigned char*>(manager),0x2f0,&group,8);
    actors={identity(manager),identity(slots[Camera]),identity(slots[Pawn])};ready=true;
    binding_thread=GetCurrentThreadId();
    auto color=reinterpret_cast<unsigned char*>(group+0x312),wait=reinterpret_cast<unsigned char*>(group+0x311);*color=1;*wait=1;
    H::TCallbackIterationData<void> info;
    moving=true; // Gate fixture intentionally avoids geometry until below.
    auto location=reinterpret_cast<unsigned char*>(manager+0x820),locked=reinterpret_cast<unsigned char*>(manager+0x854);
    *location=1;*locked=1;
    pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);
    check(*color==0&&*wait==1&&frames.size()==1);
    check(*location==0&&*locked==0);
    // The actual game still rejects collisions in its Location=0 branch.
    // Only the original evaluator's completed result is scoped at confirmation.
    original_evaluate=fake_evaluate;
    evaluate_confirmation(nullptr,reinterpret_cast<void*>(manager));
    check(*color==0&&*wait==1);
    post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);
    check(*color==1&&frames.empty()&&*location==1&&*locked==1);
    evaluate_confirmation(nullptr,reinterpret_cast<void*>(manager));
    check(*color==1&&frames.empty()); // Original preview evaluation is retained.
    pre(info,reinterpret_cast<U::UObject*>(member1),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);check(*color==1&&frames.empty());
    pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Tick]),nullptr);check(*color==1&&frames.empty());
    *wait=0;pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[VRLeft]),nullptr);check(*wait==0&&*color==0);
    evaluate_confirmation(nullptr,reinterpret_cast<void*>(manager));check(*wait==0&&*color==0);
    post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[VRLeft]),nullptr);
    check(*color==1&&*wait==0&&*location==1&&*locked==1);
    // A replacement card must never inherit restored constraints from a
    // previous confirmation on the same manager object.
    pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);
    int32_t replacement_card=2;put(reinterpret_cast<unsigned char*>(manager),0x790,&replacement_card,4);
    post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);
    check(*location==0&&*locked==0&&*wait==0&&frames.empty());
    *location=1;*locked=1;
    pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);
    int32_t changed=999;put(items.data(),20*24+16,&changed,4);
    post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);check(*color==0&&frames.empty());*color=1;
    moving=false;*wait=1;*locked=0;
    struct Members{uintptr_t data;int32_t num,max;};std::array<uintptr_t,2> members{member1,member2};Members a{reinterpret_cast<uintptr_t>(members.data()),2,2};put(reinterpret_cast<unsigned char*>(group),0x2c8,&a,16);put(reinterpret_cast<unsigned char*>(group),0x2c0,&target,8);
    *reinterpret_cast<unsigned char*>(manager+0x820)=1;
    // Target location handler reads the root's most recent position.
    move_free(manager,true);check(traces==1&&positions[group].x==310&&positions[group].z==12);
    check(positions[member1].x==310&&positions[member2].z==12&&*color==1);
    move_free(manager,false);check(traces==1); // cheap per-frame synchronization, bounded raycasts
    *reinterpret_cast<unsigned char*>(manager+0x9fb)=1;auto old=move_count;move_free(manager,true);check(move_count==old&&traces==1);
    *reinterpret_cast<unsigned char*>(manager+0x9fb)=0;floor_hit=false;move_free(manager,true);check(traces==2&&move_count==old);
    move_free(manager,false);check(traces==2&&move_count==old); // no-hit scans are bounded too
    floor_hit=true;pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);check(traces==3&&*color==0&&positions[member1].x==310);
    post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);check(*color==1);
    uint32_t destroyed=0x8000;put(reinterpret_cast<unsigned char*>(manager),8,&destroyed,4);pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Click]),nullptr);check(frames.empty()&&*color==1);
    // Exercise the production binder against only private fake object memory.
    // The fixture runs in _build; these files never reach the game's Mod folder.
    std::array<std::array<unsigned char,128>,32> param_fields{};size_t used=0;
    auto layout=[&](Slot slot,std::initializer_list<std::pair<uint32_t,uint32_t>> list){
        uintptr_t first{};
        auto begin=used;
        for(auto [offset,size]:list){auto& f=param_fields[used++];uint32_t dim=1;put(f.data(),0x30,&dim,4);put(f.data(),0x34,&size,4);put(f.data(),0x48,&offset,4);}
        for(size_t i=begin;i<used;i++){uintptr_t next=i+1<used?reinterpret_cast<uintptr_t>(param_fields[i+1].data()):0;put(param_fields[i].data(),0x18,&next,8);}
        if(used>begin)first=reinterpret_cast<uintptr_t>(param_fields[begin].data());put(reinterpret_cast<unsigned char*>(slots[slot]),0x50,&first,8);
    };
    layout(GetPawnLocation,{{0,24}});layout(GetCameraRotation,{{0,24}});layout(TargetLocation,{{0,24}});
    layout(SetLocation,{{0,24},{24,1},{32,256},{288,1},{289,1}});
    layout(Trace,{{0,8},{8,24},{32,24},{56,1},{57,1},{64,16},{80,1},{88,256},{344,1},{348,16},{364,16},{380,4},{384,1}});
    layout(GetWidgetParent,{{0,8}});layout(GetVisibility,{{0,1}});layout(SetVisibility,{{0,1}});
    module=reinterpret_cast<HMODULE>(1);folder=L".";creation=0x1234;pre_id=post_id=0;
    std::array<unsigned char,32> code{0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x70,0x88,0x91,0xf2,0x04,0x00,0x00,0x48,0x8b,0xf1,0x44,0x88,0x81,0xf1,0x04,0x00,0x00,0x84};
    fixture_selection_code=reinterpret_cast<uintptr_t>(code.data());fixture_set_lock_original=reinterpret_cast<void*>(&fake_set_lock);
    auto original=slots;
    auto bind_fixture=[&](std::array<uintptr_t,Count> config){
        FILE* file=nullptr;fopen_s(&file,"scene-bind.txt","wb");check(file!=nullptr);
        std::fprintf(file,"FD_SCENE_2 %lu %llx %u\n",GetCurrentProcessId(),creation,unsigned(Count));
        for(auto value:config)std::fprintf(file,"%llx\n",static_cast<unsigned long long>(value));std::fclose(file);
        scene_bind(nullptr);
    };
    auto empty=original;empty[Manager]=empty[Camera]=empty[Pawn]=0;bind_fixture(empty);
    check(!ready&&std::string(error)=="idle"&&H::registrations==0&&fixture_mh_calls==0);
    auto partial=original;partial[Camera]=0;bind_fixture(partial);check(!ready&&H::registrations==0);
    fixture_mh_create_status=9; // Actual binder must stay usable when native code detouring fails.
    destroyed=0;put(reinterpret_cast<unsigned char*>(manager),8,&destroyed,4);bind_fixture(original);
    check(ready&&std::string(error)=="ready"&&H::registrations==2&&selection_target==0&&fixture_mh_calls==2);
    bind_fixture(empty);check(!ready&&H::registrations==2);
    // Transient confirmation allocation failure stays card-ready and recovers cleanly on retry.
    fixture_confirm_create_status=MH_ERROR_MEMORY_ALLOC;
    bind_fixture(original);check(ready&&!placement_ready&&std::string(error)=="ready_placement_retry"&&H::registrations==2);
    fixture_confirm_create_status=MH_OK;fixture_mh_create_status=MH_OK;
    bind_fixture(original);check(ready&&placement_ready&&std::string(error)=="ready"&&selection_target==fixture_selection_code&&H::registrations==2);
    // Exhausting bounded confirmation retries degrades cleanly to ready_confirmation_unavailable.
    fixture_confirm_create_status=MH_ERROR_MEMORY_ALLOC;
    for(unsigned i=0;i<max_confirm_attempts;i++){
        bind_fixture(original);check(ready&&!placement_ready&&std::string(error)=="ready_placement_retry");
    }
    bind_fixture(original);check(ready&&!placement_ready&&std::string(error)=="ready_confirmation_unavailable");
    fixture_confirm_create_status=MH_OK;
    bind_fixture(original);check(ready&&placement_ready&&std::string(error)=="ready"&&H::registrations==2);
    // VR's inherited manager/group must bind and accept both hand-confirm
    // paths. Unrelated classes must still fail closed, with no new callbacks.
    auto vr_manager_class=reinterpret_cast<uintptr_t>(objects[32].data());
    auto vr_group_class=reinterpret_cast<uintptr_t>(objects[33].data());
    auto unrelated_class=reinterpret_cast<uintptr_t>(objects[34].data());
    auto vr_card_class=reinterpret_cast<uintptr_t>(objects[35].data());
    put(objects[32].data(),0x40,&slots[ManagerClass],8);
    put(objects[33].data(),0x40,&slots[GroupClass],8);
    put(objects[35].data(),0x40,&slots[PoseClass],8);
    put(reinterpret_cast<unsigned char*>(manager),16,&vr_manager_class,8);
    put(reinterpret_cast<unsigned char*>(group),16,&vr_group_class,8);
    bind_fixture(original);check(ready&&H::registrations==2&&preview(manager)==group);
    const Vec vr_root{900,-250,80},vr_member1{910,-260,85},vr_member2{920,-270,90};
    positions[group]=vr_root;positions[member1]=vr_member1;positions[member2]=vr_member2;
    auto vr_traces=traces;auto vr_moves=move_count;
    auto vr_positions_unchanged=[&]{
        return std::memcmp(&positions[group],&vr_root,sizeof(Vec))==0 &&
            std::memcmp(&positions[member1],&vr_member1,sizeof(Vec))==0 &&
            std::memcmp(&positions[member2],&vr_member2,sizeof(Vec))==0;
    };
    move_free(manager,true);
    check(vr_positions_unchanged()&&traces==vr_traces&&move_count==vr_moves);
    for(auto trigger:{VRLeft,VRRight}){
        *color=1;pre(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[trigger]),nullptr);
        check(*color==0&&frames.size()==1);
        check(vr_positions_unchanged()&&traces==vr_traces&&move_count==vr_moves);
        post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[trigger]),nullptr);
        check(*color==1&&frames.empty());
    }
    post(info,reinterpret_cast<U::UObject*>(manager),reinterpret_cast<U::UFunction*>(slots[Tick]),nullptr);
    check(vr_positions_unchanged()&&traces==vr_traces&&move_count==vr_moves);
    // A derived manager or group individually must not invoke the Desktop fallback.
    put(reinterpret_cast<unsigned char*>(manager),16,&slots[ManagerClass],8);
    move_free(manager,true);check(vr_positions_unchanged()&&traces==vr_traces);
    put(reinterpret_cast<unsigned char*>(manager),16,&vr_manager_class,8);
    put(reinterpret_cast<unsigned char*>(group),16,&slots[GroupClass],8);
    move_free(manager,true);check(vr_positions_unchanged()&&traces==vr_traces);
    put(reinterpret_cast<unsigned char*>(group),16,&vr_group_class,8);
    put(reinterpret_cast<unsigned char*>(group),16,&unrelated_class,8);check(preview(manager)==0);
    put(reinterpret_cast<unsigned char*>(group),16,&vr_group_class,8);
    put(reinterpret_cast<unsigned char*>(manager),16,&unrelated_class,8);
    bind_fixture(original);check(!ready&&std::string(error)=="idle"&&H::registrations==2);
    put(reinterpret_cast<unsigned char*>(manager),16,&slots[ManagerClass],8);
    put(reinterpret_cast<unsigned char*>(group),16,&slots[GroupClass],8);
    bind_fixture(original);check(ready&&preview(manager)==group);
    original_set_lock=&fake_set_lock; // Test optional fast-path semantics independently of failed installation.
    auto card=reinterpret_cast<uintptr_t>(objects[25].data());put(reinterpret_cast<unsigned char*>(card),16,&slots[PoseClass],8);
    auto lock_image=reinterpret_cast<uintptr_t>(objects[26].data()),mask_image=reinterpret_cast<uintptr_t>(objects[27].data()),lock_group=reinterpret_cast<uintptr_t>(objects[28].data());
    auto wrong_parent=reinterpret_cast<uintptr_t>(objects[29].data()),scene_text=reinterpret_cast<uintptr_t>(objects[30].data()),scene_icons=reinterpret_cast<uintptr_t>(objects[31].data());
    put(reinterpret_cast<unsigned char*>(card),0x338,&lock_group,8);put(reinterpret_cast<unsigned char*>(card),0x630,&lock_image,8);
    put(reinterpret_cast<unsigned char*>(card),0x348,&scene_text,8);put(reinterpret_cast<unsigned char*>(card),0x350,&scene_icons,8);
    put(reinterpret_cast<unsigned char*>(lock_image),16,&slots[ImageClass],8);put(reinterpret_cast<unsigned char*>(mask_image),16,&slots[ImageClass],8);
    widgets[lock_image]={lock_group,0};widgets[mask_image]={lock_group,0};widgets[lock_group]={0,0};widgets[scene_text]={lock_group,3};widgets[scene_icons]={lock_group,3};fixture_mask=mask_image;
    int32_t card_id=58;put(reinterpret_cast<unsigned char*>(card),0x368,&card_id,4);
    unsigned char room=2;struct Rooms{uintptr_t data;int32_t num,max;} rooms{reinterpret_cast<uintptr_t>(&room),1,1};put(reinterpret_cast<unsigned char*>(card),0x4e0,&rooms,16);
    check(set_lock(reinterpret_cast<void*>(card),false,false)==-1&&load<unsigned char>(card+0x4f0)==0);
    check(load<unsigned char>(card+0x600)==1&&load<unsigned char>(card+0x4f2)==0&&load<unsigned char>(card+0x4f1)==0);
    check(set_lock(reinterpret_cast<void*>(card),true,false)==58&&load<unsigned char>(card+0x4f0)==1);
    check(set_lock(reinterpret_cast<void*>(card),false,true)==-1&&load<unsigned char>(card+0x4f1)==1);
    fake_set_lock(reinterpret_cast<void*>(card),false,false);check(!unlock_scene_card(card,59)&&load<unsigned char>(card+0x4f0)==1);
    room=1;check(!unlock_scene_card(card,58));room=2;
    uint32_t cdo=0x10;put(reinterpret_cast<unsigned char*>(card),8,&cdo,4);check(!unlock_scene_card(card,58));cdo=0;put(reinterpret_cast<unsigned char*>(card),8,&cdo,4);
    ready=false;check(set_lock(reinterpret_cast<void*>(card),false,false)==58&&load<unsigned char>(card+0x4f0)==1);ready=true;
    auto selection_fixture=[&](unsigned entries=1,uintptr_t lock=0,uintptr_t mask=0,unsigned long pid=0){
        FILE* file=nullptr;fopen_s(&file,"scene-selection.txt","wb");check(file!=nullptr);
        std::fprintf(file,"FD_SCENE_2 %lu %llx %u\n",pid?pid:GetCurrentProcessId(),creation,entries);
        if(entries)std::fprintf(file,"%llx %llx %llx\n",static_cast<unsigned long long>(card),static_cast<unsigned long long>(lock?lock:lock_image),static_cast<unsigned long long>(mask?mask:mask_image));
        std::fclose(file);scene_refresh(nullptr);
    };
    selection_fixture();
    check(load<unsigned char>(card+0x4f0)==0);
    check(selection_cards.size()==1);
    put(reinterpret_cast<unsigned char*>(manager),16,&vr_manager_class,8);
    put(reinterpret_cast<unsigned char*>(group),16,&vr_group_class,8);
    put(reinterpret_cast<unsigned char*>(card),16,&vr_card_class,8);
    bind_fixture(original);fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    check(ready&&load<unsigned char>(card+0x4f0)==0&&selection_cards.size()==1);
    fake_set_lock(reinterpret_cast<void*>(card),true,false);selection_fixture();
    check(load<unsigned char>(card+0x4f0)==1&&load<unsigned char>(card+0x4f2)==1);
    put(reinterpret_cast<unsigned char*>(manager),16,&slots[ManagerClass],8);
    put(reinterpret_cast<unsigned char*>(group),16,&slots[GroupClass],8);
    put(reinterpret_cast<unsigned char*>(card),16,&slots[PoseClass],8);
    bind_fixture(original);check(ready);
    fake_set_lock(reinterpret_cast<void*>(card),false,false);
    pre(info,reinterpret_cast<U::UObject*>(card),reinterpret_cast<U::UFunction*>(slots[Tick]),nullptr);
    check(load<unsigned char>(card+0x4f0)==0&&load<unsigned char>(card+0x600)==1);
    fake_set_lock(reinterpret_cast<void*>(card),false,false);
    post(info,reinterpret_cast<U::UObject*>(card),reinterpret_cast<U::UFunction*>(slots[Tick]),nullptr);check(load<unsigned char>(card+0x4f0)==0);
    fake_set_lock(reinterpret_cast<void*>(card),true,false);
    pre(info,reinterpret_cast<U::UObject*>(card),reinterpret_cast<U::UFunction*>(slots[Tick]),nullptr);check(load<unsigned char>(card+0x4f0)==1);
    check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty());
    fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    check(widgets[lock_image].visibility==2&&widgets[mask_image].visibility==2&&appearances.size()==1);
    check(widgets[lock_group].visibility==0&&widgets[scene_text].visibility==3&&widgets[scene_icons].visibility==3);
    auto writes=fixture_visibility_writes;clear_card_context(card);clear_card_context(card);
    check(fixture_visibility_writes==writes); // Cached checks do not rewrite already-hidden images.
    auto calls=fixture_set_lock_calls;auto saved_appearances=appearances.size();int32_t worker_result{};
    std::thread worker([&]{worker_result=set_lock(reinterpret_cast<void*>(card),false,false);});worker.join();
    check(fixture_set_lock_calls==calls+1&&worker_result==58&&load<unsigned char>(card+0x4f0)==1);
    check(fixture_visibility_writes==writes&&appearances.size()==saved_appearances&&widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0);
    check(load<unsigned char>(card+0x600)==1&&widgets[lock_group].visibility==0&&widgets[scene_text].visibility==3&&widgets[scene_icons].visibility==3);
    clear_card_context(card); // Return to the normal main-thread guarded state.
    check(set_lock(reinterpret_cast<void*>(card),true,false)==58&&widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty());
    set_lock(reinterpret_cast<void*>(card),false,false);check(widgets[lock_image].visibility==2&&widgets[mask_image].visibility==2);
    set_lock(reinterpret_cast<void*>(card),false,true);check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty());
    set_lock(reinterpret_cast<void*>(card),false,false);
    widgets[mask_image].visibility=4;*reinterpret_cast<unsigned char*>(card+0x4f2)=1;clear_card_context(card);
    check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==4&&appearances.empty()); // Preserve a new visibility explicitly written by the game.
    set_lock(reinterpret_cast<void*>(card),false,false);
    card_id=59;put(reinterpret_cast<unsigned char*>(card),0x368,&card_id,4);fake_set_lock(reinterpret_cast<void*>(card),true,false);clear_card_context(card);
    check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty()); // Pooled card switched to another owned state.
    card_id=58;put(reinterpret_cast<unsigned char*>(card),0x368,&card_id,4);fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    fixture_room_compatible=true;set_lock(reinterpret_cast<void*>(card),false,false);
    check(widgets[lock_group].visibility==2&&widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty());
    fixture_room_compatible=false;fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    widgets[mask_image].parent=wrong_parent;clear_card_context(card);
    check(widgets[lock_image].visibility==0&&appearances.empty()); // Removed child is not modified during restoration.
    widgets[mask_image].visibility=4;clear_card_context(card);check(widgets[mask_image].visibility==4&&widgets[lock_image].visibility==0);
    widgets[mask_image].parent=lock_group;fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    auto mask_serial=load<int32_t>(reinterpret_cast<uintptr_t>(items.data())+27*24+16);int32_t new_image_serial=888;put(items.data(),27*24+16,&new_image_serial,4);widgets[mask_image].visibility=4;clear_card_context(card);
    check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==4&&appearances.empty()); // Recycled image identity never receives a restoration write.
    put(items.data(),27*24+16,&mask_serial,4);fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    selection_fixture(0);check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty()&&selection_cards.empty());
    selection_fixture();bind_fixture(empty);check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty());bind_fixture(original);
    fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    room=1;clear_card_context(card);check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty());room=2;
    fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    changing_visual=true;writes=fixture_visibility_writes;clear_card_context(card);check(fixture_visibility_writes==writes);changing_visual=false;
    selection_fixture(1,lock_image,scene_icons);check(widgets[lock_image].visibility==0&&widgets[mask_image].visibility==0&&appearances.empty()); // Non-image hint cannot be used as a mask.
    fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture();
    fake_set_lock(reinterpret_cast<void*>(card),false,false);
    int32_t recycled=999;put(items.data(),25*24+16,&recycled,4);
    pre(info,reinterpret_cast<U::UObject*>(card),reinterpret_cast<U::UFunction*>(slots[Tick]),nullptr);check(load<unsigned char>(card+0x4f0)==1);
    fake_set_lock(reinterpret_cast<void*>(card),false,false);selection_fixture(1,lock_image,mask_image,GetCurrentProcessId()+1);check(load<unsigned char>(card+0x4f0)==1);
    std::remove("scene-selection.txt");std::remove("scene-selection-count.txt");
    std::remove("scene-visual-count.txt");
    std::remove("scene-bind.txt");std::remove("scene-status.txt");std::remove("scene-native.log");
    std::printf("{\"checks\":%u,\"passed\":true,\"real_game_calls\":false}\n",checks);
}
