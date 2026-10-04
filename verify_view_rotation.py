"""Run actual Trigger-yaw state machine and adapter pivot callbacks via Lupa."""
import ast
import hashlib
import json
import math
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / 'fd_firstperson_stabilizer/Scripts'
SOURCES = {name: (SCRIPTS / name).read_bytes() for name in
           ('view_rotation.lua', 'adapter.lua', 'math3d.lua')}


def literal(path, name):
    tree = ast.parse((ROOT / path).read_text(encoding='utf-8'))
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))


UNIT = r'''
local f={trigger=0,grip=0,yaw=0,pawn_yaw=0,time=10,reads={},turns={},sample_calls=0,logs={}}
local function obj(id)return {IsValid=function()return true end,GetAddress=function()return id end}end
f.pc=obj(1);f.pawn=obj(2);f.hand='Right'
FName=setmetatable({},{__call=function(_,value)return {ToString=function()return value end}end})
function f.pc:GetInputAnalogKeyState(key)
 local name=key.KeyName:ToString();f.reads[#f.reads+1]=name
 assert(name=='OculusTouch_'..f.hand..'_Trigger_Axis' or name=='OculusTouch_'..f.hand..'_Grip_Axis',
  'must not read secondary hand, stick, keyboard or other keys')
 if name:find('Trigger',1,true)then return f.trigger end;return f.grip
end
f.config={singlehand={enabled=true,hand='Right'}}
f.ctx={view_rotation_identity='world:pc:pawn',view_rotation_mode='H:free',pc=f.pc,pawn=f.pawn,
 view_rotation_allowed=true,view_movement_allowed=true,in_h_mode=true,in_dance=false,
 menu_open=false,tracking=true,view_rotation_time=f.time,ui_trigger_hover=false}
function f.ctx.view_rotation_sample()
 f.sample_calls=f.sample_calls+1
 if f.bad_sample then return f.bad_sample end
 return {yaw=f.yaw,pawn_yaw=f.pawn_yaw,tracked=f.tracked~=false}
end
function f.ctx.view_turn(degrees)
 assert(type(degrees)=='number' and degrees==degrees and math.abs(degrees)<=15)
 f.turns[#f.turns+1]=degrees
 if not f.refuse then f.pawn_yaw=(f.pawn_yaw+degrees+180)%360-180 end
 if f.throw then error('write completed then callback failed')end
 return not f.refuse
end
return f
'''


def unit(hand='Right', options=None):
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(UNIT)
    f.hand = hand;f.config.singlehand.hand = hand
    if options is not None:f.config.view_rotation = lua.table_from(options)
    module = lua.execute(SOURCES['view_rotation.lua'].decode())
    controller = module.open(f.config, lambda s: f.logs.__setitem__(len(f.logs) + 1, s))
    return f, lua, controller


def tick(f, controller, trigger=None, grip=None, yaw=None, elapsed=.02):
    if trigger is not None:f.trigger = trigger
    if grip is not None:f.grip = grip
    if yaw is not None:f.yaw = yaw
    f.time += elapsed;f.ctx.view_rotation_time = f.time
    return controller.tick(f.ctx)


def start(f, controller, yaw=0):
    assert not tick(f, controller, trigger=0, grip=0).moved
    result = tick(f, controller, trigger=1, yaw=yaw)
    assert result.active and not result.moved and len(f.turns) == 0


def held_release_and_baseline():
    f, _, c = unit()
    assert not tick(f, c, trigger=1, yaw=80).active
    assert not tick(f, c, yaw=100).moved and f.sample_calls == 0
    start(f, c, 100)
    assert tick(f, c, yaw=103).moved and f.turns[1] == 6
    assert not tick(f, c, trigger=0).active
    assert tick(f, c, trigger=.6).active == False
    assert not tick(f, c, trigger=.85, yaw=150).moved
    assert tick(f, c, yaw=151).moved and f.turns[2] == 2
    return {'legacy_config_defaults_enabled': True, 'initial_hold_requires_release': True,
            'Trigger_hysteresis_and_first_baseline_do_not_jump': True}


def yaw_wrap_and_limits():
    for old, new, expected in ((179, -179, 4), (-179, 179, -4), (0, 12, 15), (0, -12, -15)):
        f, _, c = unit();start(f, c, old)
        assert tick(f, c, yaw=new).moved and f.turns[1] == expected
        assert not tick(f, c, yaw=new).moved and len(f.turns) == 1
        assert tick(f, c, yaw=new+1).moved and f.turns[2] == 2
    f, _, c = unit();start(f, c)
    result = tick(f, c, yaw=31)
    assert not result.moved and not result.active and len(f.turns) == 0
    assert not tick(f, c, yaw=32).moved
    return {'shortest_signed_yaw_wrap': True, 'gain_two_and_max_fifteen_degrees': True,
            'clamp_discards_debt_and_tracking_jump_requires_release': True}


def recovery_lifecycle():
    changes = [('menu_open', True, False), ('tracking', False, True), ('in_dance', True, False),
               ('ui_trigger_hover', True, False), ('view_movement_allowed', False, True),
               ('view_rotation_allowed', False, True), ('view_rotation_mode', 'H:POV:other', 'H:POV:other')]
    for field, blocked, restored in changes:
        f, _, c = unit();start(f, c)
        f.ctx[field] = blocked
        assert not tick(f, c, yaw=2).moved, field
        f.ctx[field] = restored
        assert not tick(f, c, yaw=5).moved, field
        tick(f, c, trigger=0);tick(f, c, trigger=1, yaw=5)
        assert tick(f, c, yaw=6).moved, field
    for grip in (.26, 1):
        f, _, c = unit();start(f, c)
        assert not tick(f, c, grip=grip, yaw=10).moved
        assert not tick(f, c, grip=0, yaw=12).moved
        tick(f, c, trigger=0);tick(f, c, trigger=1, yaw=12)
        assert tick(f, c, yaw=13).moved
    f, _, c = unit();start(f, c);f.tracked = False
    assert not tick(f, c, yaw=2).moved
    f.tracked = True;assert not tick(f, c, yaw=4).moved
    return {'menu_tracking_dance_H_scope_permission_and_mode_restore_require_release': True,
            'any_primary_Grip_down_blocks_rotation_combo_priority_preserved': True,
            'pose_tracking_recovery_requires_release': True}


def clock_external_yaw_and_binding():
    for elapsed in (0, -.02, .21):
        f, _, c = unit();start(f, c)
        assert not tick(f, c, yaw=1, elapsed=elapsed).moved
        assert not tick(f, c, yaw=2).moved
    f, _, c = unit();start(f, c);f.pawn_yaw = 3
    assert not tick(f, c, yaw=1).moved and 'external' in c.readiness().reason
    f, _, c = unit();start(f, c);f.ctx.view_rotation_identity = 'new-world'
    assert not tick(f, c, yaw=30).moved
    assert c.readiness().active == False
    return {'stalled_reverse_or_large_gap_no_accumulated_compensation': True,
            'external_Pawn_yaw_and_world_binding_change_require_release': True}


def primary_only_and_reset():
    for hand in ('Right', 'Left'):
        f, _, c = unit(hand);start(f, c)
        assert tick(f, c, yaw=1).moved
        assert len(set(f.reads.values())) == 2
        writes = len(f.turns);c.reset()
        assert not tick(f, c, yaw=2).moved and len(f.turns) == writes
        c.discard();assert c.readiness().hand is None
        assert not tick(f, c, yaw=3).moved
        assert not c.tick(None).moved and len(f.turns) == writes
    f, _, c = unit(options={'enabled': False})
    assert not tick(f, c, trigger=1).moved and len(f.reads) == 0
    return {'Right_and_Left_read_only_selected_Trigger_and_Grip': True,
            'reset_discard_no_write_and_disabled_no_input_poll': True}


def malformed_and_native_failure():
    for options in ({'gain': False}, {'gain': float('nan')}, {'gain': 5}, {'enabled': 1},
                    {'max_step_degrees': 16}, {'max_tracking_step_degrees': 31},
                    {'max_sample_gap_seconds': 0}, {'release_threshold': .9}):
        try:unit(options=options)
        except Exception:pass
        else:raise AssertionError(('configuration accepted', options))
    for kind in ('analog', 'pose', 'sample_missing', 'clock', 'turn_missing', 'refused', 'throw'):
        f, lua, c = unit();start(f, c)
        if kind == 'analog':f.trigger = float('nan')
        elif kind == 'pose':f.bad_sample = lua.table_from({'yaw': 2, 'pawn_yaw': 0, 'tracked': 1})
        elif kind == 'sample_missing':f.ctx.view_rotation_sample = None
        elif kind == 'clock':f.time = float('nan')
        elif kind == 'turn_missing':f.ctx.view_turn = None
        elif kind == 'refused':f.refuse = True
        else:f.throw = True
        result = tick(f, c, yaw=2)
        assert result.error and not result.active, kind
        assert result.moved == (kind in ('refused', 'throw')), kind
        assert not tick(f, c, yaw=3).moved, kind
    f, lua, c = unit();lua.execute('FName={}')
    assert tick(f, c, trigger=1).error and len(f.reads) == 0
    return {'invalid_config_NaN_pose_missing_clock_and_API_fail_closed': True,
            'callback_throw_after_write_preserves_moved_for_main_reobserve': True,
            'noncallable_FName_no_fake_string_keys': True}


ADAPTER_SETUP = r'''
local f,math3d=...
f.config.singlehand.enabled=true
f.clock=20
local library={IsValid=function()return true end}
local clock=setmetatable({IsValid=function()return true end},{__call=function(_,receiver,pawn)
 assert(receiver==library and pawn==f.pawn,'native real-time UFunction receiver changed')
 f.clock_calls=(f.clock_calls or 0)+1;return f.clock
end})
local previous=StaticFindObject
function StaticFindObject(path)
 if path=='/Script/Engine.Default__GameplayStatics'then if f.missing_clock then return nil end;return library end
 if path=='/Script/Engine.GameplayStatics:GetRealTimeSeconds'then if f.missing_clock then return nil end;return clock end
 return previous(path)
end
function f.pawn:K2_GetActorRotation()return {Pitch=0,Yaw=math3d.yaw_degrees(f.pose.Rotation),Roll=0}end
for _,name in ipairs({'R_MC_Hand','L_MC_Hand'})do
 f.pawn[name].K2_GetComponentRotation=function()error('rotation must use local MC RelativeRotation, not world pose')end
end
return f
'''


def native(pov=False, hand='Right', h=True):
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(literal('verify_integration.py', 'FIXTURE'))
    lua.execute(literal('verify_grip_adapter.py', 'SETUP'), f)
    math3d = lua.execute(SOURCES['math3d.lua'].decode())
    lua.execute(ADAPTER_SETUP, f, math3d)
    f.config.singlehand.hand = hand
    f.no_manager = not h;f.manager.bInPOV = pov;f.pc.customManager.InHMode = h
    f.pawn.bOperateDisabled = True
    other = 'L_MC_Hand' if hand == 'Right' else 'R_MC_Hand'
    f.pawn[other] = None
    f.pawn['VRWidgetInteractionLeft' if hand == 'Right' else 'VRWidgetInteractionRight'] = None
    adapter = lua.execute(SOURCES['adapter.lua'].decode()).open(math3d, f.config, lambda _: None)
    adapter.refresh()
    raw = adapter.observe() if h else adapter.observe_menu(None)
    if pov:raw.calibrated = True;raw.tracking_ready = True
    ctx = adapter.input_context(raw)
    assert ctx and ctx.view_movement_allowed, ctx and ctx.view_movement_reason
    return f, lua, math3d, adapter, ctx


def near_vec(actual, expected):
    for k in ('X', 'Y', 'Z'):assert math.isclose(actual[k], expected[k], abs_tol=1e-8), k


def adapter_full_eye_pivot_and_relative_primary():
    for pov in (False, True):
        for hand in ('Right', 'Left'):
            f, lua, m, adapter, ctx = native(pov, hand)
            assert ctx.view_rotation_allowed and ctx.view_rotation_time == 20 and f.clock_calls >= 1
            assert lua.eval('type')(f.pawn.K2_GetActorTransform) == 'table'
            assert lua.eval('type')(f.pawn.GetActorTransform) == 'table'
            f.pawn['R_MC_Hand' if hand == 'Right' else 'L_MC_Hand'].RelativeRotation.Yaw = 179
            assert ctx.view_rotation_sample().yaw == 179
            # Tilted/scaled Pawn + room-scale eye: the full eye world position is invariant.
            f.pose.Rotation = m.from_rotator(lua.table_from({'Pitch': 17, 'Yaw': 31, 'Roll': -8}))
            f.pose.Scale3D = lua.table_from({'X': 1.2, 'Y': .8, 'Z': 1.1})
            local_eye = m.inverse_position(f.pose, f.eye)
            old_rotation = f.pose.Rotation;scene_loc = f.scene.RelativeLocation;scene_rot = f.scene.RelativeRotation
            assert ctx.view_turn(8) == True and f.transform_calls == 1
            assert f.actor_getter_calls == 1
            near_vec(m.position(f.pose, local_eye), f.eye)
            expected = m.mul(m.yaw(8), old_rotation)
            for axis in ('X', 'Y', 'Z', 'W'):assert math.isclose(f.pose.Rotation[axis], expected[axis], abs_tol=1e-8)
            assert f.pose.Scale3D.X == 1.2 and f.pose.Scale3D.Y == .8 and f.pose.Scale3D.Z == 1.1
            assert f.scene.RelativeLocation.X == scene_loc.X and f.scene.RelativeRotation.Yaw == scene_rot.Yaw
            assert f.pawn.bOperateDisabled == True and f.camera.bLockToHmd == True
            if pov:assert ctx.pov_turn(2) == True
            else:
                try:ctx.pov_turn(2)
                except Exception:pass
                else:raise AssertionError('POV wrapper accepted free mode')
    return {'native_real_time_UFunction_explicit_receiver': True,
            'selected_MC_relative_yaw_only_other_hand_absent': True,
            'H_free_and_POV_rotate_full_Pawn_transform_around_eye_without_world_eye_drift': True,
            'Scene_HMD_operation_flag_scale_and_native_POV_wrapper_preserved': True}


def actual_transform_reflection_failures():
    for kind in ('getter_missing', 'getter_throw', 'getter_malformed', 'setter_missing', 'setter_refused'):
        f, lua, _, adapter, ctx = native()
        c = lua.execute(SOURCES['view_rotation.lua'].decode()).open(f.config, lambda _: None)
        assert not c.tick(ctx).moved
        f.analog['OculusTouch_Right_Trigger_Axis'] = 1;f.clock += .02
        assert c.tick(adapter.input_context(ctx)).active
        if kind == 'getter_missing':f.missing_actor_getter = True
        elif kind == 'getter_throw':f.actor_getter_error = True
        elif kind == 'getter_malformed':f.malformed_actor_transform = lua.table_from({'Translation': f.pose.Translation})
        elif kind == 'setter_missing':f.missing_actor_setter = True
        else:f.refuse_turn = True
        f.pawn.R_MC_Hand.RelativeRotation.Yaw = 3;f.clock += .02
        result = c.tick(adapter.input_context(ctx))
        assert result.error and not result.active, kind
        assert f.transform_calls == (1 if kind == 'setter_refused' else 0), kind
        assert f.pawn.bOperateDisabled == True
        near_vec(f.pose.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    return {'actual_state_and_adapter_use_reflected_GetTransform_not_either_Actor_script_alias': True,
            'missing_reflection_bad_return_native_failure_no_transform_mutation': True}


def adapter_live_guards_and_clock_isolation():
    for kind in ('owner', 'world', 'view', 'menu', 'dance', 'tracking', 'blend', 'native_grab', 'UI'):
        f, _, _, _, ctx = native()
        if kind == 'owner':f.pawn.owner = f.pc.pawn
        elif kind == 'world':f.pawn.world = f.pc.pawn
        elif kind == 'view':f.pc.view_target = f.pc.pawn
        elif kind == 'menu':f.menu.bVisible = True
        elif kind == 'dance':ctx.in_dance = True
        elif kind == 'tracking':f.hand_tracked = False
        elif kind == 'blend':f.pawn.bHBlending = True
        elif kind == 'native_grab':f.pawn.GrabIndex = 1
        else:ctx.ui_trigger_hover = True
        try:ctx.view_turn(3)
        except Exception:pass
        else:raise AssertionError(('live guard accepted', kind))
        assert f.transform_calls == 0 and f.pawn.bOperateDisabled == True
    f, _, _, adapter, ctx = native(h=False)
    assert ctx.view_rotation_allowed and ctx.grip_allowed
    assert ctx.view_turn(3) == True and f.transform_calls == 1
    f, _, _, adapter, ctx = native();f.missing_clock = True
    fresh = adapter.input_context(ctx)
    assert not fresh.view_rotation_allowed and fresh.grip_allowed and fresh.view_movement_allowed
    return {'live_native_ownership_world_ViewTarget_menu_dance_tracking_blend_grab_UI_guard_before_write': True,
            'idle_Grip_and_Trigger_rotation_available_missing_clock_only_disables_rotation': True}


def actual_state_with_adapter():
    for pov in (False, True):
        f, lua, m, adapter, ctx = native(pov=pov)
        c = lua.execute(SOURCES['view_rotation.lua'].decode()).open(f.config, lambda _: None)
        local_eye = m.inverse_position(f.pose, f.eye)
        trigger = 'OculusTouch_Right_Trigger_Axis'
        assert not c.tick(ctx).moved
        f.analog[trigger] = 1;f.clock += .02
        ctx = adapter.input_context(ctx);assert not c.tick(ctx).moved
        f.pawn.R_MC_Hand.RelativeRotation.Yaw = 4;f.clock += .02
        ctx = adapter.input_context(ctx);result = c.tick(ctx)
        assert result.moved and result.active and f.transform_calls == 1
        near_vec(m.position(f.pose, local_eye), f.eye)
        f.clock += .02;ctx = adapter.input_context(ctx)
        assert c.tick(ctx).active and f.transform_calls == 1
        assert f.pawn.bOperateDisabled == True
    return {'actual_module_plus_actual_adapter_Hfree_and_POV': True,
            'own_turn_readback_not_misidentified_as_external_change': True}


def unknown_ui_hover_disarms_and_live_adapter_fails_closed():
    for hand in ('Right','Left'):
        f, _, c = unit(hand);start(f,c)
        f.ctx.ui_trigger_hover=None
        assert not tick(f,c,yaw=3).moved and not c.readiness().armed and len(f.turns)==0
        f.ctx.ui_trigger_hover=False
        assert not tick(f,c,yaw=5).moved
        tick(f,c,trigger=0);tick(f,c,trigger=1,yaw=5)
        assert tick(f,c,yaw=6).moved
        f,lua,_,adapter,ctx=native(hand=hand)
        lua.globals().f=f;lua.globals().HAND=hand
        lua.execute(r'''
local w=f.pawn['VRWidgetInteraction'..HAND]
w.hover=true
function w:GetHoveredWidgetComponent()error('UI hover unavailable')end
''')
        fresh=adapter.input_context(ctx)
        assert fresh.ui_trigger_hover is None and not fresh.view_rotation_allowed and fresh.grip_allowed
        fresh.ui_trigger_hover=False # Deliberately stale context; live getter still fails.
        try:fresh.view_turn(3)
        except Exception:pass
        else:raise AssertionError('live unknown UI hover permitted an Actor write')
        assert f.transform_calls==0
    return {'unknown_UI_disarms_rotation_recovery_requires_release':True,
            'actual_adapter_unknown_getter_blocks_fresh_and_stale_rotation_but_not_Grip':True}


groups = [('release_hysteresis_baseline', held_release_and_baseline),
          ('yaw_wrap_clamp_and_discontinuity', yaw_wrap_and_limits),
          ('mode_menu_tracking_Grip_lifecycle', recovery_lifecycle),
          ('clock_external_yaw_binding', clock_external_yaw_and_binding),
          ('primary_hand_and_cleanup', primary_only_and_reset),
          ('malformed_config_and_native_failure', malformed_and_native_failure),
          ('actual_adapter_relative_sample_full_eye_pivot', adapter_full_eye_pivot_and_relative_primary),
          ('actual_adapter_live_guards_clock_isolation', adapter_live_guards_and_clock_isolation),
          ('actual_Actor_transform_reflection_failure_scope', actual_transform_reflection_failures),
          ('actual_module_with_adapter', actual_state_with_adapter),
          ('unknown_UI_hover_state_and_live_adapter_fail_closed',unknown_ui_hover_disarms_and_live_adapter_fails_closed)]
cases = []
for name, test in groups:
    try:cases.append({'name': name, 'passed': True, 'details': test()})
    except Exception as exc:cases.append({'name': name, 'passed': False, 'error': str(exc), 'traceback': traceback.format_exc()})
unchanged = all((SCRIPTS / name).read_bytes() == source for name, source in SOURCES.items())
report = {'scope': 'Actual Lua state machine and adapter callbacks; reflected native-clock, local-owner, motion-controller and transform fixtures',
          'passed': all(c['passed'] for c in cases) and unchanged, 'cases': cases,
          'source_sha256': {name: hashlib.sha256(data).hexdigest() for name, data in SOURCES.items()},
          'source_unchanged_during_verification': unchanged,
          'limits': 'Offline behavior and callback contracts only; no game, headset, hardware, native Enhanced Input consumption or comfort outcome verified.'}
(ROOT / 'view-rotation-verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
raise SystemExit(0 if report['passed'] else 1)
