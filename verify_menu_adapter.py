"""Run actual adapter menu binding with local native UI mocks; no game access."""
import ast
import hashlib
import json
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SCRIPTS=ROOT/'fd_firstperson_stabilizer/Scripts'
SOURCES={name:(SCRIPTS/name).read_bytes() for name in ('adapter.lua','math3d.lua')}
# Reuse only the existing fixture literal; do not execute its test/report runner.
tree=ast.parse((ROOT/'verify_dance_adapter.py').read_text(encoding='utf-8'))
FIXTURE=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
             and any(isinstance(t,ast.Name) and t.id=='FIXTURE' for t in n.targets))
SETUP=r'''
f.config.singlehand={enabled=true,hand=HAND}
f.dance.MyDanceSystem=nil;f.pc.customManager.InHMode=true
local other=HAND=='Right' and 'Left' or 'Right'
local wic=f.pawn['VRWidgetInteraction'..HAND]
wic.class='/Script/UMG.WidgetInteractionComponent';wic.owner=f.pawn
function wic:GetOwner()return self.owner end
wic.PointerIndex=HAND=='Right' and 2 or 1
wic.presses=0;wic.releases=0
function wic:PressPointerKey(key)assert(key=='LeftMouseButton');self.presses=self.presses+1 end
function wic:ReleasePointerKey(key)assert(key=='LeftMouseButton');self.releases=self.releases+1 end
local aim=f.obj('MotionController',f.world);aim.owner=f.pawn
function aim:GetOwner()return self.owner end
f.pawn[HAND=='Right' and 'R_MC_Aim' or 'L_MC_Aim']=aim
local tracked_hand=f.obj('MotionController',f.world);tracked_hand.owner=f.pawn
function tracked_hand:GetOwner()return self.owner end
function tracked_hand:IsTracked()return true end
f.pawn[HAND=='Right' and 'R_MC_Hand' or 'L_MC_Hand']=tracked_hand
f.pawn['VRWidgetInteraction'..other]=nil
f.pawn[HAND=='Right' and 'L_MC_Aim' or 'R_MC_Aim']=nil
setmetatable(f.pawn,{__index=function(_,key)
 if key=='VRWidgetInteraction'..other or key==(HAND=='Right' and 'L_MC_Aim' or 'R_MC_Aim') then
  error('secondary controller must never be read')
 end
end})
f.wic=wic;f.aim=aim;f.hand=HAND
f.hover=false
function wic:IsOverHitTestVisibleWidget()return f.hover end
function wic:GetHoveredWidgetComponent()return f.hover_widget end
function f.visible_ui()
 local owner=f.obj('LocalFloatingUIActor',f.world);owner.bHidden=false
 local component=f.obj('/Script/UMG.WidgetComponent',f.world);component.owner=owner;component.visible=true
 function component:GetOwner()return self.owner end
 function component:IsVisible()return self.visible end
 f.hover_widget=component;f.hover=true;return component,owner
end
f.menu.Widget.class='/Script/UMG.WidgetComponent';f.menu.Widget.owner=f.menu
function f.menu.Widget:GetOwner()return self.owner end
f.menu.bHidden=true;f.timeline_playing=false;f.timeline_position=0;f.collision_writes=0;f.timeline_queries=0
local timeline=f.obj('/Script/Engine.TimelineComponent',f.world);timeline.owner=f.menu
function timeline:GetOwner()return self.owner end
f.menu.OpenMenuAnimationTimeline=timeline;f.timeline=timeline
local timeline_functions={}
for _,name in ipairs({'IsPlaying','GetPlaybackPosition'})do
 local method=name;local fn=f.obj('UFunction',f.world)
 setmetatable(fn,{__call=function(_,receiver,...)
  assert(receiver==timeline and select('#',...)==0,'timeline native receiver/signature changed')
  f.timeline_queries=f.timeline_queries+1
  if method=='IsPlaying'then return f.timeline_playing else return f.timeline_position end
 end})
 timeline_functions['/Script/Engine.TimelineComponent:'..name]=fn
end
local collision_fn=f.obj('UFunction',f.world)
setmetatable(collision_fn,{__call=function(_,receiver,value)
 assert(receiver==f.menu.Widget and value==0,'startup collision write escaped owned menu Widget')
 f.collision_writes=f.collision_writes+1;receiver.collision=value
end})
f.raw_trigger=0;f.native_events={};f.native_lookups=0;f.raw_queries=0
FName=function(value)return {ToString=function()return value end}end
function f.pc:GetInputAnalogKeyState(key)
 assert(key.KeyName:ToString()=='OculusTouch_'..HAND..'_Trigger_Axis','secondary or wrong raw key read')
 f.raw_queries=f.raw_queries+1;return f.raw_trigger
end
local click_functions={}
for _,entry in ipairs({{stage='start',index=HAND=='Right' and 1 or 4},
 {stage='move',index=HAND=='Right' and 0 or 3},{stage='release',index=HAND=='Right' and 2 or 5}})do
 local stage=entry.stage
 local name='InpActEvt_IA_Menu_Click_'..HAND..'_K2Node_EnhancedInputActionEvent_'..entry.index
 local fn=f.obj('UFunction',f.world)
 setmetatable(fn,{__call=function(_,receiver,value,e,t,source)
  assert(receiver==f.menu and type(value)=='table' and next(value)==nil and e==0 and t==0 and source==nil,
   'native menu click UFunction owner/signature mismatch')
  assert(receiver['WidgetInteractionRef'..HAND]==f.wic,'wrong selected menu Ref receiver')
  f.native_events[#f.native_events+1]=stage
  if stage=='start'then f.wic:PressPointerKey('LeftMouseButton')
  elseif stage=='release'then f.wic:ReleasePointerKey('LeftMouseButton')end
  if f.throw_stage==stage then error('native '..stage..' error after side effect')end
 end})
 click_functions['/Script/Angelscript.A_VR_Actor_MainMenu:'..name]=fn
end
local native_find=StaticFindObject
local menu_event=HAND=='Right' and 'InpActEvt_IA_Menu_Open_Right_K2Node_EnhancedInputActionEvent_42'
 or 'InpActEvt_IA_Menu_Open_Left_K2Node_EnhancedInputActionEvent_43'
local menu_fn=f.obj('UFunction',f.world)
setmetatable(menu_fn,{__call=function(_,receiver,value,e,t,source)
 assert(receiver==f.pawn and type(value)=='table' and next(value)==nil and e==0 and t==0 and source==nil)
 f.native_menu=(f.native_menu or 0)+1
 f.menu.bVisible=not f.menu.bVisible
 f.menu.bActiveMenuHandRight=HAND=='Right'
 -- Model native ShowUI's GetViewTarget-derived Aim selecting a stale target.
 if f.menu.bVisible then f.menu.MotionControllerAimRef=f.stale_aim end
end})
function StaticFindObject(path)
 if timeline_functions[path]then if f.missing_timeline_reflection then return nil end;return timeline_functions[path]end
 if path=='/Script/Engine.PrimitiveComponent:SetCollisionEnabled'then return collision_fn end
 if click_functions[path] then
  f.native_lookups=f.native_lookups+1
  if f.missing_callbacks then return nil end
  return click_functions[path]
 end
 if path=='/Script/Angelscript.A_VR_MainPawn:'..menu_event then return menu_fn end
 return native_find(path)
end
f.adapter=assert(load(ADAPTER_SOURCE))().open(f.math,f.config,function(s)f.logs[#f.logs+1]=s end)
f.adapter.refresh()
f.ctx={pc=f.pc,pawn=f.pawn,tracking=true,singlehand_tracked=true,in_dance=false,in_pov=true,
 menu_click_consumer_ready=true}
function f.open()return f.adapter.menu_command(f.ctx,HAND=='Right')end
function f.trigger(value)f.raw_trigger=value;return f.adapter.menu_trigger_tick(f.ctx)end
function f.click(pressed)
 if pressed then f.trigger(0);f.trigger(1)else f.trigger(0)end
end
'''

CASES=[
('Native deployment preview reserves Trigger even without Widget hover',r'''
local manager=f.obj('/Script/Angelscript.A_VR_HPreviewManager',f.world)
local group=f.obj('/Script/Angelscript.A_VR_PreviewGroup',f.world)
manager.preview=group;f.pc.hPreviewManager=manager
local c=f.adapter.input_context(f.ctx)
assert(c.native_trigger_priority==true and not c.singlehand_camera_allowed and not c.view_rotation_allowed)
f.trigger(0);f.trigger(1);f.trigger(0)
assert(#f.native_events==0 and f.raw_queries==0)
manager.preview=nil;c=f.adapter.input_context(f.ctx);assert(c.native_trigger_priority==false)
''','Right'),
('Deployment floating UI uses original Trigger callbacks without custom double dispatch',r'''
f.visible_ui()
local manager=f.obj('/Script/Angelscript.A_VR_HPreviewManager',f.world)
manager.preview=f.obj('/Script/Angelscript.A_VR_PreviewGroup',f.world);f.pc.hPreviewManager=manager
local c=f.adapter.input_context(f.ctx)
assert(c.ui_trigger_hover==true and c.native_trigger_priority==true and not c.menu_click_route_ready)
f.trigger(0);f.trigger(1);f.trigger(0)
assert(#f.native_events==0 and f.raw_queries==0 and f.wic.presses==0)
-- A native deployment input handler remains untouched; no proxy PlaceH call.
assert(f.open() and f.menu.bVisible)
c=f.adapter.input_context(f.ctx);assert(c.menu_click_route_ready)
f.trigger(0);f.trigger(1);f.trigger(0)
assert(table.concat(f.native_events,',')=='start,release')
''','Right'),
('Preview foreign identities fail closed while missing native objects are inactive',r'''
for _,kind in ipairs({'managerClass','managerWorld','groupClass','groupWorld','readError'})do
 local manager=f.obj('/Script/Angelscript.A_VR_HPreviewManager',f.world)
 local group=f.obj('/Script/Angelscript.A_VR_PreviewGroup',f.world);manager.preview=group;f.pc.hPreviewManager=manager
 if kind=='managerClass'then manager.class='Wrong'
 elseif kind=='managerWorld'then manager.world=f.obj('ForeignWorld')
 elseif kind=='groupClass'then group.class='Wrong'
 elseif kind=='groupWorld'then group.world=f.obj('ForeignWorld')
 else manager.preview=nil;setmetatable(manager,{__index=function(_,k)if k=='preview'then error('unreadable preview')end end})end
 local c=f.adapter.input_context(f.ctx)
 assert(c.native_trigger_priority==nil and not c.singlehand_camera_allowed and not c.menu_click_route_ready,kind)
 f.trigger(0);f.trigger(1);assert(#f.native_events==0 and f.raw_queries==0,kind)
end
f.pc.hPreviewManager=nil;assert(f.adapter.input_context(f.ctx).native_trigger_priority==false)
''','Right'),
('Late native timeline and animation readiness retry without first A menu workaround',r'''
local timeline=f.menu.OpenMenuAnimationTimeline;f.menu.OpenMenuAnimationTimeline=nil
f.menu.Widget.collision=1;f.menu.bHidden=nil
assert(f.adapter.input_context(f.ctx).menu_open==true and f.collision_writes==0)
f.menu.OpenMenuAnimationTimeline=timeline;f.timeline_playing=true
for i=1,31 do f.adapter.input_context(f.ctx)end
assert(f.collision_writes==0)
f.timeline_playing=false
for i=1,31 do f.adapter.input_context(f.ctx)end
assert(f.collision_writes==1 and f.adapter.input_context(f.ctx).menu_open==false)
for i=1,100 do f.adapter.input_context(f.ctx)end
assert(f.collision_writes==1 and not f.native_menu)
''','Right'),
('Closed native MainMenu stale hover ignores unavailable Actor bitfield without allowing foreign UI',r'''
f.menu.bHidden=nil;f.hover=true;f.hover_widget=f.menu.Widget
function f.menu.Widget:IsVisible()return true end
local c=f.adapter.input_context(f.ctx)
assert(c.menu_open==false and c.ui_trigger_hover==false and not c.menu_click_route_ready)
local widget,owner=f.visible_ui();owner.bHidden=nil
c=f.adapter.input_context(f.ctx)
assert(c.ui_trigger_hover==nil and not c.menu_click_route_ready)
''','Right'),
('Right first menu binds local WIC and Aim with no left controller reads',r'''
assert(f.open() and f.native_menu==1 and f.menu.WidgetInteractionRefRight==f.wic)
assert(f.menu.MotionControllerAimRef==f.aim and f.menu.bActiveMenuHandRight)
f.click(true);f.click(false);assert(f.wic.presses==1 and f.wic.releases==1)
assert(f.open() and not f.menu.bVisible and f.native_menu==2)
''','Right'),
('Left selected preset mirrors local Ref only, without right controller reads',r'''
assert(f.open() and f.menu.WidgetInteractionRefLeft==f.wic)
assert(f.menu.MotionControllerAimRef==f.aim and not f.menu.bActiveMenuHandRight)
f.click(true);f.click(false);assert(f.wic.presses==1 and f.wic.releases==1)
''','Left'),
('Visible menu refresh repairs selected references after native initialization',r'''
assert(f.open());f.menu.WidgetInteractionRefRight=nil;f.menu.MotionControllerAimRef=nil
assert(f.adapter.input_context(f.ctx))
assert(f.menu.WidgetInteractionRefRight==f.wic and f.menu.MotionControllerAimRef==f.aim)
''','Right'),
('Native secondary-hand menu open keeps its own Aim and Ref authoritative',r'''
assert(f.open());local secondary=f.obj('SecondaryAim',f.world);local secondary_wic=f.obj('SecondaryWIC',f.world)
f.menu.bActiveMenuHandRight=false;f.menu.MotionControllerAimRef=secondary
f.menu.WidgetInteractionRefLeft=secondary_wic;f.menu.WidgetInteractionRefRight=nil
assert(f.adapter.input_context(f.ctx))
assert(f.menu.MotionControllerAimRef==secondary and f.menu.WidgetInteractionRefLeft==secondary_wic)
assert(f.menu.WidgetInteractionRefRight==f.wic)
''','Right'),
('Foreign WIC owner/world or wrong PointerIndex rejects open before any write',r'''
local before=f.menu.MotionControllerAimRef
f.wic.owner=f.obj('ForeignPawn',f.world);assert(not f.open() and not f.native_menu)
assert(f.menu.WidgetInteractionRefRight==nil and f.menu.MotionControllerAimRef==before)
f.wic.owner=f.pawn;f.wic.world=f.obj('ForeignWorld');assert(not f.open() and not f.native_menu)
f.wic.world=f.world;f.wic.PointerIndex=1;assert(not f.open() and not f.native_menu)
''','Right'),
('Missing/foreign selected Aim never falls back to secondary controller',r'''
f.pawn.R_MC_Aim=nil;assert(not f.open() and not f.native_menu and f.menu.WidgetInteractionRefRight==nil)
f.pawn.R_MC_Aim=f.aim;f.aim.owner=f.obj('ForeignPawn',f.world)
assert(not f.open() and not f.native_menu and f.menu.WidgetInteractionRefRight==nil)
''','Right'),
('Visible menu still closes when selected interaction is lost',r'''
assert(f.open());f.wic.valid=false;assert(f.open() and f.menu.bVisible==false)
assert(f.native_menu==2)
''','Right'),
('Target replacement and untracked context reject opening without scanning',r'''
local scans=f.scans.A_VR_MainPawn
f.ctx.tracking=false;assert(not f.open() and not f.native_menu)
f.ctx.tracking=true;f.pc.VRPawn=f.obj('/Script/Angelscript.A_VR_MainPawn',f.world)
assert(not f.open() and not f.native_menu and f.scans.A_VR_MainPawn==scans)
''','Right'),
('Startup hidden collision is repaired and background hover never becomes menu-open',r'''
f.menu.Widget.collision=1;f.hover=true
local c=f.adapter.input_context(f.ctx)
assert(c.menu_open==false and c.menu_visible==false and c.menu_toggle_ready==true)
assert(c.ui_trigger_hover==false and not c.menu_click_route_ready)
assert(f.menu.Widget.collision==0 and f.collision_writes==1)
assert(f.open() and f.menu.bVisible==true)
c=f.adapter.input_context(f.ctx);assert(c.menu_primary_active and c.menu_click_route_ready)
''','Right'),
('Initial hidden idle collision is cleared once without changing native animation',r'''
f.menu.Widget.collision=1
local c=f.adapter.input_context(f.ctx)
assert(c.menu_open==false and c.menu_toggle_ready and f.menu.Widget.collision==0)
assert(f.collision_writes==1 and f.timeline_queries==2 and f.timeline_position==0 and not f.timeline_playing)
for i=1,10 do f.adapter.input_context(f.ctx)end
assert(f.collision_writes==1 and f.timeline_queries==2)
f.menu.Widget.collision=1;assert(f.adapter.input_context(f.ctx).menu_open==true)
assert(f.collision_writes==1) -- Do not take an external collision change back.
''','Right'),
('Playing menu animations are never finalized or collision-disabled',r'''
f.menu.Widget.collision=1;f.timeline_playing=true
assert(f.adapter.input_context(f.ctx).menu_open==true and f.collision_writes==0)
f.timeline_playing=false;for i=1,10 do f.adapter.input_context(f.ctx)end
assert(f.collision_writes==0 and f.timeline_queries==1)
''','Right'),
('Stopped nonzero-position menu remains protected instead of being treated as startup',r'''
f.menu.Widget.collision=1;f.timeline_position=.1
assert(f.adapter.input_context(f.ctx).menu_open==true and f.collision_writes==0)
f.timeline_position=0;f.adapter.input_context(f.ctx)
assert(f.collision_writes==0 and f.timeline_queries==2)
''','Right'),
('Unsupported timeline API leaves locomotion protected without recurring native exceptions',r'''
f.menu.Widget.collision=1;f.missing_timeline_reflection=true
assert(f.adapter.input_context(f.ctx).menu_open==true and f.collision_writes==0)
local logs=#f.logs;for i=1,10 do f.adapter.input_context(f.ctx)end
assert(#f.logs==logs and f.timeline_queries==0 and f.collision_writes==0)
assert(f.open()) -- Explicit A/menu wrapper remains available.
''','Right'),
('Held Trigger on menu entry requires release before one paired click and drag',r'''
assert(f.open());f.trigger(1);f.trigger(1);assert(#f.native_events==0)
f.trigger(0);f.trigger(.2);f.trigger(1);f.trigger(0)
assert(table.concat(f.native_events,',')=='start,move,release')
assert(f.wic.presses==1 and f.wic.releases==1 and f.native_lookups==3)
f.trigger(0);f.trigger(1);f.trigger(0);assert(f.wic.presses==2 and f.wic.releases==2)
assert(f.native_lookups==3)
''','Right'),
('Unconfirmed consumption and inactive/native secondary menu perform no raw polling',r'''
assert(f.open());f.ctx.menu_click_consumer_ready=false
f.trigger(0);f.trigger(1);assert(#f.native_events==0 and f.raw_queries==0)
f.ctx.menu_click_consumer_ready=true;f.menu.bActiveMenuHandRight=false
f.trigger(0);f.trigger(1);assert(#f.native_events==0 and f.raw_queries==0)
''','Right'),
('Close native menu completes owned press before toggling, with no duplicate release',r'''
assert(f.open());f.trigger(0);f.trigger(1);assert(f.wic.presses==1)
assert(f.open() and f.wic.releases==1 and not f.menu.bVisible)
f.trigger(1);assert(f.wic.releases==1)
assert(f.open());f.trigger(1);assert(f.wic.presses==1)
f.trigger(0);f.trigger(1);assert(f.wic.presses==2)
''','Right'),
('Tracking loss or consumer loss releases once and requires release on recovery',r'''
for _,gate in ipairs({'tracking','singlehand_tracked','menu_click_consumer_ready'})do
 assert(f.open());f.trigger(0);f.trigger(1);local n=f.wic.releases
 f.ctx[gate]=false;f.trigger(1);f.trigger(1);assert(f.wic.releases==n+1)
 f.ctx[gate]=true;local p=f.wic.presses;f.trigger(1);assert(f.wic.presses==p)
 f.trigger(0);f.trigger(1);assert(f.wic.presses==p+1)
 f.trigger(0);assert(f.open())
end
''','Right'),
('Map discard and foreign/replacement widget do not receive old pointer callbacks',r'''
assert(f.open());f.trigger(0);f.trigger(1);local n=#f.native_events
f.adapter.reset();f.trigger(1);assert(#f.native_events==n)
f.adapter.refresh();f.trigger(1);assert(#f.native_events==n)
f.trigger(0);f.trigger(1);local n=#f.native_events
f.pc.VRPawn=f.obj('ReplacementPawn',f.world);f.trigger(0);assert(#f.native_events==n)
''','Right'),
('Missing reflected callbacks fail once per menu lifecycle with no helper fallback',r'''
assert(f.open());f.missing_callbacks=true
assert(f.trigger(0).error);local n=f.native_lookups
for i=1,10 do assert(f.trigger(1).error)end
assert(f.native_lookups==n and f.raw_queries==0 and #f.native_events==0)
assert(f.open());f.trigger(1);f.missing_callbacks=false;assert(f.open())
f.trigger(0);f.trigger(1);assert(f.wic.presses==1)
''','Right'),
('Native press failure after side effect is paired with release and disarmed',r'''
assert(f.open());f.trigger(0);f.throw_stage='start'
assert(f.trigger(1).error and f.wic.presses==1 and f.wic.releases==1)
f.throw_stage=nil;f.trigger(1);assert(f.wic.presses==1)
f.trigger(0);f.trigger(1);assert(f.wic.presses==2)
''','Right'),
('Every native click callback marks changed before dispatch; polling alone stays unchanged',r'''
assert(f.open())
local idle=f.trigger(0);assert(idle.changed==false and idle.active)
local started=f.trigger(1);assert(started.changed==true and started.pressed)
local moved=f.trigger(1);assert(moved.changed==true and moved.pressed)
local released=f.trigger(0);assert(released.changed==true and not released.pressed)
assert(f.trigger(0).changed==false and f.trigger(.1).changed==false)
''','Right'),
('Inactive owned-release reports changed once; discarded owners never claim dispatch',r'''
assert(f.open());f.trigger(0);f.trigger(1)
f.ctx.menu_click_consumer_ready=false
assert(f.trigger(1).changed==true and f.wic.releases==1)
assert(f.trigger(1).changed==false and f.wic.releases==1)
f.ctx.menu_click_consumer_ready=true;f.trigger(0);f.trigger(1)
f.pc.VRPawn=f.obj('ReplacementPawn',f.world)
assert(f.trigger(0).changed==false and f.wic.releases==1)
''','Right'),
('Started, Triggered and Completed errors retain the pre-dispatch changed flag',r'''
for _,stage in ipairs({'start','move','release'})do
 assert(f.open());f.trigger(0)
 if stage~='start'then f.trigger(1)end
 f.throw_stage=stage
 local result=f.trigger(stage=='release' and 0 or 1)
 assert(result.changed==true and result.error,stage)
 f.throw_stage=nil;f.trigger(0);assert(f.open())
end
''','Right'),
('Reobserved light Trigger pointer ownership remains explicit until paired release',r'''
f.visible_ui();local c=f.adapter.input_context(f.ctx);assert(c.menu_pointer_pressed==false)
f.trigger(0);assert(f.trigger(.22).pressed)
c=f.adapter.input_context(f.ctx);assert(c.menu_pointer_pressed==true)
f.trigger(.06);assert(f.adapter.input_context(f.ctx).menu_pointer_pressed==true)
f.trigger(.05);assert(f.adapter.input_context(f.ctx).menu_pointer_pressed==false)
''','Right'),
('Reobserved pointer ownership refuses foreign WIC and a changed selected hand',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
f.wic.owner=f.obj('ForeignPawn',f.world)
assert(f.adapter.input_context(f.ctx).menu_pointer_pressed==false)
f.wic.owner=f.pawn;assert(f.adapter.input_context(f.ctx).menu_pointer_pressed==true)
f.config.singlehand.hand='Left';f.pawn.VRWidgetInteractionLeft=f.wic
assert(f.adapter.input_context(f.ctx).menu_pointer_pressed==false)
''','Right'),
('Deployment floating UI uses native pointer callbacks while MainMenu remains hidden',r'''
local widget,owner=f.visible_ui()
local c=f.adapter.input_context(f.ctx)
assert(c.menu_visible==false and c.menu_open==false and c.ui_trigger_hover==true and c.menu_click_route_ready)
assert(f.menu.WidgetInteractionRefRight==f.wic and not f.native_menu)
f.trigger(1);assert(#f.native_events==0) -- Held on entering UI requires release.
f.trigger(0);f.trigger(1);f.trigger(1);f.trigger(0)
assert(table.concat(f.native_events,',')=='start,move,release')
assert(f.wic.presses==1 and f.wic.releases==1 and not f.menu.bVisible and not f.native_menu)
''','Right'),
('Left selected floating UI route reads no right pointer or raw Trigger',r'''
f.visible_ui();local c=f.adapter.input_context(f.ctx)
assert(c.menu_click_route_ready and c.ui_trigger_hover and c.menu_open==false)
f.trigger(0);f.trigger(1);f.trigger(0)
assert(f.wic.presses==1 and f.wic.releases==1 and f.menu.WidgetInteractionRefLeft==f.wic)
''','Left'),
('Hidden owner, hidden component, missing or foreign hovered UI cannot receive clicks',r'''
for _,kind in ipairs({'actorHidden','componentHidden','missing','foreignWorld','foreignClass','unknownVisibility'})do
 local widget,owner=f.visible_ui()
 if kind=='actorHidden'then owner.bHidden=true
 elseif kind=='componentHidden'then widget.visible=false
 elseif kind=='missing'then f.hover_widget=nil
 elseif kind=='foreignWorld'then widget.world=f.obj('ForeignWorld')
 elseif kind=='foreignClass'then widget.class='BackgroundMesh'
 else widget.visible=nil end
 local c=f.adapter.input_context(f.ctx)
 assert(c.menu_open==false and not c.menu_click_route_ready,kind)
 f.trigger(0);f.trigger(1);assert(#f.native_events==0 and f.raw_queries==0,kind)
end
''','Right'),
('Floating UI capture survives hover loss and reacquire until physical release without repeat Started',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
assert(f.wic.presses==1)
f.hover=false;local c=f.adapter.input_context(f.ctx)
assert(c.menu_pointer_pressed and c.menu_click_route_ready and c.ui_trigger_hover==false)
f.trigger(1);f.trigger(1);assert(f.wic.releases==0 and f.wic.presses==1)
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(1);assert(f.wic.presses==1 and f.wic.releases==0)
f.trigger(0);assert(f.wic.releases==1)
assert(f.adapter.input_context(f.ctx).menu_pointer_pressed==false)
f.trigger(1);f.trigger(0);assert(f.wic.presses==2 and f.wic.releases==2)
''','Right'),
('Captured pointer survives unknown hover while newly held unknown UI never starts',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
function f.wic:GetHoveredWidgetComponent()error('hover query unavailable')end
local c=f.adapter.input_context(f.ctx)
assert(c.ui_trigger_hover==nil and c.menu_pointer_pressed and c.menu_click_route_ready)
assert(f.trigger(1).pressed and f.wic.presses==1 and f.wic.releases==0)
f.trigger(0);assert(f.wic.releases==1)
c=f.adapter.input_context(f.ctx);assert(not c.menu_click_route_ready)
f.trigger(1);assert(f.wic.presses==1) -- A raw hold never creates capture.
''','Right'),
('Explicit opening MainMenu releases floating capture; native closing releases MainMenu capture',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
assert(f.open() and f.wic.releases==1 and f.menu.bVisible)
f.trigger(1);assert(f.wic.presses==1)
f.trigger(0);f.trigger(1);assert(f.wic.presses==2)
f.menu.bVisible=false -- Native B/other lifecycle closed it; hovering a UI cannot extend this capture.
local c=f.adapter.input_context(f.ctx);assert(not c.menu_pointer_pressed and not c.menu_click_route_ready)
assert(f.trigger(1).changed and f.wic.releases==2 and f.wic.presses==2)
f.trigger(1);assert(f.wic.presses==2)
''','Right'),
('Tracking loss terminates floating capture after hover loss and recovery requires release',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1);f.hover=false
f.adapter.input_context(f.ctx);f.ctx.tracking=false
assert(f.trigger(1).changed and f.wic.releases==1)
f.ctx.tracking=true;f.visible_ui();f.adapter.input_context(f.ctx)
f.trigger(1);assert(f.wic.presses==1)
f.trigger(0);f.trigger(1);assert(f.wic.presses==2)
''','Right'),
('Foreign captured refs are not repaired to resurrect capture during reobservation',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
local foreign=f.obj('ForeignWIC',f.world);f.menu.WidgetInteractionRefRight=foreign
local c=f.adapter.input_context(f.ctx)
assert(not c.menu_pointer_pressed and not c.menu_click_route_ready and f.menu.WidgetInteractionRefRight==foreign)
local n=#f.native_events;f.ctx.menu_click_consumer_ready=false
f.trigger(1);assert(#f.native_events==n and f.wic.releases==0)
f.ctx.menu_click_consumer_ready=true;f.adapter.input_context(f.ctx);f.trigger(1)
assert(f.wic.presses==1) -- Lost ownership discarded; current hold cannot recover a press.
''','Right'),
('Native secondary-hand menu opening ends floating primary capture without overriding secondary Aim',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
local secondary=f.obj('SecondaryAim',f.world)
f.menu.bVisible=true;f.menu.bActiveMenuHandRight=false;f.menu.MotionControllerAimRef=secondary
assert(not f.adapter.input_context(f.ctx).menu_click_route_ready)
assert(f.trigger(1).changed and f.wic.releases==1 and f.menu.MotionControllerAimRef==secondary)
f.trigger(1);assert(f.wic.presses==1)
''','Right'),
('Changing selected hand completes only the old owned press without polling its raw Trigger again',r'''
f.visible_ui();f.adapter.input_context(f.ctx);f.trigger(0);f.trigger(1)
local reads=f.raw_queries;f.config.singlehand.hand='Left'
f.pawn.VRWidgetInteractionLeft=f.wic
f.adapter.input_context(f.ctx);local result=f.trigger(1)
assert(result.changed and f.wic.releases==1 and f.wic.presses==1 and f.raw_queries==reads)
f.trigger(1);assert(f.wic.releases==1 and f.raw_queries==reads)
''','Right'),
('Visible floating UI never takes the native secondary-hand MainMenu authority',r'''
assert(f.open());f.menu.bActiveMenuHandRight=false
local otheraim=f.obj('OtherAim',f.world);f.menu.MotionControllerAimRef=otheraim
f.visible_ui();local c=f.adapter.input_context(f.ctx)
assert(c.ui_trigger_hover==true and not c.menu_click_route_ready and c.menu_open==true)
f.trigger(0);f.trigger(1);assert(#f.native_events==0 and f.menu.MotionControllerAimRef==otheraim)
''','Right'),
]
cases=[]
for name,body,hand in CASES:
    lua=LuaRuntime(unpack_returned_tuples=True)
    lua.globals().ADAPTER_SOURCE=SOURCES['adapter.lua'].decode()
    lua.globals().MATH_SOURCE=SOURCES['math3d.lua'].decode()
    lua.globals().HAND=hand
    f=lua.execute(FIXTURE);lua.globals().f=f
    try:
        lua.execute(SETUP);lua.execute(body)
        cases.append({'name':name,'passed':True})
    except Exception as error:
        cases.append({'name':name,'passed':False,'error':str(error)})
# An independent full movement fixture verifies that the hidden-menu repair
# reaches the actual Grip movement/collision adapter, beyond a menu boolean.
try:
    def literal(path,name):
        tree=ast.parse(path.read_text(encoding='utf-8'))
        return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
                    and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
    lua=LuaRuntime(unpack_returned_tuples=True)
    f=lua.execute(literal(ROOT/'verify_integration.py','FIXTURE'))
    lua.execute(literal(ROOT/'verify_grip_adapter.py','SETUP'),f)
    lua.globals().f=f;lua.globals().ADAPTER_SOURCE=SOURCES['adapter.lua'].decode()
    lua.globals().MATH_SOURCE=SOURCES['math3d.lua'].decode()
    lua.execute(r'''
f.menu.bHidden=true;f.menu.Widget.class='/Script/UMG.WidgetComponent';f.menu.Widget.collision=1
function f.menu.Widget:GetOwner()return f.menu end
local timeline={}
function timeline:IsValid()return true end
function timeline:GetAddress()return 900001 end
function timeline:IsA(c)return c.path=='/Script/Engine.TimelineComponent'end
function timeline:GetOwner()return f.menu end
function timeline:GetWorld()return f.world end
f.menu.OpenMenuAnimationTimeline=timeline
local previous=StaticFindObject
local function reflected(run)
 return setmetatable({IsValid=function()return true end},{__call=function(_,...)return run(...)end})
end
local playing=reflected(function(receiver)assert(receiver==timeline);return false end)
local position=reflected(function(receiver)assert(receiver==timeline);return 0 end)
local collision=reflected(function(receiver,value)assert(receiver==f.menu.Widget and value==0);receiver.collision=0 end)
function StaticFindObject(path)
 if path=='/Script/Engine.TimelineComponent:IsPlaying'then return playing end
 if path=='/Script/Engine.TimelineComponent:GetPlaybackPosition'then return position end
 if path=='/Script/Engine.PrimitiveComponent:SetCollisionEnabled'then return collision end
 return previous(path)
end
local adapter=assert(load(ADAPTER_SOURCE))().open(assert(load(MATH_SOURCE))(),f.config,function()end)
adapter.refresh();local ctx=adapter.input_context(adapter.observe_menu(nil))
assert(ctx and ctx.menu_open==false and ctx.grip_allowed==true,ctx and ctx.grip_error)
local actual=ctx.grip_move({X=100,Y=200,Z=300},{X=100,Y=200,Z=310})
assert(actual.Z==310 and f.move_calls==1 and f.menu.Widget.collision==0)
''')
    cases.append({'name':'Full actual Grip/collision adapter moves vertically after startup hidden-menu cleanup','passed':True})
except Exception as error:
    cases.append({'name':'Full actual Grip/collision adapter moves vertically after startup hidden-menu cleanup','passed':False,'error':str(error)})
unchanged=all((SCRIPTS/name).read_bytes()==data for name,data in SOURCES.items())
result={'passed':all(c['passed'] for c in cases) and unchanged,'offline_only':True,'count':len(cases),'cases':cases,
        'source_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in SOURCES.items()},
        'source_unchanged_during_verification':unchanged,
        'limits':'Actual adapter Lua and reflected native Started/Triggered/Completed callback contracts are mocked. Shared context consumption is supplied as a strict prerequisite. No claim of Quest ray tracing, real physical key consumption or game/headset menu click success.'}
(ROOT/'menu-adapter-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,indent=2))
raise SystemExit(0 if result['passed'] else 1)
