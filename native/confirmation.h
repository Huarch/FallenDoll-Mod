// The original confirmation recomputes collisions even for Location=0. Its
// private EvaluatePlacement call must finish before the scoped color override.
// No work is added to Tick; ordinary previews retain their original hints.
using EvaluateFn=void(__fastcall*)(void*,void*);
static EvaluateFn original_evaluate;
static uintptr_t evaluate_target;
static void __fastcall evaluate_confirmation(void* context,void* manager) {
    original_evaluate(context,manager);
    if(!ready || GetCurrentThreadId()!=binding_thread || frames.empty())return;
    auto& frame=frames.back();
    uintptr_t current=reinterpret_cast<uintptr_t>(manager);
    if(current!=frame.context || (!frame.location&&!frame.lock_position)
      || !live(frame.manager) || !live(frame.preview)
      || load<int32_t>(current+layout.manager_card_id)!=frame.card_id
      || preview(current)!=frame.preview.pointer)return;
    // CanSelectPos is deliberately untouched. It still blocks unready assets.
    *reinterpret_cast<unsigned char*>(frame.preview.pointer+layout.current_color)=0;
}
#ifndef FD_SCENE_TEST
static bool match_evaluate(uintptr_t code) {
    if(!executable_code(code,96))return false;
    static constexpr unsigned char prefix[]={0x48,0x89,0x5c,0x24,0x08,0x57,0x48,0x83,0xec,0x20,0x48,0x8b,0x82};
    static constexpr unsigned char own[]={0x48,0x8b,0xda,0x48,0x8b,0xf9,0x48,0x85,0xc0};
    static constexpr unsigned char flags[]={0x8b,0x40,0x08,0x0f,0xba,0xe0,0x1e};
    static constexpr unsigned char set_args[]={0x44,0x0f,0xb6,0xc0,0x48,0x8b,0xcf,0xe8};
    auto* bytes=reinterpret_cast<const unsigned char*>(code);
    if(std::memcmp(bytes,prefix,sizeof(prefix)) || load<uint32_t>(code+13)!=layout.preview
      || std::memcmp(bytes+17,own,sizeof(own)) || std::memcmp(bytes+32,flags,sizeof(flags))
      || bytes[45]!=0xe8 || std::memcmp(bytes+60,"\x48\x8b\x93",3)
      || load<uint32_t>(code+63)!=layout.preview || std::memcmp(bytes+72,set_args,sizeof(set_args)))return false;
    // Verify that the called group setter writes exactly the independently
    // resolved currentColor field; a similarly shaped method is not enough.
    uintptr_t setter=code+84+load<int32_t>(code+80);
    return executable_code(setter,72) && load<uint16_t>(setter+0x16)==0xba80
      && load<uint32_t>(setter+0x18)==layout.current_color
      && !std::memcmp(reinterpret_cast<void*>(setter+0x3c),"\x44\x88\x82",3)
      && load<uint32_t>(setter+0x3f)==layout.current_color;
}
#endif
static HookInstallResult install_confirmation() {
#ifdef FD_SCENE_TEST
    if(fixture_confirm_create_status==MH_ERROR_MEMORY_ALLOC||fixture_confirm_create_status==MH_ERROR_MEMORY_PROTECT)
        return HookInstallResult::Retryable;
    return fixture_confirm_create_status==MH_OK?HookInstallResult::Installed:HookInstallResult::Failed;
#else
    if(!placement_ready)return HookInstallResult::Failed;
    auto* named=reinterpret_cast<U::UObject*>(slots[Manager])->GetFunctionByNameInChain(L"OnInputPlace");
    uintptr_t reflected=reinterpret_cast<uintptr_t>(named);
    if(!object(reflected))return HookInstallResult::Failed;
    uintptr_t function=load<uintptr_t>(reflected+0xe0),type=load<uintptr_t>(function+0xd0);
    if(!readable(function,0x148)||!readable(type,0x1e8)||load<uintptr_t>(type+0x60)!=slots[ManagerClass])return HookInstallResult::Failed;
    struct Methods{uintptr_t data;int32_t num,max;};
    auto methods=load<Methods>(type+0x1d8);
    if(methods.num<1||methods.num>512||methods.max<methods.num||methods.max>4096||!readable(methods.data,methods.num*8))return HookInstallResult::Failed;
    uintptr_t target{};unsigned matches{};
    for(int32_t i=0;i<methods.num;i++){
        uintptr_t method=load<uintptr_t>(methods.data+i*8);
        if(!readable(method,0x148)||load<uintptr_t>(method+0xd0)!=type)continue;
        uintptr_t code=load<uintptr_t>(method+0x140);
        if(code==evaluate_target){target=code;++matches;continue;}
        if(match_evaluate(code)){target=code;++matches;}
    }
    if(matches!=1){char line[128];std::snprintf(line,sizeof(line),"confirmation evaluator candidates=%u; deployment override not installed",matches);log(line);return HookInstallResult::Failed;}
    if(evaluate_target)return target==evaluate_target?HookInstallResult::Installed:HookInstallResult::Failed;
    auto initialized=MH_Initialize();if(initialized!=MH_OK&&initialized!=MH_ERROR_ALREADY_INITIALIZED)return HookInstallResult::Failed;
    auto created=MH_CreateHook(reinterpret_cast<void*>(target),reinterpret_cast<void*>(&evaluate_confirmation),reinterpret_cast<void**>(&original_evaluate));
    if(created!=MH_OK){
        bool retryable=(created==MH_ERROR_MEMORY_ALLOC||created==MH_ERROR_MEMORY_PROTECT);
        char line[192];std::snprintf(line,sizeof(line),"confirmation_create_%u allocator=%s allocation_error=%lu retryable=%u",
            static_cast<unsigned>(created),FDMinHookAllocatorMode(),static_cast<unsigned long>(FDMinHookVirtualAlloc2Error()),retryable?1u:0u);
        log(line);return retryable?HookInstallResult::Retryable:HookInstallResult::Failed;
    }
    auto enabled=MH_EnableHook(reinterpret_cast<void*>(target));
    if(enabled!=MH_OK){
        MH_RemoveHook(reinterpret_cast<void*>(target));original_evaluate=nullptr;
        bool retryable=(enabled==MH_ERROR_MEMORY_ALLOC||enabled==MH_ERROR_MEMORY_PROTECT);
        char line[128];std::snprintf(line,sizeof(line),"confirmation_enable_%u retryable=%u",static_cast<unsigned>(enabled),retryable?1u:0u);
        log(line);return retryable?HookInstallResult::Retryable:HookInstallResult::Failed;
    }
    evaluate_target=target;
    char line[192];std::snprintf(line,sizeof(line),"confirmation collision result override installed; allocator=%s; local synchronous restricted-card scope only; no periodic work",FDMinHookAllocatorMode());log(line);
    return HookInstallResult::Installed;
#endif
}
