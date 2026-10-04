"""Execute actual adapter callbacks; reflected input, sphere-hit and transform mocks."""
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
local function trivial()return {IsValid=function()return true end}end
f.pawn.K2_GetActorTransform=trivial();f.pawn.GetActorTransform=trivial()
f.pawn.GetTransform=trivial();f.pawn.K2_SetActorTransform=trivial()
function f.camera:K2_GetComponentLocation()return f.eye end
f.sphere_trace=function(world,old,proposed,radius,types,complex,ignore,debug,out,ignoreself,color,hitcolor,time)
 assert(world==f.pawn and radius==8 and #types==1 and types[1]==10 and complex==false
  and next(ignore)==nil and debug==0 and ignoreself==true and color.R==1 and color.G==0
  and color.B==0 and color.A==1 and hitcolor.R==0 and hitcolor.G==1 and hitcolor.B==0
  and hitcolor.A==1 and time==5,'native collision trace parameters changed')
 assert(type(out)=='table' and next(out)==nil,'FHitResult out must start as an empty table')
 f.query_old=old;f.query_proposed=proposed
 if f.unknown_hit then return nil end
 if f.missing_out then return true end
 if f.corrected then
  local normal=f.normal or {X=0,Y=0,Z=1}
  out.Location={X=f.corrected.X-normal.X,Y=f.corrected.Y-normal.Y,Z=f.corrected.Z-normal.Z}
  out.Normal=normal;return true
 end
 return false
end
function f.pawn:K2_SetActorLocation(location,sweep,hit,teleport)
 assert(sweep==false and type(hit)=='table' and teleport==true)
 f.move_calls=f.move_calls+1
 if f.refuse_move then return false end
 f.pose.Translation={X=location.X,Y=location.Y,Z=location.Z}
 return true
end
local get_transform=setmetatable(trivial(),{__call=function(_,receiver,...)
 assert(receiver==f.pawn and select('#',...)==0,'GetTransform explicit Pawn receiver/no-out contract changed')
 f.actor_getter_calls=(f.actor_getter_calls or 0)+1
 if f.malformed_actor_transform then return f.malformed_actor_transform end
 if f.actor_getter_error then error('native GetTransform failed')end
 return f.pose
end})
local set_transform=setmetatable(trivial(),{__call=function(_,receiver,pose,sweep,hit,teleport)
 assert(receiver==f.pawn and sweep==false and type(hit)=='table' and next(hit)==nil and teleport==true,
  'K2_SetActorTransform explicit receiver/empty hit out contract changed')
 f.transform_calls=f.transform_calls+1
 if f.refuse_turn then return false end
 f.pose=pose;return true
end})
local previous_find=StaticFindObject
function StaticFindObject(path)
 if path=='/Script/Engine.Actor:GetTransform'then if f.missing_actor_getter then return nil end;return get_transform end
 if path=='/Script/Engine.Actor:K2_SetActorTransform'then if f.missing_actor_setter then return nil end;return set_transform end
 if path=='/Script/Engine.Actor:GetActorTransform' or path=='/Script/Engine.Actor:K2_GetActorTransform'then
  error('unreflected Actor transform alias looked up')
 end
 return previous_find(path)
end
function f.pawn:PawnRotate()error('legacy PawnRotate must not implement the new pivot turn')end
for _,side in ipairs({'Left','Right'})do
 local interaction=f.pawn['VRWidgetInteraction'..side]
 interaction.class='/Script/UMG.WidgetInteractionComponent';interaction.owner=f.pawn
 interaction.PointerIndex=side=='Right' and 2 or 1
 function interaction:GetOwner()return self.owner end
 f.pawn[side=='Right' and 'R_MC_Aim' or 'L_MC_Aim']=f.pawn[side=='Right' and 'R_MC_Hand' or 'L_MC_Hand']
end
return f
'''


def fixture(pov=False, native_h=False):
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(FIXTURE)
    lua.execute(SETUP, f)
    if pov or native_h:
        f.no_manager = False
        f.manager.bInPOV = pov
        f.pc.customManager.InHMode = True
    math3d = lua.execute(SOURCES['math3d.lua'].decode())
    adapter = lua.execute(SOURCES['adapter.lua'].decode()).open(math3d, f.config, lambda _: None)
    adapter.refresh()
    raw = adapter.observe() if pov or native_h else adapter.observe_menu(None)
    if pov:
        raw.calibrated = True;raw.tracking_ready = True
    ctx = adapter.input_context(raw)
    assert ctx and ctx.grip_allowed, ctx and ctx.grip_error
    f.adapter = adapter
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
    return {'engine_SphereTrace_8cm_object10_location_plus_normal_and_Z100_offset': True,
            'collision_corrected_vector_applied_and_actual_Pawn_read_back': True}


def invalid_moves_no_write():
    for kind in ('missing', 'overstep', 'stale', 'other_view', 'unknown_hit', 'missing_reflection', 'invalid_normal'):
        f, lua, _, ctx = fixture()
        old, target = vec(lua, 100, 200, 300), vec(lua, 101, 202, 303)
        if kind == 'missing': f.missing_out = True
        elif kind == 'overstep': f.corrected = vec(lua, 200, 200, 400)
        elif kind == 'stale': old.X = 99
        elif kind=='other_view': f.pc.view_target = f.manager
        elif kind=='unknown_hit': f.unknown_hit=True
        elif kind=='missing_reflection': f.missing_collision=True
        else: f.corrected=vec(lua,101,202,403);f.normal=vec(lua,float('nan'),0,1)
        rejected(lambda: ctx.grip_move(old, target))
        assert f.move_calls == 0 and f.transform_calls == 0
        close(f.pose.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    f, lua, _, ctx = fixture();f.refuse_move = True
    rejected(lambda: ctx.grip_move(vec(lua, 100, 200, 300), vec(lua, 101, 202, 303)))
    assert f.move_calls == 1
    close(f.pose.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    return {'missing_hit_out_overstep_stale_view_unknown_hit_missing_reflection_or_invalid_normal_fail_before_write': True,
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
    rejected(lambda: ctx.grip_sample('Left'))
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
    f, lua, math3d, ctx = fixture(pov=True)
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
    assert ctx.pov_turn(-30) == True
    assert f.transform_calls == 2
    return {'actual_adapter_rotates_complete_Pawn_transform_around_actual_eye_world_point': True,
            'pitch_roll_scale_preserved_without_legacy_PawnRotate': True,
            'native_POV_view_target_change_keeps_verified_snap_write': True}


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
       GetWorld=function()return f.world end,VR_StepViewIndex={}}
     ctx.in_dance=true;ctx.dance={owned=true,system=system,manager=manager,player_id=17}
     local original=StaticFindObject
     function StaticFindObject(path)
      if path=='/Script/Angelscript.A_DanceManager:InputEvent__IA_Menu_Open_Right'then
       return setmetatable({IsValid=function()return true end},{__call=function(_,receiver,value,e,t,source)
        assert(receiver==manager and type(value)=='table' and next(value)==nil and e==0 and t==0 and source==nil)
        f.dance_steps=(f.dance_steps or 0)+1
       end})
      end
      return original(path)
     end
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


def reflected_menu_and_grab_completion():
    for hand in ('Left','Right'):
        f,lua,math3d,ctx=fixture()
        f.config.singlehand=lua.table_from({'enabled':True,'hand':hand})
        adapter=lua.execute(SOURCES['adapter.lua'].decode()).open(math3d,f.config,lambda _:None)
        adapter.refresh() # Bind the native menu before exercising its callback.
        assert adapter.menu_command(ctx,hand=='Right') is True and f.native_menu==1
        assert hand in f.last_input_wrapper
        f.menu_decline=True
        assert adapter.menu_command(ctx,hand=='Right') is False and f.native_menu==2
        f.menu_decline=False
        f.pawn.GrabIndex=1 if hand=='Left' else 2
        assert adapter.stop_grab(ctx) is True and f.pawn.GrabIndex==0
        expected='InpActEvt_IA_Move_Grab_'+hand+'_K2Node_EnhancedInputActionEvent_'+('5' if hand=='Left' else '2')
        assert f.last_input_wrapper==expected
        count=len(f.events);assert adapter.stop_grab(ctx) is True and len(f.events)==count
        ctx.tracking=False;assert adapter.menu_command(ctx,True) is False and len(f.events)==count
        ctx.tracking=True;ctx.in_dance=True;assert adapter.menu_command(ctx,True) is False
        ctx.in_dance=False;f.pawn.owner=f.world
        assert adapter.menu_command(ctx,True) is False and adapter.stop_grab(ctx) is False
        assert len(f.events)==count
    f,lua,math3d,ctx=fixture();adapter=lua.execute(SOURCES['adapter.lua'].decode()).open(math3d,f.config,lambda _:None)
    adapter.refresh()
    f.missing_wrapper='/Script/Angelscript.A_VR_MainPawn:InpActEvt_IA_Menu_Open_Right_K2Node_EnhancedInputActionEvent_42'
    rejected(lambda:adapter.menu_command(ctx,True));assert f.native_menu is None
    f.missing_wrapper='/Script/Angelscript.A_VR_MainPawn:InpActEvt_IA_Move_Grab_Right_K2Node_EnhancedInputActionEvent_2'
    f.pawn.GrabIndex=2;rejected(lambda:adapter.stop_grab(ctx));assert f.pawn.GrabIndex==2
    return {'Left_Right_true_UFunction_wrapper_and_four_unused_args':True,
            'internal_ToggleMenu_GrabEnd_are_noncallable_and_never_used':True,
            'missing_wrapper_owner_change_tracking_or_dance_gate_prevent_side_effects':True}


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


def operation_flag_independent_three_axis_camera_translation():
    for mode in ('idle', 'Hfree', 'POV'):
        f, lua, math3d, ctx = fixture(pov=mode == 'POV', native_h=mode == 'Hfree')
        f.pawn.bOperateDisabled = True
        if mode == 'POV':f.pc.view_target = f.manager
        ctx = f.adapter.input_context(ctx)
        assert ctx.grip_allowed and ctx.view_movement_allowed and ctx.view_movement_reason is None, mode
        rotation = math3d.from_rotator(lua.table_from({'Pitch': 20, 'Yaw': 15, 'Roll': 5}))
        f.pose.Rotation = rotation;f.pose.Scale3D = vec(lua, 2, 3, 4)
        expected_rotation = {a: rotation[a] for a in ('X', 'Y', 'Z', 'W')}
        for axis in ('X', 'Y', 'Z'):
            old = vec(lua, f.pose.Translation.X, f.pose.Translation.Y, f.pose.Translation.Z)
            proposed = vec(lua, old.X, old.Y, old.Z);proposed[axis] += 2
            actual = ctx.grip_move(old, proposed)
            close(actual, {a: proposed[a] for a in ('X', 'Y', 'Z')})
            for a, value in expected_rotation.items():assert f.pose.Rotation[a] == value
            close(f.pose.Scale3D, {'X': 2, 'Y': 3, 'Z': 4})
            assert f.pawn.bOperateDisabled == True
        assert f.move_calls == 3 and f.transform_calls == 0
    return {'idle_Hfree_and_native_camera_ViewTarget_POV_move_X_Y_Z_with_native_operation_flag_true': True,
            'translation_preserves_complete_Pawn_rotation_and_scale_and_operation_flag': True}


def movement_permission_and_live_guards_have_specific_reasons():
    cases = (
        ('menu', lambda f, ctx: setattr(f.menu, 'bVisible', True), 'native menu'),
        ('collision', lambda f, ctx: setattr(f.menu.Widget, 'collision', 1), 'native menu'),
        ('dance', lambda f, ctx: setattr(ctx, 'in_dance', True), 'dance'),
        ('view', lambda f, ctx: setattr(f.pc, 'view_target', f.manager), 'ViewTarget'),
        ('tracking', lambda f, ctx: setattr(ctx, 'tracking', False), 'tracking'),
        ('hand', lambda f, ctx: setattr(f, 'hand_tracked', False), 'controller tracking'),
        ('blend', lambda f, ctx: setattr(f.pawn, 'bHBlending', True), 'bHBlending=true'),
        ('grab', lambda f, ctx: setattr(f.pawn, 'GrabIndex', 2), 'GrabIndex=2'),
    )
    for name, mutate, reason in cases:
        f, lua, _, ctx = fixture();f.pawn.bOperateDisabled = True
        mutate(f, ctx)
        rejected(lambda: ctx.grip_move(vec(lua, 100, 200, 300), vec(lua, 101, 202, 303)))
        assert f.move_calls == 0 and f.transform_calls == 0 and f.pawn.bOperateDisabled == True, name
        # input_context normalizes dance/menu observations. Preserve explicit
        # unavailable HMD evidence and actual dance ownership in this fixture.
        if name == 'dance':f.pc.DanceManager = f.manager;f.manager.MyDanceSystem = f.manager
        refreshed = f.adapter.input_context(ctx)
        assert refreshed.view_movement_allowed == False and refreshed.grip_allowed == False, name
        assert reason in refreshed.view_movement_reason, (name, refreshed.view_movement_reason)
    for kind in ('target', 'H_mode', 'manager_owner'):
        f, lua, _, ctx = fixture(pov=True);f.pawn.bOperateDisabled = True
        if kind == 'calibration':ctx.calibrated = False
        elif kind == 'tracking_ready':ctx.tracking_ready = False
        elif kind == 'target':f.manager.PovComp.POVCurrentIndex = 1
        elif kind == 'H_mode':f.pc.customManager.InHMode = False
        else:f.manager.owner = f.pc.pawn
        rejected(lambda: ctx.pov_turn(30))
        assert f.transform_calls == 0 and f.pawn.bOperateDisabled == True, kind
    for kind in ('calibration','tracking_ready'):
        f, _, _, ctx = fixture(pov=True);f.pawn.bOperateDisabled = True
        setattr(ctx, 'calibrated' if kind=='calibration' else 'tracking_ready', False)
        assert ctx.pov_turn(30) is True and f.transform_calls==1,kind
    f, _, _, ctx = fixture(pov=True);f.pc.view_target=f.menu
    rejected(lambda:ctx.pov_turn(30))
    assert f.transform_calls==0
    return {'menu_collision_dance_nonVR_view_tracking_blend_native_grab_live_changes_block_before_movement': True,
            'adapter_observation_exposes_same_boolean_permission_and_specific_blocked_reason': True,
            'POV_Hmanager_ownership_native_Hmode_and_participant_checked_before_snap_write': True,
            'optional_eye_calibration_and_reparent_tracking_do_not_block_whole_Pawn_turn':True,
            'unrelated_same_world_POV_ViewTarget_is_rejected':True}


def hover_does_not_globally_block_translation():
    for mode in ('idle', 'Hfree', 'POV'):
        f, lua, _, ctx = fixture(pov=mode == 'POV', native_h=mode == 'Hfree')
        f.pawn.bOperateDisabled = True
        # Native Grab is independent of the pointer. Both stale/background
        # hover and a live visible floating UI retain all XYZ Grip movement.
        for kind in ('background', 'hidden', 'visible', 'unknown'):
            lua.globals().f=f;lua.globals().KIND=kind
            lua.execute(r'''
local w=f.pawn.VRWidgetInteractionRight;w.hover=true
local c={world=f.world,class='/Script/UMG.WidgetComponent',visible=KIND=='visible'}
function c:IsValid()return true end
function c:GetAddress()return 98701 end
function c:IsA(cl)return cl.path==self.class end
function c:GetWorld()return self.world end
function c:IsVisible()if KIND=='unknown'then error('unknown UI visibility')end;return self.visible end
local owner={bHidden=KIND=='hidden'}
function owner:IsValid()return true end
function owner:GetWorld()return f.world end
function c:GetOwner()return owner end
function w:GetHoveredWidgetComponent()if KIND=='background'then return nil end;return c end
''')
            current=f.adapter.input_context(ctx)
            assert current.menu_open is False and current.grip_allowed and current.view_movement_allowed, (mode, kind, current.view_movement_reason)
            old=vec(lua,f.pose.Translation.X,f.pose.Translation.Y,f.pose.Translation.Z)
            proposed=vec(lua,old.X+1,old.Y+2,old.Z+3)
            close(current.grip_move(old,proposed), {'X':proposed.X,'Y':proposed.Y,'Z':proposed.Z})
            if kind == 'visible':
                current.ui_trigger_hover=False # UI became visible after the context sample.
                assert current.view_turn(15) is True
                assert f.transform_calls == 1, 'hover alone must not claim native Trigger ownership'
        assert f.move_calls == 4 and f.transform_calls == 1, mode
    return {'idle_Hfree_POV_background_hidden_visible_unknown_hover_preserve_Grip_XYZ': True,
            'live_visible_UI_hover_alone_does_not_block_rotation': True,
            'actual_menu_visibility_drag_collision_gates_remain_covered_separately': True}


def operation_flag_true_verified_POV_snap_turn():
    f, lua, _, ctx = fixture(pov=True)
    f.pawn.bOperateDisabled = True;ctx = f.adapter.input_context(ctx)
    assert ctx.view_movement_allowed and ctx.grip_allowed
    assert ctx.pov_turn(30) == True and f.transform_calls == 1
    assert f.pawn.bOperateDisabled == True
    return {'verified_POV_true_operation_flag_does_not_block_native_eye_pivot_snap': True,
            'native_operation_flag_preserved': True}


def reflected_actor_transform_and_failures():
    f, lua, _, ctx = fixture(pov=True)
    assert lua.eval('type')(f.pawn.K2_GetActorTransform) == 'table'
    assert lua.eval('type')(f.pawn.GetActorTransform) == 'table'
    sample = ctx.grip_sample('Right')
    close(sample.pawn.Translation, {'X': 100, 'Y': 200, 'Z': 300})
    assert f.actor_getter_calls == 1 and f.transform_calls == 0
    assert ctx.view_turn(4) == True and f.actor_getter_calls == 2 and f.transform_calls == 1
    for kind in ('missing_getter', 'getter_throw', 'malformed', 'missing_setter', 'setter_refuse'):
        f, lua, _, ctx = fixture(pov=True)
        if kind == 'missing_getter':f.missing_actor_getter = True
        elif kind == 'getter_throw':f.actor_getter_error = True
        elif kind == 'malformed':f.malformed_actor_transform = lua.table_from({'Translation': vec(lua, 1, 2, 3)})
        elif kind == 'missing_setter':f.missing_actor_setter = True
        else:f.refuse_turn = True
        if kind not in ('missing_setter', 'setter_refuse'):rejected(lambda: ctx.grip_sample('Right'))
        rejected(lambda: ctx.view_turn(4))
        assert f.transform_calls == (1 if kind == 'setter_refuse' else 0), kind
        close(f.pose.Translation, {'X': 100, 'Y': 200, 'Z': 300})
        assert f.pawn.bOperateDisabled == False
    return {'both_unreflected_getter_aliases_and_even_member_GetTransform_are_TrivialObject': True,
            'actual_Actor_GetTransform_UFunction_returns_complete_FTransform_with_explicit_receiver': True,
            'actual_K2_SetActorTransform_receiver_sweepfalse_empty_hitout_teleporttrue_boolreturn': True,
            'missing_reflection_native_error_and_malformed_transform_do_not_write': True}


def opposite_native_drag_owner_is_preserved():
    for primary, native_index in (('Right', 1), ('Left', 2)):
        f, lua, _, ctx = fixture(pov=True)
        f.config.singlehand = lua.table_from({'enabled': True, 'hand': primary})
        f.pawn.GrabIndex = native_index
        adapter = f.adapter;ctx = adapter.input_context(ctx)
        assert ctx.singlehand_allowed and not ctx.singlehand_camera_allowed
        assert not ctx.grip_allowed and not ctx.view_movement_allowed
        assert ctx.menu_ready and 'GrabIndex=' in ctx.view_movement_reason
        calls = len(f.events)
        assert adapter.stop_grab(ctx) == False and len(f.events) == calls
        rejected(lambda: ctx.grip_sample(primary))
        rejected(lambda: ctx.grip_move(vec(lua, 100, 200, 300), vec(lua, 101, 202, 303)))
        rejected(lambda: ctx.view_turn(3))
        assert f.pawn.GrabIndex == native_index and f.move_calls == 0 and f.transform_calls == 0
        assert len(f.events) == calls
        f.pawn.GrabIndex = 0;ctx = adapter.input_context(ctx)
        assert ctx.singlehand_camera_allowed and ctx.grip_allowed and ctx.grip_sample(primary).tracked
    for missing_index in (None, '0'):
        f, lua, _, ctx = fixture()
        f.config.singlehand = lua.table_from({'enabled': True, 'hand': 'Right'})
        f.pawn.GrabIndex = missing_index
        ctx = f.adapter.input_context(ctx)
        assert not ctx.singlehand_camera_allowed
    return {'Right_preset_Left_native_drag_and_Left_preset_Right_native_drag_owner_are_not_cleared': True,
            'native_owner_blocks_custom_sample_translation_turn_and_camera_actions_but_keeps_menu_permission': True,
            'native_release_restores_custom_camera_permission_unknown_index_fails_closed': True}


def staged_idle_manager_free_camera_and_POV_boundary():
    def idle():
        f, lua, math3d, _ = fixture()
        f.no_manager = False;f.manager.bInPOV = False;f.manager.owner = f.pc.pawn
        f.config.singlehand = lua.table_from({'enabled': True, 'hand': 'Right'})
        f.pawn.bOperateDisabled = True
        adapter = f.adapter;adapter.refresh()
        assert adapter.observe() is None # no fabricated local manager binding
        ctx = adapter.input_context(adapter.observe_menu(None))
        return f, lua, math3d, adapter, ctx
    f, lua, _, adapter, ctx = idle()
    assert ctx.menu_only and ctx.grip_mode_known and ctx.grip_allowed and ctx.singlehand_camera_allowed
    old = vec(lua, 100, 200, 300);actual = ctx.grip_move(old, vec(lua, 102, 203, 304))
    close(actual, {'X': 102, 'Y': 203, 'Z': 304})
    assert f.pawn.bOperateDisabled and f.transform_calls == 0 and f.manager.owner.address == f.pc.pawn.address
    f.manager.bInPOV = True
    blocked = adapter.input_context(adapter.observe_menu(None))
    assert not blocked.grip_mode_known and not blocked.grip_allowed and not blocked.singlehand_camera_allowed
    rejected(lambda: blocked.grip_sample('Right'))
    for kind in ('unknown', 'stale', 'new_world', 'foreign_world', 'wrong_pawn_owner', 'wrong_PC_VRPawn'):
        f, _, _, adapter, ctx = idle()
        if kind == 'unknown':f.manager.bInPOV = None
        elif kind == 'stale':f.manager.valid = False
        elif kind == 'new_world':f.manager.world = f.pc.pawn
        elif kind == 'foreign_world':
            f.manager.world = f.pc.pawn;f.manager.bInPOV = True;adapter.refresh()
        elif kind == 'wrong_pawn_owner':f.pawn.owner = f.pc.pawn
        else:f.pc.VRPawn = f.pc.pawn
        fresh = adapter.observe_menu(None)
        if kind in ('wrong_pawn_owner', 'wrong_PC_VRPawn'):assert fresh is None
        else:
            fresh = adapter.input_context(fresh)
            assert fresh.grip_allowed == (kind == 'foreign_world'), kind
    f, _, _, adapter, _ = idle();f.manager.owner = f.pc;f.manager.bInPOV = True;f.pc.customManager.InHMode = True
    adapter.refresh();native = adapter.observe()
    assert native.in_pov == True
    uncalibrated = adapter.input_context(native)
    assert uncalibrated.grip_allowed and uncalibrated.view_movement_reason is None
    return {'unique_local_owned_idle_Pawn_allows_XYZ_despite_staged_unowned_false_POV_manager': True,
            'no_foreign_manager_fabricated_Hbinding_operation_flag_and_native_left_logic_unchanged': True,
            'cached_same_world_manager_true_unknown_stale_or_world_change_blocks_next_frame_without_scan': True,
            'foreign_world_POV_does_not_poison_local_free_and_foreign_PC_Pawn_ownership_is_rejected': True,
            'real_local_POV_Pawn_movement_remains_available_without_optional_eye_calibration': True}


cases = []
for name, fn in [('reflected_SphereTrace_collision_move', vector_out_collision),
                 ('invalid_movement_no_write', invalid_moves_no_write),
                 ('local_tracking_sample_and_clench', tracking_sample_and_clench),
                 ('eye_pivot_complete_transform', eye_pivot_full_transform),
                 ('selected_hand_adapter_scope', selected_adapter_has_no_unused_hand_dependency),
                 ('owned_dance_view_cycle', dance_cycle_is_owned_and_menu_closed),
                 ('reflected_menu_and_grab_completion', reflected_menu_and_grab_completion),
                 ('owned_ViewTarget_runtime_write_scope', owned_viewtarget_scope_rechecked_before_writes),
                 ('operation_flag_independent_three_axis_camera_translation', operation_flag_independent_three_axis_camera_translation),
                 ('unified_view_permission_live_block_reasons', movement_permission_and_live_guards_have_specific_reasons),
                 ('pointer_hover_independent_Grip_XYZ', hover_does_not_globally_block_translation),
                 ('operation_flag_true_verified_POV_snap_turn', operation_flag_true_verified_POV_snap_turn),
                 ('reflected_Actor_transform_no_script_alias', reflected_actor_transform_and_failures),
                 ('opposite_native_drag_owner_preserved', opposite_native_drag_owner_is_preserved),
                 ('idle_staged_Hmanager_free_camera_and_POV_boundary', staged_idle_manager_free_camera_and_POV_boundary)]:
    try: cases.append({'name': name, 'passed': True, 'details': fn()})
    except Exception as exc:
        cases.append({'name': name, 'passed': False, 'error': str(exc), 'traceback': traceback.format_exc()})
unchanged = all((SCRIPTS / name).read_bytes() == data for name, data in SOURCES.items())
result = {'scope': 'actual adapter.lua callbacks executed via Lupa; strict local UObject, reflected input wrappers, native sphere-trace FHitResult and transform mocks',
          'passed': all(c['passed'] for c in cases) and unchanged, 'cases': cases,
          'source_sha256': {name: hashlib.sha256(data).hexdigest() for name, data in SOURCES.items()},
          'source_unchanged_during_verification': unchanged,
          'limits': 'Offline callback contracts only. No real sphere trace, Enhanced Input consumption, game, headset or hardware outcome established.'}
(ROOT / 'grip-adapter-verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result, indent=2))
raise SystemExit(0 if result['passed'] else 1)
