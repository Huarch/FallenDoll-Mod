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
local f={x=0,y=0,grip=0,reads={},turns={},logs={},hand='Right'}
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
 in_dance=false,native_trigger_priority=false,stick_axes_consumed=true}
function f.ctx.view_turn(d)
 f.turns[#f.turns+1]=d
 if f.throw then error('native setter completed then failed')end
 return not f.refuse
end
return f
'''
def unit(hand='Right',options=None):
    lua=LuaRuntime(unpack_returned_tuples=True);f=lua.execute(UNIT);f.hand=hand;f.config.singlehand.hand=hand
    if options is not None:f.config.view_rotation=lua.table_from(options)
    c=lua.execute(SOURCES['view_rotation.lua'].decode('utf-8-sig')).open(f.config,lambda s:f.logs.__setitem__(len(f.logs)+1,s))
    return f,lua,c
def tick(f,c,x=None,y=None,grip=None):
    if x is not None:f.x=x
    if y is not None:f.y=y
    if grip is not None:f.grip=grip
    return c.tick(f.ctx)
def center(f,c,grip=1):
    assert not tick(f,c,x=0,y=0,grip=grip).moved

def snap_center_and_vertical_priority():
    f,_,c=unit();assert not tick(f,c,x=1).moved
    center(f,c);assert tick(f,c,x=.7).moved and f.turns[1]==30
    assert not tick(f,c,x=1).moved and not tick(f,c,x=-1).moved
    center(f,c);assert tick(f,c,x=-.7).moved and f.turns[2]==-30
    center(f,c);assert not tick(f,c,x=.7,y=1).moved
    assert not tick(f,c,x=1,y=.1).moved # vertical gesture cannot become turn without center
    center(f,c);assert not tick(f,c,x=.59).moved
    assert not tick(f,c,x=.7).moved # deadzone excursion also requires center
    return {'initial_held_stick_requires_center':True,'one_signed_30_degree_turn_per_centered_gesture':True,'vertical_or_diagonal_Y_dominance_keeps_native_route':True}

def H_grip_and_translation_ownership():
    f,_,c=unit();f.ctx.in_h_mode=True;f.ctx.view_rotation_mode='H:POV';center(f,c,grip=0)
    assert not tick(f,c,x=1).moved
    assert not tick(f,c,grip=1).moved
    center(f,c,grip=1);r=tick(f,c,x=-1)
    assert r.moved and r.grip_suppressed and r.active
    r=tick(f,c,x=0,grip=.4);assert not r.moved and r.grip_suppressed
    r=tick(f,c,grip=.2);assert not r.grip_suppressed
    f,_,c=unit();center(f,c,grip=1);r=tick(f,c,x=1)
    assert r.grip_suppressed
    assert tick(f,c,x=0,grip=1).grip_suppressed # no immediate drag when stick returns
    assert not tick(f,c,grip=0).grip_suppressed
    return {'H_requires_Grip_press_and_recentered_stick':True,'H_Grip_plus_stick_owns_translation_until_Grip_release':True,'Grip_hysteresis_retains_owner_at_point_four_releases_at_point_two':True}

def state_interruptions_and_release():
    for field,blocked,restored in [('menu_open',True,False),('tracking',False,True),('in_dance',True,False),
        ('view_rotation_allowed',False,True),('view_movement_allowed',False,True),('native_trigger_priority',True,False),
        ('native_trigger_priority',None,False),('singlehand_suppress_grip',True,False),('menu_pointer_pressed',True,False)]:
        f,_,c=unit();center(f,c);f.ctx[field]=blocked
        assert not tick(f,c,x=1).moved,field
        f.ctx[field]=restored;assert not tick(f,c).moved,field
        center(f,c);assert tick(f,c,x=1).moved,field
    f,_,c=unit();center(f,c);f.ctx.view_rotation_mode='idle:other';assert not tick(f,c,x=1).moved
    f.ctx.view_rotation_identity='world2';assert not tick(f,c).moved
    return {'menu_tracking_preview_unknown_native_scope_Trigger_and_pointer_pause_require_center':True,'mode_and_world_change_do_not_use_old_armed_state':True}

def primary_only_snapshot_and_cleanup():
    for h in ('Left','Right'):
        f,_,c=unit(h);center(f,c);assert tick(f,c,x=1).moved
        assert len(set(f.reads.values()))==3
        c.reset();assert not tick(f,c).moved
        c.discard();assert c.readiness().hand is None;assert not c.tick(None).moved
    f,_,c=unit(options={'enabled':False});assert not tick(f,c,x=1).moved and len(f.reads)==0
    f,_,c=unit();f.ctx.view_axis_x=0;f.ctx.view_axis_y=0;f.ctx.view_axis_grip=1
    center(f,c);f.ctx.view_axis_x=1;assert c.tick(f.ctx).moved and len(f.reads)==0
    return {'only_primary_X_Y_Grip_no_Trigger_or_pose_reads':True,'same_frame_snapshot_avoids_duplicate_polling':True,'reset_discard_disabled_no_old_writes':True}

def malformed_and_callback_failure():
    for opts in ({'snap_turn_degrees':91},{'snap_turn_degrees':float('nan')},{'deadzone':0},{'center_threshold':.8},{'enabled':1},{'grip_release_threshold':.9}):
        try:unit(options=opts)
        except Exception:pass
        else:raise AssertionError(opts)
    for kind in ('analog','turn_missing','refuse','throw'):
        f,_,c=unit();center(f,c)
        if kind=='analog':f.x=float('nan')
        elif kind=='turn_missing':f.ctx.view_turn=None;f.x=1
        elif kind=='refuse':f.refuse=True;f.x=1
        else:f.throw=True;f.x=1
        r=c.tick(f.ctx);assert r.error and not r.active
        assert r.moved==(kind in ('refuse','throw'))
        f.x=1;assert not c.tick(f.ctx).moved
    f,_,c=unit();center(f,c);f.ctx.stick_axes_consumed=False
    assert not tick(f,c,x=1).moved and 'consumer' in c.readiness().reason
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
    ctx.stick_axes_consumed=True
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
    return {'actual_reflected_GetTransform_and_setter':True,'Hfree_POV_Left_Right_full_eye_pivot_preserves_scene_HMD_scale':True,'no_controller_yaw_or_clock_dependency':True}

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
        r=c.tick(ctx);assert r.error and not r.active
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
        eye=m.inverse_position(f.pose,f.eye);r=c.tick(ctx)
        assert r.moved and f.transform_calls==1
        near(m.position(f.pose,eye),f.eye)
        assert not c.tick(ctx).moved and f.transform_calls==1
        f.analog['OculusTouch_Right_Thumbstick_X']=0
        assert c.tick(ctx).grip_suppressed==h
    return {'actual_stick_module_plus_actual_adapter_Hfree_POV':True,'held_stick_does_not_repeat_and_H_Grip_latch_preserved':True}

groups=[('snap_center_rearm_and_native_Y_priority',snap_center_and_vertical_priority),('H_Grip_and_translation_ownership',H_grip_and_translation_ownership),
 ('context_interruptions_and_release',state_interruptions_and_release),('primary_input_snapshot_and_cleanup',primary_only_snapshot_and_cleanup),
 ('malformed_config_native_failure_and_consumer_gate',malformed_and_callback_failure),('actual_adapter_full_eye_pivot',adapter_full_eye_pivot),
 ('actual_adapter_live_safety',adapter_live_safety),('actual_transform_reflection_failures',actual_transform_reflection_failures),('actual_module_with_adapter',actual_module_and_adapter),('idle_native_stick_boundary',idle_never_consumed_or_polled)]
cases=[]
for name,test in groups:
    try:cases.append({'name':name,'passed':True,'details':test()})
    except Exception as e:cases.append({'name':name,'passed':False,'error':str(e),'traceback':traceback.format_exc()})
unchanged=all((SCRIPTS/n).read_bytes()==s for n,s in SOURCES.items())
report={'scope':'Actual stick snap-turn Lua and adapter ownership/Actor eye-pivot fixtures','passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
 'source_sha256':{n:hashlib.sha256(s).hexdigest() for n,s in SOURCES.items()},'source_unchanged_during_verification':unchanged,
 'limits':'Offline contracts only; original Enhanced Input Y pass-through/consumption, headset comfort and real-game outcomes remain unverified.'}
(ROOT/'view-rotation-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 1)
