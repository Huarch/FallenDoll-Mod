"""Actual Lua stick snap-turn and native Actor pivot contracts; no headset execution."""
import ast
import hashlib
import json
import math
import traceback
from pathlib import Path
from lupa import LuaRuntime
ROOT=Path(__file__).resolve().parent
SCRIPTS=ROOT/'fd_firstperson_stabilizer/Scripts'
SOURCES={n:(SCRIPTS/n).read_bytes() for n in ('view_rotation.lua','adapter.lua','math3d.lua')}
def literal(path,name):
    tree=ast.parse((ROOT/path).read_text(encoding='utf-8-sig'))
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
UNIT=r'''
local f={x=0,y=0,grip=0,reads={},turns={},rotations={},logs={},hand='Right',pitch=0}
local function obj(id)return {IsValid=function()return true end,GetAddress=function()return id end}end
f.pc=obj(1);f.pawn=obj(2)
FName=setmetatable({},{__call=function(_,s)return {ToString=function()return s end}end})
function f.pc:GetInputAnalogKeyState(k)
 local n=k.KeyName:ToString();f.reads[#f.reads+1]=n
 assert(n=='OculusTouch_'..f.hand..'_Thumbstick_X' or n=='OculusTouch_'..f.hand..'_Thumbstick_Y' or n=='OculusTouch_'..f.hand..'_Grip_Axis','secondary hand/Trigger must not be read')
 if n:find('Thumbstick_X',1,true)then return f.x end
 if n:find('Thumbstick_Y',1,true)then return f.y end;return f.grip
end
f.config={singlehand={enabled=true,hand='Right'}}
f.ctx={pc=f.pc,pawn=f.pawn,view_rotation_identity='world:pc:pawn',view_rotation_mode='idle:free',
 view_rotation_allowed=true,view_movement_allowed=true,tracking=true,menu_open=false,in_h_mode=true,
 in_dance=false,native_trigger_priority=false,stick_axes_consumed=true,view_rotation_time=0}
function f.ctx.view_rotate(y,p,limit)
 f.rotations[#f.rotations+1]={yaw=y,pitch=p,limit=limit}
 f.turns[#f.turns+1]=y;local target=math.max(-limit,math.min(limit,f.pitch+p));local applied=target-f.pitch;f.pitch=target
 if f.throw then error('native setter completed then failed')end
 if f.refuse then return nil end
 return {changed=math.abs(y)>0.000001 or math.abs(applied)>0.000001,pitch=target}
end
return f
'''
def unit(hand='Right',options=None):
    lua=LuaRuntime(unpack_returned_tuples=True);f=lua.execute(UNIT);f.hand=hand;f.config.singlehand.hand=hand
    if options is not None:f.config.view_rotation=lua.table_from(options)
    c=lua.execute(SOURCES['view_rotation.lua'].decode('utf-8-sig')).open(f.config,lambda s:f.logs.__setitem__(len(f.logs)+1,s))
    return f,lua,c
def tick(f,c,x=None,y=None,grip=None,dt=1/60):
    if x is not None:f.x=x
    if y is not None:f.y=y
    if grip is not None:f.grip=grip
    f.ctx.view_rotation_time+=dt
    return c.tick(f.ctx)
def ready(f,c,grip=1):
    assert not tick(f,c,x=0,y=0,grip=grip).moved

def continuous_yaw_pitch_and_deadzone():
    f,_,c=unit();ready(f,c)
    r=tick(f,c,x=1);assert r.moved and r.started and math.isclose(f.rotations[1].yaw,1.5,abs_tol=1e-8)
    r=tick(f,c,x=1);assert r.moved and not r.started and len(f.rotations)==2
    r=tick(f,c,x=0,y=1);assert r.moved and math.isclose(f.rotations[3].pitch,1,abs_tol=1e-8)
    r=tick(f,c,x=1,y=-1);assert r.moved and f.rotations[4].yaw>0 and f.rotations[4].pitch<0
    count=len(f.rotations);assert not tick(f,c,x=.2,y=-.2).moved and len(f.rotations)==count
    return {'held_stick_rotates_every_fresh_frame':True,'X_yaw_Y_pitch_and_diagonal_combine':True,'deadzone_has_no_write':True}

def H_grip_and_translation_ownership():
    f,_,c=unit();f.ctx.in_h_mode=True;f.ctx.view_rotation_mode='H:POV';ready(f,c,grip=0)
    assert not tick(f,c,x=1).moved
    f.ctx.view_grip_down=True;r=tick(f,c,x=-1,grip=0)
    assert r.moved and r.grip_suppressed and r.active
    r=tick(f,c,x=0,y=0,grip=0);assert not r.moved and r.grip_suppressed
    f.ctx.view_grip_down=False;r=tick(f,c,grip=0);assert not r.grip_suppressed
    return {'H_requires_shared_Grip':True,'shared_translation_owner_survives_zero_raw_sample':True,'centered_stick_stays_owned_until_Grip_release':True}

def state_interruptions_and_release():
    for field,blocked,restored in [('menu_open',True,False),('tracking',False,True),('in_dance',True,False),
        ('view_rotation_allowed',False,True),('view_movement_allowed',False,True),('native_trigger_priority',True,False),
        ('native_trigger_priority',None,False),('singlehand_suppress_grip',True,False),('menu_pointer_pressed',True,False)]:
        f,_,c=unit();ready(f,c);f.ctx[field]=blocked
        assert not tick(f,c,x=1).moved,field
        f.ctx[field]=restored;assert not tick(f,c,x=0,y=0).moved,field
        assert tick(f,c,x=1).moved,field
    f,_,c=unit();ready(f,c);f.ctx.view_rotation_mode='idle:other';assert not tick(f,c,x=1).moved
    f.ctx.view_rotation_identity='world2';assert not tick(f,c).moved
    return {'menu_tracking_preview_unknown_native_scope_Trigger_and_pointer_pause_require_center':True,'mode_and_world_change_do_not_use_old_armed_state':True}

def primary_only_snapshot_and_cleanup():
    for h in ('Left','Right'):
        f,_,c=unit(h);ready(f,c);assert tick(f,c,x=1).moved
        assert len(set(f.reads.values()))==3
        c.reset();assert not tick(f,c).moved
        c.discard();assert c.readiness().hand is None;assert not c.tick(None).moved
    f,_,c=unit(options={'enabled':False});assert not tick(f,c,x=1).moved and len(f.reads)==0
    f,_,c=unit();f.ctx.view_axis_x=0;f.ctx.view_axis_y=0;f.ctx.view_axis_grip=1
    ready(f,c);f.ctx.view_axis_x=1;f.ctx.view_rotation_time+=1/60;assert c.tick(f.ctx).moved and len(f.reads)==0
    f,_,c=unit();f.ctx.view_axis_x=0;f.ctx.view_axis_y=0;f.ctx.view_axis_grip=0;f.ctx.view_grip_down=True
    ready(f,c,grip=0);f.ctx.view_axis_x=1;f.ctx.view_rotation_time+=1/60;r=c.tick(f.ctx)
    assert r.moved and r.grip_suppressed and f.turns[1]>0 and len(f.reads)==0
    f.ctx.view_axis_x=0;f.ctx.view_grip_down=False;f.ctx.view_rotation_time+=1/60;r=c.tick(f.ctx)
    assert not r.moved and not r.grip_suppressed
    f.ctx.view_axis_x=1;f.ctx.view_rotation_time+=1/60;r=c.tick(f.ctx)
    assert not r.moved and len(f.turns)==1
    return {'only_primary_X_Y_Grip_no_Trigger_or_pose_reads':True,'same_frame_snapshot_avoids_duplicate_polling':True,
            'shared_Grip_owner_survives_zero_raw_snapshot_and_releases_cleanly':True,
            'reset_discard_disabled_no_old_writes':True}

def malformed_and_callback_failure():
    for opts in ({'yaw_degrees_per_second':361},{'pitch_degrees_per_second':181},{'pitch_limit_degrees':91},{'deadzone':1},{'max_dt':.3,'max_gap':.2},{'enabled':1},{'grip_release_threshold':.9}):
        try:unit(options=opts)
        except Exception:pass
        else:raise AssertionError(opts)
    for kind in ('analog','turn_missing','refuse','throw'):
        f,_,c=unit();ready(f,c)
        if kind=='analog':f.x=float('nan')
        elif kind=='turn_missing':f.ctx.view_rotate=None;f.x=1
        elif kind=='refuse':f.refuse=True;f.x=1
        else:f.throw=True;f.x=1
        f.ctx.view_rotation_time+=1/60;r=c.tick(f.ctx);assert r.error and not r.active,(kind,r.error,r.active)
        assert r.moved==(kind in ('refuse','throw'))
        f.x=1;assert not c.tick(f.ctx).moved
    f,_,c=unit();ready(f,c);f.ctx.stick_axes_consumed=False
    assert not tick(f,c,x=1).moved and 'consumer' in c.readiness().reason
    f,_,c=unit();f.ctx.view_grip_down=1
    assert c.tick(f.ctx).error and 'shared view-turn Grip state' in c.readiness().reason
    return {'config_and_NaN_refused':True,'no_turn_without_confirmed_axis_consumption':True,'native_refusal_or_postwrite_throw_preserves_moved_for_reobserve':True}


def idle_never_consumed_or_polled():
    f,_,c=unit();f.ctx.in_h_mode=False;f.ctx.view_rotation_allowed=True
    assert not tick(f,c,x=1,grip=1).moved and len(f.reads)==0
    f.ctx.in_h_mode=None;assert not c.tick(f.ctx).moved and len(f.reads)==0
    f.ctx.in_h_mode=True;f.config.singlehand.enabled=False
    assert not c.tick(f.ctx).moved and len(f.reads)==0
    f,lua,_,a,ctx=native(h=False)
    assert not ctx.view_rotation_allowed and ctx.grip_allowed
    return {'idle_and_unknown_H_state_do_not_poll_or_turn':True,'idle_adapter_keeps_Grip_but_denies_custom_stick_turn':True}

ADAPTER_SETUP=r'''
local f,math3d=...
f.config.singlehand.enabled=true
f.now=0
local old_find=StaticFindObject
local clock_library={IsValid=function()return true end}
local clock=setmetatable({IsValid=function()return true end},{__call=function(_,lib,obj)
 assert(lib==clock_library and obj==f.pawn);return f.now
end})
function StaticFindObject(path)
 if path=='/Script/Engine.Default__GameplayStatics'then return clock_library end
 if path=='/Script/Engine.GameplayStatics:GetRealTimeSeconds'then return clock end
 return old_find(path)
end
function f.pawn:K2_GetActorRotation()return {Pitch=0,Yaw=math3d.yaw_degrees(f.pose.Rotation),Roll=0}end
for _,name in ipairs({'R_MC_Hand','L_MC_Hand'})do
 f.pawn[name].RelativeRotation=nil
 f.pawn[name].K2_GetComponentRotation=function()error('stick turn must not read controller yaw')end
end
return f
'''
def native(pov=False,hand='Right',h=True):
    lua=LuaRuntime(unpack_returned_tuples=True);f=lua.execute(literal('verify_integration.py','FIXTURE'))
    lua.execute(literal('verify_grip_adapter.py','SETUP'),f)
    m=lua.execute(SOURCES['math3d.lua'].decode('utf-8-sig'));lua.execute(ADAPTER_SETUP,f,m)
    f.config.singlehand.hand=hand;f.no_manager=not h;f.manager.bInPOV=pov;f.pc.customManager.InHMode=h
    f.pawn.bOperateDisabled=True
    f.pawn['L_MC_Hand' if hand=='Right' else 'R_MC_Hand']=None
    f.pawn['VRWidgetInteractionLeft' if hand=='Right' else 'VRWidgetInteractionRight']=None
    a=lua.execute(SOURCES['adapter.lua'].decode('utf-8-sig')).open(m,f.config,lambda _:None);a.refresh()
    raw=a.observe() if h else a.observe_menu(None)
    if pov:raw.calibrated=True;raw.tracking_ready=True
    ctx=a.input_context(raw);assert ctx and ctx.view_movement_allowed,ctx and ctx.view_movement_reason
    ctx.stick_axes_consumed=True;ctx.view_rotation_time=0
    return f,lua,m,a,ctx

def near(actual,expected):
    for k in ('X','Y','Z'):assert math.isclose(actual[k],expected[k],abs_tol=1e-8),k

def adapter_full_eye_pivot():
    for pov,h in ((False,True),(True,True)):
        for hand in ('Right','Left'):
            f,lua,m,a,ctx=native(pov,hand,h)
            assert ctx.view_rotation_allowed
            f.pose.Rotation=m.from_rotator(lua.table_from({'Pitch':17,'Yaw':31,'Roll':-8}));f.pose.Scale3D=lua.table_from({'X':1.2,'Y':.8,'Z':1.1})
            eye=m.inverse_position(f.pose,f.eye);old=f.pose.Rotation;scene=f.scene.RelativeLocation;scene_rot=f.scene.RelativeRotation
            assert ctx.view_turn(30) is True and f.actor_getter_calls==1 and f.transform_calls==1
            near(m.position(f.pose,eye),f.eye)
            expected=m.mul(m.yaw(30),old)
            for k in ('X','Y','Z','W'):assert math.isclose(f.pose.Rotation[k],expected[k],abs_tol=1e-8)
            assert f.pose.Scale3D.X==1.2 and f.pose.Scale3D.Y==.8
            assert f.scene.RelativeLocation.X==scene.X and f.scene.RelativeRotation.Yaw==scene_rot.Yaw
            assert f.pawn.bOperateDisabled is True and f.camera.bLockToHmd is True
    f,lua,m,a,ctx=native();f.pose.Rotation=m.from_rotator(lua.table_from({'Pitch':0,'Yaw':31,'Roll':0}))
    eye=m.inverse_position(f.pose,f.eye);r=ctx.view_rotate(0,30,90)
    assert r.changed and math.isclose(r.pitch,30,abs_tol=1e-7);near(m.position(f.pose,eye),f.eye)
    r=ctx.view_rotate(0,30,90);assert r.changed and math.isclose(r.pitch,60,abs_tol=1e-7)
    r=ctx.view_rotate(0,30,90);assert r.changed and math.isclose(r.pitch,90,abs_tol=1e-7)
    calls=f.transform_calls;r=ctx.view_rotate(0,10,90);assert not r.changed and f.transform_calls==calls
    r=ctx.view_rotate(10,10,90);assert r.changed and math.isclose(r.pitch,90,abs_tol=1e-7)
    return {'actual_reflected_GetTransform_and_setter':True,'Hfree_POV_Left_Right_full_eye_pivot_preserves_scene_HMD_scale':True,
            'continuous_pitch_clamps_at_plus_minus_90_while_yaw_continues':True}

def adapter_live_safety():
    for kind in ('owner','world','view','menu','dance','tracking','blend','native_grab'):
        f,_,_,a,ctx=native()
        if kind=='owner':f.pawn.owner=f.pc.pawn
        elif kind=='world':f.pawn.world=f.pc.pawn
        elif kind=='view':f.pc.view_target=f.pc.pawn
        elif kind=='menu':f.menu.bVisible=True
        elif kind=='dance':ctx.in_dance=True
        elif kind=='tracking':f.hand_tracked=False
        elif kind=='blend':f.pawn.bHBlending=True
        else:f.pawn.GrabIndex=1
        try:ctx.view_turn(30)
        except Exception:pass
        else:raise AssertionError(('guard accepted',kind))
        assert f.transform_calls==0
    f,_,_,a,ctx=native();ctx.ui_trigger_hover=None;ctx.menu_click_route_ready=True
    assert ctx.view_turn(30) is True # mere hover is not Trigger ownership for stick
    return {'live_owner_world_ViewTarget_menu_dance_tracking_blend_other_hand_grab_guard':True,'unknown_or_visible_hover_alone_does_not_block_stick':True}

def actual_transform_reflection_failures():
    for kind in ('getter_missing','getter_throw','getter_malformed','setter_missing','setter_refused'):
        f,lua,_,a,ctx=native(h=True)
        c=lua.execute(SOURCES['view_rotation.lua'].decode('utf-8-sig')).open(f.config,lambda _:None);f.analog['OculusTouch_Right_Grip_Axis']=1;assert not c.tick(ctx).moved
        if kind=='getter_missing':f.missing_actor_getter=True
        elif kind=='getter_throw':f.actor_getter_error=True
        elif kind=='getter_malformed':f.malformed_actor_transform=lua.table_from({'Translation':f.pose.Translation})
        elif kind=='setter_missing':f.missing_actor_setter=True
        else:f.refuse_turn=True
        f.analog['OculusTouch_Right_Thumbstick_X']=1
        ctx.view_rotation_time+=1/60;r=c.tick(ctx);assert r.error and not r.active
        assert f.transform_calls==(1 if kind=='setter_refused' else 0)
        near(f.pose.Translation,{'X':100,'Y':200,'Z':300})
    return {'missing_real_reflection_bad_transform_setter_failure_no_fake_script_alias':True}

def actual_module_and_adapter():
    for pov,h in ((False,True),(True,True)):
        f,lua,m,a,ctx=native(pov=pov,h=h)
        c=lua.execute(SOURCES['view_rotation.lua'].decode('utf-8-sig')).open(f.config,lambda _:None)
        assert not c.tick(ctx).moved
        if h:f.analog['OculusTouch_Right_Grip_Axis']=1
        f.analog['OculusTouch_Right_Thumbstick_X']=1
        ctx.view_rotation_time+=1/60;eye=m.inverse_position(f.pose,f.eye);r=c.tick(ctx)
        assert r.moved and f.transform_calls==1
        near(m.position(f.pose,eye),f.eye)
        ctx.view_rotation_time+=1/60;assert c.tick(ctx).moved and f.transform_calls==2
        f.analog['OculusTouch_Right_Thumbstick_X']=0
        ctx.view_rotation_time+=1/60
        assert c.tick(ctx).grip_suppressed==h
    return {'actual_continuous_module_plus_adapter_Hfree_POV':True,'held_stick_repeats_each_frame_and_Grip_latch_preserved':True}

def hmd_pitch_auto_level_and_seamless_grip_resume():
    f,lua,m,a,ctx=native(h=True)
    f.config.view_rotation=lua.table_from({'hmd_aligned_pitch':True})
    f.pose.Rotation=m.identity().Rotation
    lua.execute("local f,m=...; function f.camera:K2_GetComponentToWorld() return {Translation=f.eye,Rotation=m.yaw(90),Scale3D={X=1,Y=1,Z=1}} end",f,m)
    eye=m.inverse_position(f.pose,f.eye)
    r=ctx.view_rotate(0,30,80)
    assert r.changed and math.isclose(r.pitch,30,abs_tol=1e-6)
    near(m.position(f.pose,eye),f.eye)
    v_hmd=m.rotate(f.pose.Rotation,lua.table_from({'X':0,'Y':1,'Z':0}))
    v_side=m.rotate(f.pose.Rotation,lua.table_from({'X':1,'Y':0,'Z':0}))
    assert math.isclose(v_hmd.Z,0.5,abs_tol=1e-6) and abs(v_side.Z)<1e-6
    lr=ctx.view_level();assert lr.changed and abs(f.pose.Rotation.X)<1e-7 and abs(f.pose.Rotation.Y)<1e-7
    near(m.position(f.pose,eye),f.eye)
    calls=f.transform_calls;lr2=ctx.view_level();assert not lr2.changed and f.transform_calls==calls
    f2,lua2,c2=unit(options={'resume_grip_after_center':True,'resume_grip_delay':0.15,'auto_level_on_exit':True,'invert_pitch':True})
    lua2.execute('local f=...; f.level_count=0; f.ctx.view_level=function() f.level_count=f.level_count+1; return {changed=true,pitch=0} end',f2)
    ready(f2,c2,grip=1)
    r1=tick(f2,c2,x=0,y=1,dt=1/60);assert r1.moved and f2.rotations[1].pitch<0
    r2=tick(f2,c2,x=0,y=0,dt=0.05);assert r2.grip_suppressed and not r2.resume_grip
    r3=tick(f2,c2,x=0,y=0,dt=0.16);assert not r3.grip_suppressed and r3.resume_grip
    f2.ctx.in_h_mode=False;f2.ctx.view_rotation_allowed=False
    r4=tick(f2,c2,x=0,y=0,dt=1/60);assert r4.leveled and f2.level_count==1
    r5=tick(f2,c2,x=0,y=0,dt=1/60);assert not r5.leveled and f2.level_count==1
    return {'hmd_aligned_pitch_avoids_head_turn_roll':True,'view_level_preserves_eye_and_skips_when_level':True,
            'seamless_grip_resume_after_center_delay':True,'auto_level_on_experiment_exit_runs_once':True,'invert_pitch_supported':True}

groups=[('hmd_pitch_auto_level_and_seamless_grip_resume',hmd_pitch_auto_level_and_seamless_grip_resume),('continuous_yaw_pitch_deadzone',continuous_yaw_pitch_and_deadzone),('H_Grip_and_translation_ownership',H_grip_and_translation_ownership),
 ('context_interruptions_and_release',state_interruptions_and_release),('primary_input_snapshot_and_cleanup',primary_only_snapshot_and_cleanup),
 ('malformed_config_native_failure_and_consumer_gate',malformed_and_callback_failure),('actual_adapter_full_eye_pivot',adapter_full_eye_pivot),
 ('actual_adapter_live_safety',adapter_live_safety),('actual_transform_reflection_failures',actual_transform_reflection_failures),('actual_module_with_adapter',actual_module_and_adapter),('idle_native_stick_boundary',idle_never_consumed_or_polled)]
cases=[]
for name,test in groups:
    try:cases.append({'name':name,'passed':True,'details':test()})
    except Exception as e:cases.append({'name':name,'passed':False,'error':str(e),'traceback':traceback.format_exc()})
unchanged=all((SCRIPTS/n).read_bytes()==s for n,s in SOURCES.items())
report={'scope':'Actual continuous stick yaw/pitch Lua and adapter ownership/Actor eye-pivot fixtures','passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
 'source_sha256':{n:hashlib.sha256(s).hexdigest() for n,s in SOURCES.items()},'source_unchanged_during_verification':unchanged,
 'limits':'Offline contracts only; original Enhanced Input Y pass-through/consumption, headset comfort and real-game outcomes remain unverified.'}
(ROOT/'view-rotation-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 1)
