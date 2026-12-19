// Temporary numerical simulation for client-only experiments. The server's
// progression formula is not shipped in the client. Both HUD bars use 0..100.
// Advance only while an isolated session is active. One small engine-frame
// callback updates local values; no timer, actor scan, or account-field writes.
struct LocalStatItem {
    uint8_t role{};
    uint8_t padding[7]{};
    double ecstasy{},sensitivity{};
    int32_t power{},max_power{};
};
static_assert(sizeof(LocalStatItem)==32);
using LocalStatsReadFn=void(*)(void*,void*);
using AttachLocalStatsFn=int(*)(void*,void**);
static LocalStatsReadFn stats_original;
static U::FStructProperty* stats_property;
static void* stats_shadow;
static std::vector<int32_t> stats_roles;
static H::GlobalCallbackId stats_tick;
static bool stats_published;
static unsigned char stats_climax_flags[256];
static void stats_read(void* context,void* output) {
    stats_original(context,output);
    if(GetCurrentThreadId()==game_thread&&active&&!ending&&stats_shadow&&stats_property)
        stats_property->CopyCompleteValue(output,stats_shadow);
}
static bool stats_attach_reader() {
    if(stats_original)return true;
    auto module=GetModuleHandleW(L"fd_clothing_guard_v05.dll");
    auto attach=module?reinterpret_cast<AttachLocalStatsFn>(GetProcAddress(module,"fd_clothing_guard_attach_local_stats_reader")):nullptr;
    return attach&&attach(reinterpret_cast<void*>(&stats_read),reinterpret_cast<void**>(&stats_original));
}
static void stats_finish() {
    if(stats_tick)H::UnregisterCallback(stats_tick);
    stats_tick=0;
    if(stats_shadow&&stats_property)stats_property->DestroyAndFreeValue(stats_shadow);
    stats_shadow=nullptr;stats_property=nullptr;
    stats_roles.clear();stats_published=false;
}
static void stats_advance(float delta);
static bool stats_prepare(const std::vector<int32_t>& roles) {
    stats_finish();
    if(roles.empty()||!live(bound.state)||!live(bound.performer)||!live(bound.controller))return false;
    auto* value=field<U::FStructProperty>(type(bound.state.pointer),L"SexValue",56);
    auto* structure=value?static_cast<U::FStructProperty*>(value)->GetStruct().Get():nullptr;
    if(!structure||structure->GetName()!=L"F_DataSexValue")return false;
    auto* items=field<U::FArrayProperty>(structure,L"HDatas",16);
    auto* male=field<U::FDoubleProperty>(structure,L"EcstasyMale",8);
    auto* male2=field<U::FDoubleProperty>(structure,L"EcstasyMale2",8);
    if(!items||!male||!male2||items->GetOffset_Internal()!=0
       ||male->GetOffset_Internal()!=16||male2->GetOffset_Internal()!=40)return false;
    auto* inner=static_cast<U::FArrayProperty*>(items)->GetInner();
    if(!inner||!inner->IsA(U::FStructProperty::StaticClass())||inner->GetElementSize()!=32)return false;
    auto* row=static_cast<U::FStructProperty*>(inner)->GetStruct().Get();
    if(!row||row->GetName()!=L"F_DataSexValueItem")return false;
    auto* role=field<U::FEnumProperty>(row,L"Character",1);
    auto* ecstasy=field<U::FDoubleProperty>(row,L"Ecstasy",8);
    auto* sensitivity=field<U::FDoubleProperty>(row,L"Sensitivity",8);
    auto* power=field<U::FIntProperty>(row,L"Power",4);
    auto* maximum=field<U::FIntProperty>(row,L"MaxPower",4);
    if(!role||!ecstasy||!sensitivity||!power||!maximum||role->GetOffset_Internal()!=0
       ||ecstasy->GetOffset_Internal()!=8||sensitivity->GetOffset_Internal()!=16
       ||power->GetOffset_Internal()!=24||maximum->GetOffset_Internal()!=28)return false;
    if(!stats_attach_reader())return false;
    Ptr address=at(bound.state.pointer,value);auto existing=read<Array>(address);
    if(!bounded(existing,32,64))return false;
    std::vector<LocalStatItem> rows;
    rows.reserve(existing.num+roles.size());
    for(int32_t i=0;i<existing.num;i++)rows.push_back(read<LocalStatItem>(existing.data+i*32));
    for(auto id:roles) {
        if(id<0||id>255)return false;
        auto existing_it=std::find_if(rows.begin(),rows.end(),[id](const auto& item){return item.role==id;});
        if(existing_it==rows.end()) {
            LocalStatItem item{};item.role=static_cast<uint8_t>(id);item.power=100;item.max_power=100;rows.push_back(item);
        } else if(existing_it->max_power<=0) {
            existing_it->max_power=100;existing_it->power=100;
        }
    }
    if(rows.size()>64)return false;
    stats_property=static_cast<U::FStructProperty*>(value);
    stats_shadow=value->AllocateAndInitializeValue();
    if(!stats_shadow){stats_property=nullptr;return false;}
    value->CopyCompleteValue(stats_shadow,reinterpret_cast<void*>(address));
    Array source{reinterpret_cast<Ptr>(rows.data()),static_cast<int32_t>(rows.size()),static_cast<int32_t>(rows.size())};
    items->CopyCompleteValue(stats_shadow,&source);
    stats_roles=roles;
    auto expected=generation;
    stats_tick=H::RegisterEngineTickPostCallback([expected](H::TCallbackIterationData<void>&,U::UEngine*,float delta,bool idle){
        if(idle||GetCurrentThreadId()!=game_thread||!active||ending||generation!=expected)return;
        if(!live(bound.state)||!live(bound.performer)){stats_finish();return;}
        stats_advance(delta);
    },{false,false,L"FDLocalExperiments",L"local_numerical_update"});
    if(!stats_tick){stats_finish();return false;}
    log_card("LOCAL_STATS ready temporary_0_100; sensitivity_gain=1/s ecstasy_gain=2/s at speed=1; real_growth_unchanged",local_card);
    return true;
}
static double stats_value(double value) {
    return std::isfinite(value)?std::clamp(value,0.0,100.0):0.0;
}
static void stats_advance(float delta) {
    if(!stats_shadow||response_pending||ending)return;
    // State 4 is the original active loop (also used by the original speed UI).
    // Preparing, paused, transition and exit animations do not accrue values.
    if(read<int32_t>(at(bound.performer.pointer,bound.anim_state))!=4)return;
    double elapsed=delta;
    if(!std::isfinite(elapsed)||elapsed<=0)return;
    elapsed=std::min(elapsed,0.25);
    double speed=read<double>(at(bound.performer.pointer,bound.speed));
    if(!std::isfinite(speed)||speed<=0)return;
    elapsed*=std::clamp(speed,0.25,3.0);
    auto values=read<Array>(reinterpret_cast<Ptr>(stats_shadow));
    if(!bounded(values,32,64))return;
    bool changed=false;
    for(int32_t i=0;i<values.num;i++) {
        Ptr item=values.data+i*32;auto role=read<uint8_t>(item);
        if(std::find(stats_roles.begin(),stats_roles.end(),role)==stats_roles.end())continue;
        double sensitivity=stats_value(read<double>(item+16));
        double ecstasy=stats_value(read<double>(item+8));
        sensitivity=std::min(100.0,sensitivity+elapsed);
        ecstasy=std::min(100.0,ecstasy+2.0*elapsed*(1.0+sensitivity/100.0));
        write(item+16,sensitivity);write(item+8,ecstasy);changed=true;
    }
    if(!changed)return;
    Ptr data=reinterpret_cast<Ptr>(stats_shadow);
    write(data+16,std::min(100.0,stats_value(read<double>(data+16))+2.0*elapsed));
    if(read<Array>(at(bound.performer.pointer,bound.males)).num>1)
        write(data+40,std::min(100.0,stats_value(read<double>(data+40))+2.0*elapsed));
    if(!stats_published){stats_published=true;log_card("LOCAL_STATS advancing via session frame delta",local_card);}
}
static unsigned char stats_climax_target() {
    unsigned char best=stats_roles.empty()?0:static_cast<unsigned char>(stats_roles.front());
    if(!stats_shadow||stats_roles.empty())return best;
    auto rows=read<Array>(reinterpret_cast<Ptr>(stats_shadow));
    if(!bounded(rows,32,64))return best;
    double best_ecstasy=-1.0;
    for(int32_t i=0;i<rows.num;i++) {
        Ptr row=rows.data+i*32;int32_t id=read<uint8_t>(row);
        if(std::find(stats_roles.begin(),stats_roles.end(),id)==stats_roles.end())continue;
        double e=stats_value(read<double>(row+8));
        if(e>best_ecstasy){best_ecstasy=e;best=static_cast<unsigned char>(id);}
    }
    return best;
}
static void stats_climax_reply(unsigned char state,unsigned char target_role) {
    if(!stats_shadow||!stats_climax_flags[state])return;
    Ptr data=reinterpret_cast<Ptr>(stats_shadow);
    if(stats_climax_flags[state]&1) {
        auto rows=read<Array>(data);
        if(!bounded(rows,32,64))return;
        bool single_target=std::find(stats_roles.begin(),stats_roles.end(),static_cast<int32_t>(target_role))!=stats_roles.end();
        bool reset_all=(stats_climax_flags[state]&2)!=0||!single_target;
        for(int32_t i=0;i<rows.num;i++) {
            Ptr row=rows.data+i*32;int32_t id=read<uint8_t>(row);
            if(std::find(stats_roles.begin(),stats_roles.end(),id)==stats_roles.end())continue;
            if(reset_all||id==static_cast<int32_t>(target_role)) {
                write(row+8,0.0);
                double sens=stats_value(read<double>(row+16));
                write(row+16,std::min(100.0,sens+5.0));
            }
        }
    }
    if(stats_climax_flags[state]&2){write(data+16,0.0);write(data+40,0.0);}
    log_card("LOCAL_STATS local climax values reset; sensitivity retained in session",local_card);
}
