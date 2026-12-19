"""Execute actual main.lua through Lupa; instrumented modules and strict native mocks."""
import hashlib
import json
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SCRIPTS=ROOT/'fd_firstperson_stabilizer/Scripts'
SOURCES={p.name:p.read_bytes() for p in SCRIPTS.glob('*.lua')}
FIXTURE=r'''
local f={events={},logs={},keys={},revision=0,calibrated=true,tracking_ok=true,gesture=false,
         controls_result={moved=false,menu_requested=false},fail_step=false,fail_status=false,noctx=false,drag=false,
         menu_fallback=false,in_dance=false,dance_allowed=true,grip_drag=false,
         grip_result={moved=false,grabbing=false},grip_failure=false,consumer_ready=true,
         consumer_prepared=true,grip_mode='free',turns=0,input_time=10,single_fired=false,native_trigger_priority=false}
local function event(name,ctx)
 f.events[#f.events+1]={name=name,revision=ctx and ctx.revision or -1,
 calibrated=ctx and ctx.calibrated,tracking_ready=ctx and ctx.tracking_ready,in_pov=ctx and ctx.in_pov,
 in_dance=ctx and ctx.in_dance,menu_only=ctx and ctx.menu_only,grip_active=ctx and ctx.grip_active}
end
f.event=event
local id=0
local function object(class,world)
 id=id+1;local o={address=id,class=class,world=world,valid=true}
 function o:IsValid()return self.valid end
 function o:GetAddress()return self.address end
 function o:GetWorld()return self.world end
 function o:IsA(c)return c and c.path==self.class end
 return o
end
local world=object('World');world.world=world
local pc=object('/Script/Angelscript.A_VR_RoomManager',world)
local pawn=object('/Script/Angelscript.A_VR_MainPawn',world)
local manager=object('/Script/Angelscript.A_VR_HManager',world)
local room=pc
room.customManager=object('CustomManager',world);room.customManager.InHMode=true
pc.pawn=object('PlayerAvatar',world);pc.VRPawn=pawn;pawn.owner=pc
pawn.bVRReady=true;pawn.bHidden=true;pawn.bOperateDisabled=false;pawn.bHBlending=false;pawn.GrabIndex=0
pawn.MoveSpeed=0.5;pawn.L_LowerClench=0;pawn.R_LowerClench=0
function pc:GetPawn()error('must not read possessed PlayerAvatar for owned VR ViewTarget')end
function pc:IsLocalController()return self.local_control~=false end
function pc:GetViewTarget()return self.view_target or pawn end
function pawn:GetOwner()return self.owner end
function pawn:GetController()error('VR ViewTarget has no possession controller')end
function pawn:IsLocallyControlled()error('VR ViewTarget is not possessed')end
manager.owner=pc
function manager:GetOwner()return self.owner end
function pawn:K2_GetActorLocation()return {X=0,Y=0,Z=100}end
function pawn:K2_GetActorRotation()return {Pitch=0,Yaw=0,Roll=0}end
function pawn:K2_GetActorScale3D()return {X=1,Y=1,Z=1}end
local parent=object('Parent',world);local scene=object('Scene',world);local camera=object('Camera',world)
local identity={Translation={X=0,Y=0,Z=0},Rotation={X=0,Y=0,Z=0,W=1},Scale3D={X=1,Y=1,Z=1}}
pawn.GetActorTransform=object('TrivialObject',world)
pawn.K2_GetActorTransform=object('TrivialObject',world)
pawn.GetTransform=object('TrivialObject',world)
for _,c in ipairs({parent,scene,camera})do
 c.bAbsoluteLocation=false;c.bAbsoluteRotation=false;c.bAbsoluteScale=false
 c.RelativeLocation={X=0,Y=0,Z=0};c.RelativeRotation={Pitch=0,Yaw=0,Roll=0};c.RelativeScale3D={X=1,Y=1,Z=1}
 function c:GetOwner()return pawn end
 function c:GetAttachParent()return self.parent end
 function c:K2_GetComponentToWorld()return identity end
end
scene.parent=parent;camera.parent=scene;camera.bLockToHmd=true;camera.bUsePawnControlRotation=false
pawn.Scene=scene;pawn.Camera=camera
function camera:K2_GetComponentLocation()return {X=10,Y=20,Z=160}end
pawn.RootComponent=parent;pawn.VROrigin=parent
local participant=object('Participant',world);participant.Camera=camera
manager.bInPOV=true;manager.PovComp=object('POV',world);manager.PovComp.POVCurrentIndex=0
manager.PovComp.PovAnimInstanceList={}
function manager.PovComp.PovAnimInstanceList:GetArrayNum()return 1 end
function manager.PovComp.PovAnimInstanceList:ForEach(fn)fn(0,{get=function()return participant end})end
local function native_menu(right)
 event('native.menu');f.native_menu=(f.native_menu or 0)+1
 if f.menu and not f.menu_decline then f.menu.bVisible=not f.menu.bVisible end
end
local function native_grab_end()event('native.grab_end');pawn.GrabIndex=0;f.drag=false;f.revision=f.revision+1 end
pawn.ToggleMenu=object('UnreflectedHelper',world);pawn.GrabEnd=object('UnreflectedHelper',world)
pawn.GrabStart=object('UnreflectedHelper',world);pawn.Grabing=object('UnreflectedHelper',world)
pawn.IsValidMoveLocation=object('UnreflectedHelper',world)
function pawn:SetActorHiddenInGame(value)event('native.hidden');self.bHidden=value end
pawn.PawnRotate=object('UnreflectedHelper',world)
function manager:VR_POV_Leave()event('native.leave');self.bInPOV=false end
function manager:VR_POV_Enter()event('native.enter');self.bInPOV=true end
function manager:VR_POV_Change()event('native.cycle')end
f.analog={};f.down={}
function pc:GetInputAnalogKeyState(key)return f.analog[key.KeyName:ToString()] or 0 end
function pc:IsInputKeyDown(key)return f.down[key.KeyName:ToString()] or false end
for _,name in ipairs({'L_MC_Hand','R_MC_Hand'})do
 local mc=object('MC',world);pawn[name]=mc;mc.parent=parent
 mc.RelativeLocation={X=0,Y=0,Z=1};mc.RelativeRotation={Pitch=0,Yaw=0,Roll=0};mc.RelativeScale3D={X=1,Y=1,Z=1}
 mc.bAbsoluteLocation=false;mc.bAbsoluteRotation=false;mc.bAbsoluteScale=false
 function mc:IsTracked()return f.hand_tracked~=false end
 function mc:GetAttachParent()return self.parent end
 function mc:GetOwner()return pawn end
 function mc:K2_GetComponentToWorld()return identity end
end
local menu=object('/Script/Angelscript.A_VR_Actor_MainMenu',world)
menu.bVisible=false;menu.bLeftDrag=false;menu.bRightDrag=false
menu.Widget=object('Widget',world);menu.Widget.collision=0
function menu.Widget:GetCollisionEnabled()return self.collision end
for _,name in ipairs({'VRWidgetInteractionLeft','VRWidgetInteractionRight'})do
 pawn[name]=object('/Script/UMG.WidgetInteractionComponent',world);pawn[name].hover=false
 pawn[name].GetOwner=function()return pawn end
 pawn[name].IsOverHitTestVisibleWidget=function(self)return self.hover end
end
manager.IMC_Default=object('IMC_Default',world)
local subsystem=object('EnhancedInputSubsystem',world)
f.default_active=false
subsystem.HasMappingContext=object('TrivialObject',world) -- Interface member is not callable.
local mapping_query=object('MappingQuery',world)
setmetatable(mapping_query,{__call=function(_,receiver,mapping,outpriority)
 assert(receiver==subsystem and mapping==manager.IMC_Default and type(outpriority)=='table'
  and next(outpriority)==nil,'explicit mapping query receiver/out contract mismatch')
 f.mapping_query_calls=(f.mapping_query_calls or 0)+1
 if f.default_unknown then error('subsystem unavailable')end
 return f.default_active
end})
local library=object('SubsystemLibrary',world)
local subsystemclass=object('SubsystemClass',world)
local getter=object('SubsystemGetter',world)
setmetatable(getter,{__call=function(_,actual_library,actual_pc,actual_class)
 assert(actual_library==library and actual_pc==pc and actual_class==subsystemclass,'local subsystem reflection call mismatch')
 return subsystem
end})
local xr=object('XR',world)
function xr:IsHeadMountedDisplayEnabled()return true end
function xr:HasValidTrackingPosition()return true end
local input_wrappers={}
for name,action in pairs({
 ['InpActEvt_IA_Menu_Open_Left_K2Node_EnhancedInputActionEvent_43']=function()native_menu(false)end,
 ['InpActEvt_IA_Menu_Open_Right_K2Node_EnhancedInputActionEvent_42']=function()native_menu(true)end,
 ['InpActEvt_IA_Move_Grab_Left_K2Node_EnhancedInputActionEvent_5']=native_grab_end,
 ['InpActEvt_IA_Move_Grab_Right_K2Node_EnhancedInputActionEvent_2']=native_grab_end,
})do
 local fn=object('InputWrapper',world)
 setmetatable(fn,{__call=function(_,receiver,value,elapsed,triggered,source)
  assert(receiver==pawn and type(value)=='table' and next(value)==nil and elapsed==0 and triggered==0 and source==nil,'reflected input wrapper parameters mismatch')
  f.last_input_wrapper=name;action()
 end});input_wrappers['/Script/Angelscript.A_VR_MainPawn:'..name]=fn
end
local collision_library=object('CollisionLibrary',world)
local collision_trace=object('CollisionTrace',world)
setmetatable(collision_trace,{__call=function(_,receiver,...)
 assert(receiver==collision_library,'wrong SphereTrace CDO')
 if f.sphere_trace then return f.sphere_trace(...)end
 return false
end})
function StaticFindObject(path)
 if path=='/Script/Engine.Actor:GetTransform'then
  return setmetatable(object('GetTransformUFunction',world),{__call=function(_,receiver)
   assert(receiver==pawn,'GetTransform reflection receiver mismatch');return identity end})
 end
 if path=='/Script/Engine.Actor:K2_SetActorTransform'then
  return setmetatable(object('SetTransformUFunction',world),{__call=function(_,receiver,pose,sweep,out,teleport)
   assert(receiver==pawn and sweep==false and type(out)=='table' and next(out)==nil and teleport==true,
    'SetActorTransform reflection receiver/parameters mismatch')
   f.last_actor_transform=pose;return true end})
 end
 if input_wrappers[path]then return f.missing_wrapper~=path and input_wrappers[path]or nil end
 if path=='/Script/Engine.Default__KismetSystemLibrary'then if f.missing_collision then return nil end;return collision_library end
 if path=='/Script/Engine.KismetSystemLibrary:SphereTraceSingleForObjects'then if f.missing_collision then return nil end;return collision_trace end
 if path:find('Default__HeadMountedDisplayFunctionLibrary',1,true)then return xr end
 if path=='/Script/Engine.Default__SubsystemBlueprintLibrary'then return library end
 if path=='/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController'then return getter end
 if path=='/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem'then return subsystemclass end
 if path=='/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext'then
  if f.mapping_reflection_missing then return nil end
  return mapping_query
 end
 return {path=path,IsValid=function()return true end}
end
function FindAllOf(name)
 if name=='A_VR_HManager'then return f.no_manager and {} or {manager}end
 if name=='A_VR_MainPawn'then return {pawn}end
 if name=='A_VR_RoomManager'then return {room}end
 if name=='A_VR_Actor_MainMenu'then return {menu}end
 error('unexpected class scan '..name)
end
FName=setmetatable({},{__call=function(_,value)return {ToString=function()return value end}end})
f.pawn=pawn;f.pc=pc;f.manager=manager;f.room=room;f.world=world;f.menu=menu
f.camera=camera;f.scene=scene;f.parent=parent;f.identity=identity
f.config={enabled=true,require_valid_tracking=true,shortcuts=true,toggle_key='F7',cycle_key='F8',recenter_key='F9',menu_key='F4',
 controls={tracking_reparent=true},gesture={enabled=false},pov_controls={enabled=true,profile='touch',grip=true,menu=true},
 dance_menu={enabled=true},singlehand={enabled=false,hand='Right',profile='touch',experimental_native_mapping=true},
 grip_controls={enabled=true,profile='touch',experimental_native_mapping=true}}
f.config.singlehand.consumer_factory=function(actual_pc,profile_name,profile)
 assert(actual_pc==pc,'single-hand consumer bound another local controller')
 event('single.consumer.create');f.single_consumers=(f.single_consumers or 0)+1
 assert(profile_name=='touch' and profile.grip_analog==true,'single-hand candidate profile mismatch')
 return {profile='touch',hand=profile.hand,prepared=f.consumer_prepared,
         ready=function()return f.consumer_ready end,
         close=function()event('single.consumer.close');f.single_closes=(f.single_closes or 0)+1 end,
         set_scope=function(enabled,combo_enabled,h_enabled,menu_enabled,view_enabled,turn_axes_active)
          f.single_scope=enabled;f.single_combo_scope=combo_enabled;f.single_h_scope=h_enabled;f.single_view_scope=view_enabled
          f.single_turn_axes_scope=turn_axes_active
          return true,enabled,h_enabled,menu_enabled,view_enabled,turn_axes_active end}
end
f.config.grip_controls.consumer_factory=function(actual_pc,profile_name,profile)
 assert(actual_pc==pc and profile_name=='touch','Grip consumer local input scope mismatch')
 event('consumer.create');f.consumer_count=(f.consumer_count or 0)+1
 return {profile='touch',prepared=f.consumer_prepared,ready=function()return f.consumer_ready end,
         close=function()event('consumer.close');f.consumer_closes=(f.consumer_closes or 0)+1 end}
end
f.position={X=0,Y=0,Z=100};f.hand_position={X=0,Y=0,Z=1}
f.hand_tracked=true
local function attach_grip(ctx)
 if not ctx then return ctx end
 ctx.grip_identity='world:pc:pawn';ctx.grip_mode=f.grip_mode
  ctx.grip_allowed=ctx.menu_open==false and ctx.in_dance~=true and ctx.tracking==true
   and ctx.pawn.bOperateDisabled==false
 ctx.grip_gain=1
 ctx.grip_sample=function(hand)
  return {position={X=f.hand_position.X,Y=f.hand_position.Y,Z=f.hand_position.Z},parent=identity,
    pawn={Translation={X=f.position.X,Y=f.position.Y,Z=f.position.Z},Rotation=identity.Rotation,Scale3D=identity.Scale3D},
    eye={X=f.position.X,Y=f.position.Y,Z=f.position.Z+160},tracked=f.hand_tracked}
 end
 ctx.grip_move=function(old,proposed)
  assert(old.X==f.position.X and old.Y==f.position.Y and old.Z==f.position.Z,'Grip move used stale Pawn pose')
  event('native.translate',ctx);f.position={X=proposed.X,Y=proposed.Y,Z=proposed.Z};f.revision=f.revision+1
  return f.position
 end
 ctx.grip_clench=function(left,right)f.left_clench=left;f.right_clench=right end
 ctx.pov_turn=function(degrees)event('native.pivot_turn',ctx);f.turns=f.turns+1;f.turn_degrees=degrees;return true end
 ctx.input_time=f.input_time;ctx.singlehand_identity='world:pc:pawn';ctx.singlehand_mode=f.grip_mode..':'..tostring(ctx.menu_open)..':'..tostring(ctx.in_dance)
 ctx.singlehand_tracked=f.hand_tracked;ctx.singlehand_allowed=ctx.tracking==true
 ctx.menu_allowed=ctx.in_dance==true and f.dance_allowed or ctx.in_dance~=true
 ctx.menu_ready=ctx.menu_allowed
 ctx.menu_command=function(right)native_menu(right);return true end
 ctx.stop_grab=function()native_grab_end();return true end
 return ctx
end
local function context()
 if f.noctx then return nil end
 return {key='world:pc:pawn:scene',revision=f.revision,pawn=pawn,pc=pc,manager=manager,scene=scene,in_pov=manager.bInPOV,
  target_key='participant',in_h_mode=f.raw_scope_missing and nil or room.customManager.InHMode,tracking=true,menu_open=false,default_input_active=false,
 native_trigger_priority=f.native_trigger_priority}
end
local adapter={
 observe=function()local ctx=context();event('adapter.observe',ctx);return ctx end,
 observe_menu=function(ctx)
  if not ctx and f.menu_fallback then
   ctx={key='menu:world:pc:pawn',revision=f.revision,pawn=pawn,pc=pc,in_pov=false,menu_only=true,
        in_h_mode=false,tracking=true,default_input_active=nil,baseline_ready=f.baseline_ready==true}
  end
  event('adapter.observe_menu',ctx);return ctx
 end,
 visibility_context=function(ctx)
  event('adapter.visibility_context',ctx)
  if ctx then ctx.in_h_mode=room.customManager.InHMode;ctx.in_dance=f.in_dance==true end
  return ctx
 end,
 refresh=function()event('adapter.refresh')end,
 input_context=function(ctx)
  if ctx then
   ctx.in_h_mode=room.customManager.InHMode
   ctx.in_dance=f.in_dance;ctx.menu_allowed=f.in_dance and f.dance_allowed
   ctx.menu_open=menu.bVisible;ctx.menu_visible=menu.bVisible
   ctx.ui_trigger_hover=false -- This fixture supplies a successful empty UI hit.
  end
  event('adapter.input_context',ctx);return attach_grip(ctx)
 end,
 reset=function()event('adapter.reset')end,
 command=function(ctx,action)
  event('adapter.command.'..action,ctx);f.command_ctx=ctx
  if ctx and (action=='enter' or action=='toggle' or action=='leave') then
   manager.bInPOV=action=='enter' or (action=='toggle' and not manager.bInPOV)
   f.revision=f.revision+1;f.grip_mode=manager.bInPOV and 'pov:0' or 'free'
  end
  return ctx~=nil
 end,
 dance_command=function(ctx,action)event('adapter.dance_command.'..(action or 'cycle'),ctx);f.dance_camera=(f.dance_camera or 0)+1;return true end,
 menu_command=function(ctx,right)return ctx.menu_command(right)end,
 stop_grab=function(ctx)return ctx.stop_grab()end,
}
local controller={
 step=function(ctx)event('controller.step',ctx);if f.fail_step then error('calibration failed')end end,
 is_calibrated=function(ctx)event('controller.is_calibrated',ctx);if f.fail_status then error('calibration status failed')end;return f.calibrated end,
 recenter=function(ctx)event('controller.recenter',ctx);assert(not f.drag,'owned drag survived recenter');f.recenter_ctx=ctx;return true end,
 reset=function()event('controller.reset')end,
}
local tracking={
 tick=function(ctx)event('tracking.tick',ctx);f.tracking_seen_calibrated=ctx and ctx.calibrated end,
 ready=function(ctx)event('tracking.ready',ctx);return f.tracking_ok and ctx and ctx.calibrated==true end,
 discard=function()event('tracking.discard')end,
 reset=function()event('tracking.reset');error('main must discard at map reset')end,
}
local controls={
 tick=function(ctx)
  event('controls.tick',ctx);f.controls_ctx=ctx
  if f.controls_result.moved or f.controls_result.menu_requested then f.revision=f.revision+1 end
  return f.controls_result
 end,
 reset=function(ctx)event('controls.reset',ctx);f.drag=false;f.revision=f.revision+1 end,
}
local input={
 tick=function(ctx,callback)event('input.tick',ctx);f.input_ctx=ctx;if f.gesture then callback()end end,
 reset=function()event('input.reset')end,
}
local single={
 grip_consumer=function()error('instrumented single-hand consumer must not drive actual native Grip')end,
 tick=function(ctx,on_action)
  event('single.tick',ctx);f.single_ctx=ctx
  if f.single_action then
   f.single_fired=on_action(ctx,f.single_action)==true
   return {changed=f.single_fired,fired=f.single_fired,menu_requested=f.single_fired and f.single_action=='menu'}
  end
  return {changed=false,fired=false,menu_requested=false}
 end,
 reset=function()event('single.reset');f.single_holding=false end,
 discard=function()event('single.discard');f.single_discarded=true;f.single_holding=false end,
 readiness=function()return {holding=f.single_holding==true,suppress_grip=f.single_holding==true,
 consumer_ready=f.menu_consumer_ready,menu_click_scope=f.menu_click_scope,
 view_rotation_scope=f.mock_pose_allowed==true and f.scope_failed~=true,
 h_controls_scope=f.mock_pose_allowed==true and f.scope_failed~=true}end,
}
local grip={
 tick=function(ctx)
  event('grip.tick',ctx);f.grip_ctx=ctx
  if f.grip_failure then return {moved=false,grabbing=false,error='consumer unavailable'}end
  if not ctx or ctx.in_dance==true or ctx.menu_open~=false then f.grip_drag=false;return {moved=false,grabbing=false}end
  if f.grip_result.moved then f.revision=f.revision+1 end
  f.grip_drag=f.grip_result.grabbing==true
  return f.grip_result
 end,
 reset=function(ctx)
  event('grip.reset',ctx);if f.grip_drag then f.revision=f.revision+1 end;f.grip_drag=false
 end,
 discard=function()event('grip.discard');f.grip_discarded=true;f.grip_drag=false end,
 readiness=function()return {grabbing=f.grip_drag,active=true}end,
}
local dance={
 active=function()return f.menu.bVisible end,
 tick=function(ctx)event('dance.tick',ctx);f.dance_tick_ctx=ctx end,
 toggle=function(ctx,right)
  event('dance.toggle',ctx);assert(ctx and ctx.in_dance==true and ctx.menu_allowed==true,'dance callback escaped gate')
  f.dance_toggles=(f.dance_toggles or 0)+1;f.dance_right=right;f.dance_ctx=ctx
  menu.bVisible=not menu.bVisible;menu.Widget.collision=menu.bVisible and 1 or 0
  return true
 end,
 discard=function()event('dance.discard');f.dance_discarded=true end,
}
f.adapter=adapter;f.controller=controller;f.tracking=tracking;f.controls=controls;f.dance=dance;f.grip=grip;f.single=single
local modules={['launch_mode.lua']={detect=function()return true,'VR fixture' end},['config.lua']=f.config,['math3d.lua']={},['native_vr.lua']=dofile('fd_firstperson_stabilizer/Scripts/native_vr.lua'),['adapter.lua']={open=function()return adapter end},
 ['controller.lua']={open=function()return controller end},['tracking.lua']={open=function()return tracking end},
 ['pov_controls.lua']={open=function()return controls end},['input.lua']={open=function()return input end},
 ['dance_menu.lua']={open=function()return dance end},['grip_controls.lua']={open=function()return grip end},
 ['singlehand.lua']={open=function()return single end},
 ['view_rotation.lua']={open=function()return {
 tick=function(ctx)
 if f.new_controls then event('rotation.tick',ctx)end
 if f.rotation_moved then f.revision=f.revision+1 end
return {moved=f.rotation_moved==true,started=f.rotation_started==true,active=f.rotation_moved==true,grip_suppressed=f.rotation_grip_suppressed==true}end,
 reset=function()if f.new_controls then event('rotation.reset')end end,
 discard=function()if f.new_controls then event('rotation.discard')end end}end},
 ['pose_controls.lua']={open=function()return {
 tick=function(ctx)if f.new_controls then event('pose.tick',ctx);f.pose_ctx=ctx end;return {changed=false,active=false}end,
 reset=function()if f.new_controls then event('pose.reset')end end,
 discard=function()if f.new_controls then event('pose.discard')end end}end},
 ['pose_adapter.lua']={open=function()return {context=function(ctx)
 if f.mock_pose_allowed then ctx.pose_allowed=true end;return ctx end,
 discard=function()if f.new_controls then event('pose.adapter.discard')end end}end},
 ['pov_visibility_adapter.lua']={open=function()return {
 context=function(ctx)
  if f.visibility_test then event('visibility.context',ctx)end
  if f.visibility_failure then error('visibility reflection unavailable')end
  return ctx end,
 discard=function()if f.visibility_test then event('visibility.adapter.discard')end end}end},
 ['pov_visibility.lua']={open=function()return {
 tick=function(ctx)if f.visibility_test then event('visibility.tick',ctx);f.visibility_ctx=ctx end;return {changed=false}end,
 discard=function()if f.visibility_test then event('visibility.discard')end end}end}}
f.modules=modules
function f.wrap_grip(instance)
 return {
  tick=function(ctx)event('grip.tick',ctx);f.grip_ctx=ctx;return instance.tick(ctx)end,
  reset=function(ctx)event('grip.reset',ctx);return instance.reset(ctx)end,
  discard=function()event('grip.discard');return instance.discard()end,
  readiness=function()return instance.readiness()end,
 }
end
function f.wrap_single(instance)
 return {
  tick=function(ctx,action)event('single.tick',ctx);f.single_ctx=ctx;return instance.tick(ctx,action)end,
  reset=function(ctx)event('single.reset',ctx);return instance.reset(ctx)end,
  discard=function()event('single.discard');return instance.discard()end,
  readiness=function()return instance.readiness()end,
  grip_consumer=function(...)return instance.grip_consumer(...)end,
 }
end
function f.wrap_controls(instance)
 return {
  tick=function(ctx)event('controls.tick',ctx);f.controls_ctx=ctx;return instance.tick(ctx)end,
  reset=function(ctx)event('controls.reset',ctx);return instance.reset(ctx)end,
  readiness=function()return instance.readiness()end,
 }
end
function dofile(path)local name=path:match('([^/\\]+)$');assert(modules[name],name);return modules[name]end
EngineTickAvailable=true
function LoopInGameThreadAfterFrames(frames,fn)assert(frames==1);f.frame=fn end
function LoopInGameThreadWithDelay(delay,fn)assert(delay==1000);f.refresh=fn end
function RegisterLoadMapPostHook(fn)f.map_hook=fn end
function RegisterBeginPlayPostHook(fn)f.begin_hook=fn end
f.notifications={}
function NotifyOnNewObject(path,fn)f.notifications[path]=fn end
Key={F4='F4',F7='F7',F8='F8',F9='F9'};ModifierKey={CONTROL=1};EGameThreadMethod={EngineTick=1}
function RegisterKeyBind(key,modifiers,fn)assert(modifiers[1]==ModifierKey.CONTROL);f.keys[key]=fn end
function ExecuteInGameThread(fn,method)assert(method==EGameThreadMethod.EngineTick);fn()end
function print(message)f.logs[#f.logs+1]=message end
return f
'''

def fixture(actual_adapter=False,actual_controls=False,grip_enabled=True,actual_grip=False,no_manager=False,
            actual_single=False,no_keyboard=False,selected_hand='Right',actual_touch=False,touch_open_failure=False,
             optional_failure=None,bad_pose_rate=False,actual_visibility=False):
    lua=LuaRuntime(unpack_returned_tuples=True)
    f=lua.execute(FIXTURE)
    f.config.grip_controls.enabled=grip_enabled
    if actual_single:
        f.config.singlehand.enabled=True
        f.config.singlehand.hand=selected_hand
    if no_keyboard:
        f.config.shortcuts=False
        lua.execute('Key=nil;ModifierKey=nil;RegisterKeyBind=nil')
    if no_manager:
        f.no_manager=True
        f.pc['class']='/Script/Angelscript.A_VR_RoomManager'
        f.pc.VRPawn=f.pawn
        f.pc.customManager=f.room.customManager
        f.pc.customManager.InHMode=False
    if actual_adapter:
        math3d=lua.execute(SOURCES['math3d.lua'].decode())
        module=lua.execute(SOURCES['adapter.lua'].decode())
        instance=module.open(math3d,f.config,lambda text:None)
        instance.refresh()
        f.actual_adapter=instance
        f.modules['math3d.lua']=math3d
        f.modules['adapter.lua']=lua.table_from({'open':lambda *args, selected_instance=instance:selected_instance})
    if actual_controls:
        module=lua.execute(SOURCES['pov_controls.lua'].decode())
        instance=module.open(f.config,lambda text:None)
        wrapped=f.wrap_controls(instance)
        f.modules['pov_controls.lua']=lua.table_from({'open':lambda *args, selected_instance=wrapped:selected_instance})
    if actual_grip:
        math3d=lua.execute(SOURCES['math3d.lua'].decode())
        module=lua.execute(SOURCES['grip_controls.lua'].decode())
        instance=module.open(math3d,f.config,lambda text:None)
        f.actual_grip=instance
        wrapped=f.wrap_grip(instance)
        f.modules['math3d.lua']=math3d
        f.modules['grip_controls.lua']=lua.table_from({'open':lambda *args, selected_instance=wrapped:selected_instance})
    if actual_single:
        module=lua.execute(SOURCES['singlehand.lua'].decode())
        instance=module.open(f.config,lambda text:None)
        f.actual_single=instance
        wrapped=f.wrap_single(instance)
        f.modules['singlehand.lua']=lua.table_from({'open':lambda *args, selected_instance=wrapped:selected_instance})
    if actual_touch:
        lua.execute(r'''
        local f=...
        f.config.touch_feedback={enabled=true,haptics=true,reactions=true}
        f.touch_hit=false;f.touch_pulses=0;f.touch_samples=0;f.touch_reactions=0
        f.touch_position={X=0,Y=0,Z=0}
        f.touch_adapter={
          context=function(ctx)
            f.event('touch.context',ctx)
            if f.touch_adapter_failure then error('isolated native touch interface failed')end
            if not ctx then return nil end
            ctx.touch_ready=not f.touch_untracked and ctx.menu_open==false and ctx.grip_active~=true
            ctx.touch_key='touch:'..tostring(ctx.in_pov);ctx.touch_time=f.input_time
            ctx.touch_sample=function()
              f.touch_samples=f.touch_samples+1
              return {contact=f.touch_hit,target_key='character',part=0,
                      position=f.touch_position,hand_position=f.touch_position,token=f}
            end
            ctx.touch_haptic=function(amplitude,duration)
              assert(amplitude<=.35 and duration<=.06)
              f.touch_pulses=f.touch_pulses+1;f.event('touch.haptic',ctx);return true
            end
            ctx.touch_react=function(sample)
              assert(sample.token==f)
              f.touch_reactions=f.touch_reactions+1;f.event('touch.reaction',ctx);return true
            end
            return ctx
          end,
          discard=function()f.event('touch.adapter.discard')end,
        }
        f.modules['touch_adapter.lua']={open=function()
          if f.touch_open_failure then error('unsupported touch construction')end
          return f.touch_adapter
        end}
        ''',f)
        f.touch_open_failure=touch_open_failure
        module=lua.execute(SOURCES['touch_feedback.lua'].decode())
        instance=module.open(f.config,lambda _:None)
        f.actual_touch=instance
        f.modules['touch_feedback.lua']=lua.table_from({'open':lambda *args, selected_instance=instance:selected_instance})
    if actual_visibility:
        lua.execute(r'''
        local f=...
        local performer={valid=true,IsxHideModeT=false}
        function performer:IsValid()return self.valid end
        function performer:GetAddress()return 8001 end
        function performer:GetWorld()return f.world end
        function performer:IsA(c)return c.path=='/Script/Angelscript.A_HPerformer' end
        local function actor(id)
          local a={bHidden=true,display=2}
          function a:IsValid()return true end
          function a:GetAddress()return id end
          function a:GetWorld()return f.world end
          function a:GetOwner()return performer end
          function a:IsA(c)return c.path=='/Script/Angelscript.A_BaseAnimCharacter' end
          return a
        end
        f.visible_male=actor(8002);f.visible_other=actor(8003);f.visibility_writes=0
        local actors={f.visible_male,f.visible_other}
        local function array()
          return {GetArrayNum=function()return #actors end,
            ForEach=function(_,fn)for i,a in ipairs(actors)do fn(i-1,{get=function()return a end})end end}
        end
        performer.AnimInstanceList=array();f.manager.MyHPerformer=performer;f.manager.IsDummy=false
        local pov=f.manager.PovComp;pov.class='/Script/Angelscript.U_ClientHPovCom';pov.owner=f.manager
        function pov:GetOwner()return self.owner end
        pov.PovAnimInstanceList=array();pov.POVCurrentIndex=0
        local original=StaticFindObject
        function StaticFindObject(path)
          if path=='/Script/Engine.Actor:SetActorHiddenInGame' then
            return setmetatable({IsValid=function()return true end},{__call=function(_,a,hidden)
              assert(a==f.visible_male,'nonselected actor received visibility write')
              a.bHidden=hidden;f.visibility_writes=f.visibility_writes+1
            end})
          end
          return original(path)
        end
        f.visible_performer=performer
        ''',f)
        for name in ('pov_visibility_adapter.lua','pov_visibility.lua'):
            f.modules[name]=lua.execute(SOURCES[name].decode())
    if optional_failure:
        lua.execute('''local f,name=...
          f.modules[name].open=function()error('optional construction failed: '..name)end
        ''',f,optional_failure)
    if bad_pose_rate:
        f.config.pose_controls=lua.table_from({'rate':0})
        f.modules['pose_controls.lua']=lua.execute(SOURCES['pose_controls.lua'].decode())
    lua.execute(SOURCES['main.lua'].decode(),name='@'+str(SCRIPTS/'main.lua'))
    return f,lua

def events(f):return [f.events[i].name for i in range(1,len(f.events)+1)]
def clear(f):
    for i in range(1,len(f.events)+1):f.events[i]=None

cases=[]
def case(name,fn):
    try:cases.append({'name':name,'passed':True,'details':fn()})
    except Exception as exc:cases.append({'name':name,'passed':False,'error':str(exc),'traceback':traceback.format_exc()})

def main_order():
    f,_=fixture();assert f.frame()==False
    order=events(f)
    expected=['adapter.refresh','adapter.observe','adapter.observe_menu','controller.step','controller.is_calibrated','tracking.tick','adapter.observe_menu',
              'controller.is_calibrated','tracking.ready','adapter.input_context','dance.tick','single.tick','controls.tick','grip.tick','input.tick',
              'adapter.observe','adapter.observe_menu','adapter.visibility_context']
    assert order==expected,order
    assert f.tracking_seen_calibrated==True and f.controls_ctx.tracking_ready==True
    assert f.input_ctx.revision==0
    return {'actual_main_frame_order':order,'calibration_exported_before_tracking':True}

def after_movement_menu_fresh():
    for flag in ('moved','menu_requested'):
        f,_=fixture();f.controls_result[flag]=True;f.frame()
        assert f.controls_ctx.revision==0 and f.input_ctx.revision==1
        order=events(f);ci=order.index('controls.tick');ii=order.index('input.tick')
        extra=['grip.reset'] if flag=='menu_requested' else []
        assert order[ci+1:ii]==extra+['adapter.observe','adapter.observe_menu','controller.is_calibrated','tracking.ready','adapter.input_context','grip.tick'],order
    return {'controls_movement_and_menu_reobserve_before_gesture':True}

def gesture_owned_drag():
    f,_=fixture();f.drag=True;f.gesture=True;f.frame()
    assert f.recenter_ctx.revision==1 and not f.drag
    order=events(f);reset=order.index('controls.reset');recenter=order.index('controller.recenter')
    assert reset<recenter and 'adapter.observe' in order[reset:recenter]
    f,_=fixture();f.manager.bInPOV=False;f.gesture=True;f.drag=True;f.frame()
    assert f.command_ctx is not None and not f.drag
    assert 'adapter.command.enter' in events(f)
    return {'gesture_ends_owned_drag_before_fresh_recenter_or_enter':True}

def key_and_map_reset():
    f,_=fixture();assert set(f['keys'].keys())=={'F4','F7','F8','F9'}
    f.drag=True;f['keys'].F9();assert not f.drag and f.recenter_ctx.revision==1
    order=events(f);assert order[-1]=='controller.recenter'
    assert order.index('controls.reset')<len(order)-1 and order.count('adapter.observe')==2
    clear(f);f.drag=True;f.map_hook()
    assert events(f)==['single.discard','grip.discard','dance.discard','controls.reset','tracking.discard','input.reset','controller.reset','adapter.reset']
    assert 'tracking.reset' not in events(f) and not any(x.startswith('native.') for x in events(f))
    assert f.events[4].revision==-1
    return {'CtrlF9_ends_drag_and_reobserves':True,'load_map_discards_without_old_world_writes':True}

def failure_transitions():
    f,_=fixture();f.fail_step=True;f.frame()
    order=events(f)
    assert 'controller.step' in order and 'controls.tick' in order and 'grip.tick' in order and 'input.tick' in order
    assert order[-3:]==['adapter.observe','adapter.observe_menu','adapter.visibility_context']
    assert any('calibration failed' in f.logs[i] for i in range(1,len(f.logs)+1))
    f,_=fixture();f.fail_status=True;f.frame();order=events(f)
    assert 'controls.tick' in order and 'grip.tick' in order and order[-3:]==['adapter.observe','adapter.observe_menu','adapter.visibility_context']
    assert f.controls_ctx.calibrated==False
    assert any('calibration status failed' in f.logs[i] for i in range(1,len(f.logs)+1))
    f,_=fixture();f.noctx=True;f.frame()
    assert f.controls_ctx is None and f.input_ctx is None
    f,_=fixture();f.calibrated=False;f.tracking_ok=False;f.frame()
    assert f.controls_ctx.calibrated==False and f.controls_ctx.tracking_ready==False
    return {'failed_calibration_keeps_controls_and_post_command_visibility_observation_running':True,
            'failed_calibration_status_keeps_controls_and_visibility_observation_running':True,'missing_context_propagates_without_commands':True,
            'uncalibrated_tracking_not_marked_ready':True}


def discovery_notifications_and_menu_dispatch():
    f,lua=fixture();f.frame();clear(f)
    f.frame();assert 'adapter.refresh' not in events(f)
    # A constructor callback must only mark dirty; even an unreadable object
    # cannot be inspected before its owner and components are initialized.
    unreadable=lua.eval("setmetatable({}, {__index=function()error('constructor object inspected')end})")
    for path in ('A_VR_MainPawn','A_VR_HManager','A_VR_Actor_MainMenu'):
        clear(f);f.notifications['/Script/Angelscript.'+path](unreadable)
        assert events(f)==[]
        f.frame();assert events(f).count('adapter.refresh')==1
    lua.execute('''local f=...
      local adapter=f.modules['adapter.lua'].open()
      adapter.menu_trigger_tick=function(ctx)
        f.event('menu.trigger',ctx);f.menu_click_seen=ctx.menu_click_consumer_ready
      end
    ''',f)
    for ready,scope in ((True,True),(True,False),(False,True),('true',True),(True,1)):
        clear(f);f.menu_consumer_ready=ready;f.menu_click_scope=scope;f.frame()
        order=events(f)
        assert order.count('menu.trigger')==1
        assert order.index('single.tick')<order.index('menu.trigger')<order.index('grip.tick')
        assert f.menu_click_seen==(ready is True and scope is True)
    return {'constructor_notifications_defer_inspection_and_refresh_once_next_frame':True,
            'no_steady_per_frame_discovery':True,
            'menu_dispatch_once_after_primary_input_with_strict_consumer_echo':True}

def native_menu_shortcut():
    f,_=fixture(actual_adapter=True)
    f['keys'].F4();assert f.native_menu==1
    f.manager.bInPOV=False;f['keys'].F4();assert f.native_menu==1
    f.manager.bInPOV=True;f.room.customManager.InHMode=False;f['keys'].F4();assert f.native_menu==1
    f.room.customManager.InHMode=True;f.pc.VRPawn=None;f['keys'].F4();assert f.native_menu==1
    return {'actual_main_and_adapter_CtrlF4_only_native_local_Hmode_POV':True,
            'outside_POV_Hmode_or_live_binding_does_not_toggle_menu':True}

def actual_controls_not_ready_gate():
    f,_=fixture(actual_controls=True);f.tracking_ok=False
    f.frame() # Release arms inputs.
    f.analog.OculusTouch_Left_Grip_Axis=1
    f.frame()
    assert not any(x.startswith('native.') for x in events(f)),events(f)
    f,_=fixture(actual_controls=True);f.calibrated=False
    f.frame();f.analog.OculusTouch_Left_Grip_Axis=1;f.frame()
    assert not any(x.startswith('native.') for x in events(f)),events(f)
    f,_=fixture(actual_controls=True);f.tracking_ok=False
    f.frame();f.down.OculusTouch_Left_Thumbstick_Click=True;f.frame()
    assert f.native_menu==1 and f.pawn.bHidden==True and f.pawn.GrabIndex==0
    assert [x for x in events(f) if x.startswith('native.')]==['native.menu']
    return {'actual_controls_reject_failed_tracking_and_uncalibrated_origins':True,
            'uncalibrated_menu_request_allowed_without_unhide_or_grip':True}

def actual_drag_gesture_reset():
    # Unreflected legacy helpers must not be replayed by the compatibility path.
    f,_=fixture(actual_controls=True,grip_enabled=False)
    f.frame();f.analog.OculusTouch_Left_Grip_Axis=1;f.frame()
    assert f.pawn.GrabIndex==0 and not f.drag
    assert not any(x.startswith('native.grab') for x in events(f))
    f.gesture=True;f.frame()
    assert f.pawn.GrabIndex==0 and not f.drag and f.recenter_ctx is not None
    order=events(f);recenter=order.index('controller.recenter')
    assert 'controls.reset' in order[:recenter] and 'adapter.observe' in order[:recenter]
    return {'unreflected_legacy_Grab_helpers_never_called':True,'gesture_remains_available_with_fresh_context':True}

def actual_controller_readiness():
    lua=LuaRuntime(unpack_returned_tuples=True)
    math3d=lua.execute(SOURCES['math3d.lua'].decode())
    con=lua.execute(SOURCES['controller.lua'].decode()).open(math3d,lua.table_from({'max_tracking_cm':1000}),lambda text:None)
    ctx=lua.execute('''
local pose={Translation={X=0,Y=0,Z=0},Rotation={X=0,Y=0,Z=0,W=1},Scale3D={X=1,Y=1,Z=1}}
local ctx={key='binding',in_pov=false,tracking=true,target_key='participant',parent_pose=pose,
 head_pose={Translation={X=20,Y=-15,Z=150},Rotation={X=0,Y=0,Z=0,W=1},Scale3D={X=1,Y=1,Z=1}},
 pawn_location={X=100,Y=200,Z=300},pawn_yaw=45}
ctx.read_scene=function()return pose end
ctx.write_scene=function(value)
 pose={Translation={X=value.Translation.X,Y=value.Translation.Y,Z=value.Translation.Z},
 Rotation={X=value.Rotation.X,Y=value.Rotation.Y,Z=value.Rotation.Z,W=value.Rotation.W},
 Scale3D={X=value.Scale3D.X,Y=value.Scale3D.Y,Z=value.Scale3D.Z}}
end
return ctx
''')
    assert con.is_calibrated(ctx)==False
    con.step(ctx);ctx.in_pov=True;con.step(ctx);assert con.is_calibrated(ctx)==True
    ctx.tracking=False;assert con.is_calibrated(ctx)==False
    ctx.tracking=True;ctx.target_key='different-participant';assert con.is_calibrated(ctx)==False
    ctx.target_key='participant';ctx.key='different-binding';assert con.is_calibrated(ctx)==False
    ctx.key='binding';ctx.read_scene().Translation.X+=5;assert con.is_calibrated(ctx)==False
    return {'actual_controller_calibration_binding_tracking_participant_and_owned_scene_gate':True}

def actual_adapter_input_context():
    f,_=fixture(actual_adapter=True)
    a=f.actual_adapter;c=a.input_context(a.observe())
    assert c.menu_open==False and c.default_input_active==False and c.in_h_mode==True
    f.default_active=True;assert a.input_context(a.observe()).default_input_active==True
    f.default_unknown=True;assert a.input_context(a.observe()).default_input_active is None
    f.default_unknown=False;f.mapping_reflection_missing=True
    count=f.mapping_query_calls
    assert a.input_context(a.observe()).default_input_active is None and f.mapping_query_calls==count
    f.mapping_reflection_missing=False;f.default_active=1
    assert a.input_context(a.observe()).default_input_active is None
    f.default_active=False;assert a.input_context(a.observe()).default_input_active==False
    f.menu.bVisible=True
    assert a.input_context(a.observe()).menu_open==True
    f.menu.bVisible=False;f.menu.Widget.collision=1
    assert a.input_context(a.observe()).menu_open==True # Closing animation still collides.
    f.menu.Widget.collision=0;f.menu.bLeftDrag=True
    assert a.input_context(a.observe()).menu_open==True
    f.menu.bLeftDrag=False;f.pawn.VRWidgetInteractionRight.hover=True
    c=a.input_context(a.observe())
    assert c.menu_open==False and c.ui_trigger_hover!=True
    f.pawn.VRWidgetInteractionRight.hover=False;f.menu.bRightDrag=None
    assert a.input_context(a.observe()).menu_open==True # Unknown is fail closed.
    f.menu.bRightDrag=False;f.menu.world=f.world # Fresh valid menu still eligible.
    assert a.input_context(a.observe()).menu_open==False
    assert a.input_context(None) is None
    return {'default_config_POV_controls_scans_native_menu':True,'closing_collision_drag_unknown_keep_menu_blocking_stale_hover_does_not':True,
            'local_subsystem_default_mapping_boolean_and_unknown_propagated':True,'nil_context_supported':True,
            'noncallable_interface_member_bypassed_by_explicit_UFunction_receiver':True,
            'missing_reflection_native_error_or_nonboolean_remain_unknown_then_recover':True}

def actual_menu_transition_fresh():
    f,_=fixture(actual_adapter=True,actual_controls=True)
    f.frame();assert f.input_ctx is not None, [f.logs[i] for i in range(1,len(f.logs)+1)]
    assert f.input_ctx.menu_open==False
    f.down.OculusTouch_Left_Thumbstick_Click=True;f.frame()
    assert f.native_menu==1 and f.input_ctx.menu_open==True
    return {'actual_controls_ToggleMenu_state_seen_by_actual_adapter_before_gesture':True}


def dance_fixture():
    # Exercise the new main.lua fallback with actual POV controls and an
    # instrumented dance transaction. No H-manager camera context is returned.
    f,lua=fixture(actual_controls=True)
    f.noctx=True;f.menu_fallback=True;f.in_dance=True
    f.manager.bInPOV=False;f.room.customManager.InHMode=False
    f.pawn.bOperateDisabled=True;f.pawn.bHBlending=False
    f.calibrated=False;f.tracking_ok=False
    return f,lua


def assert_dance_menu_only(f):
    order=events(f)
    assert not any(x.startswith('native.') for x in order),order
    assert 'controller.recenter' not in order and not any(x.startswith('adapter.command.') for x in order),order
    assert f.pawn.bHidden==True and f.pawn.GrabIndex==0 and not f.drag
    assert f.pawn.bOperateDisabled==True and f.pawn.bHBlending==False
    for i in range(1,len(f.events)+1):
        e=f.events[i]
        if e.name=='controller.step':
            assert e.in_pov is None or (e.in_pov==False and e.menu_only==True),'dance fallback was treated as active POV'
        if e.name=='dance.toggle':
            assert e.in_pov==False and e.in_dance==True and e.menu_only==True


def dance_keyboard_menu_callback():
    f,_=dance_fixture()
    f['keys'].F4()
    assert f.dance_toggles==1 and f.dance_right==True and f.menu.bVisible==True
    assert f.dance_ctx.menu_only==True and f.dance_ctx.in_pov==False
    assert 'controller.step' not in events(f)
    f['keys'].F4()
    assert f.dance_toggles==2 and f.menu.bVisible==False
    assert_dance_menu_only(f)
    return {'actual_main_CtrlF4_uses_dance_toggle_with_non_HPOV_menu_fallback':True,
            'open_close_without_camera_calibration_recenter_native_Grip_POV_or_Pawn_visibility_writes':True}


def dance_thumbstick_callback_and_release():
    f,_=dance_fixture()
    f.frame() # Arm the actual controls after a released sample.
    f.analog.OculusTouch_Left_Grip_Axis=1
    f.down.OculusTouch_Left_Thumbstick_Click=True
    f.frame()
    assert f.dance_toggles==1 and f.dance_right==False and f.menu.bVisible==True
    assert f.input_ctx.menu_open==True and f.input_ctx.menu_only==True
    f.frame();assert f.dance_toggles==1 # A held click cannot repeat.
    f.down.OculusTouch_Left_Thumbstick_Click=False;f.frame()
    f.down.OculusTouch_Left_Thumbstick_Click=True;f.frame()
    assert f.dance_toggles==2 and f.menu.bVisible==False and f.input_ctx.menu_open==False
    f.down.OculusTouch_Left_Thumbstick_Click=False;f.frame()
    f.down.OculusTouch_Right_Thumbstick_Click=True;f.frame()
    assert f.dance_toggles==3 and f.dance_right==True
    assert_dance_menu_only(f)
    return {'actual_main_and_actual_controls_left_right_Thumbstick_route_to_dance_callback':True,
            'held_click_requires_release_and_menu_change_is_reobserved':True,
            'held_Grip_in_uncalibrated_dance_does_not_move_or_unhide_Pawn':True}


def dance_gate_and_map_discard():
    f,_=dance_fixture();f.dance_allowed=False
    f.frame();f.down.OculusTouch_Left_Thumbstick_Click=True;f.frame()
    assert f.dance_toggles is None and 'dance.toggle' not in events(f)
    assert_dance_menu_only(f)
    f,_=dance_fixture();f['keys'].F4();assert f.menu.bVisible==True
    clear(f)
    f.pawn.valid=False;f.pc.valid=False;f.menu.valid=False
    f.map_hook()
    assert events(f)==['single.discard','grip.discard','dance.discard','controls.reset','tracking.discard','input.reset','controller.reset','adapter.reset'],events(f)
    assert f.dance_discarded==True and not any(x.startswith('native.') for x in events(f))
    return {'actual_controls_refuse_unapproved_dance_menu_context':True,
            'actual_main_map_hook_discards_dance_before_invalid_old_world_references_without_native_restore':True}


def grip_main_fresh_and_shortcuts():
    f,_=fixture();f.grip_result.moved=True;f.grip_result.grabbing=True;f.frame()
    assert f.grip_ctx.revision==0 and f.input_ctx.revision==1
    order=events(f);gi=order.index('grip.tick');ii=order.index('input.tick')
    assert order[gi+1:ii]==['adapter.observe','adapter.observe_menu','controller.is_calibrated','tracking.ready','adapter.input_context']
    for key,operation in [('F7','adapter.command.toggle'),('F8','adapter.command.cycle'),('F9','controller.recenter')]:
        f,_=fixture();f.grip_drag=True;f['keys'][key]()
        order=events(f);assert order.index('grip.reset')<order.index(operation)
        assert f.grip_drag==False and 'adapter.observe' in order[order.index('grip.reset'):order.index(operation)]
    f,_=fixture();f.grip_drag=True;f.gesture=True;f.frame()
    order=events(f);assert order.index('grip.reset')<order.index('controller.recenter')
    return {'pure_translation_reobserved_before_gesture':True,'all_POV_shortcuts_end_owned_Grip_before_fresh_camera_command':True}


def actual_grip_menu_reset_and_discard():
    f,_=fixture(actual_grip=True,actual_controls=True)
    f.frame();f.analog.OculusTouch_Left_Grip_Axis=1;f.frame()
    assert f.actual_grip.readiness().grabbing==True
    f.hand_position.Z=3;f.frame();assert f.position.Z==98
    clear(f);f.down.OculusTouch_Left_Thumbstick_Click=True;f.frame()
    assert f.native_menu==1 and f.actual_grip.readiness().grabbing==False
    assert f.position.Z==98 and events(f).index('grip.reset')<events(f).index('native.menu')
    assert f.input_ctx.menu_open==True
    f.frame();assert f.position.Z==98
    f.down.OculusTouch_Left_Thumbstick_Click=False;f.frame()
    f.down.OculusTouch_Left_Thumbstick_Click=True;f.frame()
    assert f.native_menu==2 and f.actual_grip.readiness().grabbing==False
    f.hand_position.Z=10;f.frame();assert f.position.Z==98 # Held Grip cannot restart after close.
    assert f.consumer_count==1 and f.consumer_closes is None
    clear(f);f.pawn.valid=False;f.pc.valid=False;f.map_hook()
    assert f.consumer_closes==1 and not any(x.startswith('native.') for x in events(f))
    return {'actual_main_menu_wrapper_releases_mod_Grip_before_native_toggle':True,
            'menu_cycle_retains_consumer_requires_Grip_release_no_stale_delta':True,
            'map_hook_closes_only_own_consumer_without_old_Pawn_calls':True}


def actual_grip_free_POV_modes_and_failures():
    for pov in (False,True):
        f,_=fixture(actual_grip=True,actual_controls=True)
        f.manager.bInPOV=pov;f.room.customManager.InHMode=pov;f.grip_mode='pov:0' if pov else 'free'
        f.frame();f.analog.OculusTouch_Left_Grip_Axis=1;f.frame()
        assert f.actual_grip.readiness().grabbing==True
        f.hand_position.Z=-2;f.frame();assert f.position.Z==103
        assert not any(x in ('native.grab_start','native.grabbing','native.grab_end','native.turn','native.pivot_turn') for x in events(f))
        f.grip_mode='pov:1' if pov else 'new-free-mode';f.hand_position.Z=-20;f.frame()
        assert f.actual_grip.readiness().grabbing==False and f.position.Z==103
        f.frame();assert f.position.Z==103
    f,_=fixture(actual_grip=True,actual_controls=True);f.consumer_prepared=False
    f.frame();f.analog.OculusTouch_Left_Grip_Axis=1;f.hand_position.Z=25;f.frame()
    assert f.position.Z==100 and f.actual_grip.readiness().grabbing==False
    f,_=fixture(actual_grip=True,actual_controls=True);f.frame()
    f.analog.OculusTouch_Left_Grip_Axis=1;f.frame();f.consumer_ready=False;f.hand_position.Z=25;f.frame()
    assert f.position.Z==100 and f.actual_grip.readiness().grabbing==False
    f,_=dance_fixture();f.grip_result.moved=True;f.grip_result.grabbing=True;f.frame()
    assert f.grip_drag==False and not any(x.startswith('native.') for x in events(f))
    return {'actual_Grip_free_and_calibrated_POV_translate_below_floor_without_rotation':True,
            'mode_or_target_change_disarms_without_applying_old_delta':True,
            'consumer_failure_and_dance_disable_movement':True}


def actual_modern_controls_no_legacy_drag_snap_latch():
    f,lua=fixture(actual_controls=True)
    # Exercise the optional legacy turn path only with the new stick owner disabled.
    f.config.view_rotation=lua.table_from({'enabled':False})
    # Real controls get the new default settings before their first frame.
    f.config.pov_controls.turn=True;f.config.pov_controls.snap_turn_degrees=30
    f.frame();f.analog.OculusTouch_Left_Grip_Axis=1;f.frame()
    assert f.pawn.GrabIndex==0 and not f.drag
    assert not any(x in ('native.grab_start','native.grabbing','native.grab_end') for x in events(f))
    f.analog.OculusTouch_Left_Grip_Axis=0;f.frame()
    f.analog.OculusTouch_Right_Thumbstick_X=1;f.frame();assert f.turns==1 and f.turn_degrees==30
    f.frame();assert f.turns==1
    f.analog.OculusTouch_Right_Thumbstick_X=-1;f.frame();assert f.turns==1
    f.analog.OculusTouch_Right_Thumbstick_X=0;f.frame()
    f.analog.OculusTouch_Right_Thumbstick_X=-1;f.frame();assert f.turns==2 and f.turn_degrees==-30
    assert 'native.turn' not in events(f)
    return {'new_Grip_config_suppresses_old_native_grab_callbacks':True,
            'POV_pivot_turn_once_per_neutral_armed_deflection_no_hold_or_reverse_repeat':True}


def actual_adapter_free_without_HManager():
    f,_=fixture(actual_adapter=True,no_manager=True)
    a=f.actual_adapter
    assert a.observe() is None # Camera calibration still requires its own manager.
    ctx=a.input_context(a.observe_menu(None))
    assert ctx is not None and ctx.in_pov==False and ctx.in_dance!=True
    assert ctx.grip_identity is not None and ctx.grip_mode is not None and ctx.grip_allowed==True
    assert ctx.grip_sample is not None and ctx.grip_move is not None and ctx.grip_clench is not None
    f.menu.bVisible=True
    assert a.input_context(a.observe_menu(None)).grip_allowed==False
    f.menu.bVisible=False;f.pawn.bOperateDisabled=True
    assert a.input_context(a.observe_menu(None)).grip_allowed==True
    f.pawn.bOperateDisabled=False;f.pawn.bVRReady=False
    blocked=a.input_context(a.observe_menu(None))
    assert blocked is None or blocked.grip_allowed!=True
    f.pawn.bVRReady=True;f.pc.VRPawn=None
    assert a.observe_menu(None) is None
    return {'actual_adapter_local_free_VR_does_not_require_HManager_for_Grip':True,
            'role_operation_flag_does_not_block_camera':True,
            'menu_not_ready_and_Pawn_replacement_reject_free_movement':True}


def single_tick(f,elapsed=0):
    f.input_time=f.input_time+elapsed;f.frame()


def singlehand_actual_main_no_keyboard():
    f,_=fixture(actual_single=True,actual_controls=True,no_keyboard=True)
    assert len(f['keys'])==0
    f.manager.bInPOV=False;f.grip_mode='free'
    single_tick(f)
    f.analog.OculusTouch_Right_Grip_Axis=1;single_tick(f)
    f.analog.OculusTouch_Right_Trigger_Axis=1;single_tick(f)
    order=events(f);action=order.index('adapter.command.toggle')
    assert f.command_ctx is not None and f.manager.bInPOV==True
    assert 'grip.reset' in order[:action] and 'controls.reset' in order[:action]
    assert 'adapter.observe' in order[order.index('grip.reset'):action]
    assert 'controller.step' in order[action+1:] and 'tracking.tick' in order[action+1:]
    assert not any('Key' in f.logs[i] for i in range(1,len(f.logs)+1))
    assert f.single_consumers==1
    f.analog.OculusTouch_Right_Grip_Axis=0;f.analog.OculusTouch_Right_Trigger_Axis=0;single_tick(f)
    # B retains the native exit route. This fixture has no keyboard API.
    clear(f);f.down.OculusTouch_Right_B_Click=True
    single_tick(f,0.5)
    assert not any(x.startswith('adapter.command.') or x=='controller.recenter' for x in events(f))
    return {'actual_main_and_actual_singlehand_operate_without_any_keyboard_globals':True,
            'selected_Grip_Trigger_resets_Grip_and_reobserves_before_native_POV_enter':True,
            'mutation_recalibrates_and_updates_tracking_before_controls':True,
            'B_does_not_become_a_mod_command':True}


def singlehand_Demo_combo_toggle_and_stick_cycle():
    f,_=fixture(actual_single=True,no_keyboard=True);single_tick(f)
    f.analog.OculusTouch_Right_Grip_Axis=1;f.analog.OculusTouch_Right_Trigger_Axis=1
    single_tick(f);single_tick(f)
    assert events(f).count('adapter.command.toggle')==1 and f.manager.bInPOV==False
    assert 'controller.recenter' not in events(f) and 'adapter.command.leave' not in events(f)
    f.analog.OculusTouch_Right_Grip_Axis=0;f.analog.OculusTouch_Right_Trigger_Axis=0;single_tick(f)
    f.analog.OculusTouch_Right_Grip_Axis=1;f.analog.OculusTouch_Right_Trigger_Axis=1
    single_tick(f);single_tick(f)
    assert events(f).count('adapter.command.toggle')==2 and f.manager.bInPOV==True
    f.analog.OculusTouch_Right_Grip_Axis=0;f.analog.OculusTouch_Right_Trigger_Axis=0;single_tick(f)
    f.down.OculusTouch_Right_Thumbstick_Click=True;single_tick(f);single_tick(f)
    assert events(f).count('adapter.command.cycle')==1 and f.native_menu is None
    return {'same_hand_Grip_Trigger_toggles_POV_only_after_full_release':True,
            'selected_Thumbstick_click_cycles_POV_once_instead_of_menu':True}


def singlehand_menu_dance_and_map_discard():
    f,_=fixture(actual_single=True,actual_controls=True,no_keyboard=True)
    f.noctx=True;f.menu_fallback=True;f.manager.bInPOV=False;f.room.customManager.InHMode=False
    single_tick(f);f.grip_drag=True;f.down.OculusTouch_Right_A_Click=True;single_tick(f,0.01)
    assert f.native_menu is None and f.dance_toggles is None
    assert not any(x.startswith('adapter.command.') or x=='controller.recenter' for x in events(f))
    f,_=fixture(actual_single=True,actual_controls=True,no_keyboard=True)
    f.noctx=True;f.menu_fallback=True;f.in_dance=True;f.manager.bInPOV=False;f.room.customManager.InHMode=False
    f.pawn.bOperateDisabled=True;single_tick(f)
    f.down.OculusTouch_Right_A_Click=True;single_tick(f,0.01)
    assert f.dance_toggles is None and f.native_menu is None
    assert not any(x.startswith('adapter.command.') or x=='controller.recenter' for x in events(f))
    assert f.pawn.bOperateDisabled==True and f.pawn.bHidden==True
    clear(f);f.pawn.valid=False;f.pc.valid=False;f.map_hook()
    assert f.single_closes==1 and not any(x.startswith('native.') for x in events(f))
    assert events(f).index('single.discard')<events(f).index('adapter.reset')
    return {'idle_A_is_not_dispatched_by_BetterVR':True,
            'dance_A_is_not_dispatched_by_BetterVR':True,
            'map_hook_closes_consumer_wrapper_without_old_Pawn_writes':True}


def singlehand_shared_actual_Grip_and_partial_Trigger():
    f,_=fixture(actual_single=True,actual_grip=True,actual_controls=True,no_keyboard=True)
    single_tick(f);f.analog.OculusTouch_Right_Grip_Axis=1;single_tick(f)
    assert f.actual_grip.readiness().grabbing==True
    f.hand_position.Z=3;single_tick(f);assert f.position.Z==98
    assert f.single_consumers==1 and f.consumer_count is None
    f.analog.OculusTouch_Right_Trigger_Axis=0.4;f.hand_position.Z=30;single_tick(f)
    assert f.position.Z==98 and f.actual_grip.readiness().grabbing==False
    assert f.grip_ctx.singlehand_suppress_grip==True
    f.analog.OculusTouch_Right_Trigger_Axis=1;single_tick(f)
    assert events(f).count('adapter.command.toggle')==1 and f.position.Z==98
    assert f.manager.bInPOV==False and 'controller.recenter' not in events(f)
    clear(f);f.pawn.valid=False;f.pc.valid=False;f.map_hook()
    assert f.single_closes==1 and 'consumer.close' not in events(f)
    assert not any(x.startswith('native.') for x in events(f))
    return {'actual_main_injects_singlehand_owned_consumer_into_actual_Grip_controller':True,
            'partial_Trigger_stops_Grip_before_combo_without_duplicate_context':True,
            'map_discard_closes_unified_context_exactly_once':True}


def shared_Grip_waits_for_first_experiment_scope():
    f,_=fixture(actual_single=True,actual_grip=True,actual_controls=True,no_keyboard=True)
    f.manager.bInPOV=False;f.room.customManager.InHMode=False;f.grip_mode='free'
    single_tick(f)
    assert f.single_consumers==1 and not f.actual_grip.readiness().consumer_ready
    assert 'waiting for the shared experiment Grip consumer' in f.actual_grip.readiness().reason
    f.room.customManager.InHMode=True;f.grip_mode='H:free';single_tick(f)
    assert f.single_consumers==1 and f.actual_grip.readiness().consumer_ready
    f.analog.OculusTouch_Right_Grip_Axis=1;single_tick(f)
    assert f.actual_grip.readiness().grabbing==True
    f.hand_position.Z=3;single_tick(f)
    assert f.position.Z==98 and f.single_consumers==1
    return {'idle_native_passthrough_does_not_poison_shared_Grip_preparation':True,
            'first_deployed_experiment_binds_once_and_Grip_translation_works':True}


def touch_after_controls_menu_and_move_gates():
    f,_=fixture(actual_single=True,no_keyboard=True,actual_touch=True)
    single_tick(f)
    assert f.actual_touch.readiness().armed
    clear(f);f.touch_hit=True;single_tick(f,.05)
    order=events(f)
    assert order.index('grip.tick')<order.index('touch.context')<order.index('touch.haptic')
    assert f.touch_pulses==1
    f.menu.bVisible=True;single_tick(f,.4)
    assert not f.actual_touch.readiness().armed and f.touch_pulses==1
    f.menu.bVisible=False;single_tick(f,.5)
    assert f.touch_pulses==1 # Held contact cannot re-enter on menu close.
    f.touch_hit=False;single_tick(f,.05)
    f.grip_result.grabbing=True;single_tick(f,.05)
    assert not f.actual_touch.readiness().armed
    return {'feedback_runs_after_camera_and_Grip_with_fresh_grabbing_state':True,
            'menu_and_viewpoint_drag_prevent_new_feedback_and_require_separation':True}


def touch_leave_failure_and_map_isolation():
    f,_=fixture(actual_single=True,no_keyboard=True,actual_touch=True)
    single_tick(f);f.touch_hit=True;single_tick(f,.05)
    f.analog.OculusTouch_Right_Grip_Axis=1;f.analog.OculusTouch_Right_Trigger_Axis=1
    single_tick(f,.05)
    assert events(f).count('adapter.command.toggle')==1 and not f.actual_touch.readiness().armed
    assert f.manager.bInPOV==False and 'controller.recenter' not in events(f)
    f.analog.OculusTouch_Right_Grip_Axis=0;f.analog.OculusTouch_Right_Trigger_Axis=0
    f.touch_adapter_failure=True;clear(f);single_tick(f,.1)
    assert 'controller.step' in events(f) and 'grip.tick' in events(f)
    f.touch_adapter_failure=False;clear(f);single_tick(f,.1)
    assert 'controller.step' in events(f) and f.touch_pulses==1
    clear(f);f.pawn.valid=False;f.pc.valid=False;f.map_hook()
    assert events(f).index('touch.adapter.discard')<events(f).index('adapter.reset')
    assert not any(x.startswith('native.') or x=='touch.haptic' for x in events(f))
    broken,_=fixture(actual_touch=True,touch_open_failure=True,no_keyboard=True)
    broken.frame()
    assert 'controller.step' in events(broken) and 'grip.tick' in events(broken)
    return {'same_target_leave_disarms_touch_without_waiting_for_large_position_jump':True,
            'touch_native_errors_and_startup_failure_preserve_existing_VR_controls':True,
            'map_discard_does_not_emit_feedback_or_write_old_objects':True}


def preview_and_stick_turn_input_ownership():
    for priority in (True, None):
        f,_=fixture();f.new_controls=True;f.mock_pose_allowed=True
        f.native_trigger_priority=priority;f.frame()
        assert f.single_ctx.h_controls_scope_ready==False
        assert f.pose_ctx.pose_allowed==False and f.controls_ctx.pose_stick_owned==False
    f,_=fixture();f.new_controls=True;f.mock_pose_allowed=True
    f.config.singlehand.enabled=True
    f.grip_drag=True;f.frame()
    rotation_event=next(f.events[i] for i in range(1,len(f.events)+1) if f.events[i].name=='rotation.tick')
    assert rotation_event.grip_active==True
    clear(f)
    f.rotation_moved=True;f.rotation_grip_suppressed=True;f.frame()
    assert f.grip_ctx.singlehand_suppress_grip==True
    assert f.controls_ctx.stick_view_owned==True
    f.rotation_moved=False;f.frame()
    assert f.grip_ctx.singlehand_suppress_grip==True
    f.rotation_grip_suppressed=False;f.frame()
    assert f.grip_ctx.singlehand_suppress_grip==False
    return {'preview_and_unknown_native_priority_disable_mod_H_axes':True,
            'previous_frame_Grip_translation_owner_reaches_rotation_context':True,
            'stick_turn_suppresses_Grip_after_fresh_observation_until_module_releases':True,
            'new_stick_owner_blocks_duplicate_legacy_POV_turn':True}


def new_h_controls_freshness_and_discard():
    f,_=fixture();f.new_controls=True;f.rotation_moved=True;f.rotation_started=True;f.mock_pose_allowed=True
    f.frame()
    assert f.pose_ctx.revision==1 and f.grip_ctx.revision==1
    assert f.single_ctx.h_controls_scope_ready==True and f.controls_ctx.pose_stick_owned==True
    order=events(f)
    ri=order.index('rotation.tick');pi=order.index('pose.tick')
    assert 'grip.reset' in order[ri:pi] and 'adapter.observe' in order[ri:pi]
    f.rotation_started=False;clear(f);f.frame();order=events(f)
    ri=order.index('rotation.tick');pi=order.index('pose.tick')
    assert 'grip.reset' not in order[ri:pi] and 'adapter.observe' in order[ri:pi]
    clear(f);f.map_hook();order=events(f)
    assert order[:3]==['rotation.discard','pose.discard','pose.adapter.discard']
    assert not any(x.startswith('native.') for x in order)
    failed,_=fixture();failed.new_controls=True;failed.mock_pose_allowed=True;failed.scope_failed=True
    failed.frame()
    assert failed.pose_ctx.pose_allowed==False and failed.controls_ctx.pose_stick_owned==False
    failed.rotation_moved=True;clear(failed);failed.frame()
    assert failed.pose_ctx.pose_allowed==False and failed.controls_ctx.pose_stick_owned==False
    return {'rotation_reobserved_before_pose_grip':True,'continuous_rotation_resets_grip_only_on_start':True,
            'H_axes_owned_prevent_duplicate_snap':True,'map_discards_without_old_world_writes':True}

def menu_callback_reobserve_before_controls():
    f,lua=fixture();f.new_controls=True;f.mock_pose_allowed=True;f.scope_failed=True
    lua.execute('''local f=...
      f.adapter.menu_trigger_tick=function(ctx)
        f.event('menu.trigger',ctx);f.revision=f.revision+1
        return {changed=true,pressed=true,error='callback changed UI then failed'}
      end
    ''',f)
    f.frame();order=events(f)
    assert f.pose_ctx.revision==1 and f.grip_ctx.revision==1
    assert f.pose_ctx.pose_allowed==False and f.controls_ctx.pose_stick_owned==False
    assert f.grip_ctx.singlehand_suppress_grip==True
    assert 'adapter.observe' in order[order.index('menu.trigger'):order.index('rotation.tick')]
    return {'UI_mutation_or_partial_callback_failure_reobserved_before_remaining_controls':True,
            'reobservation_cannot_restore_unconsumed_H_axes':True}

def free_snapshot_fallback_tracking_boundary():
    for ready in (False,True):
        f,_=fixture();f.noctx=True;f.menu_fallback=True;f.baseline_ready=ready
        f.frame()
        tracking_event=next(f.events[i] for i in range(1,len(f.events)+1) if f.events[i].name=='tracking.tick')
        assert tracking_event.menu_only==(True if ready else None)
        assert tracking_event.in_pov==(False if ready else None)
        controller_event=next(f.events[i] for i in range(1,len(f.events)+1) if f.events[i].name=='controller.step')
        assert controller_event.menu_only==True
    return {'unknown_fallback_does_not_imply_tracking_exit':True,'known_free_snapshot_reaches_controller_before_input':True}

def optional_initialization_failure_preserves_core():
    for name in ('view_rotation.lua','pose_adapter.lua','pose_controls.lua',
                 'pov_visibility_adapter.lua','pov_visibility.lua'):
        f,_=fixture(no_keyboard=True,optional_failure=name)
        assert f.frame()==False
        order=events(f)
        assert 'controller.step' in order and 'single.tick' in order and 'grip.tick' in order and 'input.tick' in order
        clear(f);f.map_hook();f.frame()
        assert 'grip.tick' in events(f)
    f,_=fixture(no_keyboard=True,bad_pose_rate=True)
    f.mock_pose_allowed=True;f.new_controls=True;f.frame()
    assert f.controls_ctx.pose_stick_owned==False and 'grip.tick' in events(f)
    assert any('POSE CONTROLS DISABLED' in f.logs[i] for i in range(1,len(f.logs)+1))
    return {'optional_open_failures_preserve_frame_camera_grip_and_menu_controls':True,
            'actual_invalid_pose_rate_disables_only_pose':True,'cleanup_safe_after_partial_initialization':True}

def visibility_after_commands_and_isolation():
    f,_=fixture();f.visibility_test=True
    f.frame();order=events(f)
    assert order.index('input.tick')<order.index('visibility.context')<order.index('visibility.tick')
    assert f.visibility_ctx is not None
    f.visibility_failure=True;clear(f);f.frame();order=events(f)
    assert 'grip.tick' in order and 'visibility.discard' in order
    f.visibility_failure=False;clear(f);f.frame()
    assert 'visibility.tick' in events(f)
    clear(f);f.map_hook();order=events(f)
    assert order.index('visibility.discard')<order.index('adapter.reset')
    assert order.index('visibility.adapter.discard')<order.index('adapter.reset')
    assert not any(x.startswith('native.') for x in order)
    return {'post_input_visibility_correction':True,'failure_preserves_controls_then_recovers':True,'map_discards_no_old_world_writes':True}

def visibility_post_command_context_is_normalized():
    f,_=fixture();f.visibility_test=True;f.raw_scope_missing=True
    f.frame();order=events(f)
    vi=order.index('visibility.context')
    assert order[vi-1]=='adapter.visibility_context'
    assert f.visibility_ctx.in_h_mode==True and f.visibility_ctx.in_dance==False
    actual,_=fixture(actual_adapter=True)
    raw=actual.actual_adapter.observe()
    assert raw.in_h_mode is None
    normalized=actual.actual_adapter.visibility_context(raw)
    assert normalized.in_h_mode==True and normalized.in_dance==False
    return {'raw_post_command_observation_is_normalized_before_visibility':True,
            'explicit_H_and_dance_scope_reaches_visibility_adapter':True}

def actual_main_real_visibility_reentry_and_late_native_hide():
    f,_=fixture(actual_visibility=True,no_keyboard=True)
    f.raw_scope_missing=True;f.manager.bInPOV=False
    f.frame();assert f.visibility_writes==0
    f.manager.bInPOV=True;f.frame()
    assert f.visible_male.bHidden==False and f.visibility_writes==1 and f.visible_other.bHidden==True
    f.visible_male.bHidden=True  # Native callback after this frame's correction.
    f.frame();assert f.visibility_writes==2 and f.visible_male.bHidden==False
    f.frame();assert f.visibility_writes==2
    f.manager.bInPOV=False;f.frame();assert f.visibility_writes==2
    f.manager.bInPOV=True;f.visible_male.bHidden=True;f.frame()
    assert f.visibility_writes==3 and f.visible_male.display==2
    f.visible_performer.IsxHideModeT=True;f.visible_male.bHidden=True;f.frame()
    assert f.visibility_writes==3 and f.visible_male.bHidden==True
    return {'actual_main_and_real_visibility_modules_repair_second_entry':True,
            'late_native_hide_repaired_next_frame_stable_frame_zero_writes':True,
            'nonselected_actor_display_settings_and_global_hide_preserved':True}

case('character_visibility_post_commands_failure_and_map_isolation',visibility_after_commands_and_isolation)
case('character_visibility_post_command_context_normalized',visibility_post_command_context_is_normalized)
case('actual_main_real_visibility_reentry_and_late_hide',actual_main_real_visibility_reentry_and_late_native_hide)
case('menu_callback_mutation_reobserve_and_consumption_gates',menu_callback_reobserve_before_controls)
case('free_snapshot_fallback_tracking_boundary',free_snapshot_fallback_tracking_boundary)
case('optional_initialization_failure_preserves_core',optional_initialization_failure_preserves_core)
case('preview_and_stick_turn_input_ownership',preview_and_stick_turn_input_ownership)
case('H_controls_scope_rotation_fresh_observation_and_discard',new_h_controls_freshness_and_discard)
case('main_calibrate_tracking_ready_controls_order',main_order)
case('post_controls_fresh_observation_before_gesture',after_movement_menu_fresh)
case('gesture_stops_owned_drag_before_recenter_or_enter',gesture_owned_drag)
case('keyboard_drag_end_and_map_discard_order',key_and_map_reset)
case('failed_or_missing_context_transitions',failure_transitions)
case('deferred_discovery_and_explicit_menu_dispatch',discovery_notifications_and_menu_dispatch)
case('actual_adapter_native_POV_only_CtrlF4',native_menu_shortcut)
case('actual_controls_tracking_readiness_gate',actual_controls_not_ready_gate)
case('actual_controls_gesture_release_fresh_context',actual_drag_gesture_reset)
case('actual_controller_readiness_matches_owned_scene',actual_controller_readiness)
case('actual_adapter_menu_closing_and_default_mapping_scope',actual_adapter_input_context)
case('actual_native_menu_state_reobserved_for_gesture',actual_menu_transition_fresh)
case('actual_main_dance_CtrlF4_menu_only_callback',dance_keyboard_menu_callback)
case('actual_main_dance_actual_controls_Thumbstick_latch',dance_thumbstick_callback_and_release)
case('actual_main_dance_menu_gate_and_map_discard',dance_gate_and_map_discard)
case('actual_main_Grip_translation_fresh_observation_and_shortcuts',grip_main_fresh_and_shortcuts)
case('actual_main_actual_Grip_menu_lifecycle_and_map_discard',actual_grip_menu_reset_and_discard)
case('actual_main_actual_Grip_free_POV_mode_and_failure_gates',actual_grip_free_POV_modes_and_failures)
case('actual_controls_modern_Grip_suppression_and_snap_turn_latch',actual_modern_controls_no_legacy_drag_snap_latch)
case('actual_adapter_free_Grip_contract_without_HManager',actual_adapter_free_without_HManager)
case('actual_main_singlehand_no_keyboard_globals',singlehand_actual_main_no_keyboard)
case('actual_main_singlehand_Demo_combo_toggle_and_stick_cycle',singlehand_Demo_combo_toggle_and_stick_cycle)
case('actual_main_singlehand_free_dance_menu_and_discard',singlehand_menu_dance_and_map_discard)
case('actual_main_singlehand_shared_Grip_and_partial_Trigger',singlehand_shared_actual_Grip_and_partial_Trigger)
case('actual_main_shared_Grip_deferred_until_first_experiment',shared_Grip_waits_for_first_experiment_scope)
case('actual_main_touch_order_menu_and_viewpoint_drag',touch_after_controls_menu_and_move_gates)
case('actual_main_touch_leave_failure_and_map_isolation',touch_leave_failure_and_map_isolation)

unchanged=all((SCRIPTS/name).read_bytes()==data for name,data in SOURCES.items())
result={'scope':'actual main.lua executed via Lupa; instrumented module order and dance transaction callbacks plus actual adapter, POV controls, pure-translation Grip controller and single-hand button state machine with strict UObject/native input fixtures',
        'configurations':'Legacy controls, default Demo-style selected-hand controls with keyboard APIs absent, and actual touch feedback through main with strict adapter callbacks.',
        'passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
        'source_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in SOURCES.items()},
        'source_unchanged_during_verification':unchanged,
        'limits':'Offline mocks execute the actual main, adapter, POV controls, pure-translation Grip controller and selected-hand button state machine with prepared candidate consumers and a collision adapter. Dance transaction is instrumented; its native behavior needs separate dance verification. These checks do not establish live UE4SS, real Enhanced Input consumption, collision geometry, stereo visibility or headset comfort.'}
(ROOT/'integration-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False,indent=2))
raise SystemExit(0 if result['passed'] else 1)
