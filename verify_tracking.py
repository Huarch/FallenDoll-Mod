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
local f={calls={},logs={},counter=0,fail_on=nil,fail_after=false,reflection=true,socket_reflection=true,fname_calls=0}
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
  assert(type(socket)=='table' and socket.fname==true and socket:ToString()=='None','not a real None FName object')
  assert(lr==0 and rr==0 and sr==0 and weld==false,'not full KeepRelative attachment')
  f.calls[#f.calls+1]={component=self,target=parent,socket=socket,pose={X=self.pose.X,Y=self.pose.Y,Z=self.pose.Z}}
  if f.fail_on==#f.calls then
   if f.fail_after then self.parent=parent end
   return false
  end
  self.parent=parent;self.socket=socket:ToString();return true
 end
 pawn[name]=o;f.components[i]=o
end
f.ctx={key='worldA:pc:pawn:scene',pawn=pawn,scene=scene,in_pov=true,calibrated=true}
local function make_fname(value)
 f.fname_calls=f.fname_calls+1
 if f.fail_fname_on==f.fname_calls then error('FName constructor failed')end
 local o={fname=true,value=value,serial=f.fname_calls}
 function o:ToString()return self.value end
 return o
end
f.make_fname=make_fname
FName=setmetatable({},{__call=function(_,value)return make_fname(value)end})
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


def known_free_manager_loss_exit():
    f,m=fixture();m.tick(f.ctx);assert_calls(f,4)
    # Main supplies nil for an unknown fallback: it cannot imply native Leave.
    m.tick(None);assert_calls(f,4);assert parent_is(f,f.scene)
    # Strict native free observation has the same Pawn/Scene but a menu key.
    fallback=L.table_from({'key':'menu:worldA:pc:pawn','pawn':f.pawn,'scene':f.scene,
                           'in_pov':False,'menu_only':True,'baseline_ready':True})
    m.tick(fallback);assert_calls(f,8);assert parent_is(f,f.origin)
    for _ in range(5):m.tick(fallback)
    assert_calls(f,8)
    f.ctx.calibrated=True;m.tick(f.ctx);assert_calls(f,12);assert parent_is(f,f.scene)
    return {'unknown_manager_observation_keeps_active_tracking_unchanged':True,
            'verified_free_same_origin_restores_latest_tracking_pose_once_without_manager':True,
            'next_owned_calibrated_POV_can_reparent_again':True}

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

def callable_fname_contract():
    for kind in ('callable_table','ordinary_function'):
        f,m=fixture()
        if kind=='ordinary_function':L.globals().FName=f.make_fname
        m.tick(f.ctx);assert_calls(f,4);assert m.ready(f.ctx)==True
        f.ctx.in_pov=False;m.tick(f.ctx);assert_calls(f,8);assert parent_is(f,f.origin)
        serials=[f.calls[i].socket.serial for i in range(1,9)]
        assert len(set(serials))==8 and serials==list(range(2,10)),serials
        assert f.fname_calls==9
    for constructor in ('nil','not_callable','wrong_name','string_return','missing_ToString','throwing_ToString'):
        f,m=fixture()
        L.execute({
            'nil':'FName=nil',
            'not_callable':'FName={}',
            'wrong_name':"FName=setmetatable({},{__call=function()return {ToString=function()return 'OtherSocket'end}end})",
            'string_return':"FName=function()return 'None'end",
            'missing_ToString':'FName=function()return {}end',
            'throwing_ToString':"FName=function()return {ToString=function()error('invalid FName')end}end",
        }[constructor])
        m.tick(f.ctx);assert_calls(f,0);assert m.ready(f.ctx)==False and parent_is(f,f.origin)
        assert any('FName None constructor unavailable' in msg for msg in f.logs.values())
    return {'callable_usertype_table_and_function_supported':True,
            'fresh_verified_None_object_for_each_entry_and_restore_attachment':True,
            'nil_noncallable_wrongname_string_or_invalid_object_fail_before_first_write':True}

def fname_failure_transaction_rollback():
    f,m=fixture();f.fail_fname_on=4 # preflight, first, second succeed; third constructor fails
    m.tick(f.ctx);assert_calls(f,4);assert parent_is(f,f.origin) and m.ready(f.ctx)==False
    assert [f.calls[i].socket.serial for i in range(1,5)]==[2,3,5,6]
    for _ in range(10):m.tick(f.ctx)
    assert_calls(f,4)
    f.ctx.in_pov=False;m.tick(f.ctx);f.ctx.in_pov=True;f.fail_fname_on=None
    m.tick(f.ctx);assert_calls(f,8);assert m.ready(f.ctx)==True
    f.ctx.in_pov=False;L.globals().FName=None;m.tick(f.ctx)
    assert_calls(f,8);assert parent_is(f,f.scene) and m.ready(f.ctx)==False
    return {'midtransaction_constructor_failure_rolls_back_successful_siblings':True,
            'blocked_binding_not_retried_until_exit':True,
            'restore_constructor_failure_never_passes_string_or_bad_socket':True}

def selected_fixture(hand='Right'):
    f,m=fixture()
    f.options.singlehand=L.table_from({'enabled':True,'hand':hand})
    return f,m,((2,4) if hand=='Right' else (1,3)),((1,3) if hand=='Right' else (2,4))

def singlehand_no_unused_dependency():
    for hand in ('Right','Left'):
        for absent in ('nil','throwing_getter'):
            f,m,selected,unused=selected_fixture(hand)
            for i in unused:
                f.components[i].valid=False
                f.components[i].GetOwner=L.eval("function() error('unused MC owner getter') end")
                f.components[i].GetAttachParent=L.eval("function() error('unused MC parent getter') end")
                f.pawn[f.names[i]]=None
            if absent=='throwing_getter':
                forbidden=L.table_from({f.names[i]:True for i in unused})
                L.eval("function(pawn,names) setmetatable(pawn,{__index=function(_,key) if names[key] then error('unused MC property getter') end end}) end")(f.pawn,forbidden)
            assert m.ready(f.ctx)==False
            m.tick(f.ctx);assert_calls(f,2);assert m.ready(f.ctx)==True
            for i in selected:
                assert same(f.components[i].parent,f.scene)
                f.components[i].pose.X+=100;f.components[i].pose.Z+=7
            for _ in range(10):
                m.tick(f.ctx);assert m.ready(f.ctx)==True
            assert_calls(f,2)
            f.ctx.in_pov=False;m.tick(f.ctx);assert_calls(f,4);assert m.ready(f.ctx)==False
            for i in selected:
                assert same(f.components[i].parent,f.origin)
                assert f.components[i].pose.X==i*10+100 and f.components[i].pose.Z==157+i
            for i in unused:
                assert same(f.components[i].parent,f.origin)
                assert f.components[i].pose.X==i*10 and f.components[i].pose.Z==150+i
            addresses={f.components[i].address for i in selected}
            assert all(call.component.address in addresses for call in f.calls.values())
    return {'Right_and_Left_with_unused_nil_and_throwing_property_getter':True,
            'exactly_two_entry_and_two_exit_KeepRelative_attachments':True,
            'unused_invalid_owner_parent_getters_never_accessed':True,
            'live_selected_tracking_pose_retained_unused_zero_calls':True}

def singlehand_selection_transition():
    f,m,selected,unused=selected_fixture('Right');m.tick(f.ctx);assert_calls(f,2)
    f.options.singlehand.hand='Left';assert m.ready(f.ctx)==False
    m.tick(f.ctx);assert_calls(f,6);assert m.ready(f.ctx)==True
    for i in selected:assert same(f.components[i].parent,f.origin)
    for i in unused:assert same(f.components[i].parent,f.scene)
    f.options.singlehand.enabled=False;assert m.ready(f.ctx)==False
    m.tick(f.ctx);assert_calls(f,12);assert m.ready(f.ctx)==True and parent_is(f,f.scene)
    f.options.singlehand.enabled=True;f.options.singlehand.hand='Right';assert m.ready(f.ctx)==False
    m.tick(f.ctx);assert_calls(f,18);assert m.ready(f.ctx)==True
    for i in selected:assert same(f.components[i].parent,f.scene)
    for i in unused:assert same(f.components[i].parent,f.origin)
    messages=list(f.logs.values())
    assert any('original 2' in msg and '(Right)' in msg for msg in messages)
    assert any('original 2' in msg and '(Left)' in msg for msg in messages)
    assert any('original 4' in msg and '(dual)' in msg for msg in messages)
    return {'wrong_hand_not_ready_before_transaction':True,'old_selected_restored_before_new_selected_attached':True,
            'explicit_false_returns_to_four_components':True,'count_and_hand_label_match_two_or_four':True}

def singlehand_unknown_configuration():
    for hand in ('Unknown','right','',False):
        f,m,_,_=selected_fixture(hand);m.tick(f.ctx)
        assert_calls(f,0);assert m.ready(f.ctx)==False
        assert any('invalid selected tracking hand' in msg for msg in f.logs.values())
    f,m,_,_=selected_fixture();m.tick(f.ctx);assert_calls(f,2)
    f.options.singlehand.hand='Unknown';assert m.ready(f.ctx)==False
    m.tick(f.ctx);assert_calls(f,2)
    return {'invalid_enabled_hand_before_first_write':True,'invalid_selection_change_does_not_restore_or_attach':True,
            'readiness_false_without_exception':True}

def singlehand_selected_replacement_and_external_parent():
    f,m,selected,unused=selected_fixture();m.tick(f.ctx)
    replacement=f.new_object('new-right-hand',f.pawn,f.world);replacement.parent=f.origin
    f.pawn.R_MC_Hand=replacement
    assert m.ready(f.ctx)==False;m.tick(f.ctx);assert_calls(f,2)
    assert same(replacement.parent,f.origin)
    f,m,selected,unused=selected_fixture();m.tick(f.ctx)
    external=f.new_object('external',f.pawn,f.world);f.components[2].parent=external
    assert m.ready(f.ctx)==False;m.tick(f.ctx);assert_calls(f,2)
    f.options.singlehand.hand='Left';m.tick(f.ctx);assert_calls(f,5)
    assert same(f.components[2].parent,external) and same(f.components[4].parent,f.origin)
    assert same(f.components[1].parent,f.scene) and same(f.components[3].parent,f.scene)
    assert m.ready(f.ctx)==True
    return {'selected_property_replacement_invalidates_ready_without_stealing_new_component':True,
            'external_selected_parent_not_stolen_during_tick_or_hand_switch':True,
            'other_owned_selected_component_restored_before_switch':True}

def singlehand_rollback():
    for fail_after in (False,True):
        f,m,selected,unused=selected_fixture();f.fail_on=2;f.fail_after=fail_after
        m.tick(f.ctx);assert m.ready(f.ctx)==False
        assert_calls(f,4 if fail_after else 3)
        assert parent_is(f,f.origin)
        addresses={f.components[i].address for i in selected}
        assert all(call.component.address in addresses for call in f.calls.values())
        n=len(f.calls);m.tick(f.ctx);assert_calls(f,n)
        f.ctx.in_pov=False;m.tick(f.ctx);f.ctx.in_pov=True;f.fail_on=None
        m.tick(f.ctx);assert m.ready(f.ctx)==True
    return {'second_selected_attachment_failure_rolls_back_only_selected':True,
            'failure_after_native_side_effect_also_restored':True,'failed_binding_not_retried_each_frame':True}

def singlehand_reset_and_world_discard():
    f,m,selected,unused=selected_fixture();m.tick(f.ctx);m.reset(f.ctx)
    assert_calls(f,4);assert parent_is(f,f.origin)
    assert all(call.component.address in {f.components[i].address for i in selected} for call in f.calls.values())
    for cleanup in ('reset','discard','cross_world'):
        f,m,selected,unused=selected_fixture();m.tick(f.ctx)
        if cleanup=='reset':m.reset()
        elif cleanup=='discard':m.discard()
        else:
            world=f.new_object('new_world');pawn=f.new_object('new_pawn',None,world)
            m.reset(L.table_from({'pawn':pawn}))
        assert_calls(f,2);assert m.ready(f.ctx)==False
    f,m,selected,unused=selected_fixture();m.tick(f.ctx)
    world=f.new_object('new_world');pawn=f.new_object('new_pawn',None,world)
    f.ctx.pawn=pawn;f.ctx.key='new-world';f.ctx.calibrated=False;f.options.singlehand.hand='Left'
    m.tick(f.ctx);assert_calls(f,2)
    return {'same_world_reset_restores_exactly_owned_two':True,'map_discard_or_missing_current_world_never_replays_old_references':True,
            'cross_world_hand_change_does_not_write_old_selected_components':True}

case('entry_exit_preserves_latest_tracking_pose',enter_exit_fresh_pose)
case('calibration_and_pov_scope_and_config_gate',scope_calibration)
case('all_four_and_reflection_preflight_before_write',preflight)
case('atomic_partial_failure_rollback',atomic_rollback)
case('compare_and_swap_external_reparent_is_preserved',external_reparent)
case('reset_skips_gc_invalid_component_or_world',reset_gc)
case('known_free_manager_loss_exit_and_owned_reentry',known_free_manager_loss_exit)
case('same_world_scene_replacement_cleanup',replace_same_world)
case('cross_world_replacement_never_replays_old_tracking',cross_world)
case('changed_component_owner_no_restore',old_owner_changed)
case('unreadable_replacement_world_no_mutation',unreadable_replacement_world)
case('ready_read_only_complete_binding_contract',ready_contract)
case('map_reset_requires_current_world_or_discards',map_reset_contract)
case('exact_native_None_socket_contract',exact_socket_contract)
case('callable_FName_preflight_and_fresh_object_contract',callable_fname_contract)
case('FName_constructor_failure_keeps_atomic_rollback',fname_failure_transaction_rollback)
case('singlehand_no_dependency_on_unused_controller',singlehand_no_unused_dependency)
case('singlehand_selection_switch_and_dual_compatibility',singlehand_selection_transition)
case('singlehand_unknown_config_fails_before_write',singlehand_unknown_configuration)
case('singlehand_selected_replacement_and_external_parent_CAS',singlehand_selected_replacement_and_external_parent)
case('singlehand_two_component_atomic_rollback',singlehand_rollback)
case('singlehand_reset_and_map_discard_only_owned_two',singlehand_reset_and_world_discard)
unchanged=SCRIPT.read_bytes()==SOURCE
result={'scope':'actual candidate tracking.lua executed through Lupa with strict UObject/attachment fixtures; no game or headset run',
        'passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
        'count':len(cases),'offline_only':True,'headset_verified':False,'off_device_behavior_verified':False,
        'source_sha256':hashlib.sha256(SOURCE).hexdigest(),'source_unchanged_during_verification':unchanged,
        'limits':'Mocks verify transaction, identity, flags, latest-pose retention, callable-table/function FName construction with validated None objects, and no repeated writes. Single-hand checks prove the module never reads or reparents unused controller objects, even when absent or throwing. Real UE4SS UFunction callability, live attachment, headset behavior with the unused controller powered off, and stereo/controller appearance remain unverified.'}
(ROOT/'offline-tracking-verification.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps(result,indent=2,ensure_ascii=False))
raise SystemExit(0 if result['passed'] else 1)
