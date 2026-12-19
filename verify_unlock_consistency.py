"""End-to-end offline checks for v0.8.84 unlock consistency fixes (native fixtures + Lua)."""
from pathlib import Path
from tempfile import TemporaryDirectory
import ctypes as c
import struct
import shutil
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / '_build'
SCRIPTS = ROOT / 'fd_clothing_guard/Scripts'

crt = c.CDLL('ucrtbase')
crt.realloc.argtypes = [c.c_void_p, c.c_size_t]
crt.realloc.restype = c.c_void_p
crt.free.argtypes = [c.c_void_p]


class Array(c.Structure):
    _fields_ = [('data', c.c_void_p), ('num', c.c_int32), ('max', c.c_int32)]


ResizeFn = c.CFUNCTYPE(None, c.POINTER(c.c_void_p), c.c_int32, c.c_int32, c.c_uint64, c.c_uint32)
FreeFn = c.CFUNCTYPE(None, c.c_void_p)


@ResizeFn
def resize(ptr, prev, n, size, alignment):
    old = ptr[0]
    p = crt.realloc(old, n * size) if n else (crt.free(old) or None)
    ptr[0] = p


@FreeFn
def free_mem(p):
    if p:
        crt.free(p)


def unpack_i32(arr):
    if not arr.num:
        return []
    return list(struct.unpack('<' + 'i' * arr.num, c.string_at(arr.data, arr.num * 4)))


# 1. Clothing guard fixture: immediate read_owned + GetAllRoleOwnedAndNewClothes + hidden table
with TemporaryDirectory(prefix='fd-verify-guard-', ignore_cleanup_errors=True) as tmp:
    dll_path = Path(tmp) / 'guard.dll'
    shutil.copy2(BUILD / 'fd_clothing_guard-fixture.dll', dll_path)
    g = c.CDLL(str(dll_path))

    # Build 3 ItemDataInfo rows (144 bytes each): visible (IsShow=1), hidden (IsShow=0), non-clothing (ItemType=2)
    rows_buf = (c.c_ubyte * (3 * 144))()
    for idx, (item_id, item_type, sub_id, is_show) in enumerate([
        (28001, 3, 1, 1),
        (28019, 3, 1, 0),
        (99001, 2, 1, 1),
    ]):
        off = idx * 144
        struct.pack_into('<i', rows_buf, off + 0, item_id)
        struct.pack_into('<I', rows_buf, off + 32, item_type)
        struct.pack_into('<i', rows_buf, off + 72, sub_id)
        struct.pack_into('<i', rows_buf, off + 80, is_show)
    table_arr = Array(c.addressof(rows_buf), 3, 3)

    BagFn = c.CFUNCTYPE(c.c_void_p, c.c_void_p)
    RowsFn = c.CFUNCTYPE(c.c_void_p, c.c_void_p, c.c_ubyte)
    AllOwnedFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array), c.POINTER(Array))
    OwnedFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array), c.POINTER(Array), c.POINTER(Array))

    @BagFn
    def fake_bag(proxy):
        return 0x1234

    @RowsFn
    def fake_rows(bag, item_type):
        return c.addressof(table_arr) if item_type == 3 else 0

    @AllOwnedFn
    def orig_all_owned(proxy, owned, fresh):
        owned.contents.data = None
        owned.contents.num = owned.contents.max = 0
        fresh.contents.data = None
        fresh.contents.num = fresh.contents.max = 0

    @OwnedFn
    def orig_owned(proxy, name, owned, fresh):
        pass

    @OwnedFn
    def fake_all(proxy, name, out, extra):
        ids = [28001, 28019]
        resize(c.cast(c.pointer(out.contents), c.POINTER(c.c_void_p)), 0, len(ids), 4, 4)
        out.contents.num = out.contents.max = len(ids)
        c.memmove(out.contents.data, struct.pack('<2i', *ids), 8)

    g.fd_read_test_configure.argtypes = [c.c_void_p] * 6
    g.fd_read_test_configure(0, 0, c.cast(orig_owned, c.c_void_p), c.cast(fake_all, c.c_void_p),
                             c.cast(resize, c.c_void_p), c.cast(free_mem, c.c_void_p))
    # Notice: g_catalogue_ready is STILL FALSE here — read_owned must STILL unlock immediately!
    owned_arr, fresh_arr = Array(), Array()
    role_w = c.create_unicode_buffer('YanShi')
    role_arr = Array(c.addressof(role_w), len(role_w), len(role_w))
    g.fd_read_test_owned.argtypes = [c.c_void_p, c.POINTER(Array), c.POINTER(Array), c.POINTER(Array)]
    g.fd_read_test_owned(0x1000, c.byref(role_arr), c.byref(owned_arr), c.byref(fresh_arr))
    assert unpack_i32(owned_arr) == [28001, 28019], unpack_i32(owned_arr)
    free_mem(owned_arr.data)

    # Test GetAllRoleOwnedAndNewClothes (read_all_owned)
    g.fd_all_owned_test_configure.argtypes = [c.c_void_p] * 4
    g.fd_all_owned_test_configure(c.cast(orig_all_owned, c.c_void_p), c.cast(fake_bag, c.c_void_p),
                                  c.cast(fake_rows, c.c_void_p), c.cast(resize, c.c_void_p))
    all_owned_arr, all_fresh_arr = Array(), Array()
    g.fd_all_owned_test_call.argtypes = [c.c_void_p, c.POINTER(Array), c.POINTER(Array)]
    g.fd_all_owned_test_call(0x1000, c.byref(all_owned_arr), c.byref(all_fresh_arr))
    assert unpack_i32(all_owned_arr) == [28001, 28019], unpack_i32(all_owned_arr)
    free_mem(all_owned_arr.data)
    print('PASS [native guard]: immediate read_owned without catalogue_ready wait + GetAllRoleOwnedAndNewClothes includes hidden clothing')

# 2. Pose/Role fixture: CountSelectedRoleCardInfo, ComposeOneCard guard, live BP pass query, >10 roles
with TemporaryDirectory(prefix='fd-verify-pose-', ignore_cleanup_errors=True) as tmp:
    dll_path = Path(tmp) / 'pose.dll'
    shutil.copy2(BUILD / 'fd_pose_unlock-fixture.dll', dll_path)
    p = c.CDLL(str(dll_path))

    class Female(c.Structure):
        _fields_ = [('index', c.c_ubyte), ('pad', c.c_ubyte * 7), ('name', Array),
                    ('id', c.c_int32), ('limit', c.c_int32), ('show', c.c_ubyte), ('pad2', c.c_ubyte * 7)]

    OwnedCardFn = c.CFUNCTYPE(c.c_void_p, c.c_void_p, c.c_void_p)
    KeysFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array))
    CountFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array), c.POINTER(c.c_int32), c.POINTER(c.c_int32))
    ComposeFn = c.CFUNCTYPE(None, c.c_void_p, c.c_int32)
    BpProxyFn = c.CFUNCTYPE(c.c_void_p, c.c_void_p)
    BpIdFn = c.CFUNCTYPE(c.c_int32, c.c_void_p, c.c_int32)
    FemalesFn = c.CFUNCTYPE(c.c_void_p, c.c_void_p)
    DestroyFn = c.CFUNCTYPE(None, c.c_void_p, c.c_int32)
    CopyFn = c.CFUNCTYPE(None, c.c_void_p, c.c_void_p, c.c_int32)
    PremiumFn = c.CFUNCTYPE(c.c_uint8, c.c_void_p, c.c_int32)
    SetRoleFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array))
    NotifyFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array))

    composed, role_sets, notified = [], [], []
    real_cards = [101]
    real_passes = {11001, 11011}  # Role 0 and new 11th role (id=40, bp=11011) are genuinely owned

    @KeysFn
    def fake_keys(ptr, out):
        resize(c.cast(c.pointer(out.contents), c.POINTER(c.c_void_p)), 0, len(real_cards), 4, 4)
        out.contents.num = out.contents.max = len(real_cards)
        c.memmove(out.contents.data, struct.pack('<i', *real_cards), 4)

    @CountFn
    def orig_count(proxy, role_name, out_count, out_owned):
        out_count.contents.value = 65
        out_owned.contents.value = 12

    @ComposeFn
    def orig_compose(proxy, card_id):
        composed.append(card_id)

    bp_obj = (c.c_ubyte * 64)()

    @BpProxyFn
    def fake_bp_proxy(proxy):
        return c.addressof(bp_obj)

    @BpIdFn
    def fake_bp_id(proxy, role_id):
        return {0: 11001, 28: 11007, 40: 11011}.get(role_id, 0)

    @PremiumFn
    def orig_premium(bp, bp_id):
        return 1 if bp_id in real_passes else 0

    role_ids = [0, 1, 10, 17, 20, 23, 28, 31, 32, 33, 40]
    role_names = ['Alet', 'Erika', 'Anya', 'Celia', 'Elizabeth', 'Juzi', 'Talon', 'Galatea', 'YanShi', 'ADA', 'NewRole11']
    name_bufs = [c.create_unicode_buffer(n) for n in role_names]
    fem_cat = (Female * 11)()
    for i, rid in enumerate(role_ids):
        fem_cat[i].index = i
        fem_cat[i].id = rid
        fem_cat[i].limit = 20
        fem_cat[i].show = 1
        fem_cat[i].name = Array(c.addressof(name_bufs[i]), len(name_bufs[i]), len(name_bufs[i]))
    fem_arr = Array(c.addressof(fem_cat), 11, 11)

    @FemalesFn
    def fake_females(proxy):
        return c.addressof(fem_arr)

    @DestroyFn
    def fake_destroy(ptr, n):
        for i in range(n):
            free_mem(c.cast(ptr, c.POINTER(Female))[i].name.data)

    @CopyFn
    def fake_copy(dst, src, n):
        for i in range(n):
            s = c.cast(src, c.POINTER(Female))[i]
            d = c.cast(dst, c.POINTER(Female))[i]
            c.memmove(c.addressof(d), c.addressof(s), c.sizeof(Female))
            d.name = Array()
            resize(c.cast(c.pointer(d.name), c.POINTER(c.c_void_p)), 0, s.name.num, 2, 2)
            d.name.num = d.name.max = s.name.num
            c.memmove(d.name.data, s.name.data, s.name.num * 2)

    @OwnedCardFn
    def orig_roles(proxy, out):
        a = c.cast(out, c.POINTER(Array)).contents
        resize(c.cast(c.pointer(a), c.POINTER(c.c_void_p)), 0, 1, c.sizeof(Female), 8)
        a.num = a.max = 1
        fake_copy(a.data, c.addressof(fem_cat[0]), 1)
        return out

    @SetRoleFn
    def orig_set_role(proxy, name_ptr):
        role_sets.append(c.wstring_at(name_ptr.contents.data))

    @NotifyFn
    def orig_notify(delegate_ptr, name_ptr):
        notified.append(c.wstring_at(name_ptr.contents.data))

    p.fd_pose_test_configure.argtypes = [c.c_void_p] * 7
    p.fd_pose_test_configure(0, 0, 0, 0, c.cast(fake_keys, c.c_void_p),
                             c.cast(resize, c.c_void_p), c.cast(free_mem, c.c_void_p))
    # Publish runtime catalogue [101, 202]
    nonce = b'verify-consistency-nonce'
    (Path(tmp) / 'pose-request.txt').write_bytes(nonce)
    (Path(tmp) / 'pose-catalogue.bin').write_bytes(b'FDPCAT01' + struct.pack('<I', len(nonce)) + nonce + struct.pack('<I2i', 2, 101, 202))
    p.fd_pose_test_catalogue_folder.argtypes = [c.c_wchar_p]
    p.fd_pose_test_catalogue_folder.restype = c.c_int
    assert p.fd_pose_test_catalogue_folder(tmp) == 1

    p.fd_pose_test_configure_extras.argtypes = [c.c_void_p] * 4
    p.fd_pose_test_configure_extras(c.cast(orig_count, c.c_void_p), c.cast(orig_compose, c.c_void_p),
                                    c.cast(fake_bp_proxy, c.c_void_p), c.cast(fake_bp_id, c.c_void_p))
    p.fd_pose_test_configure_roles.argtypes = [c.c_void_p] * 6
    p.fd_pose_test_configure_roles(c.cast(orig_roles, c.c_void_p), c.cast(orig_premium, c.c_void_p), 0,
                                   c.cast(fake_females, c.c_void_p), c.cast(fake_destroy, c.c_void_p), c.cast(fake_copy, c.c_void_p))
    p.fd_pose_test_configure_selection.argtypes = [c.c_void_p] * 3
    p.fd_pose_test_configure_selection(c.cast(orig_set_role, c.c_void_p), 0, c.cast(orig_notify, c.c_void_p))

    proxy_buf = (c.c_ubyte * 512)()
    struct.pack_into('<Q', proxy_buf, 0x1e8, 0xdeadbeef)

    # Test CountSelectedRoleCardInfo
    cnt, own = c.c_int32(0), c.c_int32(0)
    p.fd_pose_test_count_role.argtypes = [c.c_void_p, c.POINTER(Array), c.POINTER(c.c_int32), c.POINTER(c.c_int32)]
    p.fd_pose_test_count_role(c.addressof(proxy_buf), c.byref(fem_cat[0].name), c.byref(cnt), c.byref(own))
    assert cnt.value == 65 and own.value == 65, (cnt.value, own.value)

    # Test ComposeOneCard guard: 101 owned -> forwarded, 202 virtual -> blocked
    p.fd_pose_test_compose.argtypes = [c.c_void_p, c.c_int32]
    p.fd_pose_test_compose(c.addressof(proxy_buf), 101)
    p.fd_pose_test_compose(c.addressof(proxy_buf), 202)
    assert composed == [101], composed

    # Test dynamic 11-role GetAllRoles
    out_roles = Array()
    p.fd_pose_test_roles.argtypes = [c.c_void_p, c.c_void_p]
    p.fd_pose_test_roles(c.addressof(proxy_buf), c.byref(out_roles))
    assert out_roles.num == 11, out_roles.num
    fake_destroy(out_roles.data, out_roles.num)
    free_mem(out_roles.data)

    # Test role_set WITHOUT ever calling IsPremium first:
    # - NewRole11 (bp 11011, genuinely owned) MUST forward to cloud setter!
    # - Talon (bp 11007, unowned) MUST stay local and NOT forward!
    p.fd_pose_test_set_role.argtypes = [c.c_void_p, c.POINTER(Array)]
    p.fd_pose_test_set_role(c.addressof(proxy_buf), c.byref(fem_cat[10].name))
    p.fd_pose_test_set_role(c.addressof(proxy_buf), c.byref(fem_cat[6].name))
    assert role_sets == ['NewRole11'], role_sets
    assert notified == ['Talon'], notified
    print('PASS [native pose]: CountSelectedRoleCardInfo parity, ComposeOneCard isolation, 11-role catalogue, live BP pass query')

# 3. Appearance fixture: 11th dynamic role isolated in memory while FDAPP002 stays compatible
with TemporaryDirectory(prefix='fd-verify-app-', ignore_cleanup_errors=True) as tmp:
    scripts_dir = Path(tmp) / 'Scripts'
    scripts_dir.mkdir()
    dll_path = scripts_dir / 'app.dll'
    shutil.copy2(BUILD / 'fd_appearance_local-fixture.dll', dll_path)
    a = c.CDLL(str(dll_path))

    class Appearance(c.Structure):
        _fields_ = [('parts', Array * 4)]

    AppGetFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array), c.POINTER(Appearance))

    @AppGetFn
    def orig_app_get(proxy, name, out):
        pass

    a.fd_app_test_configure.argtypes = [c.c_void_p, c.c_void_p, c.c_wchar_p]
    a.fd_app_test_configure(c.cast(orig_app_get, c.c_void_p), c.cast(resize, c.c_void_p), str(scripts_dir))
    a.fd_app_test_set.argtypes = [c.c_void_p, c.POINTER(Array), c.POINTER(Appearance)]
    a.fd_app_test_get.argtypes = [c.c_void_p, c.POINTER(Array), c.POINTER(Appearance)]

    proxy_buf = (c.c_ubyte * 512)()
    struct.pack_into('<Q', proxy_buf, 0x1e8, 0xdeadbeef)
    new_role = c.create_unicode_buffer('NewRole11')
    new_role_arr = Array(c.addressof(new_role), len(new_role), len(new_role))
    val_bytes = (c.c_ubyte * 2)(3, 1)
    src_app = Appearance()
    src_app.parts[1] = Array(c.addressof(val_bytes), 1, 1)
    a.fd_app_test_set(c.addressof(proxy_buf), c.byref(new_role_arr), c.byref(src_app))
    dst_app = Appearance()
    a.fd_app_test_get(c.addressof(proxy_buf), c.byref(new_role_arr), c.byref(dst_app))
    assert dst_app.parts[1].num == 1 and c.string_at(dst_app.parts[1].data, 2) == bytes([3, 1])
    free_mem(dst_app.parts[1].data)
    print('PASS [native appearance]: 11th dynamic role isolated and readable locally')

# 4. Lua checks: auto_mode unreflected fallback, customization WBP_Character_Main + template skip, events pending EventOnPlaying + TrivialObject
lua = LuaRuntime(unpack_returned_tuples=True)
lua.globals().directory = str(SCRIPTS) + '/'
lua.execute(r'''
local serial=100
local function obj(name)
  serial=serial+1
  return {address=serial,name=name,alive=true,
    IsValid=function(self) return self.alive end,
    GetAddress=function(self) return self.address end,
    GetFullName=function(self) return self.name end,
    GetFName=function(self) return {ToString=function() return self.name:match('([^%.:/]+)$') or self.name end} end}
end
local world=obj('World /Game/Room')
local checkbox=obj('checkboxMain');checkbox.enabled=false
checkbox.GetIsEnabled=function(self) return self.enabled end
checkbox.SetIsEnabled=function(self,v) self.enabled=v end
local toggle=obj('toggleMode');toggle.IsLock=true;toggle.checkboxMain=checkbox
local ui=obj('WBP_H_Menu_C /Game/Room.Menu');ui.toggleMode=toggle
ui.GetWorld=function() return world end;ui.IsVisible=function() return true end
local performer=obj('A_HPerformer /Game/Room.Perf');performer.IsMyHPerformer=true;performer.GetWorld=function() return world end
local ctrl=obj('A_ClientHController /Game/Room.Ctrl');ctrl.MyHPerformer=performer;ctrl.HWidgetNew=ui;ctrl.GetWorld=function() return world end
StaticFindObject=function() return nil end -- simulate AOT-stripped SetAutoModeButtonEnable & SetUnlock
FindAllOf=function(k) if k=='A_ClientHController' then return {ctrl} elseif k=='U_UI_MenuH' then return {ui} else return {} end end
local ready=true
local auto=dofile(directory..'auto_mode.lua').open(directory,function() end,function() return ready end,dofile(directory..'object_cache.lua').open(false,false))
auto.tick()
assert(toggle.IsLock==false and checkbox.enabled==true,'unreflected auto-mode fallback failed to unlock')
ready=false;auto.tick()
assert(toggle.IsLock==true and checkbox.enabled==false,'unreflected auto-mode fallback failed to restore')

-- Customization template skip + WBP_Character_Main CostumeCom manager role resolution
local template=obj('WBP_Character_InGame_ColorSetting_C /Game/UI/Character/Widgets/Screen/WBP_Character_Main.WBP_Character_Main_C:WidgetTree.UI_InGame_ColorSetting')
template.Visibility=0;template.IsVisible=function() return true end
local live_ui=obj('WBP_Character_InGame_ColorSetting_C /Engine/Transient.WBP_Character_Main_C_1.WidgetTree.UI_InGame_ColorSetting')
live_ui.InHall=true;live_ui.CustomData={Name=''};live_ui.Visibility=0;live_ui.IsVisible=function() return true end
live_ui.GetWorld=function() return world end
local btn=obj('Button_PubicHairVisible');btn.Visibility=3;btn.RenderOpacity=0.35
btn.SetVisibility=function(self,v) self.Visibility=v end;btn.SetRenderOpacity=function(self,v) self.RenderOpacity=v end
live_ui.Button_PubicHairVisible=btn
local mgr=obj('A_PreviewCharacterManager /Game/Title.Prev');mgr.CostumeCom=obj('CostumeCom')
mgr.GetWorld=function() return world end
mgr.GetClass=function() return {IsValid=function() return true end,GetFName=function() return {ToString=function() return 'A_PreviewCharacterManager' end} end,GetSuperStruct=function() return nil end} end
mgr.Character=obj('Char');mgr.Character.CachedSuitCom=obj('Suit');mgr.Character.CachedSuitCom.Data={Name='YanShi'}
live_ui.OnSliderChange={GetBindings=function() return {{Object=mgr,FunctionName='OnCustomChange'}} end}
FindAllOf=function(k) if k=='U_UI_InGame_ColorSetting' then return {template,live_ui} else return {} end end
local logs={}
local cust=dofile(directory..'customization.lua').open(function(m) logs[#logs+1]=m end,directory)
cust.tick(true)
assert(btn.Visibility==0,'WBP_Character_Main customization failed to unlock')
for _,m in ipairs(logs) do assert(not m:find('WidgetTree.UI_InGame_ColorSetting: active role',1,true),'asset template was not skipped: '..m) end
assert(table.concat(logs,'\n'):find('for YanShi',1,true),'manager role name was not resolved for WBP_Character_Main')
''')
print('PASS [Lua]: auto_mode unreflected fallback + WBP_Character_Main customization & template skip')

# 5. Events: TrivialObject safe skip + pending EventOnPlaying flush on action=2
lua2 = LuaRuntime(unpack_returned_tuples=True)
lua2.globals().directory = str(SCRIPTS) + '/'
lua2.execute(r'''
local hooks,action_cb,bridge_post={},nil,nil
RegisterHook=function(path,pre,post)
  if path=='/Script/UMG.Widget:ForceLayoutPrepass' then bridge_post=post;return 1,2 end
  if path=='/Script/Paralogue.RoomManagerBase:OnLocalPlayerActionChanged' then action_cb=pre;return 3,4 end
end
RegisterLoadMapPostHook=function() end
RegisterBeginPlayPostHook=function() end
local serial=200
local function obj(name)
  serial=serial+1
  return {address=serial,name=name,IsValid=function() return true end,GetAddress=function(self) return self.address end,
    GetFullName=function(self) return self.name end,GetOuter=function() return obj('Pkg') end,
    HasAnyInternalFlags=function() return true end}
end
local btn_cls=obj('/Script/UMG.Button');local kismet=obj('Kismet')
local prime=setmetatable(obj('Prime'),{__call=function() return false end})
StaticFindObject=function(path)
  if path=='/Script/UMG.Button' then return btn_cls end
  if path=='/Script/Engine.Default__KismetSystemLibrary' then return kismet end
  if path=='/Script/Engine.KismetSystemLibrary:K2_TimerExists' then return prime end
end
StaticConstructObject=function() return obj('Bridge') end
EInternalObjectFlags={RootSet=1}
local ev_logs,reloads={},{}
dofile(directory..'events.lua').prepare(function(m) ev_logs[#ev_logs+1]=m end)
local ev=dofile(directory..'events.lua').open(
  function(m) ev_logs[#ev_logs+1]=m end,
  function() end,
  function(reason,arg) reloads[#reloads+1]={reason,arg} end,
  function() end,
  function() end,
  function() return true end
)
-- TrivialObject on UI_InGame_Costume must not log error
local mgr=obj('CustomMgr');local root=obj('NewWidget');local costume=obj('UI_InGame_Costume')
costume.EventDressSelecterChange={GetBindings=function() return {} end}
costume.EventChangeSpecialDressState=setmetatable({},{__index=function() error('attempt to call a TrivialObject value') end})
root.UI_InGame_Costume=costume;mgr.NewWidget=root
mgr.EventChangeRoomPresetSlot={GetBindings=function() return {} end,Add=function(self,o,f) self._b={{Object=o,FunctionName={ToString=function() return f end}}} end}
mgr.EventChangeRoomPresetSlot.GetBindings=function(self) return self._b or {} end
ev.bind_room(mgr)
for _,m in ipairs(ev_logs) do assert(not m:find('TrivialObject',1,true),'TrivialObject error leaked: '..m) end

-- EventOnPlaying arriving before action=2 must be silent in idle and flush on action=2
local perf=obj('HPerformer');perf.IsMyHPerformer=true
local perf_bindings={}
perf.EventOnPlaying={GetBindings=function() return perf_bindings end,
  Add=function(_,o,f) perf_bindings[#perf_bindings+1]={Object=o,FunctionName={ToString=function() return f end}} end}
ev.bind_h_performer(perf)
assert(#perf_bindings==1)
bridge_post({get=function() return perf_bindings[1].Object end})
assert(#reloads==0,'idle EventOnPlaying must not trigger reload immediately')
action_cb(nil,nil,nil,{get=function() return 2 end})
assert(#reloads==2 and reloads[1][1]=='local H action entered' and reloads[2][1]=='local H performer playing' and reloads[2][2]==perf,
  'pending EventOnPlaying did not flush when action=2 arrived')
''')
print('PASS [Lua events]: TrivialObject skipped cleanly + pre-action EventOnPlaying flushes on action=2')

# 6. Verify GetAllFemales (index 13) 16-byte preflight does not overlap hooked GetAllRoleOwnedAndNewClothes
import re
pose_hdr = (ROOT / 'native/pose-targets.generated.h').read_text(encoding='utf-8')
read_hdr = (ROOT / 'native/read-targets.generated.h').read_text(encoding='utf-8')
pose_src = (ROOT / 'native/pose.c').read_text(encoding='utf-8')
m_fem = re.search(r'"GetAllFemales"\s*,\s*0x([0-9a-fA-F]+)', pose_hdr)
m_all = re.search(r'"GetAllRoleOwnedAndNewClothes"\s*,\s*0x([0-9a-fA-F]+)', read_hdr)
assert m_fem and m_all, 'missing GetAllFemales or GetAllRoleOwnedAndNewClothes target spec'
rva_fem, rva_all = int(m_fem.group(1), 16), int(m_all.group(1), 16)
assert rva_all - rva_fem == 16, f'expected 16-byte adjacency, got {rva_all - rva_fem:#x}'
assert '(i==13)?16:32' in pose_src, 'pose.c missing 16-byte preflight limit for GetAllFemales'
print('PASS [pose preflight]: GetAllFemales 16-byte preflight avoids hooked GetAllRoleOwnedAndNewClothes at +0x10')

# 7. Playtest 0.9.1+ U_AC_Suit.DisplayState: experiment restore (single + multi-female) & unreflected GetWornClothes save
with TemporaryDirectory(prefix='fd-verify-exp-outfit-', ignore_cleanup_errors=True) as tmp:
    scripts_dir = Path(tmp) / 'Scripts'
    shutil.copytree(SCRIPTS, scripts_dir, ignore=shutil.ignore_patterns('*.dll'))
    outfits_path = Path(tmp) / 'outfits.json'
    outfits_path.write_text('''{
      "schema": 1,
      "roles": {
        "role-id:0": {
          "current": {"parts": [{"type": 3, "good": 30097}, {"type": 16, "good": 40026}], "colors": [], "flags": {"CustomClothColor": false}},
          "original": {"parts": [{"type": 1, "good": 20003}], "colors": [], "flags": {"CustomClothColor": false}},
          "slots": {}
        },
        "role-id:32": {
          "current": {"parts": [{"type": 1, "good": 28001}], "colors": [], "flags": {"CustomClothColor": false}},
          "original": {"parts": [{"type": 1, "good": 28000}], "colors": [], "flags": {"CustomClothColor": false}},
          "slots": {}
        }
      }
    }''', encoding='utf-8')
    lua3 = LuaRuntime(unpack_returned_tuples=True)
    lua3.globals().directory = str(scripts_dir) + '/'
    lua3.execute(r'''
    local json = dofile(directory..'json.lua')
    local serial = 500
    local function obj(name)
      serial = serial + 1
      return {address=serial, name=name, alive=true,
        IsValid=function(self) return self.alive end,
        GetAddress=function(self) return self.address end,
        GetFullName=function(self) return self.name end,
        GetFName=function(self) return {ToString=function() return self.name:match('([^%.:/]+)$') or self.name end} end}
    end
    local function arr(items)
      return {GetArrayNum=function() return #items end, ForEach=function(_,cb) for i,v in ipairs(items) do cb(i, {get=function() return v end}) end end}
    end
    local function del()
      local b={}
      return {GetBindings=function() return b end, Add=function(_,o,f) b[#b+1]={Object=o,FunctionName={ToString=function() return f end}} end}
    end
    local hooks = {}
    RegisterHook = function(path, pre, post) hooks[path]={pre=pre,post=post}; return 1,2 end
    RegisterLoadMapPostHook = function() end
    RegisterBeginPlayPostHook = function() end
    ExecuteInGameThread = function(fn) fn() end
    ExecuteWithDelay = function(_, fn) fn() end
    EInternalObjectFlags = {RootSet=1}

    local world = obj('World /Game/Room')
    local btn_cls = obj('/Script/UMG.Button'); btn_cls.GetOuter=function() return obj('Pkg') end
    local kismet = obj('Kismet')
    local prime = setmetatable(obj('Prime'), {__call=function() return false end})
    local preset_calls = {}
    local on_preset = setmetatable(obj('OnRolePresetEquipped'), {__call=function(_, mgr, role_name)
      preset_calls[#preset_calls+1] = {role=role_name, index=mgr.FemaleSelectIndex, in_h=mgr.InHMode}
    end})
    -- NOTE: U_AC_Suit:GetWornClothes intentionally returns nil (AOT-stripped in Playtest 0.9.1+)!
    StaticFindObject = function(path)
      if path=='/Script/UMG.Button' then return btn_cls end
      if path=='/Script/Engine.Default__KismetSystemLibrary' then return kismet end
      if path=='/Script/Engine.KismetSystemLibrary:K2_TimerExists' then return prime end
      if path=='/Script/Angelscript.A_CustomManager:OnRolePresetEquipped' then return on_preset end
      return nil
    end
    StaticConstructObject = function()
      local b = obj('Bridge'); b.HasAnyInternalFlags = function() return true end; return b
    end

    local function make_playtest_suit(role_char, suit_id_val, diy_upper, mouth_ball, upper_state, mouth_state)
      local suit = obj('U_AC_Suit')
      suit.InitSuitCompleted = true
      suit.DisplayState = {
        Character = role_char,
        CurrentSuitID = suit_id_val,
        DIYState = {UpperID=diy_upper or 0},
        DataDressState = {UpperState=upper_state or 0},
        Special = {MouthBall=mouth_ball or 0, MouthBallState=mouth_state or 0},
      }
      suit.DisplayClothColors = {ApplyColorToAll=false, ApplyGlossinessToAll=false, CustomClothColor=false, Current=arr({})}
      -- Reproduce exact Playtest 0.9.1+ UE4SS bug: missing legacy fields return a brand-new TrivialObject table each access!
      return setmetatable(suit, {__index=function(_, k)
        if k=='CurrentSuitID' or k=='character' or k=='Character' or k=='CustomClothColor' then return {} end
      end})
    end

    local female_cls = obj('/Script/Angelscript.A_CharacterFemale'); female_cls.GetSuperStruct=function() return nil end
    local alet = obj('A_CharacterAlet /Game/Room.Room:PersistentLevel.Alet')
    alet.GetWorld=function() return world end; alet.GetClass=function() return female_cls end
    alet.AC_Suit = make_playtest_suit(0, 20003, 30097, 40026, 0, 0)

    local erika = obj('A_CharacterErika /Game/Room.Room:PersistentLevel.Erika')
    erika.GetWorld=function() return world end; erika.GetClass=function() return female_cls end
    erika.AC_Suit = make_playtest_suit(1, 21001, 0, 0, 0, 0) -- Erika has NO local profile in outfits.json

    local yanshi = obj('A_CharacterYanShi /Game/Room.Room:PersistentLevel.YanShi')
    yanshi.GetWorld=function() return world end; yanshi.GetClass=function() return female_cls end
    yanshi.AC_Suit = make_playtest_suit(32, 28000, 0, 0, 0, 0) -- YanShi HAS a local profile

    local perf = obj('A_HPerformer /Game/Room.Room:PersistentLevel.Perf')
    perf.IsMyHPerformer = true; perf.GetWorld = function() return world end
    perf.AnimInstanceList = arr({alet}); perf.EventOnPlaying = del()

    local adjust = obj('U_UI_InGame_Customize /Engine/Transient.Adjust')
    adjust.IsVisible = function() return true end
    adjust.EventDressSelecterChange = del()
    local root_ui = obj('NewWidget'); root_ui.UI_InGame_Customize = adjust

    local standing_alet = obj('A_CharacterAlet /Game/Room.Room:PersistentLevel.StandingAlet')
    standing_alet.GetWorld=function() return world end; standing_alet.GetClass=function() return female_cls end
    standing_alet.bAvatarHasInitialized = true; standing_alet.AvatarData = {RoleId=0, Character=0}
    standing_alet.AC_Suit = make_playtest_suit(0, 0, 30097, 40026, 0, 0)
    standing_alet.IsLocallyControlled = function() return true end

    local custom = obj('A_CustomManager /Game/Room.Room:PersistentLevel.Custom')
    custom.GetWorld = function() return world end
    custom.PlayerAvatar = standing_alet
    custom.InHMode = false; custom.HPerformer = nil; custom.FemaleSelectIndex = 0
    custom.NewWidget = root_ui; custom.EventChangeRoomPresetSlot = del()
    adjust.EventDressSelecterChange:Add(custom, 'OnChangeDressState')

    local proxy = obj('RolesSystemProxy /Engine/Transient.Proxy')
    proxy.GetAllRoles = function() return arr({{ID=0,Name='Alet'},{ID=1,Name='Erika'},{ID=32,Name='YanShi'}}) end

    FindAllOf = function(kind)
      if kind=='RolesSystemProxy' then return {proxy} end
      if kind=='A_CustomManager' then return {custom} end
      if kind=='A_HPerformer' then return {perf} end
      return {}
    end

    local logs, published, wakes, nonce_seq = {}, 0, {}, 0
    local function log(m) logs[#logs+1]=m end
    dofile(directory..'events.lua').prepare(log)
    local w = dofile(directory..'wardrobe.lua').open(
      directory, json,
      function() nonce_seq=nonce_seq+1; return true, {pid=1, process_created='1', nonce='n'..nonce_seq} end,
      log, function() published = published + 1 end,
      nil, function(reason) wakes[#wakes+1]=reason end
    )
    -- 0) Standing room stabilizes and restores Alet once (no duplicate replay on extra ticks)
    w.tick(); w.tick(); w.tick()
    assert(#preset_calls == 1 and preset_calls[1].role == 'Alet' and preset_calls[1].in_h == false,
      'standing room restore did not fire cleanly: '..tostring(#preset_calls))

    -- 1) Enter single-female experiment: despite com.CurrentSuitID returning fresh TrivialObject each tick,
    -- DisplayState.CurrentSuitID stabilizes and restores standing outfit for Alet!
    preset_calls = {}
    custom.InHMode = true; custom.HPerformer = perf
    w.invalidate('local H action entered')
    w.tick() -- entering phase must NOT apply before EventOnPlaying
    assert(#preset_calls == 0, 'experiment restored prematurely before EventOnPlaying')
    w.invalidate('local H performer playing', perf)
    w.tick(); w.tick()
    assert(#preset_calls == 1 and preset_calls[1].role == 'Alet' and preset_calls[1].in_h == true,
      'experiment standing outfit restore did not fire: '..tostring(#preset_calls))
    assert(published >= 1, 'local overlay was not published before experiment restore')

    -- 2) Experiment state save when U_AC_Suit:GetWornClothes is nil (AOT-stripped): reads DisplayState!
    alet.AC_Suit.DisplayState.DataDressState.UpperState = 2
    alet.AC_Suit.DisplayState.Special.MouthBallState = 1
    assert(#adjust.EventDressSelecterChange:GetBindings() == 2, 'dress state delegate was not bound')
    for _, b in ipairs(adjust.EventDressSelecterChange:GetBindings()) do
      if b.FunctionName:ToString() == 'ForceLayoutPrepass' then
        local ctx = {get=function() return b.Object end}
        hooks['/Script/UMG.Widget:ForceLayoutPrepass'].post(ctx)
      end
    end
    for _, m in ipairs(logs) do assert(not m:find('experiment state save failed',1,true), 'state save failed: '..m) end

    -- 3) Exit experiment AFTER modifying clothing state: standing avatar MUST wake & sync back!
    preset_calls = {}; wakes = {}
    custom.InHMode = false; custom.HPerformer = nil
    w.invalidate('local H action exited')
    assert(#wakes == 1 and wakes[1] == 'local H action exited', 'dirty experiment exit did not wake standing sync')
    w.tick(); w.tick()
    assert(#preset_calls == 1 and preset_calls[1].role == 'Alet' and preset_calls[1].in_h == false,
      'standing room did not sync updated experiment dress state on exit: '..tostring(#preset_calls))

    -- 4) Enter & exit experiment WITHOUT changing clothing: standing avatar must NOT needlessly flash/re-apply!
    preset_calls = {}; wakes = {}
    custom.InHMode = true; custom.HPerformer = perf
    w.invalidate('local H action entered')
    w.invalidate('local H performer playing', perf)
    w.tick(); w.tick()
    assert(#preset_calls == 1 and preset_calls[1].in_h == true)
    preset_calls = {}; wakes = {}
    custom.InHMode = false; custom.HPerformer = nil
    w.invalidate('local H action exited')
    assert(#wakes == 0, 'clean experiment exit should not trigger unnecessary standing wake')
    w.tick(); w.tick()
    assert(#preset_calls == 0, 'clean experiment exit needlessly re-applied standing outfit')

    -- 5) Multi-female experiment where females[1] (Erika) has NO local profile, females[2] (YanShi) DOES!
    preset_calls = {}
    custom.InHMode = true; custom.HPerformer = perf
    perf.AnimInstanceList = arr({erika, yanshi})
    custom.FemaleSelectIndex = 0
    w.invalidate('local H action entered')
    w.invalidate('local H performer playing', perf)
    w.tick(); w.tick()
    assert(#preset_calls == 1 and preset_calls[1].role == 'YanShi' and preset_calls[1].index == 1,
      'multi-female second participant restore failed')
    assert(custom.FemaleSelectIndex == 0, 'FemaleSelectIndex was not restored after multi-female sync')
    ''')
    import json
    saved_after = json.loads(outfits_path.read_text(encoding='utf-8'))['roles']['role-id:0']['current']['parts']
    by_type = {p['type']: p for p in saved_after}
    assert by_type[3].get('stat') == 2 and by_type[16].get('stat') == 1, saved_after
print('PASS [Lua wardrobe]: DisplayState experiment restore (single + multi-female) + unreflected GetWornClothes save')

# 8. Schema v2 native capture + outfit_state authority invariants (no split-brain, no nonce drop, Lobby decoupled from UICostume/CheckedSlotIndex, delayed dress-state never overwrites newer Equip)
with TemporaryDirectory(prefix='fd-verify-authority-', ignore_cleanup_errors=True) as tmp:
    tmp_path = Path(tmp)
    scripts_dir = tmp_path / 'Scripts'
    shutil.copytree(SCRIPTS, scripts_dir, ignore=shutil.ignore_patterns('*.dll'))
    dll_path = scripts_dir / 'guard-v2.dll'
    shutil.copy2(BUILD / 'fd_clothing_guard-fixture.dll', dll_path)
    g2 = c.CDLL(str(dll_path))

    WornFn = c.CFUNCTYPE(c.c_void_p, c.c_void_p, c.POINTER(Array), c.POINTER(Array))
    ColorFn = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array), c.c_void_p)

    @WornFn
    def empty_worn(proxy, out, name):
        c.memset(out, 0, c.sizeof(Array))
        return c.addressof(out.contents)

    @ColorFn
    def empty_color(proxy, name, out):
        c.memset(out, 0, 24)

    g2.fd_read_test_configure.argtypes = [c.c_void_p] * 6
    g2.fd_read_test_configure(empty_worn, empty_color, None, None, None, None)
    nonce = b'authority-test-nonce'
    (scripts_dir / 'guard-request.txt').write_bytes(nonce)
    (scripts_dir / 'wardrobe-overlay.bin').write_bytes(
        b'FDOVL007' + struct.pack('<I', len(nonce)) + nonce + struct.pack('<II', 1, 0)
    )
    g2.fd_read_test_reload()

    role_buf = c.create_unicode_buffer('Alet')
    role_arr = Array(c.addressof(role_buf), len(role_buf), len(role_buf))

    def pack_parts(rows):
        buf = c.create_string_buffer(b''.join(struct.pack('<iIi', gid, tp, st) for gid, tp, st in rows))
        return buf, Array(c.addressof(buf), len(rows), len(rows))

    def pack_colors(apply_all=False, gloss_all=False, custom=False):
        buf = c.create_string_buffer(24)
        buf[16] = bytes([1 if apply_all else 0])
        buf[17] = bytes([1 if gloss_all else 0])
        buf[18] = bytes([1 if custom else 0])
        return buf

    g2.fd_capture_test_equip.argtypes = [c.c_void_p, c.POINTER(Array), c.POINTER(Array)]
    g2.fd_capture_test_color.argtypes = [c.c_void_p, c.POINTER(Array), c.c_void_p]
    g2.fd_capture_test_save.argtypes = [c.c_void_p, c.POINTER(Array), c.c_int, c.POINTER(Array), c.c_void_p, c.c_void_p]

    # Native sequence:
    # 1) Equip full suit 20002
    # 2) SavePreset slot 0 (full suit 20002)
    # 3) Equip DIY 30097 (IMMEDIATELY AFTER SavePreset!)
    # 4) Color change ONLY (ApplyColorToAll=True) -> MUST keep DIY 30097, NOT resurrect 20002!
    b1, a1 = pack_parts([(20002, 1, 0)])
    c1 = pack_colors(False, False, False)
    g2.fd_capture_test_equip(None, c.byref(role_arr), c.byref(a1))
    g2.fd_capture_test_save(None, c.byref(role_arr), 0, c.byref(a1), None, c1)
    b2, a2 = pack_parts([(30097, 3, 0)])
    g2.fd_capture_test_equip(None, c.byref(role_arr), c.byref(a2))
    c2 = pack_colors(True, False, True)
    g2.fd_capture_test_color(None, c.byref(role_arr), c2)
    g2.fd_capture_test_flush()

    # 5) Stale SavePreset arriving AFTER Equip MUST NEVER overwrite `current`!
    g2.fd_capture_test_save(None, c.byref(role_arr), 1, c.byref(a1), None, c1)  # seq 5: stale full suit 20002 in slot 1
    g2.fd_capture_test_flush()

    import json as _json
    cap_data = _json.loads((scripts_dir / 'wardrobe-capture.json').read_text(encoding='utf-8'))
    assert cap_data['schema'] == 2 and len(cap_data['events']) == 5
    status_with_different_nonce = {
        'pid': cap_data['pid'],
        'process_created': cap_data['process_created'],
        'nonce': 'completely-different-later-probe-nonce',
        'capture_sequence': '5',
        'capture_exported': '5',
        'capture_acked': '0',
    }

    lua4 = LuaRuntime(unpack_returned_tuples=True)
    lua4.globals().directory = str(scripts_dir) + '/'
    lua4.globals().save_file = str(tmp_path / 'outfits-auth.json')
    lua4.globals().status_tbl = lua4.table_from(status_with_different_nonce)
    lua4.execute(r'''
    local json = dofile(directory..'json.lua')
    local serial = 900
    local function obj(name)
      serial = serial + 1
      return {address=serial, name=name, IsValid=function() return true end,
        GetAddress=function(self) return self.address end,
        GetFullName=function(self) return self.name end}
    end
    local world = obj('World /Game/Title')
    local proxy = obj('RolesSystemProxy /Engine/Transient.Proxy')
    proxy.GetAllRoles = function() return {{ID=0, Name='Alet'}} end
    FindAllOf = function(k) if k=='RolesSystemProxy' then return {proxy} end return {} end

    local published_count = 0
    local logs = {}
    local storage = dofile(directory..'storage.lua').open(save_file, json, function(m) logs[#logs+1]=m end)
    local overlay = dofile(directory..'overlay.lua').open(storage, json, function() published_count=published_count+1 end, function(m) logs[#logs+1]=m end, directory)
    overlay.refresh()
    local auth = dofile(directory..'outfit_state.lua').open({
      storage=storage, overlay=overlay, directory=directory,
      guarded=function() return true, status_tbl end,
      log=function(m) logs[#logs+1]=m end,
    })

    -- Test P0#2: Simulated persistence failure MUST NOT advance consumed_seq/acked_seq!
    local real_put_current = storage.put_current
    local fail_once = true
    storage.put_current = function(...)
      if fail_once then fail_once = false; return false end
      return real_put_current(...)
    end
    local ok_fail = auth.drain_native(status_tbl)
    assert(ok_fail == false and auth.last_sequence() == 0, 'failed persistence must not advance acked_seq')
    storage.put_current = real_put_current

    -- Retry succeeds cleanly even with a DIFFERENT probe nonce!
    local ok, _, changed = auth.drain_native(status_tbl)
    assert(ok and changed['role-id:0'] ~= nil and auth.last_sequence() == 5, 'capture retry or ack failed')
    local cur = auth.current('role-id:0')
    -- Test P0#1: Stale SavePreset (seq 5, good 20002) AFTER Equip(30097)+Color MUST NOT overwrite current!
    assert(#cur.parts == 1 and cur.parts[1].good == 30097, 'stale SavePreset or Color resurrected 20002!')
    assert(cur.flags.ApplyColorToAll == true and cur.flags.CustomClothColor == true, 'color flags lost')

    -- Test P0#3: Incomplete drain (observed > exported/file) MUST fail and block activate_preset!
    local behind_status = {
      pid=status_tbl.pid, process_created=status_tbl.process_created,
      nonce='n', capture_sequence='99', capture_exported='99', capture_acked='5',
    }
    local ok_incomplete = auth.drain_native(behind_status)
    assert(ok_incomplete == false, 'incomplete drain was not rejected')
    local ok_act = pcall(auth.activate_preset, 0, 'Alet', 0, behind_status)
    assert(ok_act == false, 'activate_preset ran despite incomplete native drain')

    -- Test P0#1 (overflow / sequence gap): dropped > 0 MUST fail drain and refuse silent ACK!
    local drop_status = {
      pid=status_tbl.pid, process_created=status_tbl.process_created,
      nonce='n', capture_sequence='5', capture_exported='5', capture_acked='5', capture_dropped='1',
    }
    assert(auth.drain_native(drop_status) == false, 'ring overflow (dropped>0) was not rejected')

    -- Test P0#3 (legacy role:<name>): key_for(nil, 'YanShi') MUST NEVER fall back to role-id:0!
    assert(auth.key_for(nil, 'YanShi') == 'role:YanShi', 'legacy role name fell back to wrong key')

    -- Test P1#6 (freshness fence): stale earlier slot 0 (seq 2) rejected once slot 1 (seq 5) is latest;
    -- latest SavePreset slot 1 (seq 5) succeeds without touching current (DIY 30097)!
    local ok_stale_slot = pcall(auth.save_preset_from_capture, 0, 'Alet', 0, status_tbl)
    assert(ok_stale_slot == false, 'stale earlier SavePreset slot 0 should be rejected after newer seq 5')
    local saved_slot, pseq = auth.save_preset_from_capture(0, 'Alet', 1, status_tbl)
    assert(saved_slot.parts[1].good == 20002 and pseq == 5, 'latest SavePreset slot 1 failed')
    assert(auth.current('role-id:0').parts[1].good == 30097, 'saving slot 1 overwrote current outfit')

    -- Delayed dress-state callback merges cleanly
    local rev_before = auth.revision('role-id:0')
    local committed_ds = auth.commit_dress_state(0, 'Alet', {[3]={good=30097, stat=2}}, status_tbl, 'experiment_dress_state')
    assert(committed_ds == true and auth.current('role-id:0').parts[1].stat == 2)
    assert(auth.revision('role-id:0') == rev_before + 1)

    -- Lobby component_presets.restore_ready MUST work WITHOUT UICostume and WITHOUT CheckedSlotIndex,
    -- MUST NEVER call OnRolePresetEquipped when manager.Wear is unpopulated (would strip lobby character naked!),
    -- and MUST NEVER write back to persistent storage!
    local suit_mod = dofile(directory..'suit_state.lua').open(dofile(directory..'arrays.lua'), function(m) logs[#logs+1]=m end)
    local applied_roles = {}
    local hall_rebuilds = 0
    local op = setmetatable(obj('OnRolePresetEquipped'), {__call=function(_, m, rname) applied_roles[#applied_roles+1]=rname end})
    local rebuild_op = setmetatable(obj('StartChangeCharacter_Delayed'), {__call=function(_, h) hall_rebuilds=hall_rebuilds+1 end})
    StaticFindObject = function(path)
      if path:find('OnRolePresetEquipped',1,true) then return op end
      if path:find('StartChangeCharacter_Delayed',1,true) then return rebuild_op end
      return nil
    end
    local suit = obj('U_AC_Suit'); suit.InitSuitCompleted = true
    local cur_flags = auth.current('role-id:0').flags or {}
    suit.DisplayState = {State={
      CurrentSuitID=0,
      DIYState={UpperID=30097},
      DataDressState={UpperState=2},
      Special={},
    },ClothColors={
      ApplyColorToAll=cur_flags.ApplyColorToAll==true,
      ApplyGlossinessToAll=cur_flags.ApplyGlossinessToAll==true,
      CustomClothColor=cur_flags.CustomClothColor==true,
    }}
    local com = obj('CostumeCom') -- NO UICostume, NO CheckedSlotIndex!
    local prev_mgr = obj('A_PreviewCharacterManager /Game/Title.Prev')
    prev_mgr.CostumeCom = com; prev_mgr.Character = obj('A_CharacterAlet'); prev_mgr.CharacterUIIsOpened = false
    prev_mgr.GetWorld = function() return world end
    local hall = obj('A_ChangeRoomManager /Game/Core/Map/Title.Title:PersistentLevel.A_ChangeRoomManager_1')
    hall.previewCharacterManager = prev_mgr; hall.DisplayedRole = {ID=0}
    hall.GetWorld = function() return world end

    local write_calls = 0
    local orig_put_cur = storage.put_current
    storage.put_current = function(...) write_calls = write_calls + 1; return orig_put_cur(...) end

    local cp = dofile(directory..'component_presets.lua').open({
      authority=auth, objects={find=function(k)
        if k=='A_ChangeRoomManager' then return {hall} end
        return {}
      end},
      storage=storage, overlay=overlay, guarded=function() return true, status_tbl end,
      publish=function() auth.publish() end,
      notifications={context=function() end, quiet=function(m,f,n) return f(m,n) end, preset_saved=function() end, preset_loaded=function() end},
      presets={apply=function() end}, arrays=dofile(directory..'arrays.lua'),
      log=function(m) logs[#logs+1]=m end,
      suit_component=function() return suit end,
      suit_matches=suit_mod.matches_profile,
    })
    -- 1. Lobby spawned via native overlay already matching local outfit -> succeeds silently, zero destructive calls!
    assert(cp.restore_ready(prev_mgr) == true, 'Lobby restore failed when DisplayState already matches')
    assert(#applied_roles == 0 and hall_rebuilds == 0, 'Already-matched closed lobby should not call OnRolePresetEquipped or rebuild')
    assert(write_calls == 0, 'Lobby automatic restore wrote to persistent storage!')
    -- Repeating restore_ready with same revision must NOT replay
    assert(cp.restore_ready(prev_mgr) == true and #applied_roles == 0 and hall_rebuilds == 0)
    -- 2. Updating authority revision (e.g. experiment edit) while Lobby is closed & Wear empty ->
    --    MUST use safe StartChangeCharacter_Delayed ONCE, NEVER empty-Wear OnRolePresetEquipped!
    storage.put_current = orig_put_cur
    auth.commit_current(0, 'Alet', {parts={{type=1,good=20003}},colors={},flags={}}, 'test_exp_edit')
    assert(cp.restore_ready(prev_mgr) == true and hall_rebuilds == 1 and #applied_roles == 0, 'Closed lobby mismatch must use StartChangeCharacter_Delayed, never empty-Wear OnRolePresetEquipped')
    -- 3. Once Wardrobe opens and populates Wear.ClothingList, OnRolePresetEquipped applies cleanly!
    prev_mgr.CharacterUIIsOpened = true
    prev_mgr.Wear = obj('U_CostumeRoleModel'); prev_mgr.Wear.ClothingList = {{id=20003}}
    assert(cp.restore_ready(prev_mgr) == true and #applied_roles == 1 and applied_roles[1] == 'Alet', 'Open wardrobe with populated Wear did not project newer revision!')
    -- 4. Full suit (type=1) material completion in lobby_materials.lua touches visible SuitUpper!
    local lm_touched = 0
    local mesh_upper = obj('SuitUpper'); mesh_upper.IsVisible = function() return true end; mesh_upper.bHiddenInGame = false
    suit.SuitUpper = mesh_upper
    local mesh_op = setmetatable(obj('SetScalarParameterValueOnMaterials'), {__call=function(_, m, p, v) assert(m==mesh_upper and v==0.0); lm_touched=lm_touched+1 end})
    FName = function(s) return s end
    local prev_find = StaticFindObject
    StaticFindObject = function(path) if path:find('SetScalarParameterValueOnMaterials',1,true) then return mesh_op end return prev_find(path) end
    local eff = obj('ChangeSuitEffect'); eff.IsPlaying = false
    prev_mgr.Character.ChangeSuitEffect = eff
    local lm = dofile(directory..'lobby_materials.lua').open({
      storage=storage, equal=function() return true end,
      suit_component=function() return suit end,
      log=function() end, defer=function(fn) fn() end,
      bind=function() return true end,
    })
    local st = lm.arm(prev_mgr, {key='role-id:0', role_name='Alet', character=prev_mgr.Character}, {parts={{type=1,good=20003}},colors={},flags={}})
    assert(st ~= nil)
    lm.applied(st, true)
    lm.complete(prev_mgr, prev_mgr.Character, eff)
    assert(lm_touched == 2, 'full suit (type=1) did not reset Diss_progress and Diss on SuitUpper!')
    StaticFindObject = prev_find

    -- 5. Room UI_InGame_Costume preset save/load/slot unlock in Standing Room & Experiment!
    local room_applies = {}
    local room_op = setmetatable(obj('CustomOnRolePresetEquipped'), {__call=function(_, m, rname) room_applies[#room_applies+1]=rname end})
    StaticFindObject = function(path)
      if path == '/Script/Angelscript.A_CustomManager:OnRolePresetEquipped' then return room_op end
      return nil
    end
    local arrays_mod = dofile(directory..'arrays.lua')
    local presets_mod = dofile(directory..'presets.lua').open(function() end, arrays_mod)
    local room_avatar = obj('AvatarPawn_Single_C /Game/Core/Map/Room_SinglePCMain.Avatar')
    room_avatar.GetWorld = function() return world end
    room_avatar.bAvatarHasInitialized = true
    room_avatar.AvatarData = {RoleId=0}
    local room_suit = obj('U_AC_Suit'); room_suit.InitSuitCompleted = true
    room_suit.DisplayState = {State={CurrentSuitID=20003,DIYState={},DataDressState={UpperState=1},Special={}}}
    room_avatar.AC_Suit = room_suit
    local btn_save = obj('Btn_Save'); btn_save.bIsEnabled = false
    btn_save.GetIsEnabled = function(s) return s.bIsEnabled end
    btn_save.SetIsEnabled = function(s, v) s.bIsEnabled = v end
    local btn_load = obj('Btn_Load'); btn_load.bIsEnabled = false
    btn_load.GetIsEnabled = function(s) return s.bIsEnabled end
    btn_load.SetIsEnabled = function(s, v) s.bIsEnabled = v end
    local plans = {}
    for idx=0,2 do
      local pl = obj('Plan_'..idx)
      pl.ClientIndex = idx; pl.IsLocked = (idx > 0); pl.IsChecked = (idx == 0)
      plans[#plans+1] = pl
    end
    local room_ui = obj('UI_InGame_Costume')
    room_ui.IsVisible = function() return true end
    room_ui.Plans = plans; room_ui.Btn_Save = btn_save; room_ui.Btn_Load = btn_load
    room_ui.IsSaveBtnCD = true; room_ui.IsLoadBtnCD = true
    local custom_mgr = obj('A_CustomManager /Game/Core/Map/Room_SinglePCMain.Custom')
    custom_mgr.GetWorld = function() return world end
    custom_mgr.PlayerAvatar = room_avatar; custom_mgr.InHMode = false; custom_mgr.CheckedSlotIndex = 2
    custom_mgr.NewWidget = obj('NewWidget'); custom_mgr.NewWidget.UI_InGame_Costume = room_ui
    local rs = dofile(directory..'room_sync.lua').open({
      suit=suit_mod, authority=auth, objects={find=function() return {} end},
      storage=storage, overlay=overlay, guarded=function() return true, status_tbl end,
      notifications={context=function() end, quiet=function(m,f,n) return f(m,n) end},
      controller={reset=function() end}, presets=presets_mod, arrays=arrays_mod,
      events={bind_room=function() end, bind_avatar=function() end, bind_hall=function() end},
      each=function() end, managers={}, is_vr_preview=function() return false end,
      local_avatar=function(a) return a==room_avatar end,
      log=function(m) logs[#logs+1]=m end,
      supports_component=function() return true end,
    })
    -- Clicking slot 2 (initially empty) unlocks all 3 Plans, clears CDs, enables Btn_Save, disables Btn_Load
    rs.on_room_costume(custom_mgr, room_ui, 'slot')
    assert(plans[2].IsLocked == false and plans[3].IsLocked == false, 'room Plans slots 1/2 were not unlocked')
    assert(room_ui.IsSaveBtnCD == false and room_ui.IsLoadBtnCD == false, 'room button CDs were not cleared')
    assert(btn_save.bIsEnabled == true and btn_load.bIsEnabled == false, 'empty slot 2 should enable Save and disable Load')
    -- Saving to slot 2 in standing room (even without fresh ClothesSavePreset capture) commits current outfit + live dress stat!
    rs.on_room_costume(custom_mgr, room_ui, 'save')
    assert(auth.has_slot('role-id:0', 2), 'room UI save to slot 2 did not persist')
    assert(storage.get('role-id:0', 2).parts[1].good == 20003 and storage.get('role-id:0', 2).parts[1].stat == 1, 'room save missed live dress state')
    assert(btn_load.bIsEnabled == true, 'Btn_Load not re-enabled after saving slot 2')
    -- Loading slot 1 (20002 saved earlier) in standing room activates slot 1 and calls A_CustomManager:OnRolePresetEquipped!
    custom_mgr.CheckedSlotIndex = 1
    rs.on_room_costume(custom_mgr, room_ui, 'load')
    assert(auth.current('role-id:0').parts[1].good == 20002, 'room UI load slot 1 did not update current outfit')
    assert(#room_applies == 1 and room_applies[1] == 'Alet', 'room UI load slot 1 did not project onto standing avatar')
    -- Loading slot 2 inside an Experiment projects onto the experiment female and updates authority!
    local exp_female = obj('A_CharacterAlet_Exp')
    exp_female.GetClass = function() return {IsValid=function() return true end, GetFullName=function() return 'Class /Script/Angelscript.A_CharacterFemale' end, GetSuperStruct=function() return nil end} end
    exp_female.AC_Suit = room_suit; exp_female.Character = 0
    local performer = obj('A_HPerformer')
    performer.GetWorld = function() return world end; performer.IsMyHPerformer = true
    performer.AnimInstanceList = {exp_female}
    custom_mgr.InHMode = true; custom_mgr.HPerformer = performer; custom_mgr.FemaleSelectIndex = 0; custom_mgr.CheckedSlotIndex = 2
    rs.on_lifecycle('local H action entered', 2)
    rs.on_lifecycle('local H performer playing', performer)
    rs.on_room_costume(custom_mgr, room_ui, 'load')
    assert(auth.current('role-id:0').parts[1].good == 20003, 'experiment UI load slot 2 did not update current outfit')
    assert(#room_applies == 2 and room_applies[2] == 'Alet', 'experiment UI load slot 2 did not project onto experiment female')
    -- Verify non-Title A_ChangeRoomManager (e.g. inside Room_SinglePCMain) NEVER triggers StartChangeCharacter_Delayed!
    local room_hall = obj('A_ChangeRoomManager /Game/Core/Map/Room_SinglePCMain.Room_SinglePCMain:PersistentLevel.A_ChangeRoomManager_2')
    room_hall.previewCharacterManager = prev_mgr; room_hall.DisplayedRole = {ID=0}; room_hall.GetWorld = function() return world end
    prev_mgr.CharacterUIIsOpened = false; prev_mgr.Wear = nil; prev_mgr.Character = obj('A_CharacterAlet_RoomPreview')
    local room_rebuilds = 0
    StaticFindObject = function(path)
      if path:find('StartChangeCharacter_Delayed',1,true) then
        return setmetatable(obj('Rebuild'), {__call=function() room_rebuilds=room_rebuilds+1 end})
      end
      return nil
    end
    local cp_room = dofile(directory..'component_presets.lua').open({
      authority=auth, objects={find=function(k) if k=='A_ChangeRoomManager' then return {room_hall} end return {} end},
      storage=storage, overlay=overlay, guarded=function() return true, status_tbl end,
      publish=function() auth.publish() end,
      notifications={context=function() end, quiet=function(m,f,n) return f(m,n) end, preset_saved=function() end, preset_loaded=function() end},
      presets={apply=function() end}, arrays=arrays_mod,
      log=function(m) logs[#logs+1]=m end,
      suit_component=function() return suit end, suit_matches=suit_mod.matches_profile,
    })
    assert(cp_room.restore_ready(prev_mgr) == false and room_rebuilds == 0, 'Room_SinglePCMain ChangeRoomManager must never trigger Title lobby rebuild')
    StaticFindObject = prev_find

    -- 6. Hot-reload event hub: reset() increments generation, clears old routes/listeners,
    --    reuses RootSet UButton bridges from hub.pool (zero duplicate allocations), and drops old-gen callbacks!
    _G.FD_CLOTHING_EVENT_HUB = nil
    local bridge_allocs = 0
    local hook_cb
    RegisterHook = function(path, pre, post)
      if path == '/Script/UMG.Widget:ForceLayoutPrepass' then hook_cb = post end
      return 1, 2
    end
    RegisterLoadMapPostHook = function() end
    RegisterBeginPlayPostHook = function() end
    EInternalObjectFlags = {RootSet = 1}
    local btn_cls = obj('Class /Script/UMG.Button'); btn_cls.GetOuter = function() return obj('Pkg') end
    local ksl = obj('Default__KismetSystemLibrary')
    local timer_fn = setmetatable(obj('K2_TimerExists'), {__call=function() return false end})
    StaticFindObject = function(path)
      if path == '/Script/UMG.Button' then return btn_cls end
      if path == '/Script/Engine.Default__KismetSystemLibrary' then return ksl end
      if path == '/Script/Engine.KismetSystemLibrary:K2_TimerExists' then return timer_fn end
      return nil
    end
    StaticConstructObject = function()
      bridge_allocs = bridge_allocs + 1
      local b = obj('NativeBridge_'..bridge_allocs)
      b.HasAnyInternalFlags = function() return true end
      return b
    end
    local ev_mod = dofile(directory..'events.lua')
    ev_mod.prepare(function() end)
    local fake_bindings = {}
    local function make_src()
      return {
        GetBindings = function() return fake_bindings end,
        Add = function(_, o, fn) fake_bindings[#fake_bindings+1] = {Object=o, FunctionName={ToString=function() return fn end}} end,
      }
    end
    local gen1_hits, gen2_hits = 0, 0
    local ev1 = ev_mod.open(function() end, function() end, function(r) if r=='hall character changed' then gen1_hits=gen1_hits+1 end end)
    local hall_hr = obj('HallHR'); hall_hr.EventChangeCharacter = make_src()
    assert(ev1.bind_hall(hall_hr) == true and bridge_allocs == 1)
    local bridge1 = fake_bindings[1].Object
    hook_cb({get=function() return bridge1 end})
    assert(gen1_hits == 1)
    -- Hot-reload reset + re-open gen 2: MUST reuse bridge1 (bridge_allocs stays 1) and route ONLY to gen 2!
    ev_mod.reset(function() end)
    local ev2 = ev_mod.open(function() end, function() end, function(r) if r=='hall character changed' then gen2_hits=gen2_hits+1 end end)
    assert(ev2.bind_hall(hall_hr) == true and bridge_allocs == 1, 'hot-reload allocated duplicate bridge instead of reusing hub.pool')
    hook_cb({get=function() return bridge1 end})
    assert(gen1_hits == 1 and gen2_hits == 1, 'hot-reload did not cleanly swap event route to new generation')
    StaticFindObject = prev_find

    -- 7. Steady-state zero-spike guarantees:
    --    a) overlay.refresh() does NOT re-scan RolesSystemProxy every 30s once roles are cached!
    local proxy_scans = 0
    local orig_find_all = FindAllOf
    FindAllOf = function(cls)
      if cls == 'RolesSystemProxy' then proxy_scans = proxy_scans + 1 end
      return orig_find_all(cls)
    end
    local orig_time = os.time
    local fake_t = 2000000000
    os.time = function() return fake_t end
    overlay.invalidate(true)
    overlay.refresh()
    assert(proxy_scans == 1)
    fake_t = fake_t + 120
    overlay.refresh()
    assert(proxy_scans == 1, 'overlay.refresh re-scanned RolesSystemProxy in steady state!')
    os.time = orig_time
    FindAllOf = orig_find_all
    --    b) room_sync.is_idle() is true when settled and false when experiment entering/ready or dress delta pending!
    rs.on_lifecycle('local H action exited', 0)
    assert(rs.is_idle() == true, 'settled standing room_sync should report idle')
    rs.on_lifecycle('local H action entered', 2)
    assert(rs.is_idle() == false, 'entering experiment should not report idle')
    ''')
    # Test P0#4: Native flush reads capture-ack.txt and retires all 5 acknowledged events!
    assert (scripts_dir / 'capture-ack.txt').exists(), 'capture-ack.txt was not written'
    g2.fd_capture_test_flush()
    cap_after = _json.loads((scripts_dir / 'wardrobe-capture.json').read_text(encoding='utf-8'))
    assert cap_after['acked_sequence'] == '5' and len(cap_after['events']) == 0, cap_after
print('PASS [authority + native v2]: ordered equip/color/save_preset, stale SavePreset isolated, persistence-failure retry, ack retirement, Lobby decoupled & read-only restore')

# 9. Verify all Lua scripts parse cleanly
for lua_file in sorted(SCRIPTS.glob('*.lua')):
    lua.execute('assert(load(...))', lua_file.read_text(encoding='utf-8'))
print('PASS: all Lua scripts parse cleanly')
