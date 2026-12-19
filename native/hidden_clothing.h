/* Expand result copies only. Source item rows, inventory and cloud writers
 * retain their original values. Catalogue work runs on original getter calls;
 * each role's hidden IDs are cached until the source array is replaced. */
typedef void *(*HiddenBagFn)(void *);
typedef const FDArray *(*HiddenRowsFn)(void *,unsigned char);
static HiddenBagFn g_hidden_bag;
static HiddenRowsFn g_hidden_rows;

/* New costume models also consume the item catalogue directly, before any
 * role-ID result augmentation. Publish a process-lifetime read-only view of
 * that catalogue. Its FString/TArray members borrow the original catalogue's
 * storage, just like the original const-reference getter; no destructor runs
 * over these view rows, and old published view buffers are never reclaimed
 * while a game caller may still retain a const reference to them. */
typedef struct FDHiddenView {
    void *proxy;const void *source;int32_t source_num;
    FDArray rows;struct FDHiddenView *next;
} FDHiddenView;
static FDHiddenView *g_hidden_views;
static unsigned g_hidden_view_count;
static SIZE_T g_hidden_view_bytes;
static SRWLOCK g_hidden_view_lock=SRWLOCK_INIT;
static volatile LONG64 g_hidden_view_builds,g_hidden_view_reads;
typedef struct {
    WCHAR name[128];const void *source;int32_t source_num;
    int32_t *ids;uint32_t num;
} FDHiddenRole;
static FDHiddenRole g_hidden_roles[128];
static unsigned g_hidden_roles_num;
static SRWLOCK g_hidden_lock=SRWLOCK_INIT;
static volatile LONG64 g_hidden_builds,g_hidden_added;
static BOOL hidden_array_valid(const FDArray *a,int32_t limit) {
    return a && a->num>=0 && a->num<=a->max && a->max<=limit && (!a->num || a->data);
}
static const FDArray *read_hidden_table(void *proxy,unsigned char type) {
    const FDArray *source=((HiddenRowsFn)g_read_originals[4])(proxy,type);
    if(type!=3 || !InterlockedCompareExchange(&g_ready,0,0) ||
       !hidden_array_valid(source,100000) || !source->num)return source;
    AcquireSRWLockExclusive(&g_hidden_view_lock);
    for(FDHiddenView *view=g_hidden_views;view;view=view->next) {
        if(view->proxy==proxy && view->source==source->data && view->source_num==source->num) {
            const FDArray *result=&view->rows;
            InterlockedIncrement64(&g_hidden_view_reads);
            ReleaseSRWLockExclusive(&g_hidden_view_lock);return result;
        }
    }
    SIZE_T bytes=(SIZE_T)source->num*144;
    if(g_hidden_view_count>=64 || bytes>16u*1024u*1024u-g_hidden_view_bytes) {
        ReleaseSRWLockExclusive(&g_hidden_view_lock);return source;
    }
    FDHiddenView *view=calloc(1,sizeof(*view));
    void *rows=view?malloc(bytes):NULL;
    if(!rows) {free(view);ReleaseSRWLockExclusive(&g_hidden_view_lock);return source;}
    memcpy(rows,source->data,bytes);
    for(int32_t i=0;i<source->num;i++) {
        unsigned char *row=(unsigned char*)rows+(SIZE_T)i*144;
        if(word(row+32)==3 && (int32_t)word(row)>0 && (int32_t)word(row+72)>0 &&
           (int32_t)word(row+80)<=0) {
            int32_t shown=1;memcpy(row+80,&shown,4);
        }
    }
    view->proxy=proxy;view->source=source->data;view->source_num=source->num;
    view->rows.data=rows;view->rows.num=view->rows.max=source->num;
    view->next=g_hidden_views;g_hidden_views=view;++g_hidden_view_count;
    g_hidden_view_bytes+=bytes;InterlockedIncrement64(&g_hidden_view_builds);
    InterlockedIncrement64(&g_hidden_view_reads);
    ReleaseSRWLockExclusive(&g_hidden_view_lock);return &view->rows;
}
static BOOL hidden_string_valid(const FDArray *a) {
    return hidden_array_valid(a,128) && a->num>0 &&
        ((const WCHAR*)a->data)[a->num-1]==0;
}
static BOOL hidden_string_equal(const FDArray *a,const FDArray *b) {
    return hidden_string_valid(a) && hidden_string_valid(b) &&
        !_wcsicmp(a->data,b->data);
}
static BOOL hidden_contains(const FDArray *a,int32_t id) {
    for(int32_t i=0;i<a->num;i++)if(((const int32_t*)a->data)[i]==id)return TRUE;
    return FALSE;
}
static BOOL hidden_matches(const unsigned char *row,const FDArray *role) {
    /* ItemDataInfo is 144 bytes; the native getter uses ItemType at +32,
     * IsShow at +80, RoleIds at +88, and the shared AnalPlug category at +40. */
    if((int32_t)word(row)<=0 || word(row+32)!=3 || (int32_t)word(row+80)>0 ||
        (int32_t)word(row+72)<=0)return FALSE;
    const FDArray *roles=(const FDArray*)(row+88);
    if(!hidden_array_valid(roles,64))return FALSE;
    for(int32_t i=0;i<roles->num;i++)
        if(hidden_string_equal((const FDArray*)roles->data+i,role))return TRUE;
    const FDArray *category=(const FDArray*)(row+40);
    return hidden_string_valid(category) && !_wcsicmp(category->data,L"AnalPlug");
}
static void read_all_hidden(void *proxy,const FDArray *role,FDArray *out,FDArray *extra) {
    ((OwnedFn)g_read_originals[3])(proxy,role,out,extra);
    if(!InterlockedCompareExchange(&g_ready,0,0) ||
        !g_hidden_bag || !g_hidden_rows || !hidden_string_valid(role) ||
        !hidden_array_valid(out,100000) || !hidden_array_valid(extra,100000))return;
    void *bag=g_hidden_bag(proxy);
    const FDArray *source=bag?g_hidden_rows(bag,3):NULL;
    if(!hidden_array_valid(source,100000) || !source->num)return;
    AcquireSRWLockExclusive(&g_hidden_lock);
    FDHiddenRole *cache=NULL;
    for(unsigned i=0;i<g_hidden_roles_num;i++)
        if(!_wcsicmp(role->data,g_hidden_roles[i].name)){cache=&g_hidden_roles[i];break;}
    if(!cache && g_hidden_roles_num<128) {
        cache=&g_hidden_roles[g_hidden_roles_num++];
        memcpy(cache->name,role->data,(size_t)role->num*sizeof(WCHAR));
    }
    if(!cache) {ReleaseSRWLockExclusive(&g_hidden_lock);return;}
    if(cache->source!=source->data || cache->source_num!=source->num) {
        int32_t *ids=malloc((size_t)source->num*sizeof(*ids));
        if(!ids) {ReleaseSRWLockExclusive(&g_hidden_lock);return;}
        uint32_t num=0;
        for(int32_t i=0;i<source->num;i++) {
            const unsigned char *row=(const unsigned char*)source->data+(size_t)i*144;
            if(!hidden_matches(row,role))continue;
            int32_t id=(int32_t)word(row);BOOL duplicate=FALSE;
            for(uint32_t j=0;j<num;j++)if(ids[j]==id){duplicate=TRUE;break;}
            if(!duplicate)ids[num++]=id;
        }
        free(cache->ids);cache->ids=ids;cache->num=num;
        cache->source=source->data;cache->source_num=source->num;
        InterlockedIncrement64(&g_hidden_builds);
    }
    uint32_t add=0;
    for(uint32_t i=0;i<cache->num;i++)
        if(!hidden_contains(out,cache->ids[i]) && !hidden_contains(extra,cache->ids[i]))add++;
    if(add && out->num+(uint32_t)add<=100000) {
        int32_t before=out->num;array_resize(out,before+(int32_t)add,4);
        out->num=before;
        for(uint32_t i=0;i<cache->num;i++)
            if(!hidden_contains(out,cache->ids[i]) && !hidden_contains(extra,cache->ids[i]))
                ((int32_t*)out->data)[out->num++]=cache->ids[i];
        InterlockedExchangeAdd64(&g_hidden_added,add);
    }
    ReleaseSRWLockExclusive(&g_hidden_lock);
    InterlockedIncrement64(&g_read_counts[3]);
}
