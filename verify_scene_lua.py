"""Execute the actual candidate Lua in a private fake UE4SS environment.

No game process is opened, no live UFunction is called, and no game install is
written. The mocked native helper uses only files inside TemporaryDirectory.
"""
from pathlib import Path
import json
import tempfile
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
MAIN = ROOT / 'fd_experiment_anywhere/Scripts/main.lua'
MOCK = r'''
now=100;phase='active';native_error='waiting_for_bind';native_ready=false
static_calls=0;find_calls=0;bind_calls=0;engine_calls=0;queued=0;loadlib_calls=0;refresh_calls=0;selection_writes=0;refresh_times={};child_scans=0;parent_reads=0;slot_reads=0
delay_queue=false;process_changed=false;fail_bind=false;fail_native=false;bind_reason=nil
fail_status_write=false;fail_status_remove=false;fail_refresh=false;selection_empty=false;selection_large=false;selection_query_error=false
local next_address=4096
local function object(name,world)
  next_address=next_address+16
  local o={name=name,address=next_address,world=world,alive=true}
  function o:IsValid() return self.alive end
  function o:GetAddress() return self.address end
  function o:GetFullName() return self.name end
  function o:GetWorld() return self.world end
  function o:GetClass() return self.class end
  return o
end
world1=object('World current');world2=object('World retired')
instance=object('U_GlobalInstance live',world1)
manager=object('A_ClientHPreviewManager live',world1)
old_manager=object('A_ClientHPreviewManager retired',world2)
default_manager=object('A_ClientHPreviewManager Default__A_ClientHPreviewManager',world1)
pawn=object('Pawn local',world1);camera=object('Camera local',world1)
second_manager=object('A_ClientHPreviewManager duplicate',world1)
card1=object('UI_SelectMoodPose_C live1',world1)
card2=object('UI_SelectMoodPose_C live2',world1)
old_card=object('UI_SelectMoodPose_C retired',world2)
default_card=object('UI_SelectMoodPose_C Default__UI_SelectMoodPose_C',world1)
world_reads=0
for _,card in ipairs({card1,card2,old_card,default_card}) do
  local original=card.GetWorld
  card.GetWorld=function(self) world_reads=world_reads+1;return original(self) end
end
image_class=object('/Script/UMG.Image')
panel_class=object('/Script/UMG.CanvasPanel')
other_class=object('/Script/UMG.TextBlock')
group1=object('CanvasPanel card1.LockGroup',world1)
group2=object('CanvasPanel card2.LockGroup',world1)
group1.class=panel_class;group2.class=panel_class
lock1=object('Image card1.LockGroup.img_Lock',world1);mask1=object('Image card1.LockGroup.NotOpen_1',world1)
lock2=object('Image card2.LockGroup.img_Lock',world1);mask2=object('Image card2.LockGroup.NotOpen_1',world1)
hint1=object('Overlay card1.LockGroup.LockGroupTextTip',world1)
for _,image in ipairs({lock1,mask1}) do image.class=image_class;image.parent=group1 end
for _,image in ipairs({lock2,mask2}) do image.class=image_class;image.parent=group2 end
group1.children={mask1,lock1,hint1};group2.children={mask2,lock2}
hint1.parent=group1;hint1.class=other_class
local function panel_slots(group)
  return setmetatable({GetArrayNum=function() slot_reads=slot_reads+1;return #group.children end},
    {__index=function(self,index)
      local child=group.children[index]
      if not child then return nil end
      if not child.Slot then
        local slot=object('PanelSlot '..child.name,world1)
        slot.Content=child
        setmetatable(slot,{__index=function(self,key) if key=='Parent' then return child.parent end end})
        child.Slot=slot
      end
      return child.Slot
    end})
end
group1.Slots=panel_slots(group1);group2.Slots=panel_slots(group2)
function replace_mask()
  mask1=object('Image card1.LockGroup.NotOpen_1',world1)
  mask1.class=image_class;mask1.parent=group1
  group1.children={mask1,lock1,hint1}
end
function add_dense_cards(count)
  dense_cards={card1,card2};known_cards={[card1.address]=true,[card2.address]=true}
  for i=3,count do
    local card=object('UI_SelectMoodPose_C dense'..i,world1)
    local group=object('CanvasPanel dense'..i..'.LockGroup',world1);group.class=panel_class
    local lock=object('Image dense'..i..'.LockGroup.img_Lock',world1)
    local mask=object('Image dense'..i..'.LockGroup.NotOpen_1',world1)
    for _,child in ipairs({lock,mask}) do child.class=image_class;child.parent=group end
    group.children={lock,mask};group.Slots=panel_slots(group)
    card.LockGroup=group;card.img_Lock=lock;card.IsNoOwnCard=0
    local original=card.GetWorld
    card.GetWorld=function(self) world_reads=world_reads+1;return original(self) end
    dense_cards[#dense_cards+1]=card;known_cards[card.address]=true
  end
end
card1.LockGroup=group1;card1.img_Lock=lock1;card1.IsNoOwnCard=0
card2.LockGroup=group2;card2.img_Lock=lock2;card2.IsNoOwnCard=1
selection_large_cards={}
for i=1,2049 do selection_large_cards[i]=object('UI_SelectMoodPose_C many'..i,world1) end
local static={}
StaticFindObject=function(path)
  static_calls=static_calls+1
  if phase=='missing_static' and path:match(':ReceiveTick$') then return nil end
  if path=='/Script/UMG.Image' then return image_class end
  if path=='/Script/UMG.CanvasPanel' then return panel_class end
  if static[path] then return static[path] end
  local o=object(path)
  if path=='/Script/Engine.Default__KismetSystemLibrary' then function o:GetCommandLine() return fixture_vr and '-vr' or '-nohmd' end end
  if path=='/Script/Engine.GameplayStatics:GetPlayerPawn' then
    setmetatable(o,{__call=function(self,library,world,index)
      engine_calls=engine_calls+1;assert(world==world1 and index==0)
      if phase=='engine_error' then error('fixture engine failure') end
      return pawn
    end})
  elseif path=='/Script/Engine.GameplayStatics:GetPlayerCameraManager' then
    setmetatable(o,{__call=function(self,library,world,index)
      engine_calls=engine_calls+1;assert(world==world1 and index==0);return camera
    end})
  elseif path=='/Script/UMG.PanelWidget:GetChildrenCount' then
    setmetatable(o,{__call=function(self,group)
      child_scans=child_scans+1;return #group.children
    end})
  elseif path=='/Script/UMG.PanelWidget:GetChildAt' then
    setmetatable(o,{__call=function(self,group,index) return group.children[index+1] end})
  elseif path=='/Script/UMG.Widget:GetParent' then
    setmetatable(o,{__call=function(self,widget) parent_reads=parent_reads+1;return widget.parent end})
  else
    setmetatable(o,{__call=function() error('AS/placement function must never be invoked by Lua') end})
  end
  static[path]=o;return o
end
FindAllOf=function(class)
  find_calls=find_calls+1
  if class=='U_GlobalInstance' then return {instance} end
  if class=='U_UI_SelectMoodPose' then
    if selection_query_error then error('fixture pose query unavailable') end
    if selection_nil then return nil end
    if selection_empty then return {} end
    if selection_large then return selection_large_cards end
    if dense_cards then return dense_cards end
    return {card2,old_card,card1,default_card,card1}
  end
  assert(class=='A_ClientHPreviewManager')
  if phase=='empty' then return {} end
  if phase=='ambiguous' then return {manager,second_manager} end
  return {old_manager,default_manager,manager}
end
RegisterHook=function() error('No RegisterHook permitted on Func=0') end
NotifyOnNewObject=function(path,callback)
  assert(path=='/Script/Angelscript.U_UI_SelectMoodPose')
  if notification_unavailable then error('fixture notification unavailable') end
  card_created=callback
end
RegisterLoadMapPostHook=function(callback) map_callback=callback end
LoopAsync=function(delay,callback) assert(delay==1000);loop_callback=callback end
ExecuteInGameThread=function(callback)
  queued=queued+1
  if delay_queue then pending_callback=callback else callback() end
end
os.time=function() return now end
local function write_status()
  if fail_status_write then return end
  local stream=assert(io.open(fd_folder..'scene-status.txt','wb'))
  stream:write('FD_SCENE_1 '..(process_changed and '9002' or '9001')..
    ' abcdef12345678 '..(native_ready and '1' or '0')..' 0 0 '..native_error..'\n')
  assert(stream:close())
end
local actual_remove=os.remove
local actual_open=io.open
io.open=function(path,mode)
  if mode=='wb' and path==fd_folder..'scene-selection.pending' then selection_writes=selection_writes+1 end
  return actual_open(path,mode)
end
os.remove=function(path)
  if fail_status_remove and path==fd_folder..'scene-status.txt' then return nil,'fixture locked status' end
  return actual_remove(path)
end
package.loadlib=function(path,symbol)
  loadlib_calls=loadlib_calls+1
  assert(path==fd_folder..'fd_experiment_anywhere_v04.dll')
  if symbol=='scene_init' then return function()
    if fail_native then error('fixture native failure') end
    if unsupported then native_error='unsupported_executable' end
    write_status()
  end end
  if symbol=='scene_probe' then return write_status end
  if symbol=='scene_bind' then return function()
    bind_calls=bind_calls+1
    local stream=assert(io.open(fd_folder..'scene-bind.txt','rb'))
    last_payload=stream:read('*a');stream:close()
    local magic,pid,stamp,count=last_payload:match('^(%S+) (%d+) (%x+) (%d+)\n')
    assert(magic=='FD_SCENE_2' and pid=='9001' and stamp=='abcdef12345678' and count=='23')
    last_slots={}
    for line in last_payload:gmatch('\n(%x+)\n?') do last_slots[#last_slots+1]=tonumber(line,16) end
    -- gmatch's newline consumption differs between Lua versions; split lines.
    last_slots={};local first=true
    for line in last_payload:gmatch('[^\n]+') do
      if first then first=false else last_slots[#last_slots+1]=tonumber(line,16) end
    end
    assert(#last_slots==23)
    for _,i in ipairs({1,2,6,7,11,12,13,14,15,16,17,18,19,20,21,22,23}) do assert(last_slots[i]>0) end
    assert(last_slots[17]==image_class.address)
    assert(last_slots[10]==0)
    assert((fixture_vr and last_slots[8]==0 and last_slots[9]>0) or (not fixture_vr and last_slots[8]>0 and last_slots[9]==0))
    local active=last_slots[3]>0 and last_slots[4]>0 and last_slots[5]>0
    native_ready=active and not fail_bind
    native_error=fail_bind and 'invalid_bind' or (active and (bind_reason or 'ready') or 'idle')
    write_status()
  end end
  if symbol=='scene_refresh' then return function()
    refresh_calls=refresh_calls+1
    refresh_times[#refresh_times+1]=now
    assert(native_ready and last_slots[3]>0 and last_slots[4]>0 and last_slots[5]>0)
    if fail_refresh then error('fixture refresh failure') end
    local stream=assert(io.open(fd_folder..'scene-selection.txt','rb'))
    last_selection=stream:read('*a');stream:close()
    local magic,pid,stamp,count=last_selection:match('^(%S+) (%d+) (%x+) (%d+)\n')
    assert(magic=='FD_SCENE_2' and pid=='9001' and stamp=='abcdef12345678')
    count=tonumber(count);assert(count<=2048)
    selection_slots={};selection_triples={};local first=true
    for line in last_selection:gmatch('[^\n]+') do
      if first then first=false else
        local card,lock,mask=line:match('^(%x+) (%x+) (%x+)$');assert(card and lock and mask)
        card,lock,mask=tonumber(card,16),tonumber(lock,16),tonumber(mask,16)
        selection_slots[#selection_slots+1]=card;selection_triples[#selection_triples+1]={card,lock,mask}
      end
    end
    assert(#selection_slots==count)
    for i,p in ipairs(selection_slots) do
      assert(p==card1.address or p==card2.address or (known_cards and known_cards[p]))
      if i>1 then assert(selection_slots[i-1]<p) end
    end
    assert(card1.IsNoOwnCard==0 and card2.IsNoOwnCard==1)
    -- This export deliberately writes no scene-status file.
  end end
  error('Unexpected symbol '..symbol)
end
'''

checks = []

def fixture(**initial):
    temp = tempfile.TemporaryDirectory(prefix='fd-scene-lua-')
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.globals().fd_folder = str(Path(temp.name)).replace('\\', '/') + '/'
    messages = []
    lua.globals().print = messages.append
    lua.execute(MOCK)
    for key, value in initial.items():
        lua.globals()[key] = value
    if initial.get('stale_ready'):
        (Path(temp.name) / 'scene-status.txt').write_text('FD_SCENE_1 7777 1111 1 99 99 ready\n', encoding='ascii')
    lua.execute(MAIN.read_text(encoding='utf-8'), name='@' + lua.globals().fd_folder + 'main.lua')
    return temp, lua, messages

def step(lua, seconds=1):
    lua.globals().now += seconds
    lua.globals().loop_callback()

with_fixture = fixture()
temp, lua, messages = with_fixture
with temp:
    g = lua.globals()
    assert g.bind_calls == 0 and g.loadlib_calls == 4 and len(messages) == 1
    assert (Path(temp.name) / 'scene-status.txt').exists()
    step(lua)
    assert g.loadlib_calls == 4 and g.bind_calls == 1 and g.last_slots[3] == 0
    assert not (Path(temp.name) / 'scene-selection.txt').exists()
    assert not any('candidate bound' in message for message in messages)
    step(lua)
    assert g.last_slots[3] == g.manager.address
    assert g.last_slots[4] == g.camera.address and g.last_slots[5] == g.pawn.address
    assert g.native_ready and any('candidate bound' in message for message in messages)
    assert g.loadlib_calls == 4
    checks.append('Startup prepares trampoline reserve without binding actors; two stable observations activate exactly once')
    initial_queries, initial_statics = g.find_calls, g.static_calls
    for _ in range(20): step(lua)
    assert g.bind_calls == 2 and g.static_calls == initial_statics
    assert g.find_calls == initial_queries
    assert g.refresh_calls == 1 and len(g.selection_slots)==2 and g.selection_writes==1
    assert g.parent_reads==g.child_scans==0
    checks.append('Twenty stable polls perform zero UMG UFunction reads and zero repeated native card refreshes; changed binding still publishes immediately')
    checks.append('Only current-world manager/local pawn/camera bind; defaults and retired worlds excluded; immutable reflection resolves once; unchanged bind writes suppressed')
    g.map_callback()
    previous_refreshes=g.refresh_calls
    assert g.last_slots[3] == g.last_slots[4] == g.last_slots[5] == 0
    assert g.bind_calls == 3
    assert not g.native_ready and g.native_error == 'idle'
    step(lua)
    assert g.last_slots[3] == 0
    assert g.refresh_calls == previous_refreshes
    step(lua)
    assert g.last_slots[3] == g.manager.address and g.bind_calls == 4
    assert g.loadlib_calls == 4 and g.refresh_calls == previous_refreshes+1
    checks.append('Map lifecycle clears all actors into idle, waits for stable scene, and rebinds without reloading helper')
    g.manager.alive = False
    step(lua)
    assert g.last_slots[3] == 0
    g.manager.alive = True
    step(lua, 2)
    assert g.last_slots[3] == 0
    step(lua)
    assert g.last_slots[3] == g.manager.address
    checks.append('Invalid cached actors clear binding and recover without calling AS input/Tick functions')
    g.pawn.world = g.world2
    step(lua)
    assert g.last_slots[3] == g.last_slots[4] == g.last_slots[5] == 0
    g.pawn.world = g.world1
    step(lua)
    assert g.last_slots[3] == 0
    step(lua)
    assert g.last_slots[3] == g.manager.address
    checks.append('Pawn/camera world mismatch disables actor binding before rebinding')
    g.delay_queue = True
    step(lua);queued = g.queued
    step(lua)
    assert g.queued == queued
    g.delay_queue = False
    g.pending_callback()
    checks.append('Pending game thread work coalesces into one observer')

for phase in ('empty', 'ambiguous', 'engine_error'):
    temp, lua, messages = fixture(phase=phase)
    with temp:
        step(lua)
        assert lua.globals().last_slots[3] == 0 and lua.globals().loadlib_calls == 4
        assert not any('candidate bound' in message for message in messages)
        lua.globals().phase = 'active'
        lua.globals().map_callback()
        step(lua, 2)
        assert lua.globals().last_slots[3] == 0
        step(lua)
        assert lua.globals().last_slots[3] == lua.globals().manager.address
        checks.append(f'{phase}: ambiguous/unavailable scene remains inactive and recovers')

temp, lua, messages = fixture(phase='missing_static')
with temp:
    step(lua)
    assert lua.globals().bind_calls == 0
    lua.globals().phase = 'active'
    step(lua)
    assert lua.globals().last_slots[3] == 0
    step(lua)
    assert lua.globals().last_slots[3] == lua.globals().manager.address
    checks.append('Late reflection availability retries without registering a nil/Func=0 hook')

temp, lua, messages = fixture(fail_bind=True)
with temp:
    step(lua)
    step(lua)
    assert not any('candidate bound' in message for message in messages)
    lua.globals().fail_bind = False
    step(lua)
    assert lua.globals().native_ready
    checks.append('Native rejection never claims activation; complete bind retried next observer')

for options in ({'unsupported': True}, {'native_error': 'unsupported_ue4ss'}, {'fail_native': True}):
    temp, lua, messages = fixture(**options)
    with temp:
        assert lua.globals().bind_calls == 0 and any('DISABLED' in message for message in messages)
        loads=lua.globals().loadlib_calls
        step(lua);step(lua)
        assert lua.globals().bind_calls == 0 and lua.globals().loadlib_calls == loads
        checks.append(f'Initialization failure {options}: observer remains disabled')

for options in ({'stale_ready': True, 'fail_status_write': True},
                {'stale_ready': True, 'fail_status_remove': True}):
    temp, lua, messages = fixture(**options)
    with temp:
        assert lua.globals().bind_calls == 0 and any('DISABLED' in message for message in messages)
        step(lua);step(lua)
        assert lua.globals().bind_calls == 0
        assert not any('candidate bound' in message for message in messages)
        checks.append(f'Stale ready status {options}: native I/O failure cannot satisfy initialization')

temp, lua, messages = fixture()
with temp:
    step(lua);step(lua)
    assert lua.globals().native_ready
    lua.globals().fail_status_write = True
    lua.globals().map_callback()
    assert lua.globals().last_slots[3] == 0
    step(lua);step(lua)
    assert 'native status missing' in messages[-1]
    assert 'candidate bound' not in messages[-1]
    checks.append('Previously ready session rejects bind response when native cannot generate fresh status')

temp, lua, messages = fixture()
with temp:
    step(lua);step(lua)
    lua.globals().process_changed = True
    for _ in range(3): step(lua)
    assert lua.globals().last_slots[3] == lua.globals().last_slots[4] == lua.globals().last_slots[5] == 0
    binds = lua.globals().bind_calls
    step(lua)
    assert lua.globals().bind_calls == binds
    assert any('DISABLED' in message and 'identity changed' in message for message in messages)
    checks.append('Probe identity mismatch clears actor slots and permanently stops the observer')

temp, lua, messages = fixture(phase='empty')
with temp:
    for _ in range(20): step(lua)
    assert lua.globals().loadlib_calls == 4 and lua.globals().last_slots[3] == 0
    lua.globals().phase='active'
    step(lua,2)
    assert lua.globals().last_slots[3] == 0
    lua.globals().instance.world=None
    for _ in range(5): step(lua)
    assert lua.globals().last_slots[3] == 0
    assert not any('candidate bound' in message for message in messages)
    checks.append('Login/empty actor phase and a one-frame preview followed by world loss remain idle without binding actors')

for actor_name in ('pawn', 'camera'):
    temp, lua, messages = fixture()
    with temp:
        actor=lua.globals()[actor_name]
        actor.alive=False
        for _ in range(10): step(lua)
        assert lua.globals().last_slots[3] == 0
        actor.alive=True
        step(lua)
        assert lua.globals().last_slots[3] == 0
        step(lua)
        assert lua.globals().native_ready
        checks.append(f'Absent/invalid local {actor_name} keeps actor slots idle until two complete valid observations')

temp, lua, messages = fixture(selection_empty=True)
with temp:
    step(lua);step(lua)
    assert lua.globals().refresh_calls == 1 and len(lua.globals().selection_slots)==0
    assert not any('panel observer submitted' in message for message in messages)
    lua.globals().selection_empty=False
    lua.globals().card_created()
    step(lua,2)
    assert lua.globals().refresh_calls == 2 and len(lua.globals().selection_slots)==2
    lua.globals().card1.world=lua.globals().world2
    step(lua)
    assert lua.globals().refresh_calls == 3 and len(lua.globals().selection_slots)==1
    assert sum('panel observer submitted' in message for message in messages)==1
    checks.append('Late panel widgets and changed world membership refresh only changed lists; panel submission log appears once')

temp, lua, messages = fixture(selection_nil=True)
with temp:
    step(lua);step(lua)
    assert lua.globals().refresh_calls == 1 and len(lua.globals().selection_slots)==0
    before=lua.globals().find_calls
    for _ in range(20):step(lua)
    assert lua.globals().refresh_calls == 1
    assert lua.globals().find_calls-before <= 10
    lua.globals().selection_nil=False
    lua.globals().card_created()
    step(lua,2)
    assert len(lua.globals().selection_slots)==2
    checks.append('UE4SS nil card result cached until card construction; unchanged empty list is exported once; late panel cards still discovered')

temp, lua, messages = fixture(notification_unavailable=True,selection_nil=True)
with temp:
    step(lua);step(lua)
    before=lua.globals().find_calls
    for _ in range(20):step(lua)
    assert lua.globals().find_calls-before == 10,(lua.globals().find_calls-before,messages)
    lua.globals().selection_nil=False
    step(lua,2)
    assert len(lua.globals().selection_slots)==2
    checks.append('Unavailable construction notification retains two-second discovery and recovers late cards without relying on events')

temp, lua, messages = fixture()
with temp:
    step(lua);step(lua)
    g=lua.globals();before=g.find_calls
    for _ in range(20):step(lua)
    assert g.find_calls==before
    g.card_created();g.card_created();g.card_created()
    step(lua);assert g.find_calls==before+1
    assert g.refresh_calls==2
    g.card1.alive=False
    step(lua);assert g.find_calls==before+2
    assert len(g.selection_slots)==1
    g.card1.alive=True;g.card_created();step(lua)
    assert len(g.selection_slots)==2
    checks.append('Stable experiment performs no global discovery; construction bursts coalesce and renew native identities even with reused pointer payload; dead and later recreated cards recover')

for options in ({'selection_large': True}, {'selection_query_error': True}):
    temp, lua, messages = fixture(**options)
    with temp:
        step(lua);step(lua)
        assert lua.globals().native_ready and lua.globals().refresh_calls == 0
        assert not (Path(temp.name) / 'scene-selection.txt').exists()
        assert 'panel observation waiting' in messages[-1]
        before=len(messages)
        step(lua)
        assert len(messages)==before
        checks.append(f'Unknown/oversized selection {options} publishes no native list and does not repeat unchanged error logs')

temp, lua, messages = fixture(fail_refresh=True)
with temp:
    step(lua);step(lua)
    assert lua.globals().refresh_calls == 1 and lua.globals().native_ready
    assert 'native selection refresh failed' in messages[-1]
    assert (Path(temp.name)/'scene-status.txt').exists()
    lua.globals().fail_refresh=False
    step(lua)
    assert lua.globals().refresh_calls == 1
    assert 'native selection refresh failed' in messages[-1]
    step(lua)
    assert lua.globals().refresh_calls == 2 and len(lua.globals().selection_slots)==2
    assert lua.globals().selection_writes == 1
    checks.append('Selection export failure retries and never uses status(refresh); only scene init/bind/probe generate responses')

temp, lua, messages = fixture()
with temp:
    step(lua);step(lua)
    assert lua.globals().refresh_calls == lua.globals().selection_writes == 1
    lua.globals().instance.world=None
    for _ in range(10): step(lua)
    assert lua.globals().refresh_calls == lua.globals().selection_writes == 1
    assert not lua.globals().native_ready
    lua.globals().instance.world=lua.globals().world1
    step(lua)
    assert lua.globals().refresh_calls == 1
    step(lua)
    assert lua.globals().refresh_calls == lua.globals().selection_writes == 2
    assert lua.globals().loadlib_calls==4
    checks.append('Ten idle ticks never refresh or rewrite selection; stable recovery refreshes once without reloading helper')

def triple(lua, card):
    for row in lua.globals().selection_triples.values():
        if row[1] == card.address:
            return row[1], row[2], row[3]
    raise AssertionError('Card absent from selection triples')


temp, lua, messages = fixture()
with temp:
    step(lua);step(lua)
    g=lua.globals()
    assert len(g.last_slots)==23
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    assert triple(lua,g.card2)==(g.card2.address,g.lock2.address,g.mask2.address)
    assert g.card2.IsNoOwnCard==1
    scans=g.child_scans
    step(lua)
    assert g.child_scans==scans and g.refresh_calls==1 and g.selection_writes==1
    step(lua)
    assert g.child_scans==scans and g.refresh_calls==1 and g.selection_writes==1
    assert g.parent_reads==0 and g.slot_reads>0
    checks.append('FD_SCENE_2 binds20 and exact image triples; reflected slots validate child membership without dispatching any UMG UFunction')

for corruption in ('wrong_name','wrong_class','wrong_panel_class','wrong_parent','wrong_card_field','incomplete','duplicate','oversized','getter_error'):
    temp,lua,messages=fixture()
    with temp:
        mutation={
            'wrong_name': "mask1.name='Image card1.LockGroup.NotOpen'",
            'wrong_class': 'mask1.class=other_class',
            'wrong_panel_class': 'group1.class=other_class',
            'wrong_parent': 'mask1.parent=group2',
            'wrong_card_field': 'card1.img_Lock=lock2',
            'incomplete': 'group1.children={lock1,hint1}',
            'duplicate': 'group1.children={lock1,mask1,mask1}',
            'oversized': 'group1.children={};for i=1,65 do group1.children[i]=hint1 end',
            'getter_error': 'group1.children=nil',
        }[corruption]
        lua.execute(mutation)
        step(lua);step(lua)
        g=lua.globals()
        assert g.native_ready and triple(lua,g.card1)==(g.card1.address,0,0)
        assert triple(lua,g.card2)==(g.card2.address,g.lock2.address,g.mask2.address)
        assert g.card2.IsNoOwnCard==1
        assert g.child_scans==g.parent_reads==0
        checks.append(f'Unsafe/incomplete visual binding {corruption} submits card,0,0 and preserves functional selection and other card')

temp,lua,messages=fixture()
with temp:
    step(lua);step(lua)
    g=lua.globals()
    g.mask1.parent=g.group2
    step(lua)
    assert triple(lua,g.card1)==(g.card1.address,0,0)
    assert g.refresh_calls==2 and g.selection_writes==2
    g.mask1.parent=g.group1
    step(lua)
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    assert g.refresh_calls==3 and g.selection_writes==3
    g.mask1.alive=False
    step(lua)
    assert triple(lua,g.card1)==(g.card1.address,0,0)
    g.mask1.alive=True
    step(lua)
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    checks.append('Cached children that reparent or become invalid immediately publish zero visual pointers; verified recovery republishes triples')

temp,lua,messages=fixture()
with temp:
    lua.execute('group1.children={lock1,hint1}')
    step(lua);step(lua)
    g=lua.globals()
    assert triple(lua,g.card1)==(g.card1.address,0,0)
    lua.execute('group1.children={mask1,lock1,hint1}')
    step(lua,2)
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    lua.globals().map_callback()
    reads=g.slot_reads
    step(lua)
    assert not g.native_ready
    step(lua)
    assert g.slot_reads>reads and g.loadlib_calls==4
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    checks.append('Late mask discovery completes visual publication; map reset clears child cache and requires two stable observations without helper reload')

temp,lua,messages=fixture()
with temp:
    step(lua);step(lua)
    g=lua.globals();previous_mask=g.mask1.address
    g.replace_mask();step(lua)
    assert g.mask1.address!=previous_mask
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    assert g.refresh_calls==2 and g.selection_writes==2
    step(lua)
    assert g.refresh_calls==2 and g.parent_reads==g.child_scans==0
    checks.append('Same-size panel child replacement publishes new mask immediately; unchanged replacement never repeats native refresh')

temp,lua,messages=fixture()
with temp:
    step(lua);step(lua)
    g=lua.globals()
    g.mask1.Slot.Content=g.lock1
    step(lua)
    assert triple(lua,g.card1)==(g.card1.address,0,0)
    assert triple(lua,g.card2)==(g.card2.address,g.lock2.address,g.mask2.address)
    g.mask1.Slot.Content=g.mask1
    step(lua)
    assert triple(lua,g.card1)==(g.card1.address,g.lock1.address,g.mask1.address)
    checks.append('Inconsistent slot/content back-reference fails closed for visuals and recovers without affecting selection or another card')

workloads=[]
for count in (20,100):
    temp,lua,messages=fixture()
    with temp:
        lua.globals().add_dense_cards(count)
        step(lua);step(lua)
        g=lua.globals();initial_slot_reads=g.slot_reads
        assert initial_slot_reads==count
        start_reads=g.world_reads;start_queries=g.find_calls
        for _ in range(25):
            reads=g.slot_reads
            step(lua)
            assert g.slot_reads-reads==4
        assert g.world_reads-start_reads==100
        assert g.find_calls==start_queries and g.refresh_calls==1 and g.selection_writes==1
        # Dirty card near the tail is visited in a bounded round-robin cycle.
        tail=g.dense_cards[count]
        tail.img_Lock.parent=g.group1
        for _ in range((count+3)//4):step(lua)
        assert triple(lua,tail)==(tail.address,0,0)
        tail.img_Lock.parent=tail.LockGroup
        for _ in range((count+3)//4):step(lua)
        assert triple(lua,tail)[1]==tail.img_Lock.address
        workloads.append({'cards':count,'steady_ticks':25,'slot_checks':100,'world_checks':100,'global_queries':0,'unchanged_native_refreshes':0,'initial_slot_checks':initial_slot_reads})
checks.append('20 and 100 card catalogues both perform exactly four slot/world checks per stable tick; unchanged payload never republishes; tail corruption/recovery completes within bounded cycle')

for is_vr in (False, True):
    temp, lua, _ = fixture(fixture_vr=is_vr)
    with temp:
        step(lua);step(lua)
        assert lua.globals().native_ready
checks.append('Desktop and VR bind only their own named deployment event; the other mode has zero input slots')

temp, lua, messages = fixture(bind_reason='ready_placement_retry')
with temp:
    step(lua);step(lua)
    g = lua.globals()
    assert g.native_ready and g.refresh_calls == 1
    assert any('retrying placement hook' in message for message in messages)
    binds_before = g.bind_calls
    step(lua, 1)
    assert g.bind_calls == binds_before # 2-second retry pacing
    g.bind_reason = 'ready'
    step(lua, 1)
    assert g.bind_calls == binds_before + 1
    assert any('candidate bound' in message for message in messages)
    binds_after = g.bind_calls
    for _ in range(5): step(lua)
    assert g.bind_calls == binds_after
checks.append('Transient ready_placement_retry retries scene_bind on a 2-second pace and stops retrying once placement recovers')

temp, lua, messages = fixture(bind_reason='ready_confirmation_unavailable')
with temp:
    step(lua);step(lua)
    g = lua.globals()
    assert g.native_ready and any('placement hook unavailable' in message for message in messages)
    assert not any('verified private script layout' in message for message in messages)
    binds_before = g.bind_calls
    for _ in range(5): step(lua)
    assert g.bind_calls == binds_before
checks.append('Permanent ready_confirmation_unavailable stops retrying and reports hook unavailability distinctly from script layout')

result = {'passed': True, 'game_used': False, 'native_status_simulated': True, 'checks': checks,'scan_workloads':workloads}
(ROOT / 'scene-lua-verification.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
print(f'Passed {len(checks)} actual Lua observer checks; no game process used')
