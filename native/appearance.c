/* Standalone Windows helper loaded by Lua package.loadlib. No UE4SS C++ ABI,
 * Lua ABI, cache replacement, process attachment, or ownership writes. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <wchar.h>
#include "MinHook.h"

typedef struct { const char *name; uintptr_t rva; unsigned char original[32]; } PoseSpec;
#include "appearance-targets.generated.h"

static HMODULE g_module;
static WCHAR g_folder[2048];
static SRWLOCK g_state_lock = SRWLOCK_INIT;
static SRWLOCK g_log_lock = SRWLOCK_INIT;
static LONG g_attempted, g_ready;
static volatile LONG64 g_counts[10];
static void *g_targets[2];
static unsigned char g_patched[2][32];
static char g_error[160] = "not_initialized";

static BOOL path_for(const WCHAR *name, WCHAR *result) {
    return swprintf(result, 2048, L"%ls\\%ls", g_folder, name) > 0;
}

static void log_event(const char *line) {
    WCHAR file[2048]; DWORD written;
    if (!g_folder[0] || !path_for(L"appearance-native.log", file)) return;
    AcquireSRWLockExclusive(&g_log_lock);
    HANDLE output = CreateFileW(file, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                               NULL, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (output != INVALID_HANDLE_VALUE) {
        WriteFile(output, line, (DWORD)strlen(line), &written, NULL);
        WriteFile(output, "\r\n", 2, &written, NULL);
        CloseHandle(output);
    }
    ReleaseSRWLockExclusive(&g_log_lock);
}

static void fail(const char *text) {
    snprintf(g_error, sizeof(g_error), "%s", text);
    InterlockedExchange(&g_ready, 0);
    log_event(text);
}

static BOOL initialize_folder_and_pin(void) {
    HMODULE pinned = NULL;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                           (LPCWSTR)(uintptr_t)&initialize_folder_and_pin, &pinned)) return FALSE;
    g_module = pinned;
    DWORD size = GetModuleFileNameW(g_module, g_folder, 2048);
    if (!size || size >= 2048) return FALSE;
    WCHAR *last = wcsrchr(g_folder, L'\\');
    if (!last) return FALSE;
    *last = 0;
    return TRUE;
}

static BOOL readable_executable_range(void *address,SIZE_T size);
typedef struct { void *data; int32_t num,max; } AppArray;
typedef struct { AppArray parts[4]; } Appearance;
typedef void (*AppearanceFn)(void *,const AppArray *,Appearance *);
typedef void (*ResizeFn)(void **,int32_t,int32_t,uint64_t,uint32_t);
static AppearanceFn g_original_get;
static ResizeFn g_resize;
static SRWLOCK g_data_lock=SRWLOCK_INIT;
static const WCHAR *kNames[]={L"Alet",L"Erika",L"Anya",L"Celia",L"Elizabeth",L"Juzi",L"Talon",L"Galatea",L"YanShi",L"ADA"};
static const unsigned kSizes[]={8,2,20,8};
#define APP_LIMIT 64
typedef struct { uint32_t active,num[4]; unsigned char rows[4][APP_LIMIT*20]; } Snapshot;
typedef struct { char magic[8],compatibility[65]; unsigned char reserved[3]; uint32_t checksum; Snapshot roles[10]; } DiskState;
static const char kDiskSchema[65]="fd-local-appearance-v2";
static Snapshot g_local[10];
#define APP_EXTRA_ROLES 32
static WCHAR g_extra_names[APP_EXTRA_ROLES][32];
static Snapshot g_extra_local[APP_EXTRA_ROLES];
static unsigned g_extra_count;
static BOOL g_primary_valid;
#ifdef FD_APPEARANCE_TEST_BUILD
static int g_test_fail_create=-1;
#endif
static BOOL valid_array(const AppArray *a) {
    return a && a->num>=0 && a->num<=APP_LIMIT && a->max>=a->num && a->max<=100000 && (!a->num || a->data);
}
static BOOL valid_role_name(const AppArray *name) {
    if(!valid_array(name) || name->num<2 || name->num>32 || ((const WCHAR*)name->data)[name->num-1])return FALSE;
    const WCHAR *s=(const WCHAR*)name->data;
    for(int i=0;i<name->num-1;i++) {
        WCHAR ch=s[i];
        if(!((ch>='a'&&ch<='z')||(ch>='A'&&ch<='Z')||(ch>='0'&&ch<='9')||ch=='_'||ch=='-'))return FALSE;
    }
    return TRUE;
}
static int role_index(const AppArray *name) {
    if(!valid_role_name(name))return -1;
    for(unsigned i=0;i<10;i++)if((int)wcslen(kNames[i])+1==name->num && !_wcsicmp(kNames[i],name->data))return (int)i;
    return -1;
}
static int extra_role_index(const AppArray *name,BOOL create) {
    if(!valid_role_name(name))return -1;
    for(unsigned i=0;i<g_extra_count;i++) {
        if((int)wcslen(g_extra_names[i])+1==name->num && !_wcsicmp(g_extra_names[i],name->data))return (int)i;
    }
    if(!create || g_extra_count>=APP_EXTRA_ROLES)return -1;
    unsigned slot=g_extra_count++;
    memcpy(g_extra_names[slot],name->data,(size_t)name->num*sizeof(WCHAR));
    memset(&g_extra_local[slot],0,sizeof(g_extra_local[slot]));
    return (int)slot;
}
static BOOL valid_rows(unsigned kind,const unsigned char *rows,unsigned count) {
    for(unsigned i=0;i<count;i++) {
        const unsigned char *row=rows+i*kSizes[kind];
        if(kind==1) {if(row[1]>1)return FALSE;continue;}
        unsigned floats=kind==2?4:1;
        for(unsigned f=0;f<floats;f++) {float n;memcpy(&n,row+4+f*4,4);if(!(n>=-1000000.0f && n<=1000000.0f))return FALSE;}
    }
    return TRUE;
}
static BOOL capture(const Appearance *value,Snapshot *copy) {
    memset(copy,0,sizeof(*copy));
    if(!value)return FALSE;
    for(unsigned k=0;k<4;k++) {
        if(!valid_array(&value->parts[k]))return FALSE;
        copy->num[k]=(uint32_t)value->parts[k].num;
        if(!valid_rows(k,value->parts[k].data,copy->num[k]))return FALSE;
        if(copy->num[k])memcpy(copy->rows[k],value->parts[k].data,copy->num[k]*kSizes[k]);
    }
    copy->active=1;return TRUE;
}
static BOOL valid_snapshot(const Snapshot *copy) {
    if(copy->active>1)return FALSE;
    for(unsigned k=0;k<4;k++)if(copy->num[k]>APP_LIMIT || !valid_rows(k,copy->rows[k],copy->num[k]))return FALSE;
    return TRUE;
}
static uint32_t checksum(const void *data,size_t size) {
    uint32_t result=2166136261u;const unsigned char *p=data;
    for(size_t i=0;i<size;i++)result=(result^p[i])*16777619u;
    return result;
}
/* Persist only bounded value rows, never pointers, account DTOs or favor data. */
static BOOL load_file(const WCHAR *name) {
    WCHAR path[2048];if(!path_for(name,path))return FALSE;
    FILE *file=_wfopen(path,L"rb");if(!file)return FALSE;
    DiskState *disk=malloc(sizeof(*disk));if(!disk) {fclose(file);return FALSE;}
    BOOL okay=fread(disk,1,sizeof(*disk),file)==sizeof(*disk) && fgetc(file)==EOF;
    fclose(file);
    if(okay)okay=(!memcmp(disk->magic,"FDAPP001",8) || (!memcmp(disk->magic,"FDAPP002",8) && !memcmp(disk->compatibility,kDiskSchema,65))) && disk->checksum==checksum(disk->roles,sizeof(disk->roles));
    for(unsigned i=0;okay && i<10;i++)okay=valid_snapshot(&disk->roles[i]);
    if(okay)memcpy(g_local,disk->roles,sizeof(g_local));free(disk);return okay;
}
static BOOL save_file(void) {
    DiskState *disk=calloc(1,sizeof(*disk));if(!disk)return FALSE;
    memcpy(disk->magic,"FDAPP002",8);memcpy(disk->compatibility,kDiskSchema,65);memcpy(disk->roles,g_local,sizeof(g_local));disk->checksum=checksum(disk->roles,sizeof(disk->roles));
    WCHAR path[2048],temporary[2048],backup[2048];DWORD written;
    if(!g_folder[0] || !path_for(L"..\\appearance-local.bin",path) || !path_for(L"..\\appearance-local.bin.tmp",temporary) || !path_for(L"..\\appearance-local.bin.bak",backup)) {free(disk);return FALSE;}
    HANDLE file=CreateFileW(temporary,GENERIC_WRITE,0,NULL,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);
    BOOL okay=file!=INVALID_HANDLE_VALUE;
    if(okay) {okay=WriteFile(file,disk,sizeof(*disk),&written,NULL) && written==sizeof(*disk) && FlushFileBuffers(file);CloseHandle(file);}
    free(disk);
    if(okay) {
        if(g_primary_valid && GetFileAttributesW(path)!=INVALID_FILE_ATTRIBUTES)okay=CopyFileW(path,backup,FALSE);
        if(okay)okay=MoveFileExW(temporary,path,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH);
        if(okay)g_primary_valid=TRUE;
    }
    return okay;
}
static void app_set(void *proxy,const AppArray *name,Appearance *value) {
    (void)proxy;InterlockedIncrement64(&g_counts[0]);
    int index=role_index(name);Snapshot copy;
    /* All appearance cloud writes remain suppressed even after readiness loss. */
    if(!InterlockedCompareExchange(&g_ready,0,0) || !capture(value,&copy)) {InterlockedIncrement64(&g_counts[3]);log_event("BLOCKED appearance write; local capture unavailable");return;}
    if(index>=0) {
        AcquireSRWLockExclusive(&g_data_lock);g_local[index]=copy;
        BOOL saved=save_file();ReleaseSRWLockExclusive(&g_data_lock);
        if(saved)InterlockedIncrement64(&g_counts[2]);else {InterlockedIncrement64(&g_counts[3]);log_event("Appearance retained in memory; local file write failed");}
        return;
    }
    AcquireSRWLockExclusive(&g_data_lock);
    int extra=extra_role_index(name,TRUE);
    if(extra>=0) g_extra_local[extra]=copy;
    ReleaseSRWLockExclusive(&g_data_lock);
    if(extra>=0) InterlockedIncrement64(&g_counts[2]);
    else {InterlockedIncrement64(&g_counts[3]);log_event("BLOCKED appearance write; local capture unavailable");}
}
static void app_get(void *proxy,const AppArray *name,Appearance *out) {
    g_original_get(proxy,name,out);
    int index=role_index(name);Snapshot copy;
    if(!out || !proxy || !InterlockedCompareExchange(&g_ready,0,0) || !*(void**)((unsigned char*)proxy+0x1e8))return;
    memset(&copy,0,sizeof(copy));
    AcquireSRWLockShared(&g_data_lock);
    if(index>=0) copy=g_local[index];
    else {
        int extra=extra_role_index(name,FALSE);
        if(extra>=0) copy=g_extra_local[extra];
    }
    ReleaseSRWLockShared(&g_data_lock);
    if(!copy.active)return;
    for(unsigned k=0;k<4;k++)if(!valid_array(&out->parts[k]))return;
    for(unsigned k=0;k<4;k++) {
        AppArray *a=&out->parts[k];
        if(a->max<(int32_t)copy.num[k]) {g_resize(&a->data,a->max,(int32_t)copy.num[k],kSizes[k],k==1?1:4);a->max=(int32_t)copy.num[k];}
        if(copy.num[k])memcpy(a->data,copy.rows[k],copy.num[k]*kSizes[k]);a->num=(int32_t)copy.num[k];
    }
    InterlockedIncrement64(&g_counts[1]);
}
#include "startup_batch.h"

static BOOL install_appearance(uintptr_t base) {
    batch_begin(base);
    void *detours[2]={(void*)&app_set,(void*)&app_get};
    for(unsigned i=0;i<4;i++) {
        void *address=(void*)(base+kAppearanceSpecs[i].rva);
        if(!readable_executable_range(address,32) || memcmp(address,kAppearanceSpecs[i].original,32)) {fail("appearance_target_or_helper_bytes_mismatch");return FALSE;}
        if(i<2)g_targets[i]=address;
    }
    g_resize=(ResizeFn)(base+kAppearanceSpecs[2].rva);
    g_install_phase="initialize";MH_STATUS initialized=MH_Initialize();
    if(initialized!=MH_OK) {batch_diagnostic(initialized);fail("appearance_minhook_initialize_failed");return FALSE;}
    unsigned created=0;MH_STATUS status=MH_OK;void *originals[2];
    g_install_phase="create";
    for(;created<2;created++) {
        g_install_index=(int)created;
#ifdef FD_APPEARANCE_TEST_BUILD
        if((int)created==g_test_fail_create && g_test_fail_remaining>0) {--g_test_fail_remaining;status=MH_ERROR_MEMORY_ALLOC;break;}
#endif
        status=MH_CreateHook(g_targets[created],detours[created],&originals[created]);if(status!=MH_OK)break;
    }
    if(created==2) {
        g_original_get=(AppearanceFn)originals[1];
        g_install_phase="queue";
        for(unsigned i=0;i<2;i++) {g_install_index=(int)i;status=MH_QueueEnableHook(g_targets[i]);if(status!=MH_OK)break;}
        if(status==MH_OK) {
            g_install_phase="apply";g_install_index=-1;status=MH_ApplyQueued();
#ifdef FD_APPEARANCE_TEST_BUILD
            if(status==MH_OK && g_test_fail_create==-2 && g_test_fail_remaining>0) {--g_test_fail_remaining;status=MH_ERROR_MEMORY_PROTECT;}
#endif
        }
    }
    if(created!=2 || status!=MH_OK) return batch_failure(kAppearanceSpecs,4,g_targets,created,status,"appearance");
    for(unsigned i=0;i<2;i++)memcpy(g_patched[i],g_targets[i],32);
    batch_ready();strcpy(g_error,"");InterlockedExchange(&g_ready,1);log_event("READY isolated local appearance read/write; account favor unchanged");return TRUE;
}
static void initialize_appearance(void) {
    if(g_attempted)return;g_attempted=1;
    if(!initialize_folder_and_pin()) {fail("appearance_module_path_failed");return;}
    WCHAR exe[2048]={0};DWORD n=GetModuleFileNameW(NULL,exe,2048);WCHAR *last=wcsrchr(exe,L'\\');
    if(!n || n>=2048 || !last || _wcsicmp(last+1,L"Paralogue-Win64-Shipping.exe")) {fail("wrong_executable_name");return;}
    if((g_primary_valid=load_file(L"..\\appearance-local.bin")))log_event("Loaded local appearance values");
    else if(load_file(L"..\\appearance-local.bin.bak"))log_event("Recovered local appearance backup");
    install_appearance((uintptr_t)GetModuleHandleW(NULL));
}
static void check_appearance(void) {
    if(!InterlockedCompareExchange(&g_ready,0,0))return;
    for(unsigned i=0;i<2;i++)if(!readable_executable_range(g_targets[i],32) || memcmp(g_targets[i],g_patched[i],32)) {fail("live_appearance_hook_bytes_changed");return;}
}
static void appearance_status(void) {
    char nonce[129],data[1400];WCHAR path[2048],temporary[2048];DWORD written;
    if(!g_folder[0] || !path_for(L"appearance-request.txt",path))return;
    FILE *file=_wfopen(path,L"rb");if(!file)return;size_t n=fread(nonce,1,129,file);fclose(file);if(n<8 || n>128)return;
    for(size_t i=0;i<n;i++)if(!((nonce[i]>='0' && nonce[i]<='9') || (nonce[i]>='a' && nonce[i]<='z') || (nonce[i]>='A' && nonce[i]<='Z') || nonce[i]=='-' || nonce[i]=='_'))return;
    nonce[n]=0;FILETIME created,exited,kernel,user;if(!GetProcessTimes(GetCurrentProcess(),&created,&exited,&kernel,&user))return;
    ULARGE_INTEGER creation;creation.LowPart=created.dwLowDateTime;creation.HighPart=created.dwHighDateTime;
    int size=snprintf(data,sizeof(data),"{\"schema\":1,\"version\":\"0.3.0-interface-v2\",\"nonce\":\"%s\",\"pid\":%lu,\"process_created\":\"%llu\",\"ready\":%s,\"abi\":\"fd-local-native-v2\",\"error\":\"%s\",\"retryable\":%s,\"install_attempts\":%u,\"install_phase\":\"%s\",\"install_index\":%d,\"install_status\":%d,\"install_win32\":%lu,\"blocked_writes\":%lld,\"local_reads\":%lld,\"local_saves\":%lld,\"capture_errors\":%lld}\n",nonce,(unsigned long)GetCurrentProcessId(),(unsigned long long)creation.QuadPart,g_ready?"true":"false",g_error,g_retry_allowed?"true":"false",g_install_attempts,g_install_phase,g_install_index,(int)g_install_status,(unsigned long)g_install_win32,(long long)g_counts[0],(long long)g_counts[1],(long long)g_counts[2],(long long)g_counts[3]);
    if(size<=0 || size>=(int)sizeof(data) || !path_for(L"appearance-response.json",path) || !path_for(L"appearance-response.json.tmp",temporary))return;
    HANDLE out=CreateFileW(temporary,GENERIC_WRITE,0,NULL,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);if(out==INVALID_HANDLE_VALUE)return;
    BOOL okay=WriteFile(out,data,(DWORD)size,&written,NULL) && written==(DWORD)size;CloseHandle(out);
    /* Only the status response is buffered; appearance-local.bin stays durable. */
    if(okay)MoveFileExW(temporary,path,MOVEFILE_REPLACE_EXISTING);
}
__declspec(dllexport) int luaopen_fd_appearance_local(void *lua) {
    (void)lua;AcquireSRWLockExclusive(&g_state_lock);initialize_appearance();appearance_status();ReleaseSRWLockExclusive(&g_state_lock);return 0;
}
__declspec(dllexport) int fd_appearance_local_probe(void *lua) {
    (void)lua;AcquireSRWLockExclusive(&g_state_lock);if(batch_retry_due())install_appearance(g_install_base);check_appearance();appearance_status();ReleaseSRWLockExclusive(&g_state_lock);return 0;
}
#ifdef FD_APPEARANCE_TEST_BUILD
__declspec(dllexport) void fd_app_test_configure(void *get,void *resize,const WCHAR *folder) {g_original_get=(AppearanceFn)get;g_resize=(ResizeFn)resize;memset(g_local,0,sizeof(g_local));memset(g_extra_local,0,sizeof(g_extra_local));memset(g_extra_names,0,sizeof(g_extra_names));g_extra_count=0;memset((void*)g_counts,0,sizeof(g_counts));g_ready=1;g_primary_valid=FALSE;swprintf(g_folder,2048,L"%ls",folder);}
__declspec(dllexport) void fd_app_test_set(void *proxy,const AppArray *name,Appearance *value) {app_set(proxy,name,value);}
__declspec(dllexport) void fd_app_test_get(void *proxy,const AppArray *name,Appearance *out) {app_get(proxy,name,out);}
__declspec(dllexport) int fd_app_test_load(void) {memset(g_local,0,sizeof(g_local));return (g_primary_valid=load_file(L"..\\appearance-local.bin")) || load_file(L"..\\appearance-local.bin.bak");}
__declspec(dllexport) void fd_app_test_ready(int ready) {g_ready=ready;}
__declspec(dllexport) uint64_t fd_app_test_count(unsigned index) {return index<10?(uint64_t)g_counts[index]:0;}
__declspec(dllexport) int fd_app_test_install(uintptr_t base,int failed) {g_ready=0;g_retry_allowed=FALSE;g_install_attempts=0;g_test_dirty_rollback=FALSE;g_test_fail_remaining=1;g_test_fail_create=failed;return install_appearance(base);}

__declspec(dllexport) int fd_app_test_startup(uintptr_t base,int failed,int failures,int dirty) {
    g_ready=0;g_retry_allowed=FALSE;g_install_attempts=0;g_test_fail_create=failed;g_test_fail_remaining=failures;g_test_dirty_rollback=dirty!=0;
    return install_appearance(base);
}
__declspec(dllexport) int fd_app_test_retry(void) {g_next_attempt=0;if(batch_retry_due())install_appearance(g_install_base);return g_ready;}
__declspec(dllexport) int fd_app_test_retryable(void) {return g_retry_allowed;}
__declspec(dllexport) int fd_app_test_attempts(void) {return (int)g_install_attempts;}
__declspec(dllexport) int fd_app_test_phase(void) {return !strcmp(g_install_phase,"apply")?3:!strcmp(g_install_phase,"create")?2:!strcmp(g_install_phase,"preflight")?1:0;}

__declspec(dllexport) int fd_app_test_shutdown(void) {g_ready=0;g_retry_allowed=FALSE;return MH_Uninitialize();}
#endif

static BOOL readable_executable_range(void *address, SIZE_T size) {
    uintptr_t current = (uintptr_t)address, end = current + size;
    while (current < end) {
        MEMORY_BASIC_INFORMATION info;
        if (!VirtualQuery((void *)current, &info, sizeof(info)) || info.State != MEM_COMMIT ||
            (info.Protect & (PAGE_GUARD | PAGE_NOACCESS))) return FALSE;
        DWORD mode = info.Protect & 0xff;
        if (mode != PAGE_EXECUTE_READ && mode != PAGE_EXECUTE_READWRITE && mode != PAGE_EXECUTE_WRITECOPY) return FALSE;
        uintptr_t next = (uintptr_t)info.BaseAddress + info.RegionSize;
        if (next <= current) return FALSE;
        current = next;
    }
    return TRUE;
}

