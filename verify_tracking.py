"""Offline actual-Lua transactions; no UE process, installation, or XR hardware."""
import hashlib
import json
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SCRIPT=ROOT/'fd_firstperson_stabilizer/Scripts/tracking.lua'
SOURCE=SCRIPT.read_bytes()
L=LuaRuntime(unpack_returned_tuples=True)
MODULE=L.execute(SOURCE.decode('utf-8'))
FIXTURE=r'''
local f={calls={},logs={},counter=0,fail_on=nil,fail_after=false,reflection=true,socket_reflection=true}
local function object(name,owner,world)
 f.counter=f.counter+1
 local o={name=name,owner=owner,world=world,address=f.counter,valid=true}
 function o:IsValid() return self.valid end
 function o:GetAddress() return self.address end
 function o:GetOwner() return self.owner end
 function o:GetWorld() return self.world end
 function o:GetAttachParent() return self.parent end
 o.socket='None'
 function o:GetAttachSocketName() return {ToString=function()return self.socket end}end
 o.bAbsoluteLocation=false;o.bAbsoluteRotation=false;o.bAbsoluteScale=false
 return o
end
local world=object('world');world.world=world
local pawn=object('pawn',nil,world)
local origin=object('origin',pawn,world)
local scene=object('scene',pawn,world);scene.parent=origin
local reflection=object('AttachFunction')
f.world=world;f.pawn=pawn;f.origin=origin;f.scene=scene
f.names={'L_MC_Hand','R_MC_Hand','L_MC_Aim','R_MC_Aim'}
f.components={}
for i,name in ipairs(f.names) do
 local o=object(name,pawn,world);o.parent=origin
 o.pose={X=i*10,Y=-i,Z=150+i}
 function o:K2_AttachToComponent(parent,socket,lr,rr,sr,weld)
  assert(socket=='None' and lr==0 and rr==0 and sr==0 and weld==false,'not full KeepRelative attachment')
  f.calls[#f.calls+1]={component=self,target=parent,pose={X=self.pose.X,Y=self.pose.Y,Z=self.pose.Z}}
  if f.fail_on==#f.calls then
   if f.fail_after then self.parent=parent end
   return false
  end
  self.parent=parent;self.socket=socket;return true
 end
 pawn[name]=o;f.components[i]=o
end
f.ctx={key='worldA:pc:pawn:scene',pawn=pawn,scene=scene,in_pov=true,calibrated=true}
function FName(value) return value end
function StaticFindObject(path)
 if path=='/Script/Engine.SceneComponent:GetAttachSocketName'then
  if f.socket_reflection then return reflection end
  return nil
 end
 assert(path=='/Script/Engine.SceneComponent:K2_AttachToComponent','wrong reflection path')
 if f.reflection then return reflection end
 return nil
end
f.options={controls={tracking_reparent=true}}
f.new_object=object
return f
'''

def fixture():
    f=L.execute(FIXTURE)
    mod=MODULE.open(f.options,lambda text:f.logs.__setitem__(len(f.logs)+1,text))
    return f,mod

def same(a,b):return a.GetAddress(a)==b.GetAddress(b)
def parent_is(f,parent):
    return all(same(f.components[i].parent,parent) for i in range(1,5))
def assert_calls(f,n):assert len(f.calls)==n,(len(f.calls),n)

cases=[]
def case(name,fn):
    try:cases.append({'name':name,'passed':True,'details':fn()})
    except Exception as exc:cases.append({'name':name,'passed':False,'error':str(exc)})

def enter_exit_fresh_pose():
    f,m=fixture();originals=[f.components[i].address for i in range(1,5)]
    m.tick(f.ctx);assert_calls(f,4);assert parent_is(f,f.scene)
    for i in range(1,5):f.components[i].pose.X+=100;f.components[i].pose.Z+=5
    for _ in range(20):m.tick(f.ctx)
    assert_calls(f,4)
    f.ctx.in_pov=False;m.tick(f.ctx)
    assert_calls(f,8);assert parent_is(f,f.origin)
    assert [f.components[i].address for i in range(1,5)]==originals
    for i in range(1,5):assert f.components[i].pose.X==i*10+100 and f.components[i].pose.Z==155+i
    return {'original_components_reused':True,'pose_not_replayed_on_exit':True,'20_active_frames_no_extra_attachment':True,'all_attach_flags_KeepRelative':True}

def scope_calibration():
    f,m=fixture();f.ctx.calibrated=False;m.tick(f.ctx);assert_calls(f,0)
    f.ctx.calibrated=True;f.ctx.in_pov=False;m.tick(f.ctx);assert_calls(f,0)
    f.ctx.in_pov=True;f.options.controls.tracking_reparent=False;m.tick(f.ctx);assert_calls(f,0)
    f.options.controls.tracking_reparent=True;m.tick(f.ctx);assert_calls(f,4)
    m.tick(None);assert_calls(f,4);assert parent_is(f,f.scene)
    return {'calibration_required':True,'pov_required':True,'explicit_config_required':True,'nil_context_does_not_guess_exit':True}

def preflight():
    for mutate in [lambda f:setattr(f.components[3],'parent',f.scene),lambda f:setattr(f.components[3],'bAbsoluteRotation',True),
                   lambda f:setattr(f.components[3],'valid',False),lambda f:setattr(f.components[3],'owner',f.world),
                   lambda f:setattr(f.scene,'bAbsoluteLocation',True),lambda f:setattr(f,'reflection',False),
                   lambda f:f.pawn.__setitem__('R_MC_Aim',f.components[1])]:
        f,m=fixture();mutate(f);m.tick(f.ctx);assert_calls(f,0)
    return {'invalid_sibling_parent_absolute_owner_gc_reflection_or_duplicate_identity_before_first_write':True}

def atomic_rollback():
    for fail_after in (False,True):
        f,m=fixture();f.fail_on=3;f.fail_after=fail_after;m.tick(f.ctx)
        assert parent_is(f,f.origin)
        assert_calls(f,6 if fail_after else 5)
        calls=len(f.calls);m.tick(f.ctx);assert_calls(f,calls)
        f.ctx.in_pov=False;m.tick(f.ctx);assert parent_is(f,f.origin)
        f.ctx.in_pov=True;f.fail_on=None;m.tick(f.ctx);assert parent_is(f,f.scene)
    return {'failed_third_attachment_rolled_back_first_two':True,'false_return_after_side_effect_also_rolled_back':True,'failed_session_not_retried_each_frame':True,'exit_rearms_retry':True}

def external_reparent():
    f,m=fixture();m.tick(f.ctx)
    external=f.new_object('external',f.pawn,f.world)
    f.components[2].parent=external
    m.tick(f.ctx);assert_calls(f,4);assert same(f.components[2].parent,external)
    f.ctx.in_pov=False;m.tick(f.ctx);assert_calls(f,7)
    assert same(f.components[2].parent,external)
    for i in (1,3,4):assert same(f.components[i].parent,f.origin)
    return {'external_parent_not_stolen_during_pov_or_exit':True,'remaining_three_restored':True}

def reset_gc():
    f,m=fixture();m.tick(f.ctx)
    f.components[4].valid=False;m.reset(f.ctx);assert_calls(f,7)
    for i in (1,2,3):assert same(f.components[i].parent,f.origin)
    f,m=fixture();m.tick(f.ctx);f.world.valid=False;m.reset(f.ctx);assert_calls(f,4)
    return {'invalid_component_skipped_other_three_restored':True,'invalid_world_no_pointer_mutation':True}

def replace_same_world():
    f,m=fixture();m.tick(f.ctx)
    scene2=f.new_object('new_scene',f.pawn,f.world);scene2.parent=f.origin
    f.ctx.key='worldA:pc:pawn:scene2';f.ctx.scene=scene2;f.ctx.calibrated=False
    m.tick(f.ctx);assert_calls(f,8);assert parent_is(f,f.origin)
    f.ctx.calibrated=True;m.tick(f.ctx);assert_calls(f,12);assert parent_is(f,scene2)
    return {'old_live_same_world_components_cleaned_before_new_binding':True,'new_binding_waits_for_calibration':True}

def cross_world():
    f,m=fixture();m.tick(f.ctx)
    world2=f.new_object('world2',None,None);world2.world=world2
    pawn2=f.new_object('pawn2',None,world2);scene2=f.new_object('scene2',pawn2,world2)
    f.ctx.key='worldB:pc2:pawn2:scene2';f.ctx.pawn=pawn2;f.ctx.scene=scene2;f.ctx.calibrated=False
    m.tick(f.ctx);assert_calls(f,4)
    return {'old_tracking_not_restored_or_applied_across_world_replacement':True}

def old_owner_changed():
    f,m=fixture();m.tick(f.ctx)
    f.components[2].owner=f.world;f.ctx.in_pov=False;m.tick(f.ctx)
    assert_calls(f,7);assert same(f.components[2].parent,f.scene)
    return {'component_no_longer_owned_by_original_pawn_not_mutated':True}

def unreadable_replacement_world():
    f,m=fixture();m.tick(f.ctx)
    pawn2=f.new_object('pawn2',None,f.world)
    pawn2.GetWorld=L.eval("function(self) error('stale world lookup') end")
    f.ctx.key='worldA:pc:pawn2:scene';f.ctx.pawn=pawn2;f.ctx.calibrated=False
    m.tick(f.ctx);assert_calls(f,4)
    f,m=fixture();m.tick(f.ctx)
    f.ctx.key='missing-pawn';f.ctx.pawn.valid=False;f.ctx.calibrated=False
    m.tick(f.ctx);assert_calls(f,4)
    return {'stale_or_invalid_current_pawn_world_discarded_without_exception_or_mutation':True}

def ready_contract():
    f,m=fixture();assert m.ready(f.ctx)==False and m.ready(None)==False
    m.tick(f.ctx);assert m.ready(f.ctx)==True
    for _ in range(20):assert m.ready(f.ctx)==True
    assert_calls(f,4)
    for mutate in [lambda f:setattr(f.ctx,'key','other-binding'),lambda f:setattr(f.ctx,'calibrated',False),
                   lambda f:setattr(f.ctx,'in_pov',False),lambda f:setattr(f.options.controls,'tracking_reparent',False),
                   lambda f:setattr(f.components[3],'parent',f.origin),lambda f:setattr(f.components[3],'valid',False),
                   lambda f:setattr(f.components[3],'owner',f.world),lambda f:setattr(f.components[3],'bAbsoluteScale',True),
                   lambda f:setattr(f.scene,'bAbsoluteLocation',True),lambda f:setattr(f.world,'valid',False),
                   lambda f:setattr(f.pawn,'world',f.new_object('different-world')),
                   lambda f:f.pawn.__setitem__('R_MC_Hand',f.new_object('replacement-hand',f.pawn,f.world))]:
        f,m=fixture();m.tick(f.ctx);mutate(f)
        assert m.ready(f.ctx)==False;assert_calls(f,4)
    f,m=fixture();f.fail_on=3;m.tick(f.ctx);assert m.ready(f.ctx)==False
    f,m=fixture();m.tick(f.ctx);f.pawn.GetWorld=L.eval("function(self) error('stale lookup') end")
    assert m.ready(f.ctx)==False;assert_calls(f,4)
    f,m=fixture();m.tick(f.ctx);f.ctx.in_pov=False;m.tick(f.ctx)
    assert m.ready(f.ctx)==False
    return {'only_complete_calibrated_matching_binding_ready':True,'four_original_live_owner_world_parent_flags_checked':True,
            'blocked_failed_transaction_not_ready':True,'replacement_component_not_ready':True,
            'stale_pointer_method_failure_returns_false':True,'read_only_no_attachment_or_pose_writes':True}

def map_reset_contract():
    f,m=fixture();m.tick(f.ctx);m.reset();assert_calls(f,4);assert m.ready(f.ctx)==False
    f,m=fixture();m.tick(f.ctx);m.discard();assert_calls(f,4);assert m.ready(f.ctx)==False
    f,m=fixture();m.tick(f.ctx)
    world2=f.new_object('new-world');pawn2=f.new_object('new-pawn',None,world2)
    m.reset(L.table_from({'pawn':pawn2}));assert_calls(f,4);assert m.ready(f.ctx)==False
    f,m=fixture();m.tick(f.ctx);m.reset(f.ctx);assert_calls(f,8);assert parent_is(f,f.origin)
    return {'reset_without_fresh_context_discards_no_write':True,'load_map_discard_has_no_old_object_calls':True,
            'reset_different_active_world_does_not_write_old_valid_objects':True,'reset_same_current_world_restores':True}

def exact_socket_contract():
    for mutate in [lambda f:setattr(f.components[3],'socket','custom-original'),lambda f:setattr(f.scene,'socket','custom-origin'),
                   lambda f:setattr(f,'socket_reflection',False),lambda f:setattr(f.components[3],'GetAttachSocketName',None)]:
        f,m=fixture();mutate(f);m.tick(f.ctx);assert_calls(f,0);assert m.ready(f.ctx)==False
    f,m=fixture();m.tick(f.ctx);f.components[2].socket='external-same-parent'
    assert m.ready(f.ctx)==False;f.ctx.in_pov=False;m.tick(f.ctx);assert_calls(f,7)
    assert f.components[2].socket=='external-same-parent' and same(f.components[2].parent,f.scene)
    for i in (1,3,4):assert same(f.components[i].parent,f.origin)
    return {'custom_original_socket_or_unknown_getter_preflight_rejected':True,
            'external_same_parent_socket_change_not_ready_and_not_stolen_on_exit':True}

case('entry_exit_preserves_latest_tracking_pose',enter_exit_fresh_pose)
case('calibration_and_pov_scope_and_config_gate',scope_calibration)
case('all_four_and_reflection_preflight_before_write',preflight)
case('atomic_partial_failure_rollback',atomic_rollback)
case('compare_and_swap_external_reparent_is_preserved',external_reparent)
case('reset_skips_gc_invalid_component_or_world',reset_gc)
case('same_world_scene_replacement_cleanup',replace_same_world)
case('cross_world_replacement_never_replays_old_tracking',cross_world)
case('changed_component_owner_no_restore',old_owner_changed)
case('unreadable_replacement_world_no_mutation',unreadable_replacement_world)
case('ready_read_only_complete_binding_contract',ready_contract)
case('map_reset_requires_current_world_or_discards',map_reset_contract)
case('exact_native_None_socket_contract',exact_socket_contract)
unchanged=SCRIPT.read_bytes()==SOURCE
result={'scope':'actual candidate tracking.lua executed through Lupa with strict UObject/attachment fixtures; no game or headset run',
        'passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
        'source_sha256':hashlib.sha256(SOURCE).hexdigest(),'source_unchanged_during_verification':unchanged,
        'limits':'Mocks verify transaction, identity, flags, latest-pose retention and no repeated writes. Real UE4SS UFunction callability, live attachment and stereo/controller appearance remain unverified.'}
(ROOT/'offline-tracking-verification.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps(result,indent=2,ensure_ascii=False))
raise SystemExit(0 if result['passed'] else 1)
