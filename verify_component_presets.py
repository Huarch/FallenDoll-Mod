"""Focused native-capture + real local-storage/Lua adapter check. No game calls."""
from pathlib import Path
import ctypes as c
import json
import shutil
import struct
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '_build/python-deps'))
from lupa import LuaRuntime

folder = ROOT / '_build/component-presets'
folder.mkdir(exist_ok=True)
shutil.copy2(ROOT / 'fd_clothing_guard/Scripts/arrays.lua', folder / 'arrays.lua')
shutil.copy2(ROOT / '_build/fd_clothing_guard-fixture.dll', folder / 'capture-fixture.dll')
dll = c.CDLL(str(folder / 'capture-fixture.dll'))

class Array(c.Structure):
    _fields_ = [('data', c.c_void_p), ('num', c.c_int32), ('max', c.c_int32)]

Worn = c.CFUNCTYPE(c.c_void_p, c.c_void_p, c.POINTER(Array), c.POINTER(Array))
Color = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(Array), c.c_void_p)

@Worn
def original_worn(proxy, out, name):
    c.memset(out, 0, c.sizeof(Array))
    return c.addressof(out.contents)

@Color
def original_color(proxy, name, out):
    c.memset(out, 0, 24)

dll.fd_read_test_configure.argtypes = [c.c_void_p] * 6
dll.fd_read_test_configure(original_worn, original_color, None, None, None, None)
dll.fd_capture_test_save.argtypes = [c.c_void_p, c.POINTER(Array), c.c_int, c.POINTER(Array), c.c_void_p, c.c_void_p]
role = c.create_unicode_buffer('Alet')
name = Array(c.cast(role, c.c_void_p), 5, 5)
serial = 0

def native_save(slot, good, stat, expanded=False):
    global serial
    serial += 1
    nonce = f'component-preset-fixture-{serial}'
    (folder / 'guard-request.txt').write_text(nonce)
    (folder / 'wardrobe-overlay.bin').write_bytes(
        b'FDOVL007' + struct.pack('<I', len(nonce)) + nonce.encode() + struct.pack('<II', 1, 0))
    dll.fd_read_test_reload()
    payload = struct.pack('<iIi', good, 3, stat)
    count = int(good != 0)
    expected = [{'good': good, 'type': 3, **({'stat': stat} if stat else {})}] if good else []
    if expanded:
        payload = b''.join(struct.pack('<iIi', good if t == 3 else 601 if t == 17 else 602 if t == 18 else 0, t, stat if t == 3 else 2) for t in range(1, 19))
        count = 18
        expected += [{'good': 601, 'type': 17, 'stat': 2}, {'good': 602, 'type': 18, 'stat': 2}]
    raw = c.create_string_buffer(payload)
    parts = Array(c.cast(raw, c.c_void_p), count, count)
    colors = c.create_string_buffer(24)
    colors[16] = b'\x01'
    dll.fd_capture_test_save(None, c.byref(name), slot, c.byref(parts), None, colors)
    dll.fd_capture_test_flush()
    data = json.loads((folder / 'wardrobe-capture.json').read_text())
    assert data['schema'] == 2
    ev = data['events'][-1]
    assert ev['kind'] == 'save_preset' and ev['slot'] == slot
    assert ev['parts'] == expected
    assert ev['flags']['ApplyColorToAll'] is True
    assert raw.raw[:len(payload)] == payload
    return {'pid': data['pid'], 'process_created': data['process_created'], 'nonce': nonce}

lua = LuaRuntime(unpack_returned_tuples=True)
lua.globals().directory = str(ROOT / 'fd_clothing_guard/Scripts') + '/'
lua.globals().capture_directory = str(folder) + '/'
lua.globals().save_path = str(folder / 'outfits-fixture.json')
for p in folder.glob('outfits-fixture.json*'):
    p.unlink()
lua.execute('''
local next_address=100
function object(t)
    t=t or {};next_address=next_address+1;local address=next_address
    t.IsValid=function()return true end;t.GetAddress=function()return address end
    t.GetFullName=function()return 'Fixture /Engine/Transient.Test' end
    t.GetWorld=function()return world end
    return t
end
world=object();ui=object({CurrRole=0,Btn_Save=object(),Btn_Reset=object()})
costume=object({UICostume=ui,CheckedSlotIndex=0})
manager=object({CostumeCom=costume,Character=object(),IsActived=true,CharacterUIIsOpened=true})
hall=object({previewCharacterManager=manager,DisplayedRole={ID=0}})
hall.GetFullName=function()return 'A_ChangeRoomManager /Game/Core/Map/Title.Title:PersistentLevel.A_ChangeRoomManager_1' end
ui.GetWorld=function()return object()end
proxy=object({GetAllRoles=function()return {{ID=0,Name='Alet'}}end})
FindAllOf=function(class)if class=='RolesSystemProxy'then return {proxy}end return {}end
logs={};notices={save=0,load=0};applies=0;binds=0
local function log(s)logs[#logs+1]=s end
json=dofile(directory..'json.lua')
storage=dofile(directory..'storage.lua').open(save_path,json,log)
overlay=dofile(directory..'overlay.lua').open(storage,json,function(p)published=p end,log,capture_directory)
local function publish()overlay.invalidate();overlay.refresh()end
storage.on_change(publish);publish()
local operation=setmetatable(object(),{__call=function(_,m,name)
    assert(m==manager and name=='Alet');applies=applies+1
end})
StaticFindObject=function(path)assert(path:find('OnRolePresetEquipped',1,true));return operation end
notifications={context=function()end,preset_saved=function()notices.save=notices.save+1 end,
    preset_loaded=function()notices.load=notices.load+1 end,quiet=function(m,f,name)return f(m,name)end}
adapter=dofile(directory..'component_presets.lua').open({
    objects={find=function(class)
        if class=='A_PreviewCharacterManager'and not discovery_empty then return {manager}end
        if class=='A_ChangeRoomManager'then return {hall}end
        return {}
    end},storage=storage,overlay=overlay,publish=publish,notifications=notifications,
    presets={apply=function()end},log=log,vr_context=function()error('desktop queried VR context')end})
events={bind_component=function(page)assert(page==ui);binds=binds+1 end}
''')

for slot, good, stat in [(0, 501, 2), (1, 0, 0), (2, 639, 1)]:
    status = native_save(slot, good, stat, expanded=slot == 2)
    lua.globals().status = lua.table_from(status)
    lua.globals().slot = slot
    lua.execute('costume.CheckedSlotIndex=slot;assert(adapter.action("save",ui,ui.Btn_Save,status))')

lua.execute('''
assert(notices.save==3)
assert(storage.get('role-id:0',0).parts[1].stat==2)
assert(#storage.get('role-id:0',1).parts==0)
assert(storage.get('role-id:0',2).parts[1].good==639)
assert(storage.get('role-id:0',2).parts[2].type==17 and storage.get('role-id:0',2).parts[3].type==18)
for slot=0,2 do
    costume.CheckedSlotIndex=slot;ui.IsSaveBtnCD=true;ui.IsLoadBtnCD=true
    assert(adapter.action('load',ui,ui.Btn_Reset,status))
    assert(not ui.IsSaveBtnCD and not ui.IsLoadBtnCD)
end
assert(notices.load==3 and applies==3)
assert(storage.get('role-id:0').parts[1].good==639)
discovery_empty=true
local previous_binds=binds
for _=1,5 do adapter.tick(events)end
assert(binds==previous_binds+5,'lobby direct reference did not recover cached empty preview query')
assert(applies==3,'maintenance replayed a loaded outfit')
local notice_count=notices.save
assert(adapter.action('save',ui,ui.Btn_Save,status))
assert(notices.save==notice_count,'stale capture reported save success')
assert(overlay.preset_capture({nonce='stale',pid=status.pid+1,process_created=status.process_created},'Alet',2)==nil)
assert(overlay.preset_capture(status,'Ada',2)==nil)
assert(overlay.preset_capture(status,'Alet',0)~=nil) -- schema v2 preserves earlier slot saves across later edits!
assert(storage.get('role-id:0',0).parts[1].good==501)
manager.CharacterUIIsOpened=false
assert(adapter.action('save',ui,ui.Btn_Save,status))
assert(notices.save==notice_count,'closed wardrobe saved data')
-- Simulate a new adapter at login/lobby re-entry while the wardrobe is closed
-- and manager.Wear is unpopulated:
-- 1) Never call A_PreviewCharacterManager:OnRolePresetEquipped with empty Wear (strips character naked!).
-- 2) If DisplayState already matches local outfit (loaded natively via GetRoleWornClothes), mark matched without rebuild.
-- 3) If DisplayState mismatches while closed in Lobby, trigger safe A_ChangeRoomManager:StartChangeCharacter_Delayed ONCE.
-- 4) Once Wardrobe opens and Wear.ClothingList is populated, mismatched preview applies OnRolePresetEquipped cleanly.
local suit_state_mod=dofile(directory..'suit_state.lua').open(dofile(directory..'arrays.lua'),log)
local suit=object({InitSuitCompleted=true,DisplayState={State={
    CurrentSuitID=0,
    DIYState={UpperID=639,Misc7ID=601,Misc8ID=602},
    DataDressState={UpperState=1,Misc7State=2,Misc8State=2},
    Special={},
},ClothColors={ApplyColorToAll=true,ApplyGlossinessToAll=false,CustomClothColor=false}}})
local rebuilds=0
local rebuild_op=setmetatable(object(),{__call=function(_,h) assert(h==hall);rebuilds=rebuilds+1 end})
local orig_find=StaticFindObject
StaticFindObject=function(path)
    if path=='/Script/Angelscript.A_ChangeRoomManager:StartChangeCharacter_Delayed' then return rebuild_op end
    return orig_find(path)
end
local deps={objects={find=function(class)
    if class=='A_ChangeRoomManager'then return {hall}end
    return {}
end},storage=storage,overlay=overlay,publish=function()overlay.invalidate();overlay.refresh()end,
    notifications=notifications,presets={apply=function()end},arrays=dofile(directory..'arrays.lua'),
    log=function(s)logs[#logs+1]=s end,guarded=function()return true,status end,
    suit_component=function()return suit end,suit_matches=suit_state_mod.matches_profile}
local restarted=dofile(directory..'component_presets.lua').open(deps)
manager.IsActived=false;manager.CharacterUIIsOpened=false;manager.Wear=nil;ui.CurrRole=999
local before=applies
-- Case A: Lobby spawned with matching local outfit via native overlay -> zero OnRolePresetEquipped, zero rebuild!
assert(restarted.restore_ready(manager))
assert(applies==before and rebuilds==0,'matching closed lobby must not call OnRolePresetEquipped or rebuild')
for _=1,5 do restarted.tick(events)end
assert(applies==before and rebuilds==0,'login restore repeated during idle maintenance')
-- Case B: New actor spawned with stale/cloud outfit while closed and Wear empty -> safe StartChangeCharacter_Delayed ONCE, NEVER OnRolePresetEquipped!
manager.Character=object();suit.InitSuitCompleted=false
assert(not restarted.restore_ready(manager) and applies==before and rebuilds==0)
suit.InitSuitCompleted=true
suit.DisplayState.State.DIYState.UpperID=999
assert(restarted.restore_ready(manager) and applies==before and rebuilds==1,'closed lobby mismatch must use StartChangeCharacter_Delayed, never empty-Wear OnRolePresetEquipped')
assert(not restarted.restore_ready(manager) and applies==before and rebuilds==1,'closed lobby mismatch must not loop rebuilds on same actor/rev')
-- Case C: Wardrobe opens and populates manager.Wear.ClothingList -> OnRolePresetEquipped is now safe and applies once!
manager.CharacterUIIsOpened=true;manager.IsActived=true;ui.CurrRole=0
manager.Wear=object({ClothingList={{id=639}}})
assert(restarted.restore_ready(manager) and applies==before+1)
assert(restarted.restore_ready(manager) and applies==before+1)
StaticFindObject=orig_find

''')
print('PASS: exact native preset arguments including 18-row input and new parts 17/18; all three local slots save/load; naked and dress states retained; notices follow commits; stale/wrong-role/wrong-slot rejected; cooldown released; no idle outfit replay')
