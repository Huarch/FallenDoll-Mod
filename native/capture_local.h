/* Observe only arguments already submitted to the blocked clothing writers.
 * Emit an ordered per-event mutation log (equip / color / save_preset) with
 * acknowledgement-based retirement, byte-bounded export, overflow reporting,
 * and lock-free UE getter calls so capture never deadlocks or drifts. */
#include <stdarg.h>
typedef struct {char *data;size_t at,capacity;BOOL okay;} FDText;
static FDText text_new(void) {FDText t={malloc(1024),0,1024,TRUE};if(!t.data)t.okay=FALSE;else t.data[0]=0;return t;}
static void text_add(FDText *t,const char *fmt,...) {
    if(!t->okay)return;
    va_list args;va_start(args,fmt);
    int n=vsnprintf(t->data+t->at,t->capacity-t->at,fmt,args);va_end(args);
    if(n<0 || t->at+(size_t)n+1>2*1024*1024){t->okay=FALSE;return;}
    if((size_t)n>=t->capacity-t->at) {
        size_t cap=t->at+(size_t)n+1;char *p=realloc(t->data,cap);
        if(!p){t->okay=FALSE;return;}t->data=p;t->capacity=cap;
        va_start(args,fmt);n=vsnprintf(t->data+t->at,t->capacity-t->at,fmt,args);va_end(args);
        if(n<0){t->okay=FALSE;return;}
    }
    t->at+=(size_t)n;
}
static char *text_finish(FDText *t) {if(!t->okay){free(t->data);return NULL;}return t->data;}
static BOOL array_shape(const FDArray *a,int limit) {return a && a->num>=0 && a->num<=limit && a->max>=a->num && (!a->num || a->data);}
static char *parts_json(const FDArray *a) {
    if(!array_shape(a,19))return NULL;
    FDText t=text_new();text_add(&t,"[");uint32_t seen=0;unsigned emitted=0;
    for(int i=0;i<a->num;i++) {
        const unsigned char *row=(const unsigned char*)a->data+i*12;int32_t id=(int32_t)word(row);unsigned type=row[4],stat=word(row+8);
        if(id<0 || type>18 || stat>2 || (seen&(1u<<type))){t.okay=FALSE;break;}seen|=1u<<type;
        if(!id)continue;
        if(stat) text_add(&t,"%s{\"good\":%d,\"type\":%u,\"stat\":%u}",emitted++?",":"",id,type,stat);
        else text_add(&t,"%s{\"good\":%d,\"type\":%u}",emitted++?",":"",id,type);
    }
    text_add(&t,"]");return text_finish(&t);
}
static BOOL number_text(float f,char out[64]) {
    if(!isfinite(f) || fabsf(f)>1e10f)return FALSE;
    snprintf(out,64,"%.9g",(double)f);
    for(char *p=out;*p;p++) {if(*p==',')*p='.';if(!strchr("0123456789-+.eE",*p))return FALSE;}
    return TRUE;
}
static char *colors_json(const void *value) {
    static const int map[19]={9,9,10,0,2,1,3,4,5,6,7,8,11,12,13,9,9,14,15};
    const FDArray *rows=value;if(!array_shape(rows,256))return NULL;
    FDText t=text_new();text_add(&t,"[");
    for(int i=0;i<rows->num;i++) {
        const unsigned char *cell=(const unsigned char*)rows->data+i*56;unsigned kind=cell[0];
        const FDArray *indices=(const FDArray*)(cell+8),*colors=(const FDArray*)(cell+24),*rough=(const FDArray*)(cell+40);
        if(kind>18 || !array_shape(indices,128) || !array_shape(colors,128) || !array_shape(rough,128) || colors->num<indices->num){t.okay=FALSE;break;}
        text_add(&t,"%s{\"part\":%d,\"values\":[",i?",":"",map[kind]);
        for(int j=0;j<indices->num;j++) {
            int32_t index=((int32_t*)indices->data)[j];float f[5];char s[5][64];
            memcpy(f,(unsigned char*)colors->data+j*16,16);f[4]=j<rough->num?((float*)rough->data)[j]:.3f;
            if(index<0 || index>1024){t.okay=FALSE;break;}
            for(int k=0;k<5;k++)if(!number_text(f[k],s[k]))t.okay=FALSE;
            if(!t.okay)break;
            text_add(&t,"%s{\"index\":%d,\"color\":{\"R\":%s,\"G\":%s,\"B\":%s,\"A\":%s},\"roughness\":%s}",j?",":"",index,s[0],s[1],s[2],s[3],s[4]);
        }
        text_add(&t,"]}");
    }
    text_add(&t,"]");return text_finish(&t);
}
static char *flags_json(const void *value) {
    const unsigned char *b=value;FDText t=text_new();
    if(b[16]>1 || b[17]>1 || b[18]>1)t.okay=FALSE;
    text_add(&t,"{\"ApplyColorToAll\":%s,\"ApplyGlossinessToAll\":%s,\"CustomClothColor\":%s}",b[16]?"true":"false",b[17]?"true":"false",b[18]?"true":"false");return text_finish(&t);
}
static void free_colors(void *value) {
    FDArray *rows=value;
    for(int i=0;i<rows->num;i++) {
        unsigned char *cell=(unsigned char*)rows->data+i*56;
        array_free((FDArray*)(cell+8));array_free((FDArray*)(cell+24));array_free((FDArray*)(cell+40));
    }
    array_free(rows);
}
static char *profile_json(const char *parts,const char *colors,const char *flags) {
    if(!parts || !colors || !flags)return NULL;
    FDText t=text_new();text_add(&t,"{\"parts\":%s,\"colors\":%s,\"flags\":%s}",parts,colors,flags);return text_finish(&t);
}

enum { FD_MUT_EQUIP = 1, FD_MUT_COLOR = 2, FD_MUT_SAVE_PRESET = 3 };
#define FD_MUTATION_RING 512
#define FD_ORIGINAL_CAP 64
#define FD_EXPORT_BYTE_BUDGET (1500 * 1024)

typedef struct { char name[128]; char *original; } FDOriginalArchive;
typedef struct {
    uint64_t seq;
    unsigned kind;
    int slot;
    char name[128];
    char *parts;
    char *colors;
    char *flags;
} FDMutation;

static FDOriginalArchive g_originals_cap[FD_ORIGINAL_CAP];
static unsigned g_originals_n;
static FDMutation g_mutations[FD_MUTATION_RING];
static unsigned g_mutations_head;
static unsigned g_mutations_count;
static uint64_t g_capture_sequence;
static uint64_t g_capture_exported;
static uint64_t g_capture_acked;
static uint64_t g_capture_dropped;
static SRWLOCK g_capture_lock=SRWLOCK_INIT;

static BOOL capture_name(const FDArray *name,char out[128]) {
    if(!array_shape(name,128) || name->num<2)return FALSE;
    const WCHAR *s=name->data;if(s[name->num-1])return FALSE;
    for(int i=0;i<name->num-1;i++){if(s[i]>127 || !strchr("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-",s[i]))return FALSE;out[i]=(char)s[i];}
    out[name->num-1]=0;return TRUE;
}
/* Acquire original cloud profile OUTSIDE g_capture_lock to eliminate reentrant lock deadlock. */
static void ensure_original_unlocked(void *proxy,const FDArray *name,const char *ascii) {
    AcquireSRWLockShared(&g_capture_lock);
    BOOL exists=FALSE;
    for(unsigned i=0;i<g_originals_n;i++) if(!strcmp(g_originals_cap[i].name,ascii)) {exists=TRUE;break;}
    BOOL full=(g_originals_n>=FD_ORIGINAL_CAP);
    ReleaseSRWLockShared(&g_capture_lock);
    if(exists || full || !g_read_originals[0] || !g_read_originals[1]) return;
    FDArray worn={0};unsigned char color[24]={0};
    ((WornFn)g_read_originals[0])(proxy,&worn,name);((ColorFn)g_read_originals[1])(proxy,name,color);
    char *parts=parts_json(&worn),*colors=colors_json(color),*flags=flags_json(color);
    array_free(&worn);free_colors(color);
    char *original=profile_json(parts,colors,flags);free(parts);free(colors);free(flags);
    if(!original) return;
    AcquireSRWLockExclusive(&g_capture_lock);
    BOOL dup=FALSE;
    for(unsigned i=0;i<g_originals_n;i++) if(!strcmp(g_originals_cap[i].name,ascii)) {dup=TRUE;break;}
    if(!dup && g_originals_n<FD_ORIGINAL_CAP) {
        strcpy(g_originals_cap[g_originals_n].name,ascii);
        g_originals_cap[g_originals_n].original=original;
        g_originals_n++;
        original=NULL;
    }
    ReleaseSRWLockExclusive(&g_capture_lock);
    free(original);
}
static void mutation_clear(FDMutation *m) {
    free(m->parts);free(m->colors);free(m->flags);
    memset(m,0,sizeof(*m));
}
static void retire_acked_locked(void) {
    while(g_mutations_count>0) {
        FDMutation *oldest=&g_mutations[g_mutations_head];
        if(oldest->seq>g_capture_acked) break;
        mutation_clear(oldest);
        g_mutations_head=(g_mutations_head+1)%FD_MUTATION_RING;
        g_mutations_count--;
    }
}
static void push_mutation(unsigned kind,const char *ascii,int slot,char *parts,char *colors,char *flags) {
    retire_acked_locked();
    unsigned idx;
    if(g_mutations_count<FD_MUTATION_RING) {
        idx=(g_mutations_head+g_mutations_count)%FD_MUTATION_RING;
        g_mutations_count++;
    } else {
        idx=g_mutations_head;
        g_mutations_head=(g_mutations_head+1)%FD_MUTATION_RING;
        if(g_mutations[idx].seq>g_capture_acked) {
            g_capture_dropped++;
            log_event("WARNING unacknowledged clothing capture evicted from ring; resync required");
        }
        mutation_clear(&g_mutations[idx]);
    }
    FDMutation *m=&g_mutations[idx];
    m->seq=++g_capture_sequence;
    m->kind=kind;
    m->slot=slot;
    strcpy(m->name,ascii);
    m->parts=parts;m->colors=colors;m->flags=flags;
}
static void capture_change(void *proxy,const FDArray *name,const void *value,BOOL dye) {
    if(!InterlockedCompareExchange(&g_ready,0,0) || !InterlockedCompareExchange((volatile LONG*)&g_catalogue_ready,0,0) || !g_read_originals[0])return;
    char ascii[128];if(!capture_name(name,ascii))return;
    char *data=dye?colors_json(value):parts_json(value),*flags=dye?flags_json(value):NULL;
    if(!data || (dye && !flags)){free(data);free(flags);log_event("LOCAL capture rejected malformed clothing arguments; cloud call still blocked");return;}
    ensure_original_unlocked(proxy,name,ascii);
    AcquireSRWLockExclusive(&g_capture_lock);
    if(dye) push_mutation(FD_MUT_COLOR,ascii,-1,NULL,data,flags);
    else push_mutation(FD_MUT_EQUIP,ascii,-1,data,NULL,NULL);
    ReleaseSRWLockExclusive(&g_capture_lock);
}
static void capture_preset(void *proxy,const FDArray *name,int slot,const FDArray *parts,const void *colors) {
    if(slot<0 || slot>2 || !InterlockedCompareExchange(&g_ready,0,0)
        || !InterlockedCompareExchange((volatile LONG*)&g_catalogue_ready,0,0) || !g_read_originals[0])return;
    char ascii[128];if(!capture_name(name,ascii))return;
    char *p=parts_json(parts),*c=colors_json(colors),*f=flags_json(colors);
    if(!p || !c || !f){free(p);free(c);free(f);return;}
    ensure_original_unlocked(proxy,name,ascii);
    AcquireSRWLockExclusive(&g_capture_lock);
    push_mutation(FD_MUT_SAVE_PRESET,ascii,slot,p,c,f);
    ReleaseSRWLockExclusive(&g_capture_lock);
}
/* Process-authenticated acknowledgement reader: retires consumed events from ring
 * and preserves the process-lifetime watermark across Lua reloads. */
static void read_capture_ack(void) {
    WCHAR file[2048];DWORD bytes=0;FILETIME created,exited,kernel,user;
    if(!path_for(L"capture-ack.txt",file) || !GetProcessTimes(GetCurrentProcess(),&created,&exited,&kernel,&user))return;
    HANDLE h=CreateFileW(file,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
    if(h==INVALID_HANDLE_VALUE)return;
    char buf[128];BOOL ok=ReadFile(h,buf,sizeof(buf)-1,&bytes,NULL);CloseHandle(h);
    if(!ok || bytes==0)return;
    buf[bytes]=0;
    ULARGE_INTEGER creation;creation.LowPart=created.dwLowDateTime;creation.HighPart=created.dwHighDateTime;
    unsigned long pid=0;unsigned long long proc_created=0,ack_seq=0;
    if(sscanf(buf,"%lu:%llu:%llu",&pid,&proc_created,&ack_seq)!=3)return;
    if(pid!=(unsigned long)GetCurrentProcessId() || proc_created!=(unsigned long long)creation.QuadPart)return;
    AcquireSRWLockExclusive(&g_capture_lock);
    if(ack_seq>g_capture_acked && ack_seq<=g_capture_sequence) {
        g_capture_acked=ack_seq;
        retire_acked_locked();
    }
    ReleaseSRWLockExclusive(&g_capture_lock);
}
/* Export unacknowledged ordered mutations (byte-bounded to stay well under 2 MiB),
 * authenticated by process identity (pid + creation time) rather than transient nonce. */
static BOOL write_captures(uint64_t *out_exported) {
    if(out_exported) *out_exported=0;
    read_capture_ack();
    WCHAR file[2048],tmp[2048];FILETIME created,exited,kernel,user;
    if(!GetProcessTimes(GetCurrentProcess(),&created,&exited,&kernel,&user))return FALSE;
    ULARGE_INTEGER creation;creation.LowPart=created.dwLowDateTime;creation.HighPart=created.dwHighDateTime;
    AcquireSRWLockShared(&g_capture_lock);
    BOOL available=(g_mutations_count!=0 || g_originals_n!=0);
    if(!available) {
        uint64_t cur=g_capture_sequence;
        ReleaseSRWLockShared(&g_capture_lock);
        if(out_exported) *out_exported=cur;
        return TRUE;
    }
    FDText t=text_new();
    /* Count how many leading unacknowledged mutations fit within the byte budget. */
    uint64_t batch_max_seq=g_capture_acked;
    unsigned batch_count=0;
    size_t est_bytes=512;
    for(unsigned i=0;i<g_originals_n;i++) est_bytes+=strlen(g_originals_cap[i].name)+strlen(g_originals_cap[i].original)+16;
    for(unsigned i=0;i<g_mutations_count;i++) {
        const FDMutation *m=&g_mutations[(g_mutations_head+i)%FD_MUTATION_RING];
        size_t ev_bytes=96+strlen(m->name)+(m->parts?strlen(m->parts):0)+(m->colors?strlen(m->colors):0)+(m->flags?strlen(m->flags):0);
        if(batch_count>0 && est_bytes+ev_bytes>FD_EXPORT_BYTE_BUDGET) break;
        est_bytes+=ev_bytes;batch_count++;batch_max_seq=m->seq;
    }
    text_add(&t,"{\"schema\":2,\"pid\":%lu,\"process_created\":\"%llu\",\"capture_sequence\":\"%llu\",\"acked_sequence\":\"%llu\",\"dropped\":\"%llu\",\"originals\":{",
        (unsigned long)GetCurrentProcessId(),(unsigned long long)creation.QuadPart,
        (unsigned long long)batch_max_seq,(unsigned long long)g_capture_acked,(unsigned long long)g_capture_dropped);
    for(unsigned i=0;i<g_originals_n;i++) {
        text_add(&t,"%s\"%s\":%s",i?",":"",g_originals_cap[i].name,g_originals_cap[i].original);
    }
    text_add(&t,"},\"events\":[");
    for(unsigned i=0;i<batch_count;i++) {
        const FDMutation *m=&g_mutations[(g_mutations_head+i)%FD_MUTATION_RING];
        const char *kname=m->kind==FD_MUT_EQUIP?"equip":(m->kind==FD_MUT_COLOR?"color":"save_preset");
        text_add(&t,"%s{\"seq\":\"%llu\",\"kind\":\"%s\",\"name\":\"%s\"",i?",":"",(unsigned long long)m->seq,kname,m->name);
        if(m->kind==FD_MUT_SAVE_PRESET) text_add(&t,",\"slot\":%d",m->slot);
        if(m->parts) text_add(&t,",\"parts\":%s",m->parts);
        if(m->colors) text_add(&t,",\"colors\":%s",m->colors);
        if(m->flags) text_add(&t,",\"flags\":%s",m->flags);
        text_add(&t,"}");
    }
    text_add(&t,"]}");
    ReleaseSRWLockShared(&g_capture_lock);
    char *data=text_finish(&t);if(!data)return FALSE;
    BOOL committed=FALSE;
    if(path_for(L"wardrobe-capture.json",file) && path_for(L"wardrobe-capture.json.tmp",tmp)) {
        HANDLE f=CreateFileW(tmp,GENERIC_WRITE,0,NULL,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);
        if(f!=INVALID_HANDLE_VALUE) {
            DWORD written;BOOL okay=WriteFile(f,data,(DWORD)strlen(data),&written,NULL) && written==strlen(data);
            if(okay)okay=FlushFileBuffers(f);
            CloseHandle(f);
            if(okay && MoveFileExW(tmp,file,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)) committed=TRUE;
        }
    }
    free(data);
    if(committed) {
        AcquireSRWLockExclusive(&g_capture_lock);
        if(batch_max_seq>g_capture_exported) g_capture_exported=batch_max_seq;
        ReleaseSRWLockExclusive(&g_capture_lock);
        if(out_exported) *out_exported=batch_max_seq;
    }
    return committed;
}
