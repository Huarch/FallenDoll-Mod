"""Actual-Lua Grip replacement verification. No game process or XR hardware access."""
import hashlib
import json
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / 'fd_firstperson_stabilizer/Scripts'
REPORT = ROOT / 'grip-controls-verification.json'

FIXTURE = r'''
local f={values={},logs={},moves={},clenches={},contexts={},maps={},objects={},adds=0,removes=0,
    reads=0,samples=0,serial=20,fail=nil}
local function object(props)
    f.serial=f.serial+1;local o=props or {};o.address=f.serial;o.valid=true
    function o:IsValid()return self.valid end
    function o:GetAddress()return self.address end
    f.objects[#f.objects+1]=o;return o
end
f.pc=object({GetInputAnalogKeyState=function(_,k)
    f.reads=f.reads+1
    local name=k.KeyName:ToString()
    if f.forbidden_key==name then error('unused hand raw input must never be read')end
    return f.values[name] or 0
end})
function f.name(value)return {text=value,ToString=function(self)return self.text end}end
FName=setmetatable({},{__call=function(_,value)return f.name(value)end})
f.subsystem=object({
    AddMappingContext=function(_,c,priority,opts)
        assert(priority==20000,'unexpected mapping priority')
        assert(opts.bForceImmediately==true,'mapping rebuild must be immediate')
        assert(opts.bNotifyUserSettings==false,'candidate must not change persisted input settings')
        f.contexts[c.address]=true;f.adds=f.adds+1
        if f.fail=='after_add' then error('fixture failure after engine-side add')end
    end,
    RemoveMappingContext=function(_,c)
        f.contexts[c.address]=nil;f.removes=f.removes+1
    end,
    HasMappingContext=function(_,c)return f.contexts[c.address]==true end,
})
f.interface_calls={AddMappingContext=0,RemoveMappingContext=0,HasMappingContext=0}
local interface={}
for name in pairs(f.interface_calls)do
 interface[name]=f.subsystem[name]
 f.subsystem[name]=object({kind='TrivialObject'})
end
local found={}
local known={
    ['/Script/EnhancedInput.InputMappingContext']=true,
    ['/Script/EnhancedInput.InputAction']=true,
    ['/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem']=true,
    ['/Script/Engine.Default__SubsystemBlueprintLibrary']=true,
    ['/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController']=true,
    ['/Script/EnhancedInput.InputMappingContext:MapKey']=true,
    ['/Script/EnhancedInput.EnhancedInputSubsystemInterface:AddMappingContext']=true,
    ['/Script/EnhancedInput.EnhancedInputSubsystemInterface:RemoveMappingContext']=true,
    ['/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext']=true,
}
function StaticFindObject(path)
    assert(known[path],'unknown reflection path: '..path)
    if path==f.missing_interface then return nil end
    if f.fail=='missing_reflection' and path=='/Script/EnhancedInput.InputAction' then return nil end
    if not found[path] then
        local o=object({path=path})
        if path:find(':GetLocalPlayerSubSystemFromPlayerController',1,true)then
            setmetatable(o,{__call=function(_,_,pc)
                assert(pc.address==f.pc.address,'wrong local player');return f.subsystem
            end})
        end
        local name=path:match('^/Script/EnhancedInput%.EnhancedInputSubsystemInterface:(.+)$')
        if interface[name]then setmetatable(o,{__call=function(_,owner,...)
            assert(owner==f.subsystem,'interface UFunction must receive exact local subsystem')
            f.interface_calls[name]=f.interface_calls[name]+1;return interface[name](owner,...)
        end})end
        found[path]=o
    end
    return found[path]
end
function StaticConstructObject(class,outer)
    if f.fail=='construct' then return nil end
    local o=object({class=class.path,outer=outer})
    if class.path=='/Script/EnhancedInput.InputAction' then o.Triggers={} end
    if class.path=='/Script/EnhancedInput.InputMappingContext' then
        function o:MapKey(action,k)
            if f.fail=='map_key' then error('fixture mapping failure')end
            f.maps[#f.maps+1]={action=action,key=k.KeyName:ToString(),context=self}
            return {Action=action,Key=k}
        end
    end
    if class.path=='/Script/EnhancedInput.InputAction' and f.fail=='consume_write' then
        setmetatable(o,{__newindex=function(self,key,v)
            if key=='bConsumeInput' then rawset(self,key,false)else rawset(self,key,v)end
        end})
    end
    return o
end
local MATH=assert(load(MATH_SOURCE))()
local MODULE=assert(load(GRIP_SOURCE))()
f.math=MATH
f.pose=MATH.identity();f.parent=MATH.identity();f.eye={X=0,Y=0,Z=160}
f.positions={Left={X=0,Y=0,Z=100},Right={X=10,Y=0,Z=100}}
f.tracked={Left=true,Right=true}
f.ctx={pc=f.pc,pawn=object(),grip_identity='world:pc:pawn',grip_mode='free',
    menu_open=false,grip_allowed=true,grip_gain=1,tracking=true}
f.ctx.grip_sample=function(hand)
    if f.forbidden_hand==hand then error('unused hand pose/tracking must never be sampled')end
    f.samples=f.samples+1
    return {position=f.positions[hand],parent=f.parent,pawn=f.pose,eye=f.eye,tracked=f.tracked[hand]}
end
f.ctx.grip_move=function(old,proposed)
    local oldcopy=MATH.vec(old);local proposedcopy=MATH.vec(proposed)
    f.moves[#f.moves+1]={old=oldcopy,proposed=proposedcopy}
    if f.fail=='move' then error('fixture collision/write failure')end
    local actual=f.collision and f.collision(oldcopy,proposedcopy) or proposedcopy
    actual=MATH.vec(actual)
    local d={X=actual.X-f.pose.Translation.X,Y=actual.Y-f.pose.Translation.Y,Z=actual.Z-f.pose.Translation.Z}
    f.pose.Translation=MATH.vec(actual)
    for _,key in ipairs({'X','Y','Z'})do
        f.parent.Translation[key]=f.parent.Translation[key]+d[key]
        f.eye[key]=f.eye[key]+d[key]
    end
    return actual
end
f.ctx.grip_clench=function(left,right)f.clenches[#f.clenches+1]={Left=left,Right=right}end
function f.down(hand,value)f.values['OculusTouch_'..hand..'_Grip_Axis']=value end
function f.new(options)
    f.options={grip_controls=options or {enabled=true,profile='touch',mapping_priority=20000,
        experimental_native_mapping=true,press_threshold=0.8,release_threshold=0.25,max_step_cm=25},gesture={enabled=false}}
    f.mod=MODULE.open(MATH,f.options,function(msg)f.logs[#f.logs+1]=msg end)
    return f.mod
end
function f.tick()return f.mod.tick(f.ctx)end
function f.start(hand)
    f.tick();f.down(hand,1);return f.tick()
end
function f.reason()return f.mod.readiness().reason end
function f.expect_reason(expected)assert(f.reason()==expected,'reason '..tostring(f.reason())..' != '..expected)end
function f.approx(a,b)assert(math.abs(a-b)<0.000001,tostring(a)..' != '..tostring(b))end
function f.move(hand,x,y,z)
    f.positions[hand]={X=x,Y=y,Z=z};return f.tick()
end
f.new()
return f
'''

CASES = [
('Shared experiment consumer defers without poisoning later preparation', r'''
local available=false;local creates=0;local closes=0;local reads=f.reads
f.new({enabled=true,profile='touch',experimental_native_mapping=true,press_threshold=0.8,
 release_threshold=0.25,max_step_cm=25,
 consumer_available=function(ctx)assert(ctx==f.ctx);return available end,
 consumer_factory=function(pc,profile)
  creates=creates+1;assert(pc==f.pc and profile=='touch')
  return {profile='touch',prepared=true,ready=function()return true end,close=function()closes=closes+1 end}
 end})
for i=1,8 do assert(not f.tick().moved)end
assert(creates==0 and f.reads==reads and not f.mod.readiness().consumer_ready)
f.expect_reason('waiting for the shared experiment Grip consumer')
available=true;f.tick()
assert(creates==1 and f.mod.readiness().consumer_ready and f.reads>reads)
f.tick();assert(creates==1)
f.mod.discard();assert(closes==1)
return 'Inactive native passthrough does not set the one-shot failure latch; first deployed experiment binds exactly once.'
'''),
('Specific adapter view block reason is surfaced once and no translation occurs', r'''
f.ctx.grip_allowed=false;f.ctx.view_movement_reason='current ViewTarget is not the local VRPawn'
f.tick();f.expect_reason('Grip movement gate is not ready: current ViewTarget is not the local VRPawn; release both Grips')
local logs=#f.logs;f.down('Right',1)
for i=1,10 do assert(not f.tick().moved)end
assert(#f.logs==logs and #f.moves==0 and not f.mod.readiness().grabbing)
return 'Adapter reason appears in the deduplicated Grip wait log; held Grip never moves through a failed view-only permission.'
'''),
('Reflected interface functions work despite TrivialObject members and missing entrypoints fail closed', r'''
f.tick();assert(f.adds==1 and f.mod.readiness().consumer_ready)
f.tick();f.mod.discard()
assert(f.interface_calls.AddMappingContext==1 and f.interface_calls.RemoveMappingContext==1)
assert(f.interface_calls.HasMappingContext>1 and next(f.contexts)==nil)
for _,name in ipairs({'AddMappingContext','RemoveMappingContext','HasMappingContext'})do
 f.missing_interface='/Script/EnhancedInput.EnhancedInputSubsystemInterface:'..name
 f.new();local adds,reads,maps=f.adds,f.reads,#f.maps;local result=f.tick()
 assert(result.error and f.adds==adds and f.reads==reads and #f.maps==maps)
 assert(not f.mod.readiness().consumer_ready);f.mod.discard()
end
return 'All native fixtures expose noncallable interface members; callable reflected UFunctions validate exact subsystem receiver, query/readiness/cleanup, and reject missing APIs before mapping or polling.'
'''),
('Callable FName and function constructors work; invalid results fail before input mutation', r'''
local saved=FName
FName=function(value)return f.name(value)end
f.tick();assert(f.adds==1 and f.mod.readiness().consumer_ready and f.reads>0)
f.mod.discard()
FName=setmetatable({},{__call=function(_,value)return f.name(value:lower())end})
f.new();f.tick();assert(f.adds==2 and f.mod.readiness().consumer_ready)
f.mod.discard()
local rejected={
 function()FName=nil end,function()FName={} end,
 function()FName=function()return nil end end,function()FName=function()return false end end,
 function()FName=function(value)return value end end,function()FName=function()return {} end end,
 function()FName=function()return {ToString=function()return 'WrongName' end}end end,
 function()FName=function()error('constructor failed')end end,
}
for _,set in ipairs(rejected)do
 set();f.new();local adds,reads,moves,clenches=f.adds,f.reads,#f.moves,#f.clenches
 local result=f.tick();f.down('Right',1);f.tick();f.down('Right',0)
 assert(result.error and not f.mod.readiness().consumer_ready)
 assert(f.adds==adds and f.reads==reads and #f.moves==moves and #f.clenches==clenches)
 f.mod.discard()
end
FName=saved
return 'Actual callable-table defaults, ordinary functions, case-insensitive Name objects; nil/plain-table/invalid results never install mappings, poll input, move or clench.'
'''),
('Native construction reserves only the two Grip axes and leaves other keys untouched', r'''
f.tick();assert(f.adds==1 and #f.maps==2)
local expected={OculusTouch_Left_Grip_Axis=true,OculusTouch_Right_Grip_Axis=true}
for _,m in ipairs(f.maps)do
    assert(expected[m.key]);expected[m.key]=nil
    assert(m.action.ValueType==1 and m.action.bConsumeInput==true)
    assert(not m.action.Triggers or #m.action.Triggers==0,'consumer must be unconditional, without chord/threshold triggers')
end
assert(next(expected)==nil and f.mod.readiness().consumer_ready)
local reads,samples,clenches=f.reads,f.samples,#f.clenches
f.maps[1].action.bConsumeInput=false;f.down('Left',1);f.tick()
assert(not f.mod.readiness().consumer_ready and f.reads==reads and f.samples==samples and #f.clenches==clenches)
f.expect_reason('consumer lost readiness; release both Grips before recovery')
return 'One transient context and two unconditional Axis1D consuming Grip actions only; corrupted consumption stops polling before sample/clench/write.'
'''),
('Construction and mapping failures remain inactive before raw polling', r'''
for _,fail in ipairs({'missing_reflection','construct','map_key','consume_write'})do
    f.mod.discard();f.fail=fail;f.new();local reads=f.reads;local samples=f.samples
    f.tick();assert(f.reads==reads and f.samples==samples and next(f.contexts)==nil)
    assert(not f.mod.readiness().consumer_ready and type(f.reason())=='string')
    f.tick();f.expect_reason('consumer preparation failed; no repeated construction in this lifecycle')
end
return 'Missing class, nil constructor, MapKey exception, and rejected consuming bool each fail closed.'
'''),
('Engine-side partial add is rolled back without touching another context', r'''
f.contexts[9999]=true;f.fail='after_add';f.tick()
assert(f.removes==1 and f.contexts[9999] and f.reads==0)
local n=0;for _ in pairs(f.contexts)do n=n+1 end;assert(n==1)
assert(not f.mod.readiness().consumer_ready)
return 'A throw after engine-side Add removes only the candidate; preexisting context survives.'
'''),
('Persistent context survives free-to-POV changes and repeated idle ticks', r'''
f.tick();local adds=f.adds
for _=1,20 do f.tick()end
f.ctx.grip_mode='pov:target1:scene1';f.tick();f.ctx.grip_mode='free';f.tick()
assert(f.adds==adds and f.removes==0 and f.mod.readiness().consumer_ready)
return 'No repeated AddMappingContext and no mapping churn across the same local identity.'
'''),
('Initially held grips cannot start until both controls fully release', r'''
f.down('Left',1);f.down('Right',1);f.tick();assert(not f.mod.readiness().grabbing)
f.expect_reason('waiting for all Grips to release')
f.down('Left',0);f.tick();assert(not f.mod.readiness().armed)
f.down('Left',1);f.tick();assert(not f.mod.readiness().grabbing)
f.down('Left',0);f.down('Right',0);f.tick();assert(f.mod.readiness().armed)
f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing and f.mod.readiness().hand=='Left')
return 'Both-hand release gate excludes held input on activation.'
'''),
('Relative XYZ movement translates with gain and never rotates the Pawn', r'''
f.ctx.grip_gain=2;f.start('Left');f.move('Left',2,3,104)
f.approx(f.pose.Translation.X,-4);f.approx(f.pose.Translation.Y,-6);f.approx(f.pose.Translation.Z,-8)
assert(f.pose.Rotation.X==0 and f.pose.Rotation.Y==0 and f.pose.Rotation.Z==0 and f.pose.Rotation.W==1)
return 'Independent X/Y/Z deltas, including height, apply negative gain without a rotation write.'
'''),
('Moving the Pawn and tracking parent produces no world-delta feedback', r'''
f.start('Left');f.move('Left',3,0,100);f.approx(f.pose.Translation.X,-3)
local n=#f.moves
for _=1,10 do f.tick()end
f.approx(f.pose.Translation.X,-3);assert(#f.moves==n)
return 'Ten stationary relative samples after parent/Pawn movement do not cause additional displacement.'
'''),
('Parent rotation transforms local movement into the correct world direction', r'''
f.parent.Rotation=f.math.yaw(90);f.pose.Rotation=f.math.yaw(90)
f.start('Left');f.move('Left',2,0,100)
f.approx(f.pose.Translation.X,0);f.approx(f.pose.Translation.Y,-2)
f.approx(f.math.yaw_degrees(f.pose.Rotation),90)
return 'Local X under 90-degree parent yaw becomes world Y while Pawn heading is preserved.'
'''),
('Second hand cannot end or steal the first hand drag', r'''
f.start('Left');f.down('Right',1);f.tick();assert(f.mod.readiness().hand=='Left')
f.down('Right',0);f.tick();assert(f.mod.readiness().grabbing and f.mod.readiness().hand=='Left')
f.move('Left',2,0,100);f.approx(f.pose.Translation.X,-2)
f.down('Right',1);f.tick();f.down('Left',0);f.tick();assert(not f.mod.readiness().grabbing)
f.tick();assert(not f.mod.readiness().grabbing,'held second hand must not automatically take over')
f.down('Right',0);f.tick();f.down('Right',1);f.tick();assert(f.mod.readiness().hand=='Right')
f.down('Right',0.6);f.tick();assert(f.mod.readiness().grabbing,'held Grip hysteresis must remain down above release threshold')
f.down('Right',0.25);f.tick();assert(not f.mod.readiness().grabbing and f.mod.readiness().armed)
return 'Non-owner release leaves owner intact; held second hand requires release before takeover; 0.6 retains owner and 0.25 releases with hysteresis.'
'''),
('Menu and unknown permission states stop movement and require release', r'''
f.start('Left');f.ctx.menu_open=true;f.tick();assert(not f.mod.readiness().grabbing)
f.expect_reason('menu open; release both Grips after menu closes')
f.ctx.menu_open=false;f.tick();assert(not f.mod.readiness().grabbing)
f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
for _,field in ipairs({'menu_open','grip_allowed'})do
    local old=f.ctx[field];f.ctx[field]=nil;local n=#f.moves;f.tick()
    assert(not f.mod.readiness().grabbing and #f.moves==n)
    f.expect_reason(field=='menu_open' and 'unknown menu gate; release both Grips'
        or 'Grip movement gate is not ready; release both Grips')
    f.ctx[field]=old;f.tick();assert(not f.mod.readiness().grabbing)
end
return 'Opened menu and unknown menu/permission values cannot move, or resume with held Grip.'
'''),
('Mode, participant, and scene changes rearm only after release', r'''
f.start('Left');local adds=f.adds
for _,mode in ipairs({'pov:participant1:scene1','pov:participant2:scene1','pov:participant2:scene2','free'})do
    f.ctx.grip_mode=mode;f.tick();assert(not f.mod.readiness().grabbing)
    f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
end
assert(f.adds==adds and f.removes==0)
return 'Each mode identity change ends drag without rebuilding the input context.'
'''),
('Tracking loss stops the owner and recovering tracking does not resume held input', r'''
f.start('Left');f.tracked.Left=false;f.tick();assert(not f.mod.readiness().grabbing)
f.expect_reason('owned controller tracking lost; release both Grips')
f.tracked.Left=true;f.tick();assert(not f.mod.readiness().grabbing)
f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
return 'Tracked=false cancels ownership and requires a fresh released-to-pressed transition.'
'''),
('Adapter permission decouples Pawn movement from optional POV eye calibration', r'''
f.ctx.in_pov=true;f.ctx.calibrated=true;f.ctx.tracking_ready=true
for _,field in ipairs({'calibrated','tracking_ready'})do
    f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
    f.ctx[field]=nil;f.positions.Left.X=f.positions.Left.X+1;local n=#f.moves;f.tick()
    assert(f.mod.readiness().grabbing and #f.moves==n+1)
    f.ctx[field]=true
end
f.ctx.tracking=nil;local n=#f.moves;f.tick();assert(not f.mod.readiness().grabbing and #f.moves==n)
return 'Once the adapter approves the owned POV, optional eye calibration flags do not disable Pawn movement; HMD tracking remains strict.'
'''),
('External parent or Pawn changes invalidate the old drag baseline', r'''
for _,kind in ipairs({'parent','parent_translation','parent_scale','pawn'})do
    f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
    local n=#f.moves
    if kind=='parent' then f.parent.Rotation=f.math.yaw(45)
    elseif kind=='parent_translation' then f.parent.Translation.Z=f.parent.Translation.Z+10
    elseif kind=='parent_scale' then f.parent.Scale3D.X=f.parent.Scale3D.X+0.1
    else f.pose.Translation.Y=f.pose.Translation.Y+20 end
    f.tick();assert(not f.mod.readiness().grabbing and #f.moves==n)
    f.expect_reason(kind=='pawn' and 'external Pawn transform change; release both Grips'
        or 'external parent tracking frame change; release both Grips')
    f.tick();assert(not f.mod.readiness().grabbing)
end
return 'Unowned parent rotation/translation/scale and Pawn translation do not become artificial controller deltas.'
'''),
('Oversized step and invalid pose refuse movement rather than clipping or writing NaN', r'''
f.start('Left');f.move('Left',100,0,100);assert(#f.moves==0 and not f.mod.readiness().grabbing)
f.down('Left',0);f.positions.Left={X=0,Y=0,Z=100};f.tick();f.down('Left',1);f.tick()
f.positions.Left={X=0/0,Y=0,Z=100};f.tick();assert(#f.moves==0 and not f.mod.readiness().grabbing)
return '100-cm relative jump exceeds max_step_cm=25; nonfinite Vector is rejected before collision/write callback.'
'''),
('Collision rejection updates the sample without accumulating movement debt', r'''
f.start('Left');f.collision=function(old)return old end
f.move('Left',10,0,100);f.approx(f.pose.Translation.X,0)
f.collision=nil;f.move('Left',11,0,100);f.approx(f.pose.Translation.X,-1)
return 'Blocked 10-cm movement is discarded; subsequent 1-cm controller movement requests only 1 cm.'
'''),
('Collision-adjusted actual position becomes the expected Pawn baseline', r'''
f.start('Left');f.collision=function(old,p)return {X=(old.X+p.X)/2,Y=p.Y,Z=p.Z}end
f.move('Left',4,0,100);f.approx(f.pose.Translation.X,-2)
f.collision=nil;f.move('Left',6,0,100);f.approx(f.pose.Translation.X,-4)
assert(f.mod.readiness().grabbing)
return 'Actual collision-adjusted Pawn location, rather than the requested location, is accepted on the next frame.'
'''),
('Invalid input, gain, and collision result fail closed with a reported error', r'''
f.down('Left',0/0);local r=f.tick();assert(r.error and #f.moves==0 and not f.mod.readiness().grabbing)
f.mod.discard();f.down('Left',0);f.new();f.start('Left');f.ctx.grip_gain=0/0
r=f.move('Left',1,0,100);assert(r.error and #f.moves==0 and not f.mod.readiness().grabbing)
f.mod.discard();f.ctx.grip_gain=1;f.down('Left',0);f.positions.Left={X=0,Y=0,Z=100};f.new();f.start('Left')
f.ctx.grip_move=function()return {X=0/0,Y=0,Z=0}end
r=f.move('Left',1,0,100);assert(r.error and not f.mod.readiness().grabbing)
return 'NaN raw Grip, NaN gain, and invalid actual collision/write return never continue a drag.'
'''),
('LowerClench receives both raw Grip values and clears on release', r'''
f.tick();f.down('Left',0.4);f.down('Right',0.7);f.tick()
local c=f.clenches[#f.clenches];f.approx(c.Left,0.4);f.approx(c.Right,0.7)
f.down('Left',0);f.down('Right',0);f.tick();c=f.clenches[#f.clenches];assert(c.Left==0 and c.Right==0)
return 'Both-hand animation values update independently of the movement owner; release writes zero.'
'''),
('Consumer proof, readiness loss, and incompatible legacy gesture fail closed', r'''
f.options.gesture.enabled=true;f.tick();assert(f.adds==0 and f.reads==0 and not f.mod.readiness().consumer_ready)
f.options.gesture.enabled=false;f.mod.discard()
f.new({enabled=true,profile='touch',consumer_factory=function()
    return {profile='touch',ready=function()return true end,close=function()end}
end});f.tick();assert(not f.mod.readiness().consumer_ready and f.reads==0)
f.mod.discard();f.new();f.tick();local n=#f.moves
for key in pairs(f.contexts)do f.contexts[key]=nil end
f.down('Left',1);f.tick();assert(not f.mod.readiness().grabbing and #f.moves==n)
f.expect_reason('consumer lost readiness; release both Grips before recovery')
return 'Conflicting enabled gesture, unproven external consumer, and disappeared native context each prevent movement.'
'''),
('External consumer seam accepts explicit proof and handles later readiness loss', r'''
local ready=true;local closed=0
f.new({enabled=true,profile='touch',consumer_factory=function(pc,profile)
    assert(pc==f.pc and profile=='touch')
    return {profile='touch',verified=true,build_verified=true,device_verified=true,
        ready=function()return ready end,close=function()closed=closed+1 end}
end})
f.start('Left');assert(f.adds==0 and f.mod.readiness().grabbing)
ready=false;local n=#f.moves;local reads,samples,clenches=f.reads,f.samples,#f.clenches
f.tick();assert(not f.mod.readiness().grabbing and #f.moves==n)
assert(f.reads==reads and f.samples==samples and #f.clenches==clenches)
f.expect_reason('consumer lost readiness; release both Grips before recovery')
assert(closed==0,'uncertain active mapping is retained until explicit discard')
ready=true;f.tick();assert(not f.mod.readiness().grabbing)
f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
f.mod.discard();assert(closed==1);f.mod.discard();assert(closed==1)
return 'Proof flags exercise the accepted factory branch; lost readiness stops polling/movement, retains the consumer, requires release on recovery, and discard closes once. This is not hardware proof.'
'''),
('Local identity change releases the old context and disarms held input', r'''
f.start('Left');local removes=f.removes;local moves=#f.moves
f.ctx.grip_identity='world2:pc:pawn'
f.tick();assert(f.removes==removes+1 and f.adds==2 and not f.mod.readiness().grabbing and #f.moves==moves)
f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().grabbing)
return 'New lifecycle identity removes only the old candidate, constructs a new one, and waits for Grip release.'
'''),
('Reset preserves the consumer while discard releases only owned input context', r'''
f.contexts[9999]=true;f.start('Left');local adds,removes=f.adds,f.removes
f.mod.reset(f.ctx);assert(not f.mod.readiness().grabbing and f.adds==adds and f.removes==removes)
f.tick();assert(not f.mod.readiness().grabbing)
f.mod.discard();assert(f.removes==removes+1 and f.contexts[9999])
f.mod.discard();assert(f.removes==removes+1)
return 'Same-session reset retains mappings and disarms held input; discard is idempotent and does not clear unrelated mappings.'
'''),
('Single right-hand movement never reads or samples an unavailable left controller', r'''
f.options.singlehand={enabled=true}
f.forbidden_key='OculusTouch_Left_Grip_Axis';f.forbidden_hand='Left'
f.tracked.Left=nil;f.positions.Left=nil;f.down('Left',0/0)
local r=f.start('Right');assert(not r.error and r.grabbing and f.mod.readiness().selected_hand=='Right')
r=f.move('Right',12,3,104);assert(not r.error and r.moved)
f.approx(f.pose.Translation.X,-2);f.approx(f.pose.Translation.Y,-3);f.approx(f.pose.Translation.Z,-4)
f.ctx.in_pov=true;f.ctx.calibrated=true;f.ctx.tracking_ready=true;f.ctx.grip_mode='pov:target:scene:Right'
f.tick();assert(not f.mod.readiness().grabbing)
f.down('Right',0);f.tick();f.down('Right',1);f.tick();r=f.move('Right',13,3,105)
assert(not r.error and r.moved and f.mod.readiness().hand=='Right')
return 'Selected Right completes free and POV XYZ movement while unused Left raw access throws, pose is nil, and tracking is unavailable.'
'''),
('Single-hand release latch depends only on the selected Grip', r'''
f.options.singlehand={enabled=true,hand='Right'}
f.down('Left',1);f.down('Right',1);f.tick();assert(not f.mod.readiness().grabbing)
f.expect_reason('waiting for Right Grip to release')
f.down('Right',0.25);f.tick();assert(f.mod.readiness().armed)
f.expect_reason('ready after Right Grip released')
f.down('Right',1);f.tick();assert(f.mod.readiness().hand=='Right')
f.down('Right',0);f.tick();assert(f.mod.readiness().armed and not f.mod.readiness().grabbing)
f.down('Right',1);f.tick();assert(f.mod.readiness().hand=='Right')
return 'Unused Left remains held throughout; only Right must release to arm, stop, and restart.'
'''),
('Selecting Left excludes unavailable Right input and preserves the opposite clench', r'''
f.options.singlehand={enabled=true,hand='Left'}
f.forbidden_key='OculusTouch_Right_Grip_Axis';f.forbidden_hand='Right'
f.tracked.Right=false;f.positions.Right=nil;f.down('Right',1)
local cosmetic={Left=0.2,Right=0.9}
f.ctx.grip_clench=function(left,right)
    assert(right==nil,'unused Right clench must not be changed')
    if left~=nil then cosmetic.Left=left end
end
f.start('Left');f.move('Left',1,2,103)
f.approx(f.pose.Translation.X,-1);f.approx(f.pose.Translation.Y,-2);f.approx(f.pose.Translation.Z,-3)
assert(f.mod.readiness().hand=='Left' and cosmetic.Left==1 and cosmetic.Right==0.9)
f.down('Left',0);f.tick();assert(cosmetic.Left==0 and cosmetic.Right==0.9)
return 'Left choice moves independently of Right and sends nil for Right cosmetic state through press and release.'
'''),
('Right-only cosmetic updates leave Left unchanged through menu and face-action pauses', r'''
f.options.singlehand={enabled=true,hand='Right'}
local cosmetic={Left=0.77,Right=0.66};local n=0
f.ctx.grip_clench=function(left,right)
    assert(left==nil and type(right)=='number');n=n+1;cosmetic.Right=right
end
f.tick();f.down('Right',0.4);f.ctx.menu_open=true;f.tick()
assert(cosmetic.Left==0.77 and cosmetic.Right==0.4)
f.ctx.menu_open=false;f.ctx.singlehand_suppress_grip=true;f.down('Right',1);f.tick()
assert(cosmetic.Left==0.77 and cosmetic.Right==1 and n>=3 and not f.mod.readiness().grabbing)
f.expect_reason('single-hand action active; release Right Grip before recovery')
return 'Unused Left is neither zeroed nor rewritten; selected Right animation still updates while movement is paused.'
'''),
('Face-action suppression ends Grip drag and requires release after the action ends', r'''
f.options.singlehand={enabled=true,hand='Right'}
f.start('Right');f.move('Right',11,0,100);local moves=#f.moves
f.ctx.singlehand_suppress_grip=true;f.move('Right',12,0,100)
assert(not f.mod.readiness().grabbing and #f.moves==moves)
f.expect_reason('single-hand action active; release Right Grip before recovery')
f.ctx.singlehand_suppress_grip=false;f.move('Right',13,0,100)
assert(not f.mod.readiness().grabbing and #f.moves==moves)
f.down('Right',0);f.tick();f.down('Right',1);f.tick();assert(f.mod.readiness().hand=='Right')
f.move('Right',14,0,100);assert(#f.moves==moves+1);f.approx(f.pose.Translation.X,-2)
return 'Held face-button/long-action pause cancels owner; releasing the face action alone never resumes drag or replays paused displacement.'
'''),
('Changing the selected hand disarms without rebuilding either Grip mapping', r'''
f.options.singlehand={enabled=true,hand='Right'}
f.start('Right');f.down('Left',1);local adds,removes=f.adds,f.removes
f.options.singlehand.hand='Left';f.tick();assert(not f.mod.readiness().grabbing)
f.expect_reason('waiting for Left Grip to release')
assert(f.adds==adds and f.removes==removes)
f.down('Left',0);f.tick();f.down('Left',1);f.tick();assert(f.mod.readiness().hand=='Left')
f.options.singlehand.enabled=false;f.tick();assert(not f.mod.readiness().grabbing)
f.expect_reason('waiting for all Grips to release')
f.down('Left',0);f.tick();assert(not f.mod.readiness().armed,'legacy dual mode must still wait for held Right')
f.down('Right',0);f.tick();assert(f.mod.readiness().armed and not f.mod.readiness().singlehand)
return 'Right-to-Left change requires fresh selected release; explicit disabled restores the original both-hand release contract without mapping churn.'
'''),
('Single-hand mode still reserves both native Grips and rolls back only its own context', r'''
f.options.singlehand={enabled=true,hand='Right'};f.tick()
assert(#f.maps==2 and f.maps[1].key=='OculusTouch_Left_Grip_Axis' and f.maps[2].key=='OculusTouch_Right_Grip_Axis')
for _,m in ipairs(f.maps)do assert(m.action.bConsumeInput==true and #m.action.Triggers==0)end
f.contexts[9999]=true;f.mod.discard();assert(f.contexts[9999] and f.removes==1)
f.new();f.options.singlehand={enabled=true,hand='Left'};f.fail='after_add';local reads=f.reads
f.tick();assert(f.contexts[9999] and f.removes==2 and f.reads==reads and not f.mod.readiness().consumer_ready)
local n=0;for _ in pairs(f.contexts)do n=n+1 end;assert(n==1)
return 'Both native Grip keys remain blocked even though only one is read; Left-mode partial Add removes only its candidate and preserves unrelated contexts.'
'''),
('Invalid selected hand fails before constructing mappings or polling either controller', r'''
f.options.singlehand={enabled=true,hand='Unknown'};local r=f.tick()
assert(r.error and f.adds==0 and f.reads==0 and not f.mod.readiness().grabbing)
assert(r.error:find('invalid selected Grip hand',1,true))
return 'Malformed enabled single-hand selection cannot silently choose another controller.'
'''),
('High gain clamps world step cleanly and grip_reanchor resumes drag without jump', r'''
f.options.singlehand={enabled=true,hand='Right'};f.ctx.grip_gain=6
f.new({enabled=true,profile='touch',mapping_priority=20000,experimental_native_mapping=true,
    press_threshold=0.65,release_threshold=0.25,max_step_cm=25,max_hand_jump_cm=30})
f.options.singlehand={enabled=true,hand='Right'}
f.start('Right')
-- 6 cm hand delta * gain 6 = 36 cm world -> clamped to 25 cm instead of aborting drag.
local r=f.move('Right',16,0,100)
assert(not r.error and r.grabbing and r.moved)
f.approx(f.pose.Translation.X,-25)
-- Simulate rotation suppression then seamless re-anchor while Grip stays held.
f.ctx.singlehand_suppress_grip=true;f.tick();assert(not f.mod.readiness().grabbing)
f.ctx.singlehand_suppress_grip=false;f.positions.Right={X=20,Y=0,Z=100}
f.ctx.grip_reanchor=true;local before=#f.moves;local rr=f.tick();f.ctx.grip_reanchor=false
assert(rr.grabbing and not rr.moved and #f.moves==before)
f.move('Right',21,0,100);f.approx(f.pose.Translation.X,-31)
return 'High-gain world delta clamps to max_step_cm while tracking teleports still abort; grip_reanchor resumes cleanly.'
'''),
]

def main():
    sources = {name: (SCRIPTS/name).read_bytes() for name in ('grip_controls.lua', 'math3d.lua')}
    checks = []
    for name, code in CASES:
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.globals().GRIP_SOURCE = sources['grip_controls.lua'].decode('utf-8')
        lua.globals().MATH_SOURCE = sources['math3d.lua'].decode('utf-8')
        f = lua.execute(FIXTURE)
        lua.globals().f = f
        try:
            details = lua.execute(code)
            checks.append({'name':name,'passed':True,'details':str(details or 'assertions passed')})
        except Exception as error:
            checks.append({'name':name,'passed':False,'error':str(error)})
    unchanged = all((SCRIPTS/name).read_bytes()==data for name,data in sources.items())
    passed = bool(checks) and all(item['passed'] for item in checks) and unchanged
    report = {'passed':passed,'offline_only':True,'actual_lua_executed':True,'count':len(checks),
        'groups':checks,'source_sha256':{n:hashlib.sha256(b).hexdigest() for n,b in sources.items()},
        'source_unchanged_during_verification':unchanged,'headset_verified':False,
        'actual_input_consumption_verified':False}
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for item in checks:
        if not item['passed']:print(item['name']+': '+item['error'])
    assert passed,'Grip verification failed; see grip-controls-verification.json'
    print(f'{len(checks)} independent actual-Lua Grip verification groups passed; headset behavior unverified')

if __name__ == '__main__':
    main()
