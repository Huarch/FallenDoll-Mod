"""Actual adapter Lua execution with scoped native mocks; no game access."""
from pathlib import Path
import hashlib
import json
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SCRIPTS=ROOT/'fd_firstperson_stabilizer/Scripts'
SOURCES={name:(SCRIPTS/name).read_bytes() for name in ('adapter.lua','math3d.lua')}
FIXTURE=r'''
local f={scans={},logs={},client_id=42,system_id=42,has_manager=false,reflect_id=true,identity_calls=0}
local next_id=0
local function obj(class,world)
 next_id=next_id+1
 local o={class=class,world=world,address=next_id,valid=true}
 function o:IsValid()return self.valid end
 function o:IsA(c)return c and c.path==self.class end
 function o:GetAddress()return self.address end
 function o:GetWorld()return self.world end
 return o
end
f.obj=obj
local world=obj('World');world.world=world;f.world=world
local gi=obj('GameInstance',world);f.gi=gi
local pc=obj('/Script/Angelscript.A_VR_RoomManager',world)
local pawn=obj('/Script/Angelscript.A_VR_MainPawn',world)
pc.pawn=obj('PlayerAvatar',world);pc.VRPawn=pawn;pawn.owner=pc;pc.local_control=true
function pc:GetPawn()error('VR owner must not depend on possessed PlayerAvatar')end
function pc:IsLocalController()return self.local_control end
function pawn:GetOwner()return self.owner end
function pawn:GetController()error('VR ViewTarget is not possessed')end
function pawn:IsLocallyControlled()error('VR ViewTarget is not possessed')end
pawn.bVRReady=true;pawn.bOperateDisabled=true;pawn.bHBlending=false;pawn.GrabIndex=0
pc.customManager=obj('CustomManager',world);pc.customManager.InHMode=false
pc.VR_MainWidget=obj('/Script/Angelscript.U_VR_UI_Main',world)
local camera_ui=obj('/Script/Angelscript.U_VR_UI_Camera',world)
pc.VR_MainWidget.VR_UI_Camera=camera_ui
function pc.VR_MainWidget:GetOwningPlayer()return pc end
function camera_ui:GetOwningPlayer()return pc end
local manager=obj('/Script/Angelscript.A_VR_HManager',world);manager.owner=pc
function manager:GetOwner()return self.owner end
manager.bInPOV=true
local dance=obj('/Script/Angelscript.A_VR_DanceManager',world)
local system=obj('/Script/Angelscript.A_DanceSystem',world);system.PlayerID=42
dance.MyDanceSystem=system;pc.DanceManager=dance
local menu=obj('/Script/Angelscript.A_VR_Actor_MainMenu',world)
menu.bVisible=false;menu.bLeftDrag=false;menu.bRightDrag=false
menu.Widget=obj('Widget',world);menu.Widget.collision=0
function menu.Widget:GetCollisionEnabled()return self.collision end
for _,name in ipairs({'VRWidgetInteractionLeft','VRWidgetInteractionRight'})do
 pawn[name]=obj('WidgetInteraction',world)
 pawn[name].IsOverHitTestVisibleWidget=function()return false end
end
local client=obj('PlayerClientInstance',world);client.outer=gi
function client:GetOuter()return self.outer end
function client:GetClass()return {GetFullName=function()return 'Class /Script/Paralogue.PlayerClientInstance'end}end
function client:GetPlayerId()f.identity_calls=f.identity_calls+1;return f.client_id end
f.clients={client};f.pawns={pawn};f.menu_candidates={menu}
local xr=obj('XR',world)
function xr:IsHeadMountedDisplayEnabled()return true end
function xr:HasValidTrackingPosition()return true end
local gameplay=obj('GameplayStatics',world)
function gameplay:GetGameInstance(actual)assert(actual==pawn,'GI query was not scoped to the local Pawn');return f.gi end
local library=obj('SubsystemLibrary',world);local subsystem_class=obj('SubsystemClass',world)
local subsystem=obj('EnhancedInputSubsystem',world)
subsystem.HasMappingContext=obj('TrivialObject',world) -- The actual interface member is not callable.
local mapping_query=obj('MappingQuery',world);f.default_active=false
setmetatable(mapping_query,{__call=function(_,receiver,mapping,priority)
 assert(receiver==subsystem and mapping==manager.IMC_Default and type(priority)=='table' and next(priority)==nil,
  'explicit HasMappingContext receiver/out contract mismatch')
 f.mapping_queries=(f.mapping_queries or 0)+1
 if f.mapping_unknown then error('mapping state unavailable')end
 return f.default_active
end})
local getter=obj('SubsystemGetter',world)
setmetatable(getter,{__call=function(_,actual_library,actual_pc,actual_class)
 assert(actual_library==library and actual_pc==pc and actual_class==subsystem_class);return subsystem
end})
local native_functions={}
function StaticFindObject(path)
 if native_functions[path]then return native_functions[path]end
 if path=='/Script/Engine.Default__GameplayStatics'then return gameplay end
 if path=='/Script/Paralogue.PlayerClientInstance:GetPlayerId'and not f.reflect_id then return nil end
 if path:find('Default__HeadMountedDisplayFunctionLibrary',1,true)then return xr end
 if path=='/Script/Engine.Default__SubsystemBlueprintLibrary'then return library end
 if path=='/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController'then return getter end
 if path=='/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem'then return subsystem_class end
 if path=='/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext'then
  if f.mapping_reflection_missing then return nil end
  return mapping_query
 end
 return {path=path,IsValid=function()return true end}
end
function FindAllOf(name)
 f.scans[name]=(f.scans[name]or 0)+1
 if name=='A_VR_HManager'then return f.has_manager and {manager}or {}end
 if name=='A_VR_MainPawn'then return f.pawns end
 if name=='A_VR_RoomManager'then return {pc}end
 if name=='A_VR_Actor_MainMenu'then return f.menu_candidates end
 if name=='PlayerClientInstance'then return f.clients end
 error('unexpected class scan '..name)
end
local identity={Translation={X=0,Y=0,Z=0},Rotation={X=0,Y=0,Z=0,W=1},Scale3D={X=1,Y=1,Z=1}}
local parent,scene,camera=obj('Parent',world),obj('Scene',world),obj('Camera',world)
for _,c in ipairs({parent,scene,camera})do
 c.bAbsoluteLocation=false;c.bAbsoluteRotation=false;c.bAbsoluteScale=false
 c.RelativeLocation={X=0,Y=0,Z=0};c.RelativeRotation={Pitch=0,Yaw=0,Roll=0};c.RelativeScale3D={X=1,Y=1,Z=1}
 function c:GetOwner()return pawn end
 function c:GetAttachParent()return self.parent end
 function c:K2_GetComponentToWorld()return identity end
end
scene.parent=parent;camera.parent=scene;camera.bLockToHmd=true;camera.bUsePawnControlRotation=false
pawn.Scene=scene;pawn.Camera=camera
function scene:K2_SetRelativeTransform(...)f.scene_writes=(f.scene_writes or 0)+1 end
function pawn:K2_GetActorLocation()return {X=0,Y=0,Z=100}end
function pawn:K2_GetActorRotation()return {Pitch=0,Yaw=0,Roll=0}end
pawn.GrabEnd=obj('UnreflectedHelper',world);pawn.ToggleMenu=obj('UnreflectedHelper',world)
manager.VR_POV_Enter=obj('UnreflectedHelper',world);manager.VR_POV_Leave=obj('UnreflectedHelper',world)
manager.VR_POV_Change=obj('UnreflectedHelper',world)
local function reflected(path,callback)
 local fn=obj('UFunction',world)
 setmetatable(fn,{__call=function(_,...)return callback(...)end});native_functions[path]=fn
end
reflected('/Script/Angelscript.U_VR_UI_Camera:OnSwitchViewSelected',function(receiver,index)
 assert(receiver==camera_ui and index==0,'wrong native POV camera widget receiver')
 f.enters=(f.enters or 0)+1;manager.bInPOV=true
end)
for _,side in ipairs({'Left','Right'})do
 local hand=side
 local menu_event=hand=='Right' and 'InpActEvt_IA_Menu_Open_Right_K2Node_EnhancedInputActionEvent_42'
  or 'InpActEvt_IA_Menu_Open_Left_K2Node_EnhancedInputActionEvent_43'
 local grab_event=hand=='Right' and 'InpActEvt_IA_Move_Grab_Right_K2Node_EnhancedInputActionEvent_2'
  or 'InpActEvt_IA_Move_Grab_Left_K2Node_EnhancedInputActionEvent_5'
 for _,item in ipairs({{name=menu_event,menu=true},{name=grab_event,menu=false}})do
  local selected=item
  reflected('/Script/Angelscript.A_VR_MainPawn:'..selected.name,function(receiver,value,e,t,source)
   assert(receiver==pawn and type(value)=='table' and next(value)==nil and e==0 and t==0 and source==nil,
    'native Pawn input wrapper receiver/parameter mismatch')
   if selected.menu then f.native_menu=(f.native_menu or 0)+1;menu.bVisible=not menu.bVisible
   else f.grab_ends=(f.grab_ends or 0)+1;pawn.GrabIndex=0 end
  end)
 end
end
manager.IMC_Default=obj('DefaultContext',world)
local participant=obj('Participant',world);participant.Camera=camera
manager.PovComp=obj('POV',world);manager.PovComp.POVCurrentIndex=0
manager.PovComp.PovAnimInstanceList={GetArrayNum=function()return 1 end,
 ForEach=function(_,fn)fn(0,{get=function()return participant end})end}
f.pc=pc;f.pawn=pawn;f.manager=manager;f.dance=dance;f.system=system;f.menu=menu;f.client=client
f.config={require_valid_tracking=true,gesture={enabled=false},pov_controls={enabled=true},dance_menu={enabled=true}}
f.math=assert(load(MATH_SOURCE))()
f.adapter=assert(load(ADAPTER_SOURCE))().open(f.math,f.config,function(s)f.logs[#f.logs+1]=s end)
function f.context()
 local ctx=f.adapter.observe_menu(f.adapter.observe())
 return f.adapter.input_context(ctx)
end
return f
'''

CASES=[
('No HManager dancer receives a scoped menu-only context and exact local identity',r'''
f.adapter.refresh();assert(f.adapter.observe()==nil)
local c=f.context();assert(c and c.menu_only and not c.in_pov and not c.in_h_mode and c.in_dance and c.menu_allowed)
assert(c.dance.owned and c.dance.player_id==42 and c.pc==f.pc and c.pawn==f.pawn)
assert(c.camera==nil and c.read_scene==nil and f.scene_writes==nil)
'''),
('Watcher identity mismatch refuses menu access without claiming the dancer',r'''
f.system.PlayerID=99;f.adapter.refresh();local c=f.context()
assert(c.in_dance and c.dance.owned==false and c.menu_allowed==false)
'''),
('GameInstance outer mismatch rejects another player subsystem',r'''
f.client.outer=f.obj('OtherGameInstance',f.world);f.adapter.refresh();local c=f.context()
assert(c.in_dance and c.dance.player_id==nil and not c.menu_allowed and f.identity_calls==0)
'''),
('Invalid and missing reflected player identity fail closed',r'''
f.client_id=0;f.adapter.refresh();assert(not f.context().menu_allowed)
f.client_id=42;f.reflect_id=false;assert(not f.context().menu_allowed)
f.reflect_id=true;f.client_id=42.5;assert(not f.context().menu_allowed)
'''),
('Two local subsystems never cache the first candidate',r'''
local other=f.obj('PlayerClientInstance',f.world);function other:GetOuter()return f.gi end
function other:GetClass()error('ambiguous first subsystem was used')end
f.clients={f.client,other};f.adapter.refresh();local c=f.context()
assert(not c.menu_allowed and c.dance.player_id==nil and f.identity_calls==0)
f.clients={f.client};assert(not f.context().menu_allowed and f.identity_calls==0)
f.adapter.refresh();assert(f.context().menu_allowed and f.identity_calls==1)
'''),
('Failed discovery scans once per refresh instead of once per frame',r'''
f.clients={};f.adapter.refresh();for i=1,30 do assert(not f.context().menu_allowed)end
assert(f.scans.PlayerClientInstance==1)
f.adapter.refresh();for i=1,30 do assert(not f.context().menu_allowed)end
assert(f.scans.PlayerClientInstance==2)
'''),
('Successful local identity uses its getter without repeated enumeration',r'''
f.adapter.refresh();for i=1,30 do assert(f.context().menu_allowed)end
assert(f.scans.PlayerClientInstance==1 and f.identity_calls==30)
'''),
('A changed GameInstance invalidates the old client and waits for refresh discovery',r'''
f.adapter.refresh();assert(f.context().menu_allowed)
f.gi=f.obj('ReplacementGameInstance',f.world);assert(not f.context().menu_allowed)
assert(f.scans.PlayerClientInstance==1)
f.client.outer=f.gi;f.adapter.refresh();assert(f.context().menu_allowed and f.scans.PlayerClientInstance==2)
'''),
('Cross-world dance managers and systems do not become eligible',r'''
f.adapter.refresh();f.dance.world=f.obj('OtherWorld');assert(not f.context().menu_allowed)
f.dance.world=f.world;f.system.world=f.obj('OtherWorld');assert(not f.context().menu_allowed)
'''),
('Owned VRPawn ignores possessed Avatar and rejects VRPawn or owner mismatch',r'''
f.adapter.refresh();f.pc.pawn=f.obj('OtherPlayerAvatar',f.world);assert(f.context()~=nil)
f.pawn.owner=f.obj('/Script/Angelscript.A_VR_RoomManager',f.world);assert(f.context()==nil)
f.pawn.owner=f.pc;f.pc.VRPawn=f.obj('WrongPawn',f.world);assert(f.context()==nil)
'''),
('Cross-world controller and nonlocal Pawn are rejected',r'''
f.adapter.refresh();f.pc.world=f.obj('OtherWorld');assert(f.context()==nil)
f.pc.world=f.world;f.pc.local_control=false;assert(f.context()==nil)
'''),
('Ambiguous same-world menu actors never enable dancer controls',r'''
f.menu_candidates={f.menu,f.obj('/Script/Angelscript.A_VR_Actor_MainMenu',f.world)}
f.adapter.refresh();local c=f.context();assert(c.menu_open==nil and not c.menu_allowed)
'''),
('Dance menu eligibility retains operation and blending restrictions',r'''
f.adapter.refresh();assert(f.context().menu_allowed)
f.pawn.bOperateDisabled=false;assert(not f.context().menu_allowed)
f.pawn.bOperateDisabled=true;f.pawn.bHBlending=true;assert(not f.context().menu_allowed)
f.pawn.bHBlending=false;f.pc.customManager.InHMode=true;assert(not f.context().menu_allowed)
'''),
('Native dance blocks all POV commands before any transition writes',r'''
f.has_manager=true;f.adapter.refresh();local c=f.adapter.observe();assert(c.in_dance)
for _,action in ipairs({'toggle','leave','enter','cycle','menu'})do assert(not f.adapter.command(c,action))end
assert(f.enters==nil and f.leaves==nil and f.cycles==nil and f.native_menu==nil and f.grab_ends==nil)
'''),
('Existing H-POV context preserves target selection and Default mapping query',r'''
f.has_manager=true;f.dance.MyDanceSystem=nil;f.pc.customManager.InHMode=true;f.pawn.bOperateDisabled=false
f.adapter.refresh();local c=f.context()
assert(c and not c.menu_only and c.in_pov and c.in_h_mode and not c.in_dance and c.menu_allowed)
assert(c.target_key and c.target_anchor and c.default_input_active==false and c.camera==f.pawn.Camera)
assert(f.scans.PlayerClientInstance==nil)
assert(f.mapping_queries==1) -- Successful query bypasses the noncallable interface member.
f.default_active=true;assert(f.context().default_input_active==true)
f.mapping_unknown=true;assert(f.context().default_input_active==nil);f.mapping_unknown=false
f.mapping_reflection_missing=true;local calls=f.mapping_queries
assert(f.context().default_input_active==nil and f.mapping_queries==calls)
f.mapping_reflection_missing=false;f.default_active=false;assert(f.context().default_input_active==false)
'''),
('Existing H-POV transition releases native drag and preserves the native menu route',r'''
f.has_manager=true;f.dance.MyDanceSystem=nil;f.pc.customManager.InHMode=true;f.pawn.bOperateDisabled=false
f.adapter.refresh();local c=f.adapter.observe();assert(f.adapter.command(c,'menu')and f.native_menu==1)
f.manager.bInPOV=false;f.pawn.GrabIndex=2;c=f.adapter.observe()
assert(f.adapter.command(c,'enter')and f.enters==1 and f.grab_ends==1 and f.pawn.GrabIndex==0)
'''),
]

checks=[]
for label,case in CASES:
    lua=LuaRuntime(unpack_returned_tuples=True)
    lua.globals().ADAPTER_SOURCE=SOURCES['adapter.lua'].decode('utf-8')
    lua.globals().MATH_SOURCE=SOURCES['math3d.lua'].decode('utf-8')
    fixture=lua.execute(FIXTURE)
    lua.globals().f=fixture
    try:
        lua.execute(case)
    except Exception as error:
        raise AssertionError(f'{label}: {error}') from error
    checks.append(label)
unchanged=all((SCRIPTS/name).read_bytes()==snapshot for name,snapshot in SOURCES.items())
assert unchanged,'source changed during verification; rerun for the final snapshot'
report={'passed':True,'offline_only':True,'checks':checks,'count':len(checks),
        'source_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in SOURCES.items()},
        'source_unchanged_during_verification':unchanged,'headset_verified':False}
(ROOT/'dance-adapter-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(f'{len(checks)} scoped dance adapter checks passed; headset outcome unverified')
