#pragma once
// Private fixture only. No UE4SS DLL, game process, or production API execution.
#include <cstdint>
#include <string>
#include <functional>
using MH_STATUS=int;
constexpr MH_STATUS MH_OK=0,MH_ERROR_ALREADY_INITIALIZED=1,MH_ERROR_MEMORY_ALLOC=9,MH_ERROR_MEMORY_PROTECT=10;
inline unsigned fixture_mh_calls;
inline MH_STATUS fixture_mh_create_status;
inline MH_STATUS fixture_confirm_create_status;
inline void* fixture_set_lock_original;
inline unsigned fixture_visibility_writes;
inline unsigned fixture_parent_reads;
inline unsigned fixture_set_lock_calls;
inline MH_STATUS MH_Initialize(){++fixture_mh_calls;return MH_OK;}
inline MH_STATUS MH_CreateHook(void*,void*,void** original){++fixture_mh_calls;if(fixture_mh_create_status==MH_OK)*original=fixture_set_lock_original;return fixture_mh_create_status;}
inline MH_STATUS MH_EnableHook(void*){++fixture_mh_calls;return MH_OK;}
inline MH_STATUS MH_RemoveHook(void*){return MH_OK;}
namespace RC::Unreal {
struct UFunction {};
struct UObject {void ProcessEvent(UFunction*,void*);};
namespace Hook {
template<class T> struct TCallbackIterationData {};
using GlobalCallbackId=uint64_t;
struct FCallbackOptions{bool once,readonly;std::wstring owner,name;};
using Callback=std::function<void(TCallbackIterationData<void>&,UObject*,UFunction*,void*)>;
inline unsigned registrations;
inline GlobalCallbackId RegisterProcessEventPreCallback(Callback,FCallbackOptions){++registrations;return 1;}
inline GlobalCallbackId RegisterProcessEventPostCallback(Callback,FCallbackOptions){++registrations;return 2;}
inline bool UnregisterCallback(GlobalCallbackId){return true;}
}}
