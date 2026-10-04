"""Execute actual adapter callbacks; native vector-out and transform mocks only."""
import ast
import hashlib
import json
import math
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / 'fd_firstperson_stabilizer/Scripts'
SOURCES = {name: (SCRIPTS / name).read_bytes() for name in ('adapter.lua', 'math3d.lua')}
# Share strict UObject mocks without executing the integration test runner.
tree = ast.parse((ROOT / 'verify_integration.py').read_text(encoding='utf-8'))
FIXTURE = next(ast.literal_eval(node.value) for node in tree.body
               if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'FIXTURE' for t in node.targets))
SETUP = r'''
local f=...
f.no_manager=true;f.pc.class='/Script/Angelscript.A_VR_RoomManager';f.pc.VRPawn=f.pawn
f.pc.customManager=f.room.customManager;f.pc.customManager.InHMode=false
f.config.grip_controls.max_step_cm=25
f.pose={Translation={X=100,Y=200,Z=300},Rotation={X=0,Y=0,Z=0,W=1},Scale3D={X=1,Y=1,Z=1}}
f.eye={X=120,Y=210,Z=460};f.move_calls=0;f.transform_calls=0
function f.pawn:K2_GetActorLocation()return f.pose.Translation end
function f.pawn:K2_GetActorTransform()return f.pose end
function f.camera:K2_GetComponentLocation()return f.eye end
function f.pawn:IsValidMoveLocation(old,proposed,out)
 assert(type(out)=='table' and next(out)==nil,'FVector out must start as an empty table')
 f.query_old=old;f.query_proposed=proposed
 if f.missing_out then return false end
 local result=f.corrected or proposed
 out.X=result.X;out.Y=result.Y;out.Z=result.Z
 return false -- The vector-out contract is independent of this native boolean.
end
function f.pawn:K2_SetActorLocation(location,sweep,hit,teleport)
 assert(sweep==false and type(hit)=='table' and teleport==true)
 f.move_calls=f.move_calls+1
 if f.refuse_move then return false end
 f.pose.Translation={X=location.X,Y=location.Y,Z=location.Z}
 return true
end
function f.pawn:K2_SetActorTransform(pose,sweep,hit,teleport)
 assert(sweep==false and type(hit)=='table' and teleport==true)
 f.transform_calls=f.transform_calls+1
 if f.refuse_turn then return false end
 f.pose=pose;return true
end
function f.pawn:PawnRotate()error('legacy PawnRotate must not implement the new pivot turn')end
return f
'''


def fixture():
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(FIXTURE)
    lua.execute(SETUP, f)
    math3d = lua.execute(SOURCES['math3d.lua'].decode())
    adapter = lua.execute(SOURCES['adapter.lua'].decode()).open(math3d, f.config, lambda _: None)
    adapter.refresh()
    ctx = adapter.input_context(adapter.observe_menu(None))
    assert ctx and ctx.grip_allowed, ctx and ctx.grip_error
    return f, lua, math3d, ctx


def vec(lua, x, y, z):
    return lua.table_from({'X': x, 'Y': y, 'Z': z})


def close(actual, expected):
    for axis in ('X', 'Y', 'Z'):
        assert math.isclose(actual[axis], expected[axis], abs_tol=1e-8), (axis, actual[axis], expected[axis])


def rejected(fn):
    try:
        fn()
    except Exception:
        return
    raise AssertionError('invalid adapter callback unexpectedly succeeded')


def vector_out_collision():
    f, lua, _, ctx = fixture()
    old = vec(lua, 100, 200, 300)
    proposed = vec(lua, 110, 208, 305)
    f.corrected = vec(lua, 103, 202, 401)
    actual = ctx.grip_move(old, proposed)
    close(f.query_old, {'X': 100, 'Y': 200, 'Z': 400})
    close(f.query_proposed, {'X': 110, 'Y': 208, 'Z': 405})
    close(actual, {'X': 103, 'Y': 202, 'Z': 301})
    assert f.move_calls == 1
    return {'empty_FVector_out_populated_and_Z100_query_offset_removed': True,
            'collision_corrected_vector_applied_and_actual_Pawn_read_back': True}


def invalid_moves_no_write():
    for kind in ('missing', 'overstep', 'stale', 'other_view'):
        f, lua, _, ctx = fixture()
        old, target = vec(lua, 100, 200, 300), vec(lua, 101, 202, 303)
        if kind == 'missing': f.missing_out = True
        elif kind == 'overstep': f.corrected = vec(lua, 200, 200, 400)
        elif kind == 'stale': old.X = 99
        else: f.pc.view_target = f.manager
        rejected(lambda: ctx.grip_move(old, target))
        assert f.move_calls == 0 and f.transform_calls == 0
        close(f.pose.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    f, lua, _, ctx = fixture();f.refuse_move = True
    rejected(lambda: ctx.grip_move(vec(lua, 100, 200, 300), vec(lua, 101, 202, 303)))
    assert f.move_calls == 1
    close(f.pose.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    return {'missing_out_overstep_stale_Pawn_or_other_view_fail_before_write': True,
            'native_SetActorLocation_false_rejected': True}


def tracking_sample_and_clench():
    f, lua, _, ctx = fixture()
    hand = f.pawn.L_MC_Hand
    hand.RelativeLocation = vec(lua, 2, 3, 4)
    sample = ctx.grip_sample('Left')
    close(sample.position, {'X': 2, 'Y': 3, 'Z': 4})
    close(sample.pawn.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    close(sample.eye, {'X': 120, 'Y': 210, 'Z': 460})
    assert sample.tracked == True and ctx.grip_gain == 4
    f.hand_tracked = False
    assert ctx.grip_sample('Left').tracked == False
    f.pawn.L_UpperClench=0.7;f.pawn.R_UpperClench=0.3
    ctx.grip_clench(0.2, 0.8)
    assert f.pawn.L_LowerClench == 0.2 and f.pawn.R_LowerClench == 0.8
    assert f.pawn.L_UpperClench == 0.7 and f.pawn.R_UpperClench == 0.3
    rejected(lambda: ctx.grip_clench(-0.1, 0.5))
    assert f.pawn.L_LowerClench == 0.2 and f.pawn.R_LowerClench == 0.8
    f.pc.view_target = f.manager
    rejected(lambda: ctx.grip_sample('Left'))
    assert f.move_calls == 0 and f.transform_calls == 0
    return {'MC_RelativeLocation_used_with_parent_and_Pawn_world_transforms': True,
            'live_tracking_state_and_native_MoveSpeed_gain_returned': True,
            'only_lower_clench_validated_and_written': True}


def eye_pivot_full_transform():
    f, lua, math3d, ctx = fixture()
    ctx.in_pov = True;ctx.calibrated = True;ctx.tracking_ready = True
    old_rotation = math3d.from_rotator(lua.table_from({'Pitch': 20, 'Yaw': 15, 'Roll': 5}))
    f.pose.Rotation = old_rotation;f.pose.Scale3D = vec(lua, 2, 3, 4)
    c, s = math.cos(math.radians(15)), math.sin(math.radians(15))
    expected_rotation = {'X': c*old_rotation.X-s*old_rotation.Y,
                         'Y': c*old_rotation.Y+s*old_rotation.X,
                         'Z': c*old_rotation.Z+s*old_rotation.W,
                         'W': c*old_rotation.W-s*old_rotation.Z}
    assert ctx.pov_turn(30) == True
    cosine, sine = math.cos(math.radians(30)), math.sin(math.radians(30))
    close(f.pose.Translation, {'X': 120-20*cosine+10*sine, 'Y': 210-20*sine-10*cosine, 'Z': 300})
    for axis in ('X', 'Y', 'Z', 'W'):
        assert math.isclose(f.pose.Rotation[axis], expected_rotation[axis], abs_tol=1e-8)
    close(f.pose.Scale3D, {'X': 2, 'Y': 3, 'Z': 4})
    assert f.transform_calls == 1 and f.move_calls == 0
    f.pc.view_target = f.manager
    rejected(lambda: ctx.pov_turn(30))
    assert f.transform_calls == 1
    return {'actual_adapter_rotates_complete_Pawn_transform_around_actual_eye_world_point': True,
            'pitch_roll_scale_preserved_without_legacy_PawnRotate': True,
            'view_target_change_prevents_snap_write': True}


def selected_adapter_has_no_unused_hand_dependency():
    for hand, unused in [('Right', 'Left'), ('Left', 'Right')]:
        f, lua, math3d, _ = fixture()
        f.config.singlehand = lua.table_from({'enabled': True, 'hand': hand})
        f.pawn['L_MC_Hand' if unused == 'Left' else 'R_MC_Hand'] = None
        f.pawn['VRWidgetInteraction' + unused] = None
        adapter = lua.execute(SOURCES['adapter.lua'].decode()).open(math3d, f.config, lambda _: None)
        adapter.refresh()
        ctx = adapter.input_context(adapter.observe_menu(None))
        assert ctx.grip_allowed and ctx.singlehand_allowed and ctx.menu_ready
        assert ctx.singlehand_tracked and ctx.input_time is None
        assert ctx.grip_sample(hand).tracked
        rejected(lambda: ctx.grip_sample(unused))
        before_left, before_right = f.pawn.L_LowerClench, f.pawn.R_LowerClench
        ctx.grip_clench(0.8 if hand == 'Left' else None, 0.8 if hand == 'Right' else None)
        assert f.pawn.L_LowerClench == (0.8 if hand == 'Left' else before_left)
        assert f.pawn.R_LowerClench == (0.8 if hand == 'Right' else before_right)
    return {'right_and_left_adapter_allow_missing_unused_MC_and_WidgetInteraction': True,
            'selected_camera_menu_tracking_and_clench_work_without_clock_or_keyboard': True}


def dance_cycle_is_owned_and_menu_closed():
    f, lua, math3d, ctx = fixture()
    lua.execute(r'''
     local f,ctx=...
     local system={PlayerID=17,IsValid=function()return true end,GetWorld=function()return f.world end,GetAddress=function()return 700 end}
     local manager={MyDanceSystem=system,IsValid=function()return true end,
       VR_StepViewIndex=function()f.dance_steps=(f.dance_steps or 0)+1 end}
     ctx.in_dance=true;ctx.dance={owned=true,system=system,manager=manager,player_id=17}
    ''', f, ctx)
    adapter = lua.execute(SOURCES['adapter.lua'].decode()).open(math3d, f.config, lambda _: None)
    assert adapter.dance_command(ctx) is True and f.dance_steps == 1
    ctx.menu_open = True
    assert adapter.dance_command(ctx) is False and f.dance_steps == 1
    ctx.menu_open = False;ctx.dance.owned = False
    assert adapter.dance_command(ctx) is False and f.dance_steps == 1
    ctx.dance.owned = True;ctx.dance.system.PlayerID = 18
    assert adapter.dance_command(ctx) is False and f.dance_steps == 1
    return {'only_current_owned_dancer_and_closed_menu_can_step_native_camera': True}


def owned_viewtarget_scope_rechecked_before_writes():
    # The shared fixture intentionally throws if any possession-only getter
    # is used. VRPawn ownership remains valid with a different PlayerAvatar.
    f, lua, _, ctx = fixture()
    assert f.pc.pawn.address != f.pawn.address
    ctx.grip_clench(0.2, 0.4)
    assert f.pawn.R_LowerClench == 0.4
    for reason in ('owner', 'VRPawn', 'nonlocal', 'world'):
        f, lua, _, ctx = fixture()
        if reason == 'owner': f.pawn.owner = f.world
        elif reason == 'VRPawn': f.pc.VRPawn = f.pc.pawn
        elif reason == 'nonlocal': f.pc.local_control = False
        else: f.pc.world = f.manager
        rejected(lambda: ctx.grip_sample('Right'))
        rejected(lambda: ctx.grip_move(vec(lua, 100, 200, 300), vec(lua, 101, 200, 300)))
        rejected(lambda: ctx.grip_clench(0.8, 0.8))
        assert f.move_calls == 0 and f.transform_calls == 0
        assert f.pawn.L_LowerClench == 0 and f.pawn.R_LowerClench == 0
    return {'different_possessed_Avatar_does_not_block_owned_VRPawn_controls': True,
            'owner_VRPawn_local_controller_and_world_rechecked_before_sample_move_or_clench': True,
            'possession_only_getters_are_throwing_mocks': True}


cases = []
for name, fn in [('FVector_out_collision_move', vector_out_collision),
                 ('invalid_movement_no_write', invalid_moves_no_write),
                 ('local_tracking_sample_and_clench', tracking_sample_and_clench),
                 ('eye_pivot_complete_transform', eye_pivot_full_transform),
                 ('selected_hand_adapter_scope', selected_adapter_has_no_unused_hand_dependency),
                 ('owned_dance_view_cycle', dance_cycle_is_owned_and_menu_closed),
                 ('owned_ViewTarget_runtime_write_scope', owned_viewtarget_scope_rechecked_before_writes)]:
    try: cases.append({'name': name, 'passed': True, 'details': fn()})
    except Exception as exc:
        cases.append({'name': name, 'passed': False, 'error': str(exc), 'traceback': traceback.format_exc()})
unchanged = all((SCRIPTS / name).read_bytes() == data for name, data in SOURCES.items())
result = {'scope': 'actual adapter.lua callbacks executed via Lupa; strict local UObject, native FVector-out and transform mocks',
          'passed': all(c['passed'] for c in cases) and unchanged, 'cases': cases,
          'source_sha256': {name: hashlib.sha256(data).hexdigest() for name, data in SOURCES.items()},
          'source_unchanged_during_verification': unchanged,
          'limits': 'Offline callback contracts only. No real sphere trace, Enhanced Input consumption, game, headset or hardware outcome established.'}
(ROOT / 'grip-adapter-verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
raise SystemExit(0 if result['passed'] else 1)
