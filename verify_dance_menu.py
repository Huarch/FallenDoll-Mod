"""Real-Lua offline dance-menu transaction tests. No game, installation, or XR."""
from pathlib import Path
import hashlib,json
from lupa import LuaRuntime
ROOT=Path(__file__).resolve().parent
SCRIPT=ROOT/'fd_firstperson_stabilizer/Scripts/dance_menu.lua'
SOURCE=SCRIPT.read_bytes()
FIXTURE=r'''
local f={calls={},logs={},missing=nil,keys={},serial=0}
local function obj(name,world)
 f.serial=f.serial+1
 local o={name=name,address=f.serial,world=world,valid=true}
 function o:IsValid()return self.valid end
 function o:GetAddress()return self.address end
 function o:GetWorld()return self.world end
 function o:GetOwner()return self.owner end
 return o
end
local function call(name,...)
 f.calls[#f.calls+1]={name=name,args={...}}
end
local world=obj('world');world.world=world
local pawn=obj('VRPawn',world);pawn.bOperateDisabled=true;pawn.bHBlending=false
local pc=obj('LocalPC',world)
local target=obj('DanceView',world);pc.pawn=obj('PossessedAvatar',world);pc.target=target
pc.VRPawn=pawn;pawn.owner=pc;pc.local_controller=true
function pc:GetPawn()error('GetPawn must not bind the unpossessed native VRPawn')end
function pc:IsLocalController()return self.local_controller end
function pc:GetViewTarget()return self.target end
function pc:SetViewTargetWithBlend(target,t,fn,exp,lock)
 assert(t==0 and fn==0 and exp==0 and lock==false,'unexpected blend arguments')
 call('SetViewTarget',target)
 if target==pawn and f.fail_view=='before' then error('view call rejected')end
 self.target=target
 if target==pawn and f.fail_view=='after' then error('view call threw after camera changed')end
end
function pc:IsInputKeyDown(key)
 assert(type(key)=='table' and key.KeyName:ToString(),'invalid FKey')
 if f.input_unknown then return nil end
 return f.keys[key.KeyName:ToString()]==true
end
local manager=obj('DanceManager',world)
local system=obj('DanceSystem',world);system.PlayerID=123;system.Character=obj('Dancer',world)
manager.MyDanceSystem=system;manager.VR_ViewIndex=2
manager.DanceKeyInputComp=obj('DanceKeyInput',world)
manager.DanceEnhancedInputComp=obj('DanceEnhancedInput',world)
manager.DanceKeyInputComp.owner=manager;manager.DanceEnhancedInputComp.owner=manager
manager.PopDanceInput={kind='TrivialObject'};manager.PushDanceInput={kind='TrivialObject'}
system.RefreshCharacter={kind='TrivialObject'}
local menu=obj('MainMenu',world);menu.bVisible=false;menu.collision=0
local widget=obj('MenuWidget',world);widget.owner=menu;widget.collision=0
function widget:GetCollisionEnabled()return self.collision end
local timeline=obj('NativeMenuTimeline',world);timeline.owner=menu;timeline.position=0.4
menu.Widget=widget;menu.OpenMenuAnimationTimeline=timeline
local direction='OpenMenuAnimationTimeline__Direction_F4D0C4BE48003D10F4D5A5A12891BED6'
menu[direction]=1;menu.bHidden=true
menu.ShowUI={kind='TrivialObject'};menu.HiddenUI={kind='TrivialObject'}
menu.SetMotionControllerReference={kind='TrivialObject'}
for _,side in ipairs({'L','R'})do
 local aim=obj(side..'Aim',world);aim.owner=pawn;pawn[side..'_MC_Aim']=aim
end
local main=obj('MainWidget',world);main.MenuIndex=0;main.bShowingUI=false;main.bHidingUI=false
function main:SetOnSelected_Event(index)
 assert(index==2,'dance menu must request wardrobe page');call('SelectPage',index);self.MenuIndex=index;self.bShowingUI=true
end
main.ReassertCurrentPage={kind='TrivialObject'}
local custom=obj('CustomManager',world);custom.PlayerAvatar=obj('OriginalAvatar',world)
custom.RefreshTable={kind='TrivialObject'}
local library=obj('PlayerControllerInputScriptMixinLibrary',world)
local functions={
 ['/Script/Engine.PlayerController:GetViewTarget']=function(owner)return owner:GetViewTarget()end,
 ['/Script/Engine.PlayerController:SetViewTargetWithBlend']=function(owner,...)return owner:SetViewTargetWithBlend(...)end,
 ['/Script/AngelscriptCode.PlayerControllerInputScriptMixinLibrary:PopInputComponent']=function(lib,controller,comp)
  assert(lib==library and controller==pc and comp.owner==manager,'wrong native input library/controller/component')
  call(comp==manager.DanceEnhancedInputComp and 'PopEnhanced' or 'PopKey',comp)
  if f.fail_pop==comp.name then error('native Pop threw after mutation')end
 end,
 ['/Script/AngelscriptCode.PlayerControllerInputScriptMixinLibrary:PushInputComponent']=function(lib,controller,comp)
  assert(lib==library and controller==pc and comp.owner==manager,'wrong native input restoration')
  call(comp==manager.DanceKeyInputComp and 'PushKey' or 'PushEnhanced',comp)
 end,
 ['/Script/Engine.Actor:SetActorHiddenInGame']=function(owner,hidden)
  assert(owner==menu and hidden==false);menu.bHidden=hidden
 end,
 ['/Script/Engine.PrimitiveComponent:SetCollisionEnabled']=function(owner,value)
  assert(owner==widget and value==1);widget.collision=value;menu.collision=value
 end,
 ['/Script/Engine.TimelineComponent:Play']=function(owner)
  assert(owner==timeline and menu.bVisible==true and menu.bHidden==false and widget.collision==1 and menu[direction]==0)
  assert(menu.MotionControllerAimRef==pawn[menu.bActiveMenuHandRight and 'R_MC_Aim' or 'L_MC_Aim'])
  assert(owner.position==0.4,'must Play current progress, not PlayFromStart')
  call('ShowUI',menu.bActiveMenuHandRight);owner.reversing=false
  if f.fail_show=='throw' then error('native Timeline.Play threw')end
  if f.fail_show=='invisible' then menu.bVisible=false end
 end,
 ['/Script/Engine.TimelineComponent:Reverse']=function(owner)
  assert(owner==timeline and menu.bVisible==false and menu[direction]==1)
  assert(widget.collision==1 or f:count('ShowUI')==0,'collision prematurely disabled before native close completion')
  assert(owner.position==0.4,'must Reverse current progress, not ReverseFromEnd')
  owner.reversing=true;call('HiddenUI')
 end,
 ['/Script/Angelscript.U_VR_UI_Main:SetOnSelected_Event']=function(owner,index)
  assert(owner==main);owner:SetOnSelected_Event(index)
 end,
}
local reflected={}
FName=setmetatable({},{__call=function(_,name)return {text=name,ToString=function(self)return self.text end}end})
function StaticFindObject(path)
 assert(functions[path] or path=='/Script/AngelscriptCode.Default__PlayerControllerInputScriptMixinLibrary','non-reflected or unknown API: '..path)
 if path==f.missing then return nil end
 if path=='/Script/AngelscriptCode.Default__PlayerControllerInputScriptMixinLibrary'then return library end
 if not reflected[path]then
  local func=obj('UFunction:'..path,world);setmetatable(func,{__call=function(_,...)return functions[path](...)end})
  reflected[path]=func
 end
 return reflected[path]
end
f.ctx={key='world:pc:pawn',pc=pc,pawn=pawn,tracking=true,in_h_mode=false,
 in_dance=true,menu_allowed=true,menu_open=false,menu_visible=false,
 dance={owned=true,manager=manager,system=system,menu=menu,main=main,custom=custom,player_id=123}}
f.world=world;f.pc=pc;f.pawn=pawn;f.target=target;f.manager=manager;f.system=system
f.menu=menu;f.main=main;f.custom=custom;f.original_avatar=custom.PlayerAvatar;f.original_character=system.Character
f.widget=widget;f.timeline=timeline;f.direction=direction
f.obj=obj;f.options={dance_menu={enabled=true,refresh_dancer_on_close=true}}
function f:observe()
 self.ctx.menu_visible=self.menu.bVisible
 self.ctx.menu_open=self.menu.bVisible or self.menu.collision~=0
 return self.ctx
end
function f:count(name)
 local n=0;for _,c in ipairs(self.calls)do if c.name==name then n=n+1 end end;return n
end
function f:sequence()
 local names={};for _,c in ipairs(self.calls)do names[#names+1]=c.name end;return table.concat(names,',')
end
function f:finish_close()
 assert(self.timeline.reversing,'original reverse animation must start before completion')
 self.menu.bVisible=false;self.menu.collision=0;self.widget.collision=0;self.menu.bHidden=true
 return self:observe()
end
function f:start()
 assert(self.mod.toggle(self:observe(),true)==true,'opening was refused')
 assert(self:sequence()=='PopEnhanced,PopKey,SetViewTarget,ShowUI','bad opening order: '..self:sequence())
 assert(self.pc.target==self.pawn and self.mod.active(),'menu did not retain transaction')
end
return f
'''
CASES={
'local_owner_and_preflight_no_writes':r'''
for _,reason in ipairs({'watcher','missing_character','missing_input','reflection','H_mode','not_disabled','H_blending','unknown_H_mode'})do
 local f=fresh()
 if reason=='watcher'then f.ctx.dance.owned=false
 elseif reason=='missing_character'then f.system.Character.valid=false
 elseif reason=='missing_input'then f.manager.DanceEnhancedInputComp.valid=false
 elseif reason=='reflection'then f.missing='/Script/Engine.TimelineComponent:Play'
 elseif reason=='H_mode'then f.ctx.in_h_mode=true
 elseif reason=='not_disabled'then f.pawn.bOperateDisabled=false
 elseif reason=='H_blending'then f.pawn.bHBlending=true
 elseif reason=='unknown_H_mode'then f.ctx.in_h_mode=nil end
 assert(f.mod.toggle(f:observe(),true)==false,'unsafe preflight accepted: '..reason)
 assert(#f.calls==0 and not f.mod.active(),'preflight wrote state: '..reason)
end
return 'watcher/missing references/reflection/H-mode/operation/blend/unknown rejected before mutations'
''',
'unpossessed_native_VR_pawn_opens_and_restores':r'''
for _,possessed in ipairs({'other_avatar','nil'})do
 local f=fresh();if possessed=='nil'then f.pc.pawn=nil end
 assert(f.pc.pawn~=f.pawn and f.pc.target~=f.pawn)
 f:start();f.mod.toggle(f:observe(),false);f.mod.tick(f:finish_close())
 assert(not f.mod.active() and f.pc.target==f.target and f:count('PushKey')==1)
end
return 'local VRPawn ownership works with another possessed avatar or nil; GetPawn always throws; original dance view restored'
''',
'local_VR_binding_preflight_rejects_before_writes':r'''
for _,reason in ipairs({'remote','unknown_local','pawn_owner','missing_owner','VRPawn','missing_VRPawn','pc_world','owner_error','local_error'})do
 local f=fresh()
 if reason=='remote'then f.pc.local_controller=false
 elseif reason=='unknown_local'then f.pc.local_controller=nil
 elseif reason=='pawn_owner'then f.pawn.owner=f.obj('OtherPC',f.world)
 elseif reason=='missing_owner'then f.pawn.owner=nil
 elseif reason=='VRPawn'then f.pc.VRPawn=f.obj('OtherPawn',f.world)
 elseif reason=='missing_VRPawn'then f.pc.VRPawn=nil
 elseif reason=='pc_world'then f.pc.world=f.obj('OtherWorld')
 elseif reason=='owner_error'then f.pawn.GetOwner=function()error('invalid owner access')end
 elseif reason=='local_error'then f.pc.IsLocalController=function()error('invalid controller access')end end
 assert(f.mod.toggle(f:observe(),true)==false,'unsafe local binding accepted: '..reason)
 assert(#f.calls==0 and not f.mod.active(),'binding preflight wrote: '..reason)
end
return 'strict local controller, VRPawn field, reciprocal owner and same-world checks fail before native writes; invalid access fails closed'
''',
'pop_two_then_pawn_view_and_show':r'''
local f=fresh();f:start()
assert(f.manager.VR_ViewIndex==2 and f.system.Character==f.original_character)
assert(f.custom.PlayerAvatar==f.original_avatar and f.pawn.bOperateDisabled==true and f.pawn.bHBlending==false)
return f:sequence()
''',
'already_pawn_view_does_not_rewrite_camera':r'''
local f=fresh();f.pc.target=f.pawn
assert(f.mod.toggle(f:observe(),false)==true)
assert(f:sequence()=='PopEnhanced,PopKey,ShowUI')
f.mod.toggle(f:observe(),false);f.mod.tick(f:finish_close())
assert(f:count('SetViewTarget')==0 and f:count('PushKey')==1)
return 'native pawn view remains unchanged on enter/exit'
''',
'wardrobe_page_waits_for_native_transitions':r'''
local f=fresh();f:start();f.main.bHidingUI=true;f.mod.tick(f:observe())
assert(f:count('SelectPage')==0 and f:count('RefreshTable')==0)
f.main.bHidingUI=false;f.main.bShowingUI=true;f.mod.tick(f:observe())
assert(f:count('SelectPage')==0)
f.main.bShowingUI=false;f.mod.tick(f:observe())
assert(f:count('SelectPage')==1 and f:count('RefreshTable')==0 and f:count('ReassertPage')==0)
f.mod.tick(f:observe());assert(f:count('RefreshTable')==0)
f.main.bShowingUI=false;f.mod.tick(f:observe())
assert(f:count('RefreshTable')==0 and f:count('ReassertPage')==0)
for i=1,20 do f.mod.tick(f:observe())end
assert(f:count('RefreshTable')==0 and f:count('SelectPage')==1)
return 'waits both transition flags; reflected page selection delegates own refresh; unavailable helpers are not called'
''',
'collision_closed_and_keys_released_before_restore':r'''
local f=fresh();f:start();assert(f.mod.toggle(f:observe(),true)==true)
f.mod.tick(f:observe())
assert(f.mod.active() and f.pc.target==f.pawn and f:count('PushKey')==0)
f.keys.OculusTouch_Right_A_Click=true;f.mod.tick(f:finish_close())
assert(f.mod.active() and f:count('PushKey')==0)
f.keys.OculusTouch_Right_A_Click=false;f.input_unknown=true;f.mod.tick(f:observe())
assert(f.mod.active() and f:count('PushKey')==0)
f.input_unknown=false;f.mod.tick(f:observe())
assert(not f.mod.active() and f.pc.target==f.target)
assert(f:count('PushKey')==1 and f:count('PushEnhanced')==1 and f:count('RefreshCharacter')==0)
return 'hidden-visible alone is insufficient; collision closure and known released keys required'
''',
'camera_CAS_external_change_still_returns_inputs':r'''
local f=fresh();f:start();local external=f.obj('ExternalView',f.world);f.pc.target=external
f.mod.tick(f:observe());assert(f:count('HiddenUI')==1 and f:count('PushKey')==0)
f.mod.tick(f:finish_close())
assert(f.pc.target==external and f:count('SetViewTarget')==1)
assert(f:count('PushKey')==1 and f:count('PushEnhanced')==1 and not f.mod.active())
return 'external view preserved independently of input-stack restoration'
''',
'view_index_CAS_preserves_external_choice':r'''
local f=fresh();f:start();f.manager.VR_ViewIndex=4
f.mod.toggle(f:observe(),false);f.mod.tick(f:finish_close())
assert(f.pc.target==f.pawn and f:count('SetViewTarget')==1 and f.manager.VR_ViewIndex==4)
assert(f:count('PushKey')==1 and not f.mod.active())
return 'changed native view index blocks camera restore, does not strand inputs'
''',
'lost_tracking_still_returns_owned_inputs':r'''
local f=fresh();f:start();f.ctx.tracking=false
assert(f.mod.toggle(f:observe(),false)==true,'tracking loss dropped owned menu transaction')
f.mod.tick(f:finish_close())
assert(f:count('PushKey')==1 and f:count('PushEnhanced')==1 and f.pc.target==f.target)
return 'tracking is an entry gate, not a restoration identity gate'
''',
'replaced_stage_world_input_discards_without_old_writes':r'''
for _,reason in ipairs({'system','manager','pawn','world','key_input','enhanced_input','key','owner','remote','pawn_owner','VRPawn','pc_world','widget','timeline','menu_world','input_owner','input_world'})do
 local f=fresh();f:start();local n=#f.calls
 if reason=='system'then f.ctx.dance.system=f.obj('OtherSystem',f.world)
 elseif reason=='manager'then f.ctx.dance.manager=f.obj('OtherManager',f.world)
 elseif reason=='pawn'then f.ctx.pawn=f.obj('OtherPawn',f.world)
 elseif reason=='world'then f.pawn.world=f.obj('OtherWorld')
 elseif reason=='key_input'then f.manager.DanceKeyInputComp=f.obj('OtherKeyInput',f.world)
 elseif reason=='enhanced_input'then f.manager.DanceEnhancedInputComp=f.obj('OtherEnhancedInput',f.world)
 elseif reason=='key'then f.ctx.key='otherbinding'
 elseif reason=='owner'then f.ctx.dance.owned=false
 elseif reason=='remote'then f.pc.local_controller=false
 elseif reason=='pawn_owner'then f.pawn.owner=f.obj('OtherPC',f.world)
 elseif reason=='VRPawn' then f.pc.VRPawn=f.obj('OtherPawn',f.world)
 elseif reason=='pc_world'then f.pc.world=f.obj('OtherWorld')
 elseif reason=='widget'then f.menu.Widget=f.obj('OtherWidget',f.world)
 elseif reason=='timeline'then f.menu.OpenMenuAnimationTimeline=f.obj('OtherTimeline',f.world)
 elseif reason=='menu_world'then f.menu.world=f.obj('OtherWorld')
 elseif reason=='input_owner'then f.manager.DanceEnhancedInputComp.owner=f.pawn
 elseif reason=='input_world'then f.manager.DanceKeyInputComp.world=f.obj('OtherWorld')end
 f.mod.tick(f:observe())
 assert(#f.calls==n and not f.mod.active(),'old object writes on replacement: '..reason)
end
return 'stage/input identity and local VR ownership/world changes discard old transaction without camera/input writes'
''',
'failed_show_binding_change_never_rolls_back_old_objects':r'''
for _,reason in ipairs({'remote','unknown_local','pawn_owner','VRPawn','pc_world','owner_error'})do
 local f=fresh();f.fail_show='throw';assert(f.mod.toggle(f:observe(),true)==false and f.mod.active())
 local n=#f.calls
 if reason=='remote'then f.pc.local_controller=false
 elseif reason=='unknown_local'then f.pc.local_controller=nil
 elseif reason=='pawn_owner'then f.pawn.owner=f.obj('OtherPC',f.world)
 elseif reason=='VRPawn' then f.pc.VRPawn=f.obj('OtherPawn',f.world)
 elseif reason=='pc_world'then f.pc.world=f.obj('OtherWorld')
 elseif reason=='owner_error'then f.pawn.GetOwner=function()error('stale owner reference')end end
 assert(f.mod.toggle(f:observe(),false)==false and #f.calls==n,'failure cleanup wrote old refs: '..reason)
 f.mod.tick(f:observe())
 assert(not f.mod.active() and #f.calls==n and f:count('PushKey')==0,'failed show restored old refs: '..reason)
end
return 'pending failed-Show rollback discards changed/invalid local binding; no old HiddenUI, camera, inputs or dancer refresh'
''',
'failed_camera_call_restores_only_when_write_took_effect':r'''
for _,failure in ipairs({'before','after'})do
 local f=fresh();f.fail_view=failure
 assert(f.mod.toggle(f:observe(),true)==false)
 assert(f.mod.active() and f:count('PopKey')==1 and f:count('ShowUI')==0)
 f.mod.tick(f:finish_close())
 assert(not f.mod.active() and f:count('PushKey')==1 and f.pc.target==f.target,
  'camera-call failure leaked temporary view: '..failure)
 assert(f:count('SetViewTarget')==(failure=='after' and 2 or 1))
end
return 'camera-call error before/after native side effect respects view CAS and restores owned input transaction'
''',
'failed_show_rolls_back_after_collision_and_release':r'''
for _,failure in ipairs({'throw','invisible'})do
 local f=fresh();f.fail_show=failure
 assert(f.mod.toggle(f:observe(),true)==false)
 assert(f.mod.active() and f:count('HiddenUI')==1 and f:count('PushKey')==0 and f.pc.target==f.pawn)
 f.mod.tick(f:observe());assert(f.mod.active() and f:count('PushKey')==0)
 f.keys.E=true;f.mod.tick(f:finish_close());assert(f:count('PushKey')==0)
 f.keys.E=false;f.mod.tick(f:observe())
 assert(not f.mod.active() and f:count('PushKey')==1 and f.pc.target==f.target)
end
return 'failed Show retains pending rollback; waits collision/key release; returns original inputs/view'
''',
'unreflected_refresh_skipped_existing_dancer_avatar_unchanged':r'''
local f=fresh();f:start();f.mod.toggle(f:observe(),false);f.mod.tick(f:finish_close())
for i=1,40 do f.mod.tick(f:observe())end
assert(f:count('RefreshCharacter')==0 and f.custom.PlayerAvatar==f.original_avatar)
assert(f.system.Character==f.original_character and f.manager.MyDanceSystem==f.system)
for _,c in ipairs(f.calls)do
 assert(c.name~='CreateCharacter' and c.name~='ClearCharacter' and c.name~='PlayDance' and c.name~='ChangeCamera')
end
assert(f.logs[#f.logs]:find('automatic dancer outfit refresh unavailable',1,true))
return 'unreflected RefreshCharacter never called; original dancer continues; native wardrobe application remains subject to real-game verification'
''',
'actor_replacement_does_not_refresh_new_dancer':r'''
local f=fresh();f:start();local other=f.obj('RespawnedDancer',f.world);f.system.Character=other
f.mod.toggle(f:observe(),false);f.mod.tick(f:finish_close())
assert(f:count('RefreshCharacter')==0,'refreshed a dancer replacement outside original session')
return 'character identity replacement is never refreshed as old menu session'
''',
'discard_map_reset_never_touches_old_objects':r'''
local f=fresh();f:start();local n=#f.calls
f.mod.discard();f.mod.tick(nil)
assert(not f.mod.active() and #f.calls==n)
return 'discard and subsequent nil-context tick have no native mutations'
''',
'singlehand_restoration_uses_only_selected_controller_release':r'''
for _,hand in ipairs({'Right','Left'}) do
 local f=fresh();f.options.singlehand={enabled=true,hand=hand}
 local prefix='OculusTouch_'..hand..'_';local trigger=1
 f.pc.IsInputKeyDown=function(_,key)
  local name=key.KeyName:ToString();assert(name:sub(1,#prefix)==prefix,'read keyboard or unused hand during dance restoration')
  return f.keys[name]==true
 end
 f.pc.GetInputAnalogKeyState=function(_,key)
  assert(key.KeyName:ToString()==prefix..'Trigger_Axis','read unused Trigger')
  return trigger
 end
 f:start();f.mod.toggle(f:observe(),hand=='Right');f.mod.tick(f:finish_close())
 assert(f.mod.active() and f:count('PushKey')==0)
 trigger=0;f.keys[prefix..(hand=='Right' and 'B_Click' or 'Y_Click')]=true
 f.mod.tick(f:observe());assert(f.mod.active() and f:count('PushKey')==0)
 f.keys={};f.mod.tick(f:observe())
 assert(not f.mod.active() and f:count('PushKey')==1 and f.pc.target==f.target)
end
return 'selected A/B/stick and Trigger release only; no keyboard or inactive controller dependency'
''',
'native_timeline_equivalence_and_only_reflected_routes':r'''
for _,right in ipairs({true,false})do
 local f=fresh();assert(f.mod.toggle(f:observe(),right))
 assert(f.menu.bVisible and not f.menu.bHidden and f.widget.collision==1)
 assert(f.menu.bActiveMenuHandRight==right and f.menu.MotionControllerAimRef==f.pawn[right and 'R_MC_Aim' or 'L_MC_Aim'])
 assert(f.menu[f.direction]==0 and f.timeline.position==0.4)
 assert(f.mod.toggle(f:observe(),right) and not f.menu.bVisible)
 assert(f.widget.collision==1 and not f.menu.bHidden and f.menu[f.direction]==1 and f.timeline.reversing)
 f.mod.tick(f:observe());assert(f.mod.active() and f:count('PushKey')==0)
 f.mod.tick(f:finish_close());assert(not f.mod.active() and f.widget.collision==0 and f.menu.bHidden)
 assert(f:count('ShowUI')==1 and f:count('HiddenUI')==1 and f:count('RefreshCharacter')==0)
end
return 'Exact ShowUI states/selected Aim/QueryOnly/direction/Play current progress; exact HiddenUI Reverse; original finished callback clears collision/hide before input restore; all old helpers remain noncallable.'
''',
'native_menu_preflight_all_apis_and_owned_components':r'''
for _,path in ipairs({
 '/Script/AngelscriptCode.Default__PlayerControllerInputScriptMixinLibrary',
 '/Script/AngelscriptCode.PlayerControllerInputScriptMixinLibrary:PushInputComponent',
 '/Script/AngelscriptCode.PlayerControllerInputScriptMixinLibrary:PopInputComponent',
 '/Script/Engine.Actor:SetActorHiddenInGame','/Script/Engine.PrimitiveComponent:SetCollisionEnabled',
 '/Script/Engine.TimelineComponent:Play','/Script/Engine.TimelineComponent:Reverse',
 '/Script/Angelscript.U_VR_UI_Main:SetOnSelected_Event'})do
 local f=fresh();f.missing=path;assert(not f.mod.toggle(f:observe(),true))
 assert(#f.calls==0 and not f.mod.active() and not f.menu.bVisible and f.widget.collision==0)
end
for _,reason in ipairs({'widgetowner','timelineowner','widgetworld','timelineworld','menuworld','aimmissing','aimowner','aimworld','direction'})do
 local f=fresh()
 if reason=='widgetowner'then f.widget.owner=f.pawn
 elseif reason=='timelineowner'then f.timeline.owner=f.pawn
 elseif reason=='widgetworld'then f.widget.world=f.obj('OtherWorld')
 elseif reason=='timelineworld'then f.timeline.world=f.obj('OtherWorld')
 elseif reason=='menuworld'then f.menu.world=f.obj('OtherWorld')
 elseif reason=='aimmissing'then f.pawn.R_MC_Aim=nil
 elseif reason=='aimowner'then f.pawn.R_MC_Aim.owner=f.menu
 elseif reason=='aimworld'then f.pawn.R_MC_Aim.world=f.obj('OtherWorld')
 elseif reason=='direction'then f.menu[f.direction]=99 end
 assert(not f.mod.toggle(f:observe(),true) and #f.calls==0 and not f.mod.active(),reason)
end
return 'All actual reflected entrypoints and exact menu widget/timeline/selected Aim owner-world identity are required before input/camera/menu mutation.'
''',
'partial_native_pop_restores_only_removed_components':r'''
for _,name in ipairs({'DanceEnhancedInput','DanceKeyInput'})do
 local f=fresh();f.fail_pop=name;assert(not f.mod.toggle(f:observe(),true) and f.mod.active())
 assert(f:count('ShowUI')==0 and f:count('SetViewTarget')==0)
 f.mod.tick(f:finish_close())
 assert(not f.mod.active() and f:count('PushEnhanced')==1)
 assert(f:count('PushKey')==(name=='DanceKeyInput' and 1 or 0))
 if name=='DanceKeyInput'then assert(f:sequence()=='PopEnhanced,PopKey,HiddenUI,PushKey,PushEnhanced')end
end
return 'Native Pop order Enhanced then Key, native restore Key then Enhanced; throw after either removal returns only the components whose removal was attempted.'
''',
'option_disabled_preflight_and_refresh_opt_out':r'''
local f=fresh();f.options.dance_menu.enabled=false
assert(f.mod.toggle(f:observe(),true)==false and #f.calls==0)
f=fresh();f.options.dance_menu.refresh_dancer_on_close=false;f:start()
f.mod.toggle(f:observe(),false);f.mod.tick(f:finish_close())
assert(f:count('PushKey')==1 and f:count('RefreshCharacter')==0)
return 'feature entry gate respected; no unreflected automatic dancer refresh with either option value'
'''
}
results=[]
for name,case in CASES.items():
 L=LuaRuntime(unpack_returned_tuples=True)
 module=L.execute(SOURCE.decode('utf8'))
 def fresh():
  f=L.execute(FIXTURE)
  f.mod=module.open(f.options,lambda msg:f.logs.__setitem__(len(f.logs)+1,msg))
  return f
 L.globals().fresh=fresh
 try:results.append({'name':name,'passed':True,'details':L.execute(case)})
 except Exception as exc:results.append({'name':name,'passed':False,'error':str(exc)})
report={'scope':'offline actual dance_menu.lua via Lupa, instrumented native UObject/transaction contracts; not real-game/XR validation',
 'source':str(SCRIPT),'source_sha256':hashlib.sha256(SOURCE).hexdigest(),
 'tests_passed':sum(x['passed'] for x in results),'tests_total':len(results),
 'all_passed':all(x['passed'] for x in results),'cases':results,
 'limitations':['Reflected PlayerControllerInputScriptMixinLibrary Push/Pop calls and native Timeline Play/Reverse use strict receiver/argument mocks, not native engine execution.',
 'Unreflected PushDanceInput/PopDanceInput/ShowUI/HiddenUI/ReassertCurrentPage/RefreshTable/RefreshCharacter are noncallable in fixtures; original UI delegates own clothing application and no automatic dancer refresh is attempted.',
 'No headset, tracking, real menu timeline/collision, backend wardrobe synchronization, or interactive input-stack behavior tested.']}
report['source_unchanged_during_verification']=SOURCE==SCRIPT.read_bytes()
report['passed']=report['all_passed'] and report['source_unchanged_during_verification']
path=ROOT/'dance-menu-verification.json';path.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
print(json.dumps({'all_passed':report['all_passed'],'passed':report['tests_passed'],'total':len(results),'source_sha256':report['source_sha256'],
 'failed':[{'name':x['name'],'error':x['error']} for x in results if not x['passed']]},ensure_ascii=False,indent=2))
raise SystemExit(0 if report['all_passed'] else 1)
