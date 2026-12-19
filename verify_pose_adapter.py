"""Actual pose adapter with explicit callable UFunction mocks and unsafe helpers."""
import json
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SOURCE_PATH=ROOT/'fd_firstperson_stabilizer/Scripts/pose_adapter.lua'
SOURCE_BYTES=SOURCE_PATH.read_bytes()
SOURCE=SOURCE_BYTES.decode('utf-8')
CONTROLS_PATH=ROOT/'fd_firstperson_stabilizer/Scripts/pose_controls.lua'
CONTROLS_BYTES=CONTROLS_PATH.read_bytes()
FIXTURE=r'''
local f={calls={},inputs={},objects={},functions={},now=10}
local serial=0
function f.obj(class,world,owner)
 serial=serial+1;local o={class='/Script/Angelscript.'..class,world=world,owner=owner,id=serial,alive=true}
 function o:IsValid()return self.alive end;function o:GetAddress()return self.id end
 function o:GetWorld()return self.world end;function o:GetOwner()return self.owner end
 function o:GetOuter()return self.outer end;function o:IsA(c)return c and self.class==c.path end
 function o:IsLocalController()return self.local_controller~=false end
 function o:IsTracked()return self.tracked~=false end
 return o
end
f.world=f.obj('World');f.pc=f.obj('A_VR_RoomManager',f.world)
f.pawn=f.obj('A_VR_MainPawn',f.world,f.pc);f.pc.VRPawn=f.pawn
function f.pc:GetViewTarget()return self.view_target or f.pawn end
f.pawn.bVRReady=true;f.pawn.bHBlending=false;f.pawn.GrabIndex=0
f.mc=f.obj('MotionController',f.world,f.pawn);f.pawn.R_MC_Hand=f.mc;f.pawn.L_MC_Hand=f.mc
f.manager=f.obj('A_VR_HManager',f.world,f.pc);f.manager.IsDummy=false;f.manager.CurrAnimState=4
f.performer=f.obj('A_HPerformer',f.world);f.manager.MyHPerformer=f.performer
f.performer.AnimBlend=.5;f.performer.AnimSpeed=1.25;f.performer.IsAutoSpeedChange=false
f.performer.CardID=9001;f.performer.AnimID=120;f.performer.IsAutoBlendChange=true;f.performer.IsAutoBlendAble=true
f.performer.BlendToNor=false;f.performer.AutoBlendTraget=.5
f.main=f.obj('U_VR_UI_Main',f.world);f.pc.VR_MainWidget=f.main
f.menu=f.obj('U_VR_UI_MenuH',f.world);f.main.VR_UI_MenuH=f.menu;f.manager.HWidgetNew=f.menu
f.widget=f.obj('U_VR_UI_InGame_Speed',f.world);f.widget.outer=f.obj('WidgetTree',f.world)
f.widget.outer.outer=f.menu;f.widget.IsAutoSpeedSelected=false;f.widget.owner=f.pc
f.objects.A_HPerformer={f.performer};f.objects.U_VR_UI_InGame_Speed={f.widget}
FName=setmetatable({},{__call=function(_,s)return {ToString=function()return s end}end})
function f.pc:GetInputAnalogKeyState(key)
 local name=key.KeyName:ToString();assert(name:find('OculusTouch_'..(f.hand or 'Right')..'_'),'unused hand read')
 f.last_key=name;return f.inputs[name] or 0
end
local function fn(callback)
 return setmetatable({IsValid=function()return true end},{__call=function(_,...)return callback(...)end})
end
f.functions['/Script/Angelscript.A_ClientHController:EventDragBody']=fn(function(m,axis)
 assert(m==f.manager and type(axis)=='number');f.calls[#f.calls+1]='blend'
 f.performer.AnimBlend=math.max(0,math.min(1,f.performer.AnimBlend+axis/8))
 if f.swap_owner then f.manager.owner=f.obj('OtherPC',f.world)end
end)
f.functions['/Script/Angelscript.U_VR_UI_InGame_Speed:OnSliderValueChanged']=fn(function(w,value)
 assert(w==f.widget and value>=0 and value<=1);f.calls[#f.calls+1]='speed'
 if not f.refuse_speed then f.performer.AnimSpeed=.5+value*1.5 end
end)
f.functions['/Script/UMG.Widget:GetOwningPlayer']=fn(function(w)return w.owner end)
f.functions['/Script/Engine.GameplayStatics:GetRealTimeSeconds']=fn(function(lib,world)assert(world==f.pawn);return f.now end)
function StaticFindObject(path)
 if f.missing==path then return nil end
 if f.functions[path]then return f.functions[path]end
 return {path=path,IsValid=function()return not path:find(':')end}
end
function FindAllOf(name)f.scans=(f.scans or 0)+1;return f.objects[name]end
-- Legacy helpers are non-callable TrivialObjects and must never be used.
f.performer.ChangeBlend={};f.performer.ChangeSpeed={};f.manager.EventDragBody={}
f.ctx={pc=f.pc,pawn=f.pawn,manager=f.manager,in_h_mode=true,in_pov=false,in_dance=false,
 menu_open=false,menu_visible=false,tracking=true}
function f.context()return f.adapter.context(f.ctx)end
return f
'''
CASES={
 'true wrappers and native readback':r'''
  assert(f.context().pose_allowed);local r=f.ctx.pose_apply(.01,.01)
  assert(r.blend_changed and r.speed_changed and math.abs(f.performer.AnimBlend-.51)<1e-9)
  assert(math.abs(f.performer.AnimSpeed-1.265)<1e-9 and f.ctx.pose_time==10 and #f.calls==2)
  f.ctx.pose_sample();assert(f.last_key:find('OculusTouch_Right_'))
 ''',
 'scope and ownership rejection no native writes':r'''
  for _,name in ipairs({'in_h_mode','tracking'})do f.ctx[name]=false;assert(not f.context().pose_allowed);f.ctx[name]=true end
  f.ctx.menu_open=true;assert(not f.context().pose_allowed);f.ctx.menu_open=false
  f.ctx.in_dance=true;assert(not f.context().pose_allowed);f.ctx.in_dance=false
  f.manager.CurrAnimState=3;assert(not f.context().pose_allowed);f.manager.CurrAnimState=4
  f.manager.IsDummy=true;assert(not f.context().pose_allowed);f.manager.IsDummy=false
  f.pc.local_controller=false;assert(not f.context().pose_allowed);f.pc.local_controller=true
  f.pc.VRPawn=nil;assert(not f.context().pose_allowed);f.pc.VRPawn=f.pawn
  f.manager.owner=f.pawn;assert(not f.context().pose_allowed);assert(#f.calls==0)
 ''',
 'POV readiness and selected tracking':r'''
  f.ctx.in_pov=true;f.manager.bInPOV=false;assert(not f.context().pose_allowed)
  f.manager.bInPOV=true;assert(f.context().pose_allowed) -- degraded calibration still allows pose controls
  local pov=f.obj('U_ClientHPovCom',f.world,f.manager);local part=f.obj('A_BaseAnimCharacter',f.world,f.performer)
  pov.POVCurrentIndex=0;pov.PovAnimInstanceList={GetArrayNum=function()return 1 end,ForEach=function(_,fn)fn(0,{get=function()return part end})end}
  f.manager.PovComp=pov
  f.pc.view_target=f.manager;assert(f.context().pose_allowed)
  f.pc.view_target=part;assert(f.context().pose_allowed)
  f.pc.view_target=f.obj('ForeignCamera',f.world);assert(not f.context().pose_allowed)
  f.pc.view_target=nil;f.ctx.calibrated=true;f.ctx.tracking_ready=true;assert(f.context().pose_allowed)
  f.mc.tracked=false;assert(not f.context().pose_allowed and #f.calls==0)
 ''',
 'Auto never toggled and blend independent':r'''
  f.widget.IsAutoSpeedSelected=true;assert(f.context().pose_allowed)
  local r=f.ctx.pose_apply(.01,.01);assert(r.blend_changed and not r.speed_changed and r.reason:find('Auto'))
  assert(f.widget.IsAutoSpeedSelected and #f.calls==1)
 ''',
 'ambiguous helper global selection and unowned widget fail speed only':r'''
  f.objects.A_HPerformer[2]=f.obj('A_HPerformer',f.world);assert(f.context().pose_allowed)
  local r=f.ctx.pose_apply(.01,.01);assert(r.blend_changed and not r.speed_changed and #f.calls==1)
  f.objects.A_HPerformer[2]=nil;f.widget.outer.outer=nil;f.context()
  r=f.ctx.pose_apply(0,.01);assert(not r.speed_changed)
 ''',
 'missing reflection and callable FName recovery':r'''
  f.missing='/Script/Angelscript.A_ClientHController:EventDragBody';assert(f.context().pose_allowed)
  local r=f.ctx.pose_apply(.01,.01);assert(not r.blend_changed and r.speed_changed)
  f.adapter.discard();FName=nil;assert(not f.context().pose_allowed)
  FName=function(s)return {ToString=function()return s end}end;assert(f.context().pose_allowed)
 ''',
 'scope replacement before callback refuses old objects':r'''
  f.context();f.manager.MyHPerformer=f.obj('A_HPerformer',f.world)
  assert(not pcall(f.ctx.pose_apply,.01,.01) and #f.calls==0)
 ''',
 'callback readback and mid-call ownership change':r'''
  f.context();f.refuse_speed=true;assert(not pcall(f.ctx.pose_apply,0,.01) and #f.calls==1)
  f.swap_owner=true;assert(not pcall(f.ctx.pose_apply,.01,.01) and #f.calls==2)
 ''',
 'limits Left mirror and identity':r'''
  f.performer.AnimBlend=1;f.performer.AnimSpeed=2;f.context()
  local r=f.ctx.pose_apply(.01,.01);assert(not r.blend_changed and not r.speed_changed and #f.calls==0)
  assert(not pcall(f.ctx.pose_apply,.2,0))
  f.hand='Left';f.config.singlehand.hand='Left';f.context();f.ctx.pose_sample()
  assert(f.last_key:find('Left') and f.ctx.pose_identity:find('Left'))
 ''',
 'selected nil never reads secondary and external ViewTarget refuses':r'''
  f.pawn.R_MC_Hand=nil;setmetatable(f.pawn,{__index=function(_,k)if k=='L_MC_Hand'then error('must not read secondary')end end})
  f.pawn.L_MC_Hand=nil;assert(not f.context().pose_allowed and #f.calls==0)
  setmetatable(f.pawn,nil);f.pawn.R_MC_Hand=f.mc;f.pc.view_target=f.obj('OtherCamera',f.world)
  assert(not f.context().pose_allowed and #f.calls==0)
 ''',
 'widget discovery cached and live write rejects new performer':r'''
  f.context();local scans=f.scans
  for i=1,10 do f.now=10+i*.01;assert(f.context().pose_allowed)end
  assert(f.scans==scans)
  f.objects.A_HPerformer[2]=f.obj('A_HPerformer',f.world)
  assert(not pcall(f.ctx.pose_apply,0,.01) and #f.calls==0)
  f.now=10.6;f.context();assert(f.scans>scans)
 ''',
 'readonly blend diagnostics reflect clamp and Auto interference without changing flags':r'''
  f.context();local r=f.ctx.pose_apply(.01,0);local d=r.blend_diagnostic
  assert(d.before==.5 and math.abs(d.after-.51)<1e-9 and d.card_id==9001 and d.anim_id==120 and d.auto_blend==true
   and d.auto_blend_able==true and d.auto_target==.5 and not d.clamped)
  f.performer.AnimBlend=1;r=f.ctx.pose_apply(.01,0)
  assert(r.blend_diagnostic.clamped and not r.blend_changed and #f.calls==1
   and f.performer.IsAutoBlendChange and f.performer.AutoBlendTraget==.5)
 ''',
 'actual controls adapter cadence keeps speed preflight and unused hand untouched':r'''
  -- Replace the unused component with an object whose every access fails.
  f.pawn.L_MC_Hand=setmetatable({},{__index=function()error('unused left hand accessed')end})
  assert(f.context().pose_allowed);f.controls.tick(f.ctx)
  f.inputs.OculusTouch_Right_Thumbstick_X=1;f.inputs.OculusTouch_Right_Thumbstick_Y=-1
  for i=1,120 do f.now=10+i/120;assert(f.context().pose_allowed)
    local r=f.controls.tick(f.ctx);assert(r.changed and not r.error)end
  local blends,speeds=0,0
  for _,c in ipairs(f.calls)do if c=='blend'then blends=blends+1 else speeds=speeds+1 end end
  assert(blends==120 and speeds==30 and math.abs(f.performer.AnimBlend-.8)<1e-8)
  assert(f.performer.AnimSpeed>=1.685-1e-8 and f.performer.AnimSpeed<=1.7+1e-8)
  assert(f.scans<=38,'global scans must follow cache refresh and speed writes, not blend frames')
  -- A fresh second performer must still abort the next speed write.
  f.objects.A_HPerformer[2]=f.obj('A_HPerformer',f.world)
  local before=speeds;f.now=11.04;f.context();local r=f.controls.tick(f.ctx)
  assert(r.error and not f.controls.readiness().armed)
  speeds=0;for _,c in ipairs(f.calls)do if c=='speed'then speeds=speeds+1 end end
  assert(speeds==before)
 ''',
 'new full rate and half pressure pass original callbacks without touching left or Auto':r'''
  f.controls=f.controls_module.open({},function()end)
  f.pawn.L_MC_Hand=setmetatable({},{__index=function()error('unused left hand accessed')end})
  f.context();f.controls.tick(f.ctx)
  f.inputs.OculusTouch_Right_Thumbstick_X=1;f.inputs.OculusTouch_Right_Thumbstick_Y=-.75
  for i=1,24 do f.now=10+i/120;f.context();local r=f.controls.tick(f.ctx)
   assert(r.changed and not r.error)end
  assert(math.abs(f.performer.AnimBlend-.7)<1e-8)
  -- Half-pressure speed remains 0.5 normalized units/s with bounded remainder.
  assert(f.performer.AnimSpeed>=1.25+(.1-1/60)*1.5-1e-8 and f.performer.AnimSpeed<=1.4+1e-8)
  local speeds=0;for _,c in ipairs(f.calls)do if c=='speed'then speeds=speeds+1 end end
  assert(speeds==6 and not f.performer.IsAutoSpeedChange and f.performer.IsAutoBlendChange)
 ''',
}
def main():
 results=[]
 for name,body in CASES.items():
  try:
   lua=LuaRuntime(unpack_returned_tuples=True);f=lua.execute(FIXTURE)
   f.config=lua.table_from({'singlehand':lua.table_from({'hand':'Right'}),
                          'pose_controls':lua.table_from({'blend_rate':.3,'speed_rate':.3})})
   f.adapter=lua.execute(SOURCE).open(f.config,lambda _:None)
   f.controls_module=lua.execute(CONTROLS_BYTES.decode('utf-8'))
   f.controls=f.controls_module.open(f.config,lambda _:None)
   lua.execute('local f=...;'+body,f);results.append({'name':name,'passed':True})
  except Exception:results.append({'name':name,'passed':False,'error':traceback.format_exc()})
 unchanged=SOURCE_PATH.read_bytes()==SOURCE_BYTES and CONTROLS_PATH.read_bytes()==CONTROLS_BYTES
 report={'passed':unchanged and all(x['passed'] for x in results),'groups':len(results),'tests':results,
  'source_unchanged_during_verification':unchanged,
  'limitations':'Actual Lua with reflection/ownership mocks; native engine fields and device behavior require runtime verification.'}
 (ROOT/'pose-adapter-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(report,indent=2));return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
