"""Execute actual touch_adapter.lua with strict reflected/native fixtures.

No game, headset, collision engine, haptic hardware or account API is exercised.
"""
import hashlib
import json
import traceback
from pathlib import Path

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SOURCE_PATH = ROOT / 'fd_firstperson_stabilizer/Scripts/touch_adapter.lua'
SOURCE = SOURCE_PATH.read_bytes()
FIXTURE = r'''
local f={now=0,scans={},queries={},plays={},reactions={},constructs=0,
 forbidden=0,read_keys={},missing={},actors={},previews={},objects={}}
local serial=0;local classes={}
local known={
 ['/Script/Angelscript.A_VR_MainPawn']=true,
 ['/Script/Angelscript.A_VR_RoomManager']=true,
 ['/Script/Angelscript.A_VR_HManager']=true,
 ['/Script/Angelscript.A_CharacterFemale']=true,
 ['/Script/Angelscript.U_AC_CharacterIdleManager']=true,
 ['/Script/Angelscript.U_AC_Suit']=true,
 ['/Script/Engine.Actor']=true,
 ['/Script/Engine.SkeletalMeshComponent']=true,
 ['/Script/Engine.Actor:GetComponentByClass']=true,
 ['/Script/Engine.PrimitiveComponent:K2_SphereOverlapComponent']=true,
 ['/Script/Engine.SphereComponent:GetScaledSphereRadius']=true,
 ['/Script/Engine.PlayerController:PlayHapticEffect']=true,
 ['/Script/Engine.HapticFeedbackEffect_Buffer']=true,
 ['/Script/Angelscript.U_AC_CharacterIdleManager:PlayTouch']=true,
 ['/Script/Engine.Default__GameplayStatics']=true,
 ['/Script/Engine.GameplayStatics:GetRealTimeSeconds']=true,
}
local function object(class,world,owner)
 serial=serial+1
 local o={address=serial,class=class,world=world,owner=owner,valid=true}
 function o:IsValid()return self.valid==true end
 function o:GetAddress()return self.address end
 function o:IsA(c)
  assert(c and c.valid and c.reflection,'IsA requires native class ref')
  return c.path==self.class or(c.path=='/Script/Engine.Actor' and self.class:match('^/Script/Angelscript%.A_')~=nil)
 end
 function o:GetWorld()return self.world end
 function o:GetOwner()return self.owner end
 f.objects[#f.objects+1]=o
 return o
end
function StaticFindObject(path)
 assert(known[path],'unapproved/non-reflected helper lookup: '..path)
 if f.missing[path]then return nil end
 if not classes[path]then
  local c=object(path);c.path=path;c.reflection=true;classes[path]=c
  if path=='/Script/Angelscript.U_AC_CharacterIdleManager:PlayTouch' and not f.uncallable_play then
   setmetatable(c,{__call=function(_,idle,affinity)
    assert(idle.class=='/Script/Angelscript.U_AC_CharacterIdleManager' and idle.valid)
    f.reflected_plays=(f.reflected_plays or 0)+1;return f.playtouch(idle,affinity)
   end})
  end
 end
 return classes[path]
end
local function make_fname(s)return {text=s,ToString=function(self)return self.text end}end
function FName(s)f.name_input_calls=(f.name_input_calls or 0)+1;return make_fname(s)end
f.world=object('World');f.world.world=f.world
f.other_world=object('World');f.other_world.world=f.other_world
f.pawn=object('/Script/Angelscript.A_VR_MainPawn',f.world)
f.pc=object('/Script/Angelscript.A_VR_RoomManager',f.world)
function f.pc:GetPawn()error('VR helper is not the possessed pawn; do not query GetPawn')end
function f.pc:IsLocalController()return self.local_controller~=false end
function f.pc:GetViewTarget()return self.view_target or f.pawn end
function f.pc:SetHapticsByValue(...)f.forbidden=f.forbidden+1;error('indefinite haptic forbidden')end
function f.pc:PlayHapticEffect(effect,hand,scale,loop)
 assert(effect.class=='/Script/Engine.HapticFeedbackEffect_Buffer' and effect.owner==self)
 assert(hand==(f.config.singlehand.hand=='Left' and 0 or 1))
 assert(type(scale)=='number' and scale>0 and scale<=.35 and loop==false)
 assert(effect.SampleRate==320 and #effect.Amplitudes>=4 and #effect.Amplitudes<=19)
 assert(effect.Amplitudes[1]==0 and effect.Amplitudes[#effect.Amplitudes]==0)
 for _,v in ipairs(effect.Amplitudes)do assert(type(v)=='number' and v==math.floor(v) and v>=0 and v<=255)end
 assert(#effect.Amplitudes/effect.SampleRate<=.06)
 f.plays[#f.plays+1]={effect=effect,hand=hand,scale=scale,loop=loop,duration=#effect.Amplitudes/effect.SampleRate}
 if f.play_throw then error('native PlayHapticEffect failed')end
end
f.pc.pawn=object('PlayerAvatar',f.world);f.pc.VRPawn=f.pawn;f.pawn.owner=f.pc
function f.pawn:IsLocallyControlled()error('unpossessed VR helper has no local controller')end
f.pawn.bVRReady=true;f.pawn.bHBlending=false;f.pawn.bOperateDisabled=false
local fields={}
setmetatable(f.pawn,{__index=function(_,key)
 if key:match('^[LR]_MC_Hand$') or key:match('^[LR]_CollisionSphere$')then
  f.read_keys[key]=(f.read_keys[key]or 0)+1
  if f.forbid_other and key:sub(1,1)~=f.forbid_other then error('other hand must not be read')end
  return fields[key]
 end
end})
for _,side in ipairs({'L','R'})do
 local mc=object('MotionController',f.world,f.pawn);mc.tracked=true;mc.position={X=0,Y=0,Z=0}
 function mc:IsTracked()return self.tracked end
 function mc:K2_GetComponentLocation()return self.position end
 local sphere=object('Sphere',f.world,f.pawn);sphere.parent=mc;sphere.radius=12;sphere.collision=3
 sphere.position={X=10,Y=0,Z=0}
 function sphere:GetAttachParent()return self.parent end
 function sphere:GetCollisionEnabled()return self.collision end
 function sphere:GetScaledSphereRadius()return self.radius end
 function sphere:K2_GetComponentLocation()return self.position end
 fields[side..'_MC_Hand']=mc;fields[side..'_CollisionSphere']=sphere
 f[side..'_mc']=mc;f[side..'_sphere']=sphere
end
function f.replace_hand(side,mc,sphere)fields[side..'_MC_Hand']=mc;fields[side..'_CollisionSphere']=sphere end
function f.female(world)
 local actor=object('/Script/Angelscript.A_CharacterFemale',world or f.world);actor.bHidden=false
 local body=object('/Script/Engine.SkeletalMeshComponent',actor.world,actor);body.collision=3;body.overlap=false;body.bone='head';body.blocking=true
 function body:GetCollisionEnabled()return self.collision end
 function body:K2_SphereOverlapComponent(center,radius,bTraceComplex,bShowTrace,bPersistent,point,normal,bone,hit)
  assert(type(center)=='table' and radius==(f.config.singlehand.hand=='Left' and f.L_sphere.radius or f.R_sphere.radius))
  assert(bTraceComplex==false and bShowTrace==false and bPersistent==false)
  local outs={point,normal,bone,hit}
  for i,out in ipairs(outs)do
   assert(type(out)=='table' and getmetatable(out)==nil and next(out)==nil,
    "mutable Out parameter must be an initially empty Lua table; input FName userdata is not an Out container")
   for j=1,i-1 do assert(out~=outs[j],'Out containers must not alias')end
  end
  f.queries[#f.queries+1]={body=self,center=center,radius=radius,point=point,normal=normal,bone=bone,hit=hit}
  if self.throw_query then error('overlap query exception')end
  if self.overlap==true then
   -- Current native implementation leaves these three output refs untouched.
   if self.write_unused_outs then
    local p=self.point or center;point.X=p.X;point.Y=p.Y;point.Z=p.Z
    normal.X=1;normal.Y=0;normal.Z=0;bone[1]=make_fname(self.bone_out or self.bone)
   end
   hit.bBlockingHit=self.blocking
   if not self.no_hit_component then
    hit.Component={Get=function()return self.hit_component or self end}
   end
   if not self.no_hit_bone then hit.BoneName=make_fname(self.bone)end
  end
  return self.overlap
 end
 actor.body=body
 actor.suit=object('/Script/Angelscript.U_AC_Suit',actor.world,actor);actor.suit.MainMesh=body
 actor.BodyParts={body}
 actor.GetMainBodyPart={kind='TrivialObject'};actor.GetSuitCom={kind='TrivialObject'}
 function actor:GetComponentByClass(class)
  if class==StaticFindObject('/Script/Angelscript.U_AC_Suit')then
   f.suit_queries=(f.suit_queries or 0)+1;return self.suit
  end
  assert(class==StaticFindObject('/Script/Angelscript.U_AC_CharacterIdleManager'),'unexpected component lookup')
  f.component_queries=(f.component_queries or 0)+1;return self.idle_component
 end
 return actor
end
f.actor=f.female();f.actors={f.actor}
f.idle=object('/Script/Angelscript.U_AC_CharacterIdleManager',f.world,f.actor)
f.idle.Character=f.actor;f.idle.currentState=1;f.idle.AnimType='Original'
f.idle.data={TouchHeadMontages={object('Montage')},TouchBreastMontages={object('Montage')},TouchuHipMontages={object('Montage')}}
f.actor.idle_component=f.idle;f.idles={f.idle}
function f.playtouch(self,affinity)
 assert(affinity==false,'account affinity reaction forbidden')
 f.reactions[#f.reactions+1]={affinity=affinity,kind=self.AnimType}
 if f.reaction_throw then
  if f.throw_state then self.currentState=f.throw_state end
  if f.throw_anim then self.AnimType=f.throw_anim end
  error('native reaction failed')
 end
 if not f.reaction_noop then self.currentState=3;self.CurrMontage=object('Montage')end
end
f.idle.PlayTouch={kind='TrivialObject'}
function f.existing_idle(owner,world)
 local idle=object('/Script/Angelscript.U_AC_CharacterIdleManager',world or owner:GetWorld(),owner)
 idle.Character=f.actor;idle.currentState=1;idle.AnimType='Original'
 idle.data=f.idle.data;idle.PlayTouch=f.idle.PlayTouch;return idle
end
f.preview=object('/Script/Angelscript.A_PreviewCharacterManager',f.world)
f.preview.Character=f.actor;f.preview.IdleCom=f.idle;f.preview.IsCanTouchCharacter=true;f.preview.Mode=0
f.preview.TouchParts={FName('head'),FName('breast'),FName('hip')};f.previews={f.preview}
function f.preview:TouchCharacter(...)f.forbidden=f.forbidden+1;error('Desktop touch forbidden')end
function f.preview:OnTouchCharacter(...)f.forbidden=f.forbidden+1;error('affinity/role proxy forbidden')end
function FindAllOf(class)
 assert(class=='A_CharacterFemale' or class=='U_AC_CharacterIdleManager','unapproved or Desktop preview scan')
 f.scans[class]=(f.scans[class]or 0)+1
 return class=='A_CharacterFemale' and f.actors or f.idles
end
local lib=StaticFindObject('/Script/Engine.Default__GameplayStatics')
function lib:GetRealTimeSeconds(pawn)assert(pawn==f.pawn);return f.now end
function StaticConstructObject(class,outer,...)
 assert(class==StaticFindObject('/Script/Engine.HapticFeedbackEffect_Buffer') and outer==f.pc)
 local args={...};assert(#args==3 and args[1]==0 and args[2]==0 and args[3]==0)
 f.constructs=f.constructs+1
 if f.construct_fail then return nil end
 local effect=object(class.path,f.world,outer)
 setmetatable(effect,{__index=function(t,k)if k=='SampleRate'then return rawget(t,'rate')elseif k=='Amplitudes'then return rawget(t,'samples')end end,
  __newindex=function(t,k,v)
   if k=='SampleRate'then rawset(t,'rate',f.bad_rate and 319 or v)
   elseif k=='Amplitudes'then
    local values={};for i,n in ipairs(v)do values[i]=n end
    if f.bad_length then table.remove(values)end
    if f.bad_amplitude then values[2]=values[2]+1 end
    rawset(t,'samples',values)
   else rawset(t,k,v)end
  end})
 f.effect=effect;return effect
end
f.config={singlehand={enabled=true,hand='Right'},touch_feedback={enabled=true,
 bone_parts={head=0,breast=1,hip=2}}}
f.ctx={pawn=f.pawn,pc=f.pc,tracking=true,menu_open=false,grip_active=false,
 ui_trigger_hover=false,menu_click_route_ready=false,
 singlehand_suppress_grip=false,in_pov=false,calibrated=false,tracking_ready=false,
 in_h_mode=false,in_dance=false,target_key='targetA'}
f.logs={};function f.log(s)f.logs[#f.logs+1]=s end
return f
'''


def fixture(hand='Right'):
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(FIXTURE)
    f.config.singlehand.hand = hand
    f.forbid_other = 'R' if hand == 'Right' else 'L'
    module = lua.execute(SOURCE.decode('utf-8')).open(f.config, f.log)
    return f, module, lua


def context(f, module, now=0):
    f.now = now
    ctx = module.context(f.ctx)
    assert ctx.touch_ready is True
    return ctx


def contact(f, module, now=0, bone='head'):
    f.actor.body.overlap = True
    f.actor.body.bone = bone
    value = context(f, module, now).touch_sample()
    assert value.contact is True
    return value


def raises(fn):
    try:
        fn()
    except Exception:
        return
    raise AssertionError('unsafe native request was not rejected')


def primary_hand_and_exact_query_contract():
    for hand in ('Right', 'Left'):
        f, module, _ = fixture(hand)
        hit = contact(f, module)
        assert hit.part == 0 and hit.actor.address == f.actor.address
        query = f.queries[1]
        assert query.radius == 12 and query.center.X == 10 and hit.hand_position.X == 0
        own, other = ('R', 'L') if hand == 'Right' else ('L', 'R')
        assert f.read_keys[own+'_MC_Hand'] > 0
        assert f.read_keys[other+'_MC_Hand'] is None and f.read_keys[other+'_CollisionSphere'] is None
        f.actor.body.overlap = False
        miss = context(f, module, 0.04).touch_sample()
        assert miss.contact is False and miss.target_key is None
        assert miss.position.X == 10 and miss.hand_position.X == 0
        f.actor.body.overlap = None
        raises(lambda: context(f, module, 0.08).touch_sample())
    return {'Right_and_Left_use_only_selected_controller_and_sphere': True,
            'unpossessed_owner_linked_VR_helper_works_without_GetPawn_or_IsLocallyControlled': True,
            'actual_scaled_sphere_center_radius_and_three_booleans_four_out_args_checked': True,
            'false_is_explicit_no_contact_and_nil_overlap_is_rejected': True}


def mutable_out_tables_and_hit_bone_source():
    for hand in ('Right', 'Left'):
        f, module, _ = fixture(hand)
        before=f.name_input_calls or 0
        f.actor.body.bone_out='hip';f.actor.body.write_unused_outs=True
        hit=contact(f,module,bone='head')
        assert hit.bone=='head' and hit.part==0
        assert (f.name_input_calls or 0)==before
        first=f.queries[1]
        assert first.bone[1].ToString(first.bone[1])=='hip'
        assert first.hit.BoneName.ToString(first.hit.BoneName)=='head'
        context(f,module,0.04).touch_sample()
        second=f.queries[2]
        # Mutation markers check Lua table independence across calls.
        for field in ('point','normal','bone','hit'):
            first[field]['previous_call_marker']=True
            assert second[field]['previous_call_marker'] is None
        f.actor.body.overlap=False
        miss=context(f,module,0.08).touch_sample()
        assert miss.contact is False
        last=f.queries[3]
        assert last.point.X is None and last.hit.BoneName is None
    return {'four_distinct_initially_empty_Lua_tables_for_mutable_vector_vector_FName_HitResult_Outs':True,
            'query_does_not_construct_input_FName_for_OutBoneName':True,
            'only_HitResult_BoneName_selects_native_body_part_even_if_name_out_disagrees':True,
            'fresh_containers_each_query_prevent_stale_hit_on_false_result':True,
            'Right_and_Left_actual_adapter_exercised':True}


def scan_cache_target_identity_and_ambiguity():
    f, module, lua = fixture()
    contact(f, module)
    for now in (0.1, 0.2, 0.4, 0.8, 0.99):
        context(f, module, now).touch_sample()
    assert f.scans['A_CharacterFemale'] == 1 and f.scans['U_AC_CharacterIdleManager'] == 1
    assert f.scans['A_PreviewCharacterManager'] is None and f.component_queries == 1
    context(f, module, 1.0).touch_sample()
    assert f.scans['A_CharacterFemale'] == 2
    # A cached target's replaced mesh must not be queried until the next scan.
    replacement = f.female()
    replacement.body.owner = f.actor
    replacement.body.overlap = True
    f.actor.body = replacement.body
    f.actor.suit.MainMesh = replacement.body
    assert context(f, module, 1.1).touch_sample().contact is False
    assert context(f, module, 2.0).touch_sample().contact is True
    wrong_world = f.female(f.other_world)
    wrong_world.body.overlap = True
    f.actors = lua.table_from([wrong_world])
    assert context(f, module, 3.0).touch_sample().contact is False
    f, module, lua = fixture()
    second = f.female();second.body.overlap = True
    f.actor.body.overlap = True
    f.actors = lua.table_from([f.actor, second])
    assert context(f, module).touch_sample().contact is False
    f, module, lua = fixture()
    f.previews = lua.table_from([f.preview, f.preview])
    assert contact(f, module).contact is True
    assert f.ctx.touch_haptic(0.2, 0.04) is True
    assert f.scans['A_PreviewCharacterManager'] is None
    f, module, lua = fixture()
    f.actors = lua.table_from([f.female() for _ in range(17)])
    raises(lambda: context(f, module).touch_sample())
    f, module, lua = fixture()
    f.actors = lua.table_from([f.female() for _ in range(16)])
    assert context(f, module).touch_sample().contact is False
    f, module, lua = fixture();f.actor.suit.MainMesh = None;f.actor.BodyParts = lua.table_from([])
    assert context(f, module).touch_sample().contact is False and len(f.queries) == 0
    return {'native_actor_existing_idle_scan_at_most_once_per_second': True,
            'cached_body_replacement_wrong_world_and_ambiguous_contacts_fail_closed': True,
            'sixteen_target_cap_and_haptics_independent_of_Desktop_preview_count': True}


def owner_tracking_menu_and_collision_guards():
    for field, value in [('tracking', False), ('menu_open', True), ('menu_open', None),
                         ('ui_trigger_hover', True), ('ui_trigger_hover', None),
                         ('menu_click_route_ready', True), ('menu_click_route_ready', None),
                         ('grip_active', True), ('singlehand_suppress_grip', True)]:
        f, module, _ = fixture();f.ctx[field] = value
        assert module.context(f.ctx).touch_ready is False, field
        assert len(f.queries) == 0
    for mutate in [lambda f: setattr(f.R_mc, 'tracked', False),
                   lambda f: setattr(f.R_sphere, 'parent', f.L_mc),
                   lambda f: setattr(f.R_sphere, 'collision', 0),
                   lambda f: setattr(f.pc, 'VRPawn', f.actor),
                   lambda f: setattr(f.pc, 'world', f.other_world),
                   lambda f: setattr(f.pc, 'local_controller', False),
                   lambda f: setattr(f.pc, 'view_target', f.actor),
                   lambda f: setattr(f.pawn, 'owner', f.actor),
                   lambda f: setattr(f.pawn, 'bHBlending', True),
                   lambda f: setattr(f.pawn, 'class', '/Script/Engine.Actor')]:
        f, module, _ = fixture();mutate(f)
        assert module.context(f.ctx).touch_ready is False
    f, module, lua = fixture();f.ctx.in_pov = True
    # Native POV with Pawn ViewTarget works even when optional auto-calibration degraded.
    assert module.context(f.ctx).touch_ready is True
    # Foreign ViewTarget in POV without a verified manager/participant is still rejected.
    f.pc.view_target = f.actor
    assert module.context(f.ctx).touch_ready is False
    # Verified native POV ViewTarget (HManager or active participant) is accepted.
    mgr = lua.execute('''
        local f=...
        local m={id=9001,class='/Script/Angelscript.A_VR_HManager',world=f.world,owner=f.pc,alive=true,bInPOV=true}
        function m:IsValid()return self.alive end
        function m:GetAddress()return self.id end
        function m:GetWorld()return self.world end
        function m:GetOwner()return self.owner end
        function m:IsA(c)return c and self.class==c.path end
        return m
    ''', f)
    f.ctx.manager = mgr;f.pc.view_target = mgr
    assert module.context(f.ctx).touch_ready is True
    f.pc.view_target = None;f.ctx.calibrated = True;f.ctx.tracking_ready = True
    assert module.context(f.ctx).touch_ready is True
    f, module, _ = fixture()
    f.missing['/Script/Engine.GameplayStatics:GetRealTimeSeconds'] = True
    assert module.context(f.ctx).touch_ready is False
    f, module, _ = fixture();f.now = float('nan')
    assert module.context(f.ctx).touch_ready is False
    f, module, _ = fixture()
    f.missing['/Script/Angelscript.A_VR_MainPawn'] = True
    assert module.context(f.ctx).touch_ready is False
    for path in ('/Script/Engine.PrimitiveComponent:K2_SphereOverlapComponent',
                 '/Script/Engine.SphereComponent:GetScaledSphereRadius',
                 '/Script/Engine.Actor:GetComponentByClass',
                 '/Script/Angelscript.U_AC_Suit',
                 '/Script/Engine.SkeletalMeshComponent'):
        f, module, _ = fixture();f.missing[path] = True
        raises(lambda: context(f, module).touch_sample())
        assert len(f.queries) == 0 and len(f.plays) == 0
    f, module, _ = fixture();hit = contact(f, module)
    f.R_sphere.parent = f.L_mc
    raises(lambda: f.ctx.touch_haptic(0.2, 0.04))
    raises(lambda: f.ctx.touch_react(hit))
    assert len(f.plays) == 0 and len(f.reactions) == 0
    return {'strict_native_local_owner_world_tracking_and_collision_hierarchy': True,
            'menu_unknown_tracking_grab_blending_or_uncalibrated_POV_reject_context': True,
            'native_clock_reflection_and_current_owner_rechecked_before_outputs': True}


def floating_ui_and_foreign_view_pause_contact_until_clear():
    f, module, lua = fixture()
    feedback = lua.execute((ROOT/'fd_firstperson_stabilizer/Scripts/touch_feedback.lua').read_text(encoding='utf-8')).open(f.config,f.log)
    feedback.tick(context(f,module,0))
    contact(f,module,.04);assert feedback.tick(f.ctx).haptic is True
    queries, pulses = len(f.queries), len(f.plays)
    f.ctx.ui_trigger_hover=True;f.ctx.menu_click_route_ready=True
    assert module.context(f.ctx).touch_ready is False
    feedback.tick(f.ctx)
    assert len(f.queries)==queries and len(f.plays)==pulses and not feedback.readiness().armed
    f.ctx.ui_trigger_hover=False;f.ctx.menu_click_route_ready=False
    feedback.tick(context(f,module,.4))
    assert len(f.plays)==pulses and not feedback.readiness().armed
    f.actor.body.overlap=False;feedback.tick(context(f,module,.45))
    assert feedback.readiness().armed
    f.actor.body.overlap=True;assert feedback.tick(context(f,module,.6)).haptic
    saved_sample=f.ctx.touch_sample;saved_haptic=f.ctx.touch_haptic
    queries,pulses=len(f.queries),len(f.plays);f.pc.view_target=f.actor
    assert module.context(f.ctx).touch_ready is False
    raises(saved_sample);raises(lambda:saved_haptic(.16,.04))
    feedback.tick(f.ctx)
    assert len(f.queries)==queries and len(f.plays)==pulses and not feedback.readiness().armed
    f.pc.view_target=None;context(f,module,1.0)
    f.pawn.world=f.other_world
    result=feedback.tick(f.ctx)
    assert result.query_error and not result.error and feedback.readiness().active
    assert len(f.queries)==queries and len(f.plays)==pulses
    f.pawn.world=f.world;feedback.tick(context(f,module,1.04))
    assert not feedback.readiness().armed and len(f.plays)==pulses
    f.actor.body.overlap=False;feedback.tick(context(f,module,1.08))
    assert feedback.readiness().armed
    return {'actual_adapter_feedback_UI_priority_pause_no_query_or_pulse':True,
            'UI_release_requires_explicit_no_contact_then_new_contact':True,
            'foreign_view_refuses_old_read_and_write_callbacks':True,
            'stale_world_during_read_recovers_only_after_explicit_no_contact':True}


def optional_bone_sphere_center_and_radius_validation():
    for mutate in [lambda f: setattr(f.R_sphere, 'radius', 0),
                   lambda f: setattr(f.R_sphere, 'radius', 25.01),
                   lambda f: setattr(f.R_sphere, 'radius', float('nan')),
                   lambda f: setattr(f.R_sphere.position, 'X', float('inf'))]:
        f, module, _ = fixture();f.actor.body.overlap = True;mutate(f)
        raises(lambda: context(f, module).touch_sample())
        assert len(f.plays) == 0 and len(f.reactions) == 0
    for point in ({'X':24,'Y':0,'Z':0},{'X':10,'Y':float('nan'),'Z':0}):
        f, module, lua=fixture();f.actor.body.overlap=True;f.actor.body.write_unused_outs=True
        f.actor.body.point=lua.table_from(point)
        hit=context(f,module).touch_sample()
        assert hit.contact is True and hit.position.X==f.R_sphere.position.X and hit.position.Y==0
    f, module, _ = fixture()
    hit = contact(f, module, bone='unknownBone')
    assert hit.part is None
    assert f.ctx.touch_react(hit) is False and len(f.reactions) == 0
    f, module, _ = fixture();f.R_sphere.radius = 25
    assert contact(f, module).contact is True
    f, module, lua = fixture();f.config.touch_feedback.bone_parts.head = 3
    raises(lambda: lua.execute(SOURCE.decode('utf-8')).open(f.config, f.log))
    return {'strict_finite_query_sphere_center_and_radius_checks': True,
            'unused_native_surface_outputs_never_used_as_contact_position':True,
            'unknown_bone_can_have_contact_haptics_but_never_guessed_reaction': True}


def native_nonblocking_overlap_without_surface_outputs():
    for hand in ('Right','Left'):
        for bone in ('head','None','',None):
            f,module,lua=fixture(hand)
            feedback=lua.execute((ROOT/'fd_firstperson_stabilizer/Scripts/touch_feedback.lua').read_text(encoding='utf-8')).open(f.config,f.log)
            feedback.tick(context(f,module,0));assert feedback.readiness().armed
            f.actor.body.blocking=False;f.actor.body.overlap=True
            f.actor.body.bone='head' if bone is None else bone;f.actor.body.no_hit_bone=bone is None
            result=feedback.tick(context(f,module,.04))
            assert result.haptic is True and len(f.plays)==1 and f.forbidden==0
            query=f.queries[len(f.queries)]
            assert query.point.X is None and query.normal.X is None and query.bone[1] is None
            sample=f.ctx.touch_sample()
            sphere=f.R_sphere if hand=='Right' else f.L_sphere
            assert sample.contact is True and sample.position.X==sphere.position.X
            if bone!='head':
                assert sample.part is None and sample.bone is None
                assert f.ctx.touch_react(sample) is False
                result=feedback.tick(context(f,module,.35))
                assert result.reaction_attempted is False and len(f.reactions)==0
            f.actor.body.overlap=False
            miss=context(f,module,.4).touch_sample();assert miss.contact is False
    return {'actual_native_shape_three_out_refs_untouched_and_nonblocking_true_overlap_produces_bounded_haptic':True,
            'sample_position_is_validated_sphere_center_not_surface_contact_point':True,
            'None_empty_or_absent_HitResult_bone_allows_haptics_but_no_reaction_or_BoneOut_guess':True,
            'false_overlap_remains_no_contact_on_both_selected_hand_presets':True}


def native_overlap_component_weakref_identity():
    for kind in ('missing','foreign_mesh','foreign_owner','foreign_world','invalid','unreadable'):
        f,module,lua=fixture();f.actor.body.overlap=True
        if kind=='missing':f.actor.body.no_hit_component=True
        elif kind=='foreign_mesh':f.actor.body.hit_component=f.female().body
        elif kind=='foreign_owner':
            f.actor.body.K2_SphereOverlapComponent=lua.eval('''function(original,f)
                return function(self,...)
                    local yes=original(self,...);self.owner=f.pawn;return yes
                end
            end''')(f.actor.body.K2_SphereOverlapComponent,f)
        elif kind=='foreign_world':
            f.actor.body.K2_SphereOverlapComponent=lua.eval('''function(original,f)
                return function(self,...)
                    local yes=original(self,...);self.world=f.other_world;return yes
                end
            end''')(f.actor.body.K2_SphereOverlapComponent,f)
        elif kind=='invalid':
            invalid=f.female().body;invalid.valid=False;f.actor.body.hit_component=invalid
        else:
            f.actor.body.K2_SphereOverlapComponent=lua.eval('''function(original)
                return function(self,center,radius,a,b,c,point,normal,bone,hit)
                    local yes=original(self,center,radius,a,b,c,point,normal,bone,hit)
                    hit.Component={Get=function()error('stale weak component')end};return yes
                end
            end''')(f.actor.body.K2_SphereOverlapComponent)
        raises(lambda:context(f,module).touch_sample())
        assert len(f.plays)==0 and len(f.reactions)==0,kind
    f,module,lua=fixture()
    feedback=lua.execute((ROOT/'fd_firstperson_stabilizer/Scripts/touch_feedback.lua').read_text(encoding='utf-8')).open(f.config,f.log)
    feedback.tick(context(f,module,0));assert feedback.readiness().armed
    f.actor.body.overlap=True;f.actor.body.no_hit_component=True
    result=feedback.tick(context(f,module,.04))
    assert result.query_error is not None and result.error is None
    assert not feedback.readiness().armed and len(f.plays)==0
    f.actor.body.no_hit_component=False
    result=feedback.tick(context(f,module,.08))
    assert result.error is None and not result.haptic
    f.actor.body.overlap=False;feedback.tick(context(f,module,.12))
    assert feedback.readiness().armed
    f.actor.body.overlap=True;result=feedback.tick(context(f,module,.16))
    assert result.haptic is True and len(f.plays)==1
    return {'OutHit_Component_uses_documented_FWeakObjectPtr_Get_with_actual_body_receiver_match':True,
            'missing_foreign_invalid_unreadable_or_changed_owner_world_is_rejected_without_outputs':True,
            'weak_reference_query_failure_retries_reads_and_requires_no_contact_before_haptic_recovery':True}


def bounded_touch_diagnostics():
    gates=[('tracking',False,'HMD tracking unavailable'),('menu_open',True,'menu open or state unknown'),
           ('ui_trigger_hover',True,'selected hand UI hover active or unknown'),
           ('menu_click_route_ready',True,'UI click route active or unknown'),
           ('grip_active',True,'view Grip adjustment active'),
           ('singlehand_suppress_grip',True,'selected Trigger gesture active')]
    for field,value,reason in gates:
        f,module,lua=fixture();lua.execute('os.clock=function()return diagnostic_time end')
        lua.globals().diagnostic_time=0;f.ctx[field]=value
        assert module.context(f.ctx).touch_ready is False
        assert len(f.logs)==1 and reason in f.logs[1]
        for _ in range(100):module.context(f.ctx)
        assert len(f.logs)==1 and len(f.queries)==0 and len(f.plays)==0
        f.ctx[field]=False if field not in ('tracking',) else True
        for _ in range(100):module.context(f.ctx)
        assert len(f.logs)==1
        lua.globals().diagnostic_time=1
        assert module.context(f.ctx).touch_ready is True and len(f.logs)==2
    for mutate,reason in [(lambda f:setattr(f.R_mc,'tracked',False),'selected hand tracking unavailable'),
                          (lambda f:setattr(f.pawn,'bHBlending',True),'native H blend active or unknown')]:
        f,module,_=fixture();mutate(f);module.context(f.ctx)
        assert reason in f.logs[1]
    f,module,lua=fixture();f.actors=lua.table_from([])
    context(f,module,0).touch_sample()
    target_logs=lambda:[v for _,v in f.logs.items() if 'target scan:' in v]
    assert len(target_logs())==1 and 'eligible body meshes=0' in target_logs()[0]
    for now in (.1,.3,.8):context(f,module,now).touch_sample()
    assert len(target_logs())==1
    f.actors=lua.table_from([f.actor]);context(f,module,1).touch_sample()
    assert len(target_logs())==2 and 'eligible body meshes=1' in target_logs()[1]
    context(f,module,2).touch_sample();assert len(target_logs())==2
    for _ in range(5):assert f.ctx.touch_haptic(.16,.04) is True
    pulses=[v for _,v in f.logs.items() if 'finite haptic dispatched:' in v]
    assert len(pulses)==1 and 'Right' in pulses[0] and 'unverified' in pulses[0]
    for mutation,field in [(lambda f:setattr(f.actor,'bHidden',True),'hidden=1'),
                           (lambda f:setattr(f.actor,'bHidden',None),'hidden_unknown=1'),
                           (lambda f:setattr(f.actor.body,'collision',0),'collision_disabled=1')]:
        f,module,lua=fixture();mutation(f);context(f,module,0).touch_sample()
        messages=[v for _,v in f.logs.items() if 'query candidates:' in v]
        assert len(messages)==1 and 'cached=1 queried=0' in messages[0] and field in messages[0]
        assert len(f.queries)==0 and len(f.plays)==0
    return {'specific_context_block_reasons_deduplicated_and_at_most_once_per_second':True,
            'zero_vs_nonzero_target_scan_counts_only_on_change':True,
            'first_native_finite_haptic_dispatch_per_lifecycle_logged_without_claiming_hardware_response':True,
            'diagnostic_clock_is_independent_of_native_touch_time_and_has_no_input_side_effect':True,
            'discovered_body_vs_hidden_unknown_hidden_or_collision_disabled_query_counts_distinguished':True}


def finite_native_haptic_buffer_and_failures():
    for hand in ('Right', 'Left'):
        f, module, _ = fixture(hand);contact(f, module)
        assert f.ctx.touch_haptic(0.35, 0.06) is True
        assert f.plays[1].loop is False and f.plays[1].duration <= 0.06
        assert f.effect.SampleRate == 320 and len(f.effect.Amplitudes) == 19
        assert f.ctx.touch_haptic(0.16, 0.06) is True and f.constructs == 1
        assert f.ctx.touch_haptic(0.16, 0.015) is True and f.constructs == 2
        assert len(f.effect.Amplitudes) == 4 and f.forbidden == 0
    for amplitude, duration in [(0.351, 0.04), (0.2, 0.061), (0.2, 0.014),
                                (float('nan'), 0.04), (0.2, float('inf')), (0, 0.04)]:
        f, module, _ = fixture();contact(f, module)
        raises(lambda: f.ctx.touch_haptic(amplitude, duration))
        assert len(f.plays) == 0 and f.forbidden == 0
    for failure in ('bad_rate', 'bad_length', 'bad_amplitude', 'construct_fail'):
        f, module, _ = fixture();contact(f, module);f[failure] = True
        raises(lambda: f.ctx.touch_haptic(0.2, 0.04))
        assert len(f.plays) == 0 and f.forbidden == 0, failure
    f, module, _ = fixture();contact(f, module)
    f.missing['/Script/Engine.PlayerController:PlayHapticEffect'] = True
    raises(lambda: f.ctx.touch_haptic(0.2, 0.04))
    assert len(f.plays) == 0 and f.forbidden == 0
    f, module, _ = fixture();contact(f, module)
    f.missing['/Script/Engine.HapticFeedbackEffect_Buffer'] = True
    raises(lambda: f.ctx.touch_haptic(0.2, 0.04))
    assert len(f.plays) == 0 and f.constructs == 0
    for mutate in [lambda effect: setattr(effect, 'SampleRate', 319),
                   lambda effect: effect.Amplitudes.__setitem__(2, effect.Amplitudes[2]+1),
                   lambda effect: effect.Amplitudes.__setitem__(len(effect.Amplitudes), None)]:
        f, module, _ = fixture();contact(f, module)
        assert f.ctx.touch_haptic(0.2, 0.04) is True
        mutate(f.effect)
        raises(lambda: f.ctx.touch_haptic(0.2, 0.04))
        assert len(f.plays) == 1 and f.constructs == 1 and f.forbidden == 0
    return {'finite_320_hz_native_buffer_byte_envelope_loop_false_scale_and_duration_bounds': True,
            'native_buffer_reused_only_for_same_sample_count': True,
            'buffer_readback_or_constructor_failures_never_fall_back_to_indefinite_haptics': True,
            'cached_buffer_external_rate_length_or_envelope_mutation_rejected_before_replay': True}


def native_reaction_permissions_and_exact_parts():
    for bone, part, kind in [('head', 0, 'Head'), ('breast', 1, 'Breast'), ('hip', 2, 'Hip')]:
        f, module, _ = fixture();hit = contact(f, module, bone=bone)
        assert hit.part == part and f.ctx.touch_react(hit) is True
        assert len(f.reactions) == 1 and f.reactions[1].kind == kind
        assert f.reactions[1].affinity is False and f.idle.currentState == 3
        assert f.idle.AnimType == kind  # Native state-3 completion owns restoration.
        assert f.forbidden == 0
    for mutate in [lambda f: setattr(f.idle, 'Character', f.female()),
                   lambda f: setattr(f.idle, 'currentState', 2),
                   lambda f: setattr(f.ctx, 'in_h_mode', True),
                   lambda f: setattr(f.ctx, 'in_h_mode', None),
                   lambda f: setattr(f.ctx, 'in_dance', True),
                   lambda f: setattr(f.pawn, 'bOperateDisabled', True)]:
        f, module, _ = fixture();hit = contact(f, module);mutate(f)
        assert f.ctx.touch_react(hit) is False
        assert len(f.reactions) == 0 and f.idle.AnimType == 'Original'
    f, module, lua = fixture();f.ctx.in_pov = True;f.ctx.calibrated = True;f.ctx.tracking_ready = True
    hit = contact(f, module);assert f.ctx.touch_react(hit) is False
    f, module, lua = fixture();hit = contact(f, module)
    f.preview.TouchParts = lua.table_from([lua.globals().FName('other')])
    f.preview.IsCanTouchCharacter=False;f.preview.Mode=9;f.preview.Character=f.female()
    assert f.ctx.touch_react(hit) is True and len(f.reactions) == 1
    for bone, field in [('head', 'TouchHeadMontages'), ('breast', 'TouchBreastMontages'), ('hip', 'TouchuHipMontages')]:
        f, module, lua = fixture();hit = contact(f, module, bone=bone)
        f.idle.data[field] = lua.table_from([])
        assert f.ctx.touch_react(hit) is False and len(f.reactions) == 0
    f, module, _ = fixture();hit = contact(f, module)
    module.reset()
    raises(lambda: f.ctx.touch_haptic(0.2, 0.04))
    assert f.ctx.touch_react(hit) is False
    return {'only_existing_idle_PlayTouch_false_after_identity_state_data_and_bone_checks': True,
            'nonidle_H_POV_dance_disabled_mismatched_characters_or_empty_montages_reject': True,
            'exact_Head_Breast_Hip_categories_without_Desktop_preview_flags_or_TouchParts': True,
            'reset_invalidates_old_tokens_without_native_cleanup_or_account_calls': True}


def reaction_fresh_contact_world_and_name_equivalence():
    for mutate in [lambda f, hit: setattr(f.actor, 'world', f.other_world),
                   lambda f, hit: setattr(f.actor.body, 'world', f.other_world),
                   lambda f, hit: setattr(f.actor, 'bHidden', True),
                   lambda f, hit: setattr(f.actor.body, 'overlap', False),
                   lambda f, hit: setattr(f.actor.body, 'bone', 'breast'),
                   lambda f, hit: setattr(hit, 'part', 2),
                   lambda f, hit: setattr(hit, 'target_key', 'stale-target-key')]:
        f, module, _ = fixture();hit = contact(f, module);mutate(f, hit)
        assert f.ctx.touch_react(hit) is False
        assert len(f.reactions) == 0 and f.idle.AnimType == 'Original'
    f, module, _ = fixture();hit = contact(f, module, bone='HEAD')
    assert hit.part == 0
    f.actor.body.bone = 'Head'
    before = len(f.queries)
    assert f.ctx.touch_react(hit) is True and len(f.queries) == before+1
    assert f.reactions[1].kind == 'Head' and f.forbidden == 0
    return {'native_reaction_requeries_contact_and_rejects_stale_world_hidden_part_target_or_bone': True,
            'FName_case_equivalence_preserves_exact_native_bone_categories': True,
            'all_new_rejections_happen_before_any_animation_state_write': True}


def native_reaction_failure_restores_only_owned_anim_type():
    f, module, _ = fixture();hit = contact(f, module);f.reaction_noop = True
    assert f.ctx.touch_react(hit) is False
    assert f.idle.AnimType == 'Original' and f.idle.currentState == 1
    f, module, _ = fixture();hit = contact(f, module);f.reaction_throw = True
    assert f.ctx.touch_react(hit) is False
    assert f.idle.AnimType == 'Original' and f.idle.currentState == 1
    f, module, _ = fixture();hit = contact(f, module)
    f.reaction_throw = True;f.throw_state = 3
    assert f.ctx.touch_react(hit) is False
    assert f.idle.currentState == 3 and f.idle.AnimType == 'Head'
    f, module, _ = fixture();hit = contact(f, module)
    f.reaction_throw = True;f.throw_anim = 'ExternalOwner'
    assert f.ctx.touch_react(hit) is False
    assert f.idle.currentState == 1 and f.idle.AnimType == 'ExternalOwner'
    return {'failed_native_reaction_restores_AnimType_only_while_state_one_and_written_value_owned': True,
            'never_force_restores_idle_state_or_overwrites_external_animation_owner': True}


def main_mesh_native_component_routes_and_guards():
    f, module, _ = fixture();hit = contact(f, module)
    assert hit.body.address == f.actor.suit.MainMesh.address
    assert f.queries[1].body.address == f.actor.suit.MainMesh.address
    assert f.ctx.touch_react(hit) is True and f.reflected_plays == 1
    for mutate in [lambda f: setattr(f.actor.suit, 'class', '/Script/Engine.Actor'),
                   lambda f: setattr(f.actor.suit, 'owner', f.pawn),
                   lambda f: setattr(f.actor.suit, 'world', f.other_world),
                   lambda f: setattr(f.actor.body, 'class', '/Script/Engine.Actor'),
                   lambda f: setattr(f.actor.body, 'owner', f.pawn),
                   lambda f: setattr(f.actor.body, 'world', f.other_world)]:
        f, module, _ = fixture();f.actor.body.overlap = True;mutate(f)
        assert context(f, module).touch_sample().contact is False and len(f.queries) == 0
    for route in ('no_suit', 'nil_MainMesh', 'invalid_MainMesh'):
        f, module, _ = fixture()
        if route == 'no_suit':f.actor.suit = None
        elif route == 'nil_MainMesh':f.actor.suit.MainMesh = None
        else:
            bad = f.female().body;bad.valid = False;f.actor.suit.MainMesh = bad
        hit = contact(f, module)
        assert hit.body.address == f.actor.BodyParts[1].address, route
    f, module, lua = fixture();f.actor.suit.MainMesh = None
    bad = f.female().body;bad.owner = f.pawn
    f.actor.BodyParts = lua.table_from([bad, f.actor.body]);f.actor.body.overlap = True
    assert context(f, module).touch_sample().contact is False and len(f.queries) == 0
    return {'native_U_AC_Suit_MainMesh_and_exact_mesh_class_owner_world_checked': True,
            'BodyParts_first_item_fallback_only_for_absent_suit_or_invalid_MainMesh': True,
            'valid_foreign_suit_or_mesh_refused_without_arbitrary_mesh_selection': True,
            'nonreflected_GetMainBodyPart_GetSuitCom_and_instance_PlayTouch_never_called': True}


def unavailable_reflected_reaction_preserves_finite_haptics():
    for failure in ('missing', 'noncallable', 'native_throw'):
        f, module, _ = fixture()
        if failure == 'missing':f.missing['/Script/Angelscript.U_AC_CharacterIdleManager:PlayTouch'] = True
        elif failure == 'noncallable':f.uncallable_play = True
        else:f.reaction_throw = True
        hit = contact(f, module)
        assert f.ctx.touch_haptic(0.2, 0.04) is True
        assert f.ctx.touch_react(hit) is False
        assert f.idle.currentState == 1 and f.idle.AnimType == 'Original'
        assert len(f.reactions) == (1 if failure == 'native_throw' else 0)
        assert f.ctx.touch_haptic(0.16, 0.04) is True and len(f.plays) == 2
        assert f.forbidden == 0 and f.constructs == 1
    return {'missing_or_noncallable_reflected_PlayTouch_returns_false_without_native_helper_fallback': True,
            'native_call_failure_only_restores_owned_AnimType_in_state_one': True,
            'finite_contact_haptics_continue_after_reaction_unavailability_or_failure': True}


def existing_idle_component_routes_and_stale_identity():
    # A manager-owned component can serve the target without Desktop preview
    # identity/permission fields. Its ownership must still be a valid local Actor.
    f, module, _ = fixture()
    f.actor.idle_component = None;f.idle.owner = f.preview
    f.preview.Character = f.female();f.preview.IsCanTouchCharacter = False
    hit = contact(f, module)
    assert f.ctx.touch_react(hit) is True and len(f.reactions) == 1
    assert f.constructs == 0 and f.forbidden == 0
    f, module, lua = fixture()
    f.actor.idle_component = None;f.idles = lua.table_from([])
    hit = contact(f, module)
    assert f.ctx.touch_haptic(0.2, 0.04) is True
    assert f.ctx.touch_react(hit) is False and len(f.reactions) == 0
    # A component added elsewhere is discovered only at the next one-second
    # scan; this adapter never constructs one to make a reaction reachable.
    f.idles = lua.table_from([f.idle]);f.actor.idle_component = f.idle
    assert context(f, module, 0.5).touch_react(hit) is False
    assert context(f, module, 1.0).touch_react(hit) is True
    assert f.scans['U_AC_CharacterIdleManager'] == 2 and f.constructs == 1
    f, module, lua = fixture()
    other = f.existing_idle(f.preview)
    third = f.existing_idle(f.preview)
    f.idles = lua.table_from([f.idle, other, third])
    hit = contact(f, module)
    assert f.ctx.touch_haptic(0.2, 0.04) is True
    assert f.ctx.touch_react(hit) is False and len(f.reactions) == 0
    f, module, _ = fixture();hit = contact(f, module)
    replacement = f.existing_idle(f.actor)
    f.actor.idle_component = replacement
    assert f.ctx.touch_react(hit) is False and len(f.reactions) == 0
    for mutate in [lambda f: setattr(f.idle, 'valid', False),
                   lambda f: setattr(f.idle, 'owner', f.preview),
                   lambda f: setattr(f.idle, 'world', f.other_world),
                   lambda f: setattr(f.idle.owner, 'world', f.other_world),
                   lambda f: setattr(f.idle, 'owner', f.world),
                   lambda f: setattr(f.idle, 'data', None)]:
        f, module, _ = fixture();hit = contact(f, module);mutate(f)
        assert f.ctx.touch_react(hit) is False
        assert len(f.reactions) == 0 and f.idle.AnimType == 'Original'
    f, module, _ = fixture()
    f.idle.world = f.other_world
    hit = contact(f, module)
    assert f.ctx.touch_haptic(0.2, 0.04) is True and f.ctx.touch_react(hit) is False
    f, module, _ = fixture()
    f.missing['/Script/Angelscript.U_AC_CharacterIdleManager'] = True
    hit = contact(f, module)
    assert f.ctx.touch_haptic(0.2, 0.04) is True and f.ctx.touch_react(hit) is False
    return {'actor_owned_and_manager_owned_existing_idle_routes_conditionally_reachable': True,
            'missing_or_ambiguous_idle_preserves_haptics_without_creating_components': True,
            'three_matching_components_keep_ambiguity_sentinel_rejected': True,
            'existing_component_discovery_is_cached_one_second_and_revalidates_identity_owner_world': True,
            'stale_replaced_invalid_foreign_world_or_empty_data_idle_never_reacts': True}


def shipped_configuration_exact_native_bones():
    config_text = (ROOT / 'fd_firstperson_stabilizer/Scripts/config.lua').read_text(encoding='utf-8')
    for bone, part, kind in [('Head', 0, 'Head'), ('R_Breast', 1, 'Breast'), ('pelvis', 2, 'Hip')]:
        f, _, lua = fixture()
        f.config = lua.execute(config_text)
        module = lua.execute(SOURCE.decode('utf-8')).open(f.config, f.log)
        hit = contact(f, module, bone=bone)
        assert hit.part == part and f.ctx.touch_react(hit) is True
        assert f.reactions[1].kind == kind and f.constructs == 0 and f.forbidden == 0
    return {'actual_current_config_exact_Head_Breast_Hip_maps_work_with_existing_idle_data': True,
            'read_only_component_lookup_does_not_create_or_enable_role_or_preview_flags': True}


def run():
    cases = []
    for name, check in [
            ('selected_hand_exact_overlap_query', primary_hand_and_exact_query_contract),
            ('mutable_out_tables_and_hit_bone_source', mutable_out_tables_and_hit_bone_source),
            ('scan_cache_target_identity_ambiguity', scan_cache_target_identity_and_ambiguity),
            ('local_owner_tracking_menu_collision_guards', owner_tracking_menu_and_collision_guards),
            ('floating_ui_foreign_view_contact_pause', floating_ui_and_foreign_view_pause_contact_until_clear),
            ('optional_bone_sphere_center_radius_validation', optional_bone_sphere_center_and_radius_validation),
            ('native_nonblocking_overlap_no_surface_outputs',native_nonblocking_overlap_without_surface_outputs),
            ('native_overlap_component_weakref_identity',native_overlap_component_weakref_identity),
            ('bounded_touch_context_target_dispatch_diagnostics',bounded_touch_diagnostics),
            ('finite_native_haptic_buffer_failure', finite_native_haptic_buffer_and_failures),
            ('native_reaction_permission_part_contract', native_reaction_permissions_and_exact_parts),
            ('native_reaction_fresh_contact_world_name', reaction_fresh_contact_world_and_name_equivalence),
            ('native_main_mesh_component_routes_identity', main_mesh_native_component_routes_and_guards),
            ('unavailable_reflected_reaction_preserves_haptics', unavailable_reflected_reaction_preserves_finite_haptics),
            ('existing_idle_discovery_routes_stale_identity', existing_idle_component_routes_and_stale_identity),
            ('shipped_configuration_exact_native_bones', shipped_configuration_exact_native_bones),
            ('native_reaction_failure_CAS_restore', native_reaction_failure_restores_only_owned_anim_type)]:
        try:
            cases.append({'name': name, 'passed': True, 'details': check()})
        except Exception as exc:
            cases.append({'name': name, 'passed': False, 'error': str(exc), 'traceback': traceback.format_exc()})
    unchanged = SOURCE_PATH.read_bytes() == SOURCE
    result = {
        'scope': 'actual touch_adapter.lua via Lupa with strict native-class/world/selected-hand collision and finite haptic/reaction mocks',
        'passed': all(case['passed'] for case in cases) and unchanged,
        'cases': cases,
        'source_sha256': {'touch_adapter.lua': hashlib.sha256(SOURCE).hexdigest()},
        'source_unchanged_during_verification': unchanged,
        'limits': 'Fixtures verify argument shape, reflected readback and guard logic only; no real SphereOverlap out marshalling, engine physics, buffer dispatch, body-part skeleton data, PlayTouch execution or headset comfort was tested.'}
    (ROOT / 'touch-adapter-verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    run()
