"""Offline POV control contract checks. No game process or installation writes."""
from pathlib import Path
import json,hashlib
from lupa import LuaRuntime
ROOT=Path(__file__).resolve().parent
lua=LuaRuntime(unpack_returned_tuples=True)
source=(ROOT/'fd_firstperson_stabilizer/Scripts/pov_controls.lua').read_bytes()
lua.globals().SOURCE=source.decode('utf-8')
result=lua.execute(r'''
local M=assert(load(SOURCE))()
local function make_name(value)return {text=value,ToString=function(self)return self.text end}end
FName=setmetatable({},{__call=function(_,value)return make_name(value)end})
local checks={};local function check(label,f)f();checks[#checks+1]=label end
local values,read_keys={},{};local events={};local reads=0
local visibility_events={}
local function obj(t)t.IsValid=function()return true end;return t end
local hand=obj({IsTracked=function()return true end})
local pawn=obj({GrabIndex=0,bOperateDisabled=false,bHidden=true,L_MC_Hand=hand,R_MC_Hand=hand})
pawn.SetActorHiddenInGame=function(self,hidden)visibility_events[#visibility_events+1]=hidden;self.bHidden=hidden end
pawn.GrabStart={};pawn.Grabing={};pawn.GrabEnd={};pawn.PawnRotate={};pawn.ToggleMenu={}
local pc=obj({GetInputAnalogKeyState=function(_,key)local name=key.KeyName:ToString();reads=reads+1;read_keys[name]=true;return values[name] or 0 end,
 IsInputKeyDown=function(_,key)local name=key.KeyName:ToString();reads=reads+1;read_keys[name]=true;return values[name]==1 end})
local ctx={key='localWorld:PC:Pawn:Scene',pc=pc,pawn=pawn,in_pov=true,in_h_mode=true,tracking=true,menu_open=false,target_key='participant1',calibrated=true,tracking_ready=true,default_input_active=false}
ctx.menu_command=function(right)events[#events+1]=right and 'menuright' or 'menuleft';return true end
local input=M.open({pov_controls={turn=true}},function()end)
local function v(hand,part,x)values['OculusTouch_'..hand..'_'..part]=x end
local function last()return events[#events]end
check('Default disabled outside POV performs no input reads or native calls',function()
 ctx.in_pov=false;input.tick(ctx);assert(reads==0 and #events==0);ctx.in_pov=true
end)
check('Unknown menu state refuses all POV control actions',function()
 ctx.menu_open=nil;input.tick(ctx);assert(reads==0 and #events==0);ctx.menu_open=false
end)
check('Held grip/menu/turn on attach must release before acting',function()
 v('Left','Grip_Axis',1);v('Right','Thumbstick_Click',1);v('Right','Thumbstick_X',1)
 input.tick(ctx);assert(#events==0);values={};input.tick(ctx)
end)
check('Another native owner is neither overwritten nor ended',function()
 pawn.GrabIndex=2;v('Left','Grip_Axis',1);local n=#events;input.tick(ctx);assert(#events==n)
 v('Left','Grip_Axis',0);input.tick(ctx);assert(pawn.GrabIndex==2);pawn.GrabIndex=0
end)
check('Legacy internal Grip and turn helpers are refused with a clear reason',function()
 local messages={};local legacy=M.open({pov_controls={turn=true}},function(v)messages[#messages+1]=v end)
 values={};ctx.menu_open=false;ctx.grip_active=false;legacy.tick(ctx)
 local n=#events;v('Left','Grip_Axis',1);local r=legacy.tick(ctx)
 assert(not r.error and not r.moved and not r.grabbing and #events==n and pawn.GrabIndex==0)
 values={};legacy.tick(ctx);v('Right','Thumbstick_X',1);r=legacy.tick(ctx)
 assert(not r.error and not r.moved and #events==n)
 assert(table.concat(messages,' '):find('legacy native Grip replay unsupported',1,true))
 assert(table.concat(messages,' '):find('legacy native turn helper is not reflected',1,true))
 values={};legacy.reset(ctx)
end)
check('Menu callbacks toggle once and missing wrappers never call internal ToggleMenu',function()
 values={};ctx.menu_open=false;input.reset(ctx);input.tick(ctx)
 local n=#events;v('Right','Thumbstick_Click',1)
 assert(input.tick(ctx).menu_requested and #events==n+1 and last()=='menuright')
 input.tick(ctx);assert(#events==n+1)
 values={};input.tick(ctx);local saved=ctx.menu_command;ctx.menu_command=nil
 v('Left','Thumbstick_Click',1);assert(not input.tick(ctx).menu_requested and #events==n+1)
 ctx.menu_command=saved;values={};input.reset(ctx)
end)
check('No Trigger X A Y B or IMC_Default action is read or replayed',function()
 for key in pairs(read_keys)do assert(not key:find('Trigger',1,true) and not key:find('_A_',1,true) and not key:find('_X_',1,true) and not key:find('_B_',1,true) and not key:find('_Y_',1,true))end
end)
check('Invalid analog data fails closed until a fresh POV session',function()
 v('Left','Grip_Axis',0/0);local r=input.tick(ctx);assert(r.error and not input.readiness().active)
 values={};local n=#events;input.tick(ctx);assert(#events==n)
 ctx.in_pov=false;input.tick(ctx);ctx.in_pov=true;input.tick(ctx);assert(input.readiness().active)
end)
check('Disabled config never creates a mapping context or reads raw input',function()
 local off=M.open({pov_controls={enabled=false}},function()end);local n=reads;off.tick(ctx);assert(reads==n)
end)
check('Tracking alignment failure refuses drag or unhide but preserves menu fallback',function()
 input.reset(ctx);values={};pawn.bHidden=true;ctx.tracking_ready=false;ctx.menu_open=false
 input.tick(ctx);v('Left','Grip_Axis',1);input.tick(ctx);assert(pawn.GrabIndex==0 and pawn.bHidden)
 v('Right','Thumbstick_Click',1);assert(input.tick(ctx).menu_requested and last()=='menuright' and pawn.bHidden)
 ctx.menu_open=true;input.tick(ctx);assert(pawn.bHidden)
 ctx.menu_open=false;ctx.tracking_ready=true;local n=#events;input.tick(ctx);assert(#events==n)
 values={};input.tick(ctx)
end)
check('Calibration loss restores owned grip-display visibility without legacy movement',function()
 ctx.grip_active=true;input.tick(ctx);assert(pawn.GrabIndex==0 and not pawn.bHidden)
 ctx.calibrated=false;input.tick(ctx);assert(pawn.GrabIndex==0 and pawn.bHidden)
 local n=#events;input.tick(ctx);assert(#events==n);ctx.calibrated=true;ctx.grip_active=false;values={};input.tick(ctx)
end)
check('Active or unknown Default mapping never duplicates original grip dispatch',function()
 for _,active in ipairs({true,'unknown'})do
  ctx.default_input_active=active==true and true or nil;values={};input.tick(ctx)
  v('Left','Grip_Axis',1);local n=#events;input.tick(ctx);assert(#events==n and pawn.GrabIndex==0)
 end
 ctx.default_input_active=false;values={};input.tick(ctx)
end)
check('External hide supersedes visibility for the rest of the same POV binding',function()
 ctx.menu_open=true;input.tick(ctx);assert(not pawn.bHidden)
 pawn.bHidden=true;local n=#visibility_events;input.tick(ctx);input.tick(ctx);assert(pawn.bHidden and #visibility_events==n)
 ctx.menu_open=false;input.tick(ctx);assert(#visibility_events==n)
 input.reset(ctx);values={};input.tick(ctx)
end)
check('Native exit visibility is never rehidden by POV cleanup',function()
 ctx.menu_open=true;input.tick(ctx);assert(not pawn.bHidden)
 ctx.in_pov=false;pawn.bHidden=false;local n=#visibility_events;input.tick(ctx);assert(not pawn.bHidden and #visibility_events==n)
 ctx.in_pov=true;ctx.menu_open=false;values={};input.tick(ctx)
end)
check('Default controls do not replay continuous joystick turning',function()
 local original=M.open({},function()end);values={};original.tick(ctx);v('Right','Thumbstick_X',1)
 local n=#events;original.tick(ctx);assert(#events==n);values={};original.reset(ctx)
end)
check('Shortcut reset restores owned visibility before forgetting menu session',function()
 local original=M.open({},function()end);values={};ctx.menu_open=true;pawn.bHidden=true
 original.tick(ctx);assert(not pawn.bHidden);original.reset(ctx);assert(pawn.bHidden)
 ctx.menu_open=false;original.tick(ctx);assert(pawn.bHidden)
 pawn.bHidden=false;original.reset(ctx);assert(not pawn.bHidden)
end)
check('New Grip module delegates movement and exposes POV hands without native Grab calls',function()
 local dedicated=M.open({grip_controls={enabled=true},pov_controls={turn=true}},function()end)
 values={};ctx.grip_active=false;ctx.menu_open=false;ctx.default_input_active=false
 dedicated.tick(ctx);local n=#events
 v('Left','Grip_Axis',1);dedicated.tick(ctx);assert(#events==n and pawn.GrabIndex==0)
 ctx.grip_active=true;pawn.bHidden=true;dedicated.tick(ctx);assert(not pawn.bHidden and #events==n)
 ctx.grip_active=false;dedicated.tick(ctx);assert(pawn.bHidden)
 dedicated.reset(ctx);values={}
end)
check('POV snap turn is explicit 30 degrees once until stick returns to neutral',function()
 local dedicated=M.open({grip_controls={enabled=true},pov_controls={turn=true,snap_turn_degrees=30}},function()end)
 local turns={};ctx.pov_turn=function(degrees)turns[#turns+1]=degrees;return true end
 values={};dedicated.tick(ctx);v('Right','Thumbstick_X',1)
 assert(dedicated.tick(ctx).moved and turns[1]==30)
 dedicated.tick(ctx);v('Right','Thumbstick_X',-1);dedicated.tick(ctx);assert(#turns==1)
 v('Right','Thumbstick_X',0);dedicated.tick(ctx);v('Right','Thumbstick_X',-1)
 assert(dedicated.tick(ctx).moved and turns[2]==-30)
 ctx.menu_open=true;dedicated.tick(ctx);ctx.menu_open=false;dedicated.tick(ctx);assert(#turns==2)
 values={};dedicated.tick(ctx);ctx.grip_active=true;v('Right','Thumbstick_X',1);dedicated.tick(ctx);assert(#turns==2)
 ctx.grip_active=false;dedicated.tick(ctx);assert(#turns==2)
 dedicated.reset(ctx);ctx.pov_turn=nil;values={}
end)
check('Selected-hand POV turn and no duplicate menu work with unused controller unavailable',function()
 for _,primary in ipairs({'Right','Left'})do
  local prefix='OculusTouch_'..primary..'_';local samples={};local turns={}
  local singlepc=obj({
   GetInputAnalogKeyState=function(_,k)
    local name=k.KeyName:ToString()
    assert(name:sub(1,#prefix)==prefix,'read unused hand analog input')
    return samples[name] or 0
   end,
   IsInputKeyDown=function(_,k)
    local name=k.KeyName:ToString()
    assert(name:sub(1,#prefix)==prefix,'read unused hand button')
    return samples[name]==1
   end})
  local singlepawn=obj({GrabIndex=0,bOperateDisabled=false,bHidden=true})
  singlepawn[primary=='Right' and 'R_MC_Hand' or 'L_MC_Hand']=hand
  local single_ctx={key='single'..primary,pc=singlepc,pawn=singlepawn,in_pov=true,in_h_mode=true,
    tracking=true,menu_open=false,calibrated=true,tracking_ready=true,default_input_active=false,
    pov_turn=function(degrees)turns[#turns+1]=degrees;return true end}
  local dedicated=M.open({singlehand={enabled=true,hand=primary},grip_controls={enabled=true},pov_controls={turn=true}},function()end)
  dedicated.tick(single_ctx)
  samples[prefix..'Thumbstick_Click']=1
  assert(not dedicated.tick(single_ctx).menu_requested)
  samples[prefix..'Thumbstick_X']=1
  assert(dedicated.tick(single_ctx).moved and turns[1]==30)
  dedicated.tick(single_ctx);assert(#turns==1)
 end
end)
check('Partially failed key construction retries with a complete fresh cache after session reset',function()
 local saved=FName
 for _,failure_index in ipairs({2,5})do
  local constructions={};local failed=false
  FName=setmetatable({},{__call=function(_,name)
   constructions[#constructions+1]=name
   if not failed and #constructions==failure_index then failed=true;error('transient FName failure')end
   return make_name(name)
  end})
  values={};ctx.menu_open=false;ctx.in_pov=true;ctx.grip_active=false;pawn.GrabIndex=0
  ctx.pov_turn=function(degrees)events[#events+1]=degrees<0 and 'turnleft' or 'turnright';return true end
  local recovering=M.open({grip_controls={enabled=true},pov_controls={turn=true}},function()end)
  local before=reads;assert(recovering.tick(ctx).error and not recovering.readiness().active)
  assert(reads==before and #constructions==failure_index)
  recovering.tick(ctx);assert(#constructions==failure_index) -- Preserve blocked-session behavior.
  ctx.in_pov=false;recovering.tick(ctx);ctx.in_pov=true
  local ready=recovering.tick(ctx)
  assert(not ready.error and recovering.readiness().active and reads>before)
  assert(#constructions==failure_index+5)
  assert(constructions[failure_index+1]=='OculusTouch_Left_Grip_Axis')
  assert(constructions[#constructions]=='OculusTouch_Right_Thumbstick_X')
  local n=#constructions;v('Right','Thumbstick_X',1)
  assert(recovering.tick(ctx).moved and last()=='turnright' and #constructions==n)
  values={};recovering.reset(ctx)
 end
 FName=saved;values={}
end)
check('Callable FName and function constructors retain Name objects; malformed constructors never poll or act',function()
 local saved=FName;values={};ctx.menu_open=false;ctx.in_pov=true;ctx.grip_active=false;pawn.GrabIndex=0
 FName=function(value)return make_name(value)end
 local valid=M.open({pov_controls={turn=true}},function()end);local before=reads
 valid.tick(ctx);assert(valid.readiness().active and reads>before);valid.reset(ctx)
 FName=setmetatable({},{__call=function(_,value)return make_name(value:lower())end})
 local canonical=M.open({},function()end);canonical.tick(ctx);assert(canonical.readiness().active);canonical.reset(ctx)
 local rejected={
  function()FName=nil end,function()FName={} end,
  function()FName=function()return nil end end,function()FName=function()return false end end,
  function()FName=function(value)return value end end,function()FName=function()return {} end end,
  function()FName=function()return {ToString=function()return 'WrongName' end}end end,
  function()FName=function()error('constructor failed')end end,
 }
 for _,set in ipairs(rejected)do
  set();local invalid=M.open({pov_controls={turn=true}},function()end)
  local count,actions,visibility=reads,#events,#visibility_events
  local result=invalid.tick(ctx)
  assert(result.error and reads==count and #events==actions and #visibility_events==visibility)
  assert(not invalid.readiness().active)
 end
 FName=saved;values={}
end)
check('Dedicated view permission permits true native operation flag and reports blocked reasons without repeating logs',function()
 local messages={};local turns={}
 local dedicated=M.open({singlehand={enabled=true,hand='Right'},grip_controls={enabled=true},pov_controls={turn=true}},function(s)messages[#messages+1]=s end)
 values={};ctx.in_pov=true;ctx.in_h_mode=true;ctx.in_dance=false;ctx.menu_open=false
 ctx.calibrated=true;ctx.tracking_ready=true;ctx.tracking=true;ctx.grip_active=false;ctx.singlehand_suppress_grip=false
 ctx.default_input_active=false;ctx.view_movement_allowed=true;ctx.view_movement_reason=nil;pawn.bOperateDisabled=true;pawn.GrabIndex=0
 ctx.pov_turn=function(degrees)turns[#turns+1]=degrees;return true end
 dedicated.tick(ctx);v('Right','Thumbstick_X',1)
 assert(dedicated.tick(ctx).moved and turns[1]==30 and pawn.bOperateDisabled==true)
 ctx.view_movement_allowed=false;ctx.view_movement_reason='bHBlending=true'
 local n=#turns;dedicated.tick(ctx);local logs=#messages
 for i=1,10 do assert(not dedicated.tick(ctx).moved)end
 assert(#turns==n and #messages==logs and messages[logs]:find('bHBlending=true',1,true))
 ctx.view_movement_allowed=true;dedicated.tick(ctx);assert(#turns==n)
 v('Right','Thumbstick_X',0);dedicated.tick(ctx);v('Right','Thumbstick_X',1)
 assert(dedicated.tick(ctx).moved and #turns==n+1 and pawn.bOperateDisabled==true)
 for _,reason in ipairs({'menu','tracking','calibration','dance','permission','malformed_permission','partial_Trigger'})do
  values={};ctx.menu_open=false;ctx.tracking=true;ctx.calibrated=true;ctx.in_dance=false;ctx.singlehand_suppress_grip=false
  ctx.view_movement_allowed=true;ctx.view_movement_reason=nil;dedicated.reset(ctx);dedicated.tick(ctx)
  if reason=='menu'then ctx.menu_open=true
  elseif reason=='tracking'then ctx.tracking=false
  elseif reason=='calibration'then ctx.calibrated=false
  elseif reason=='dance'then ctx.in_dance=true
  elseif reason=='permission'then ctx.view_movement_allowed=false
  elseif reason=='malformed_permission'then ctx.view_movement_allowed='yes'
  else ctx.singlehand_suppress_grip=true end
  v('Right','Thumbstick_X',1);local count=#turns
  assert(not dedicated.tick(ctx).moved and #turns==count,reason)
 end
 ctx.menu_open=false;ctx.tracking=true;ctx.calibrated=true;ctx.in_dance=false;ctx.singlehand_suppress_grip=false
 ctx.view_movement_allowed=nil;values={};dedicated.reset(ctx);dedicated.tick(ctx);v('Right','Thumbstick_X',1)
 assert(not dedicated.tick(ctx).moved) -- Missing new permission keeps conservative legacy behavior.
 dedicated.reset(ctx);values={};ctx.view_movement_reason=nil;ctx.pov_turn=nil;pawn.bOperateDisabled=false
end)
check('H animation axes never also dispatch POV snap turning',function()
 local turns=0;local d=M.open({pov_controls={turn=true},grip_controls={enabled=true},singlehand={enabled=true,hand='Right'}},function()end)
 values={};ctx.in_pov=true;ctx.in_h_mode=true;ctx.in_dance=false;ctx.tracking=true
 ctx.calibrated=true;ctx.tracking_ready=true;ctx.menu_open=false;ctx.view_movement_allowed=true
 ctx.singlehand_suppress_grip=false;ctx.grip_active=false;ctx.pose_stick_owned=true
 ctx.pov_turn=function()turns=turns+1;return true end;d.tick(ctx)
 v('Right','Thumbstick_X',1);assert(not d.tick(ctx).moved and turns==0)
 ctx.pose_stick_owned=nil;ctx.pov_turn=nil;values={};d.reset(ctx)
end)
return checks
''')
checks=list(result.values())
assert source==(ROOT/'fd_firstperson_stabilizer/Scripts/pov_controls.lua').read_bytes()
(ROOT/'pov-controls-verification.json').write_text(json.dumps({'passed':True,'source_sha256':hashlib.sha256(source).hexdigest(),'source_unchanged_during_verification':True,'offline_only':True,'checks':checks,'count':len(checks),'headset_verified':False},indent=2)+'\n',encoding='utf-8')
print(f'{len(checks)} POV control restoration checks passed; headset outcome unverified')
