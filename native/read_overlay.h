/* Exact-build READ results only; no proxy/account storage mutation. */
#include <math.h>
#include "read-targets.generated.h"
typedef struct { void *data; int32_t num, max; } FDArray;
typedef struct { WCHAR name[128]; uint32_t parts_at, parts_n, colors_at, colors_n, mask, bits; } FDProfile;
static SRWLOCK g_overlay_lock=SRWLOCK_INIT;
static unsigned char *g_overlay;
static FDProfile g_profiles[128];
static uint32_t g_profiles_n;
static BOOL g_catalogue_ready;
static char g_overlay_nonce[129];
static uintptr_t g_base;
static void *g_read_targets[6], *g_read_originals[6];
static unsigned char g_read_patched[6][32];
static volatile LONG64 g_read_counts[5];
static volatile LONG64 g_read_rejected;
typedef void *(*WornFn)(void *,FDArray *,const FDArray *);
typedef void (*ColorFn)(void *,const FDArray *,void *);
typedef void (*OwnedFn)(void *,const FDArray *,FDArray *,FDArray *);
typedef void (*AllOwnedFn)(void *,FDArray *,FDArray *);
typedef void (*ResizeFn)(void **,int32_t,int32_t,uint64_t,uint32_t);
typedef void (*FreeFn)(void *);
static ResizeFn g_resize;
static FreeFn g_free;
static OwnedFn g_all;
static uint32_t word(const unsigned char *p) { uint32_t n; memcpy(&n,p,4); return n; }
static BOOL take(uint32_t *at,uint32_t n,uint32_t size) { if (*at>size || n>size-*at) return FALSE; *at+=n; return TRUE; }
static void array_resize(FDArray *a,int32_t n,uint32_t size) {
    g_resize(&a->data,a->max,n,size,4);
    a->num=a->max=n;
}
static void array_free(FDArray *a) {
    if(a->data) g_free(a->data);
    memset(a,0,sizeof(*a));
}
#include "hidden_clothing.h"
static FDProfile *find_profile(const FDArray *name) {
    if(!name || !name->data || name->num<1 || name->num>128) return NULL;
    const WCHAR *s=name->data;
    if(s[name->num-1]!=0) return NULL;
    for(uint32_t i=0;i<g_profiles_n;i++) if(!wcscmp(s,g_profiles[i].name)) return &g_profiles[i];
    return NULL;
}
static BOOL profile_goods_valid(void *proxy,const FDArray *name,const FDProfile *p) {
    FDArray all={0},fresh={0}; BOOL okay=TRUE; uint32_t bad_good=0;
    g_all(proxy,name,&all,&fresh);
    for(uint32_t i=0;i<p->parts_n;i++) {
        uint32_t good=word(g_overlay+p->parts_at+i*12); BOOL found=FALSE;
        for(int j=0;j<all.num;j++) if(((uint32_t*)all.data)[j]==good) {found=TRUE;break;}
        for(int j=0;!found && j<fresh.num;j++) if(((uint32_t*)fresh.data)[j]==good) {found=TRUE;break;}
        if(!found) {okay=FALSE;bad_good=good;break;}
    }
    if(!okay) {
        LONG64 count=InterlockedIncrement64(&g_read_rejected);
        if(count<=16) {
            char msg[192];
            snprintf(msg,sizeof(msg),"OVERLAY profile rejected role=%ls bad_good=%u catalogue_count=%d+%d",
                p->name,(unsigned)bad_good,all.num,fresh.num);
            log_event(msg);
        }
    }
    array_free(&all);array_free(&fresh);return okay;
}
static void *read_worn(void *proxy,FDArray *out,const FDArray *name) {
    void *result=((WornFn)g_read_originals[0])(proxy,out,name);
    if(!InterlockedCompareExchange(&g_ready,0,0)) return result;
    AcquireSRWLockShared(&g_overlay_lock);
    FDProfile *p=find_profile(name);
    if(p && profile_goods_valid(proxy,name,p)) {
        array_resize(out,(int32_t)p->parts_n,12);
        if(p->parts_n) memcpy(out->data,g_overlay+p->parts_at,p->parts_n*12);
        InterlockedIncrement64(&g_read_counts[0]);
    }
    ReleaseSRWLockShared(&g_overlay_lock);return result;
}
static void read_color(void *proxy,const FDArray *name,void *out) {
    ((ColorFn)g_read_originals[1])(proxy,name,out);
    if(!InterlockedCompareExchange(&g_ready,0,0)) return;
    AcquireSRWLockShared(&g_overlay_lock);
    FDProfile *p=find_profile(name);
    if(p && profile_goods_valid(proxy,name,p)) {
        FDArray *rows=out;
        for(int i=0;i<rows->num;i++) {
            unsigned char *cell=(unsigned char*)rows->data+i*56;
            array_free((FDArray*)(cell+8));array_free((FDArray*)(cell+24));array_free((FDArray*)(cell+40));
        }
        array_resize(rows,(int32_t)p->colors_n,56);
        if(rows->num) memset(rows->data,0,(size_t)rows->num*56);
        uint32_t at=p->colors_at;
        for(uint32_t i=0;i<p->colors_n;i++) {
            unsigned char *cell=(unsigned char*)rows->data+i*56;
            uint32_t type=word(g_overlay+at),n=word(g_overlay+at+4);at+=8;cell[0]=(unsigned char)type;
            FDArray *indices=(FDArray*)(cell+8),*colors=(FDArray*)(cell+24),*rough=(FDArray*)(cell+40);
            array_resize(indices,(int32_t)n,4);array_resize(colors,(int32_t)n,16);array_resize(rough,(int32_t)n,4);
            for(uint32_t j=0;j<n;j++,at+=24) {
                memcpy((unsigned char*)indices->data+j*4,g_overlay+at,4);
                memcpy((unsigned char*)colors->data+j*16,g_overlay+at+4,16);
                memcpy((unsigned char*)rough->data+j*4,g_overlay+at+20,4);
            }
        }
        for(uint32_t i=0;i<3;i++) if(p->mask&(1u<<i)) ((unsigned char*)out)[16+i]=(p->bits>>i)&1;
        InterlockedIncrement64(&g_read_counts[1]);
    }
    ReleaseSRWLockShared(&g_overlay_lock);
}
static void read_owned(void *proxy,const FDArray *name,FDArray *owned,FDArray *fresh) {
    ((OwnedFn)g_read_originals[2])(proxy,name,owned,fresh);
    if(!InterlockedCompareExchange(&g_ready,0,0) || !g_all) return;
    FDArray all={0},extra={0};
    g_all(proxy,name,&all,&extra);
    if(all.num+extra.num>0 && all.num+extra.num<10000) {
        array_resize(owned,all.num+extra.num,4);
        if(all.num) memcpy(owned->data,all.data,(size_t)all.num*4);
        if(extra.num) memcpy((unsigned char*)owned->data+all.num*4,extra.data,(size_t)extra.num*4);
        /* These are result copies, not the actual inventory/new-item records. */
        array_resize(fresh,0,4);InterlockedIncrement64(&g_read_counts[2]);
    }
    array_free(&all);array_free(&extra);
}
static void read_all_owned(void *proxy,FDArray *owned,FDArray *fresh) {
    ((AllOwnedFn)g_read_originals[5])(proxy,owned,fresh);
    if(!InterlockedCompareExchange(&g_ready,0,0) || !g_hidden_bag || !g_hidden_rows
       || !hidden_array_valid(owned,100000) || !hidden_array_valid(fresh,100000)) return;
    void *bag=g_hidden_bag(proxy);
    const FDArray *source=bag?g_hidden_rows(bag,3):NULL;
    if(!hidden_array_valid(source,100000) || !source->num) return;
    int32_t *ids=malloc((size_t)source->num*sizeof(*ids));
    if(!ids) return;
    int32_t count=0;
    for(int32_t i=0;i<source->num;i++) {
        const unsigned char *row=(const unsigned char*)source->data+(size_t)i*144;
        int32_t id=(int32_t)word(row);
        if(id<=0 || word(row+32)!=3 || (int32_t)word(row+72)<=0) continue;
        BOOL duplicate=FALSE;
        for(int32_t j=0;j<count;j++) if(ids[j]==id){duplicate=TRUE;break;}
        if(!duplicate) ids[count++]=id;
    }
    if(count>0 && count<100000) {
        array_resize(owned,count,4);
        memcpy(owned->data,ids,(size_t)count*4);
        array_resize(fresh,0,4);
        InterlockedIncrement64(&g_read_counts[4]);
    }
    free(ids);
}
/* Called synchronously by the existing nonce probe; never calls Lua or UE. */
static void reload_overlay(void) {
    WCHAR path[2048];char nonce[129];DWORD n=0;uint32_t at=0;FDProfile parsed[128];
    if(!read_nonce(nonce) || !path_for(L"wardrobe-overlay.bin",path)) return;
    HANDLE f=CreateFileW(path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
    if(f==INVALID_HANDLE_VALUE) return;
    DWORD size=GetFileSize(f,NULL);
    if(size<20 || size>2*1024*1024) {CloseHandle(f);return;}
    unsigned char *data=malloc(size);
    BOOL okay=data && ReadFile(f,data,size,&n,NULL) && n==size;CloseHandle(f);
    if(!okay) {free(data);return;}
    if(memcmp(data,"FDOVL007",8)) goto rejected;
    at=8;uint32_t len=word(data+at);at+=4;
    if(len!=strlen(nonce) || !take(&at,len,size) || memcmp(data+12,nonce,len)) goto rejected;
    if(!take(&at,8,size)) goto rejected;
    uint32_t ready=word(data+at-8),count=word(data+at-4);if(ready>1 || (!ready && count) || count>128) goto rejected;
    memset(parsed,0,sizeof(parsed));
    for(uint32_t i=0;i<count;i++) {
        FDProfile *p=&parsed[i];
        if(!take(&at,4,size)) goto rejected;len=word(data+at-4);
        if(!len || len>256 || !take(&at,len,size) || memchr(data+at-len,0,len)) goto rejected;
        int chars=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,(char*)data+at-len,(int)len,p->name,127);
        if(!chars) goto rejected;p->name[chars]=0;
        for(uint32_t j=0;j<i;j++) if(!wcscmp(p->name,parsed[j].name)) goto rejected;
        if(!take(&at,12,size)) goto rejected;
        p->mask=word(data+at-12);p->bits=word(data+at-8);p->parts_n=word(data+at-4);p->parts_at=at;
        if(p->mask>7 || p->bits>7 || p->parts_n>19 || !take(&at,p->parts_n*12,size)) goto rejected;
        uint32_t seen=0;
        for(uint32_t j=0;j<p->parts_n;j++) {
            const unsigned char *part=data+p->parts_at+j*12;
            uint32_t good=word(part),type=word(part+4);
            if(!good || good>INT32_MAX || type>18 || word(part+8)>2 || (seen&(1u<<type))) goto rejected;
            seen|=1u<<type;
        }
        if(!take(&at,4,size)) goto rejected;p->colors_n=word(data+at-4);p->colors_at=at;
        if(p->colors_n>256) goto rejected;
        for(uint32_t j=0;j<p->colors_n;j++) {
            if(!take(&at,8,size)) goto rejected;
            uint32_t type=word(data+at-8),values=word(data+at-4);
            if(type>18 || values>128 || !take(&at,values*24,size)) goto rejected;
            for(uint32_t k=0;k<values;k++) {
                const unsigned char *v=data+at-values*24+k*24;
                if(word(v)>1024) goto rejected;
                for(unsigned t=1;t<6;t++) {float x;memcpy(&x,v+t*4,4);if(!isfinite(x) || fabsf(x)>1e10f) goto rejected;}
            }
        }
    }
    if(at!=size) goto rejected;
    AcquireSRWLockExclusive(&g_overlay_lock);
    unsigned char *previous=g_overlay;g_overlay=data;g_profiles_n=count;memcpy(g_profiles,parsed,sizeof(parsed));strcpy(g_overlay_nonce,nonce);InterlockedExchange((volatile LONG*)&g_catalogue_ready,(LONG)ready);
    ReleaseSRWLockExclusive(&g_overlay_lock);free(previous);return;
rejected:free(data);
}
