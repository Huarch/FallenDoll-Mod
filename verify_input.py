"""Offline gesture safety/lifecycle contract tests; never accesses a game process."""
from pathlib import Path
import json,hashlib
from lupa import LuaRuntime
ROOT=Path(__file__).resolve().parent
lua=LuaRuntime(unpack_returned_tuples=True)
source=(ROOT/'fd_firstperson_stabilizer/Scripts/input.lua').read_bytes()
lua.globals().INPUT_SOURCE=source.decode('utf-8')
result=lua.execute(r'''
local M=assert(load(INPUT_SOURCE))()
local checks={};local function check(name,fn)fn();checks[#checks+1]=name end
local function make_name(value)return {text=value,ToString=function(self)return self.text end}end
FName=setmetatable({},{__call=function(_,value)return make_name(value)end})
local values={};local reads,closed,installed,fired=0,0,0,0
local pc={GetInputAnalogKeyState=function(_,key)reads=reads+1;return values[key.KeyName:ToString()] or 0 end,
 IsInputKeyDown=function(_,key)reads=reads+1;return values[key.KeyName:ToString()]==1 end}
local ctx={pc=pc,key='world:pawn:scene',in_h_mode=true,menu_open=false,in_pov=false}
local cb=function()fired=fired+1 end
local function consumer(_,profile)
 installed=installed+1
 return {verified=true,build_verified=true,device_verified=true,profile=profile,
 ready=function()return true end,close=function()closed=closed+1 end}
end
local function fresh(options)return M.open({gesture=options},function()end)end
check('Default disabled never reads input or creates native mappings',function()
 local input=M.open({},function()end);input.tick(ctx,cb);assert(reads==0 and not input.readiness().active)
end)
check('Explicit enable without verified consumer stays inactive',function()
 local input=fresh({enabled=true,profile='touch'});input.tick(ctx,cb);assert(reads==0 and not input.readiness().active)
end)
check('Unverified device consumer is closed and no raw polling occurs',function()
 local input=fresh({enabled=true,profile='touch',consumer_factory=function()return {verified=true,profile='touch',close=function()closed=closed+1 end}end})
 local before=closed;input.tick(ctx,cb);assert(closed==before+1 and reads==0)
end)
local input=fresh({enabled=true,profile='touch',consumer_factory=consumer})
local function v(hand,part,value)values['OculusTouch_'..hand..'_'..part..'_Axis']=value end
check('Enable while held is disarmed until complete release',function()
 v('Left','Grip',1);v('Left','Trigger',1);input.tick(ctx,cb);assert(fired==0)
 v('Left','Grip',0);v('Left','Trigger',0);input.tick(ctx,cb);assert(input.readiness().armed)
end)
check('Opposite hands cannot form same-hand combo',function()
 v('Left','Grip',1);v('Right','Trigger',1);input.tick(ctx,cb);assert(fired==0)
 v('Left','Grip',0);v('Right','Trigger',0);input.tick(ctx,cb)
end)
check('Same hand fires once while held, including POV mapping change',function()
 v('Left','Grip',1);v('Left','Trigger',1);input.tick(ctx,cb);assert(fired==1)
 ctx.in_pov=true;for _=1,10 do input.tick(ctx,cb)end;assert(fired==1)
end)
check('Partial release cannot rearm and analog hysteresis rejects jitter',function()
 v('Left','Trigger',0.5);input.tick(ctx,cb);v('Left','Trigger',0.8);input.tick(ctx,cb);assert(fired==1)
 v('Left','Trigger',0);input.tick(ctx,cb);v('Left','Trigger',1);input.tick(ctx,cb);assert(fired==1)
 v('Left','Grip',0);v('Left','Trigger',0);input.tick(ctx,cb)
 v('Right','Grip',1);v('Right','Trigger',1);input.tick(ctx,cb);assert(fired==2)
end)
check('Opening or unknown menu closes mappings and clears latch',function()
 local before=closed;ctx.menu_open=true;input.tick(ctx,cb);assert(closed==before+1 and not input.readiness().active)
 ctx.menu_open=nil;input.tick(ctx,cb);assert(not input.readiness().active)
 ctx.menu_open=false;values={};input.tick(ctx,cb)
end)
check('World/pawn binding change closes old mappings and held pose cannot fire',function()
 local before=closed;ctx.key='newworld:newpawn:newscene';v('Left','Grip',1);v('Left','Trigger',1)
 input.tick(ctx,cb);assert(closed==before+1 and fired==2 and not input.readiness().armed)
end)
check('Invalid analog value closes mapping and refuses action',function()
 values['OculusTouch_Left_Grip_Axis']=0/0;input.tick(ctx,cb);assert(not input.readiness().active and fired==2)
end)
check('Reset is idempotent and closes active context',function()
 values={};input.tick(ctx,cb);local before=closed;input.reset();input.reset();assert(closed==before+1)
end)
check('Index profile uses Trackpad Force and never A menu button',function()
 assert(M.profiles.index_trackpad.grip=='Trackpad_Force');assert(M.profiles.index_trackpad.grip_analog)
end)
local serial,construct_count,contexts,removed=100,0,{},0
local native_fail
local function obj(props)
 serial=serial+1;props=props or {};props.address=serial
 props.IsValid=function()return true end
 props.GetAddress=function(self)return self.address end
 return props
end
pc.IsValid=function()return true end
pc.GetAddress=function()return 77 end
local subsystem=obj({
 AddMappingContext=function(_,context,priority,options)
  assert(priority==10000 and options.bForceImmediately and options.bIgnoreAllPressedKeysUntilRelease)
  contexts[context.address]=true;if native_fail=='after_add' then error('fixture failure after native add')end
 end,
 RemoveMappingContext=function(_,context)contexts[context.address]=nil;removed=removed+1 end,
 HasMappingContext=function(_,context)return contexts[context.address]==true end,
})
local reflected_calls={AddMappingContext=0,RemoveMappingContext=0,HasMappingContext=0}
local interface={}
for name in pairs(reflected_calls)do
 interface[name]=subsystem[name];subsystem[name]=obj({kind='TrivialObject'})
end
local find_cache={}
StaticFindObject=function(path)
 if native_fail==path then return nil end
 if native_fail=='missing_chord' and path=='/Script/EnhancedInput.InputTriggerChordAction' then return nil end
 if not find_cache[path] then
  local v=obj({path=path})
  if path:find(':GetLocalPlayerSubSystemFromPlayerController',1,true) then setmetatable(v,{__call=function()return subsystem end})end
  local name=path:match('^/Script/EnhancedInput%.EnhancedInputSubsystemInterface:(.+)$')
  if interface[name]then setmetatable(v,{__call=function(_,owner,...)
   assert(owner==subsystem,'interface UFunction must receive exact subsystem')
   reflected_calls[name]=reflected_calls[name]+1;return interface[name](owner,...)
  end})end
  find_cache[path]=v
 end
 return find_cache[path]
end
StaticConstructObject=function(class,outer)
 construct_count=construct_count+1
 local o=obj({class=class.path,outer=outer})
 if class.path:find('InputMappingContext',1,true) then
  o.MapKey=function(_,action,k)
   if native_fail=='map_key' then error('fixture MapKey unsupported')end
   assert(k.KeyName:ToString():find('OculusTouch_',1,true));return {Action=action}
  end
 end
 return o
end
local native_options={enabled=true,profile='touch',experimental_native_mapping=true}
check('Native candidate constructs real transient chord context before raw polling',function()
 values={};local input=fresh(native_options);local before=construct_count
 input.tick(ctx,cb);assert(construct_count==before+11 and input.readiness().active)
 v('Left','Grip',1);v('Left','Trigger',1);input.tick(ctx,cb);assert(fired==3)
 input.reset();assert(next(contexts)==nil)
 assert(reflected_calls.AddMappingContext==1 and reflected_calls.RemoveMappingContext==1 and reflected_calls.HasMappingContext>1)
end)
check('TrivialObject interface members are bypassed; missing reflected interfaces never construct or poll',function()
 for _,name in ipairs({'AddMappingContext','RemoveMappingContext','HasMappingContext'})do
  native_fail='/Script/EnhancedInput.EnhancedInputSubsystemInterface:'..name
  local before,constructed=reads,construct_count
  local invalid=fresh(native_options);invalid.tick(ctx,cb)
  assert(reads==before and construct_count==constructed and not invalid.readiness().active and next(contexts)==nil)
 end
 native_fail=nil
end)
check('Missing chord reflection causes no input reads or mapping mutation',function()
 native_fail='missing_chord';local before=reads;fresh(native_options).tick(ctx,cb)
 assert(reads==before and next(contexts)==nil);native_fail=nil
end)
check('MapKey failure leaves native game input contexts untouched and no polling',function()
 native_fail='map_key';local before=reads;fresh(native_options).tick(ctx,cb)
 assert(reads==before and next(contexts)==nil);native_fail=nil
end)
check('Failure after native add removes only the new transient context',function()
 native_fail='after_add';local before=removed;local prior_reads=reads
 fresh(native_options).tick(ctx,cb);assert(removed==before+1 and next(contexts)==nil and reads==prior_reads)
 native_fail=nil
end)
check('Native ForEach with zero-based callback index validates storage order',function()
 local construct=StaticConstructObject
 StaticConstructObject=function(class,outer)
  local o=construct(class,outer)
  if class.path=='/Script/EnhancedInput.InputAction' then
   local props={}
   setmetatable(o,{__index=props,__newindex=function(self,k,v)
    if k=='Triggers' then
     local ordered=v;local array={ForEach=function(_,cb)
      for i,value in ipairs(ordered)do cb(i-1,{get=function()return value end})end
     end};setmetatable(array,{__len=function()return #ordered end,
      __index=function(_,key)assert(type(key)~='number','must not numerically index native TArray')end})
     props[k]=array
    else rawset(self,k,v)end
   end})
  end
  return o
 end
 values={};local input=fresh(native_options);input.tick(ctx,cb);assert(input.readiness().active);input.reset()
 StaticConstructObject=construct
end)
check('Callable FName and ordinary function constructors work; invalid Names fail before consumer installation',function()
 local saved=FName;values={}
 FName=function(value)return make_name(value)end
 local input=fresh({enabled=true,profile='touch',consumer_factory=consumer});local before=reads
 input.tick(ctx,cb);assert(input.readiness().active and reads>before);input.reset()
 FName=setmetatable({},{__call=function(_,value)return make_name(value:lower())end})
 local canonical=fresh({enabled=true,profile='touch',consumer_factory=consumer})
 canonical.tick(ctx,cb);assert(canonical.readiness().active);canonical.reset()
 local rejected={
  function()FName=nil end,function()FName={} end,
  function()FName=function()return nil end end,function()FName=function()return false end end,
  function()FName=function(value)return value end end,function()FName=function()return {} end end,
  function()FName=function()return {ToString=function()return 'WrongName' end}end end,
  function()FName=function()error('constructor failed')end end,
 }
 for _,set in ipairs(rejected)do
  set();local prior_reads,prior_installed,prior_fired,prior_construct=reads,installed,fired,construct_count
  local invalid=fresh({enabled=true,profile='touch',consumer_factory=consumer})
  invalid.tick(ctx,cb);assert(not invalid.readiness().active)
  fresh(native_options).tick(ctx,cb)
  assert(reads==prior_reads and installed==prior_installed and fired==prior_fired and construct_count==prior_construct)
  assert(next(contexts)==nil)
 end
 FName=saved;values={}
end)
return checks
''')
checks=list(result.values())
assert source==(ROOT/'fd_firstperson_stabilizer/Scripts/input.lua').read_bytes()
(ROOT/'input-verification.json').write_text(json.dumps({'passed':True,'source_sha256':hashlib.sha256(source).hexdigest(),'source_unchanged_during_verification':True,'offline_only':True,'checks':checks,'count':len(checks),'native_consumer_implemented':True,'enabled_by_default':False,'headset_verified':False,'actual_consumption_verified':False},indent=2)+'\n',encoding='utf-8')
print(f'{len(checks)} input construction/safety/lifecycle checks passed; transient consumer candidate stays off by default')
