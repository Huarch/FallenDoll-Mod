"""Execute final Demo-style singlehand.lua with reflected Enhanced Input mocks."""
import hashlib
import json
import math
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SOURCE_PATH=ROOT/'fd_firstperson_stabilizer/Scripts/singlehand.lua'
SOURCE=SOURCE_PATH.read_bytes()
FIXTURE=r'''
local f={down={},analog={},queries={},actions={},ready=true,prepared=true,creates=0,closes=0,
 scope=false,h_scope=false,scope_calls=0,mappings={},objects={},adds=0,removes=0,classes={}}
local address=0
local function object(kind)
 address=address+1;local o={kind=kind,address=address,valid=true}
 function o:IsValid()return self.valid end
 function o:GetAddress()return self.address end
 return o
end
local pc=object('PC');local pawn=object('Pawn')
function pc:IsInputKeyDown(key)local name=key.KeyName:ToString();f.queries[name]=true;return f.down[name] or false end
function pc:GetInputAnalogKeyState(key)local name=key.KeyName:ToString();f.queries[name]=true;return f.analog[name] or 0 end
function f.name(value)return {text=value,ToString=function(self)return self.text end}end
FName=setmetatable({},{__call=function(_,value)return f.name(value)end})
f.config={singlehand={enabled=true,hand='Right',profile='touch',experimental_native_mapping=true,mapping_priority=30000}}
f.config.singlehand.consumer_factory=function(actual_pc,profile_name,profile)
 assert(actual_pc==pc and profile_name=='touch' and profile.hand==f.config.singlehand.hand)
 f.creates=f.creates+1
 return {profile='touch',hand=profile.hand,prepared=f.prepared,
   ready=function()f.ready_calls=(f.ready_calls or 0)+1;return f.ready end,close=function()f.closes=f.closes+1 end,
   set_scope=function(enabled,combo_enabled,h_enabled,menu_enabled,view_enabled,turn_axes_active)
    f.scope=enabled;f.combo_scope=combo_enabled;f.scope_calls=f.scope_calls+1
    if f.legacy_scope then return f.scope_failure~=true end
    f.h_scope=h_enabled
    if f.bad_h_echo then return f.scope_failure~=true,enabled,not h_enabled end
    local axes_echo=turn_axes_active
    if f.bad_axes_echo then axes_echo=not turn_axes_active end
    return f.scope_failure~=true,enabled,h_enabled,menu_enabled,view_enabled,axes_echo
   end}
end
f.ctx={pc=pc,pawn=pawn,key='world:pc:pawn',singlehand_identity='one',singlehand_mode='pov:closed',
 singlehand_allowed=true,singlehand_tracked=true,in_pov=true,in_h_mode=true,
 tracking=true,menu_open=false,in_dance=false,menu_allowed=true,menu_ready=true,grip_allowed=true,ui_trigger_hover=false,native_trigger_priority=false}
function f.callback(ctx,action)assert(ctx==f.ctx);f.actions[#f.actions+1]=action;return true end
local subsystem=object('Subsystem');local library=object('SubsystemLibrary')
function subsystem:AddMappingContext(context,priority,options)
 assert(priority==30000 and options.bForceImmediately==true and options.bIgnoreAllPressedKeysUntilRelease==true)
 f.adds=f.adds+1;f.active_context=context
 if f.add_throw then error('engine add threw after mutation')end
end
function subsystem:RemoveMappingContext(context,options)
 assert(context==f.active_context and options.bForceImmediately==true)
 f.removes=f.removes+1;f.active_context=nil
end
function subsystem:HasMappingContext(context,out)
 assert(type(out)=='table');return f.active_context==context
end
f.subsystem=subsystem;f.interface_calls={AddMappingContext=0,RemoveMappingContext=0,HasMappingContext=0}
local interface={}
for name in pairs(f.interface_calls)do
 interface[name]=subsystem[name]
 subsystem[name]=object('TrivialObject') -- UE4SS interface-member lookup is not callable.
end
local getter=object('Getter')
setmetatable(getter,{__call=function(_,actual_library,actual_pc,class)
 assert(actual_library==library and actual_pc==pc);return subsystem
end})
function StaticFindObject(path)
 if path==f.missing_interface then return nil end
 if path=='/Script/Engine.Default__SubsystemBlueprintLibrary'then return library end
 if path=='/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController'then return getter end
 if not f.classes[path]then
  local o=object(path);f.classes[path]=o
  local name=path:match('^/Script/EnhancedInput%.EnhancedInputSubsystemInterface:(.+)$')
  if interface[name]then setmetatable(o,{__call=function(_,owner,...)
   assert(owner==subsystem,'interface UFunction must receive the local subsystem owner')
   f.interface_calls[name]=f.interface_calls[name]+1;return interface[name](owner,...)
  end})end
 end
 return f.classes[path]
end
function StaticConstructObject(class,outer,...)
 local o=object(class.kind);o.outer=outer;f.objects[#f.objects+1]=o
 if class.kind=='/Script/EnhancedInput.InputTriggerDown'then
  setmetatable(o,{__index=function(t,k)if k=='ActuationThreshold'then return rawget(t,'threshold_value')end end,
   __newindex=function(t,k,v)
    if k=='ActuationThreshold'then
     local bad_h=f.reject_h_scope and outer.bConsumeInput==true and outer.Triggers and #outer.Triggers==1
     rawset(t,'threshold_value',(f.bad_threshold or f.reject_scope or bad_h) and 0 or v)
    else rawset(t,k,v)end
   end})
 end
 if class.kind=='/Script/EnhancedInput.InputAction'then o.Triggers={} end
 if class.kind=='/Script/EnhancedInput.InputMappingContext'then
  f.creates=f.creates+1
  function o:MapKey(action,key)
   local mapping={Action=action,Key=key};f.mappings[#f.mappings+1]=mapping
   if f.bad_map then mapping.Action=object('wrongAction')end
   return mapping
  end
 end
 if f.bad_consume and class.kind=='/Script/EnhancedInput.InputAction'then
  setmetatable(o,{__newindex=function(t,k,v)if k=='bConsumeInput'then rawset(t,k,false)else rawset(t,k,v)end end})
 end
 return o
end
return f
'''


def fixture(hand='Right',native=False):
    lua=LuaRuntime(unpack_returned_tuples=True)
    f=lua.execute(FIXTURE);f.config.singlehand.hand=hand
    if native:f.config.singlehand.consumer_factory=None
    module=lua.execute(SOURCE.decode()).open(f.config,lambda _:None)
    return f,module,lua


def tick(f,module):return module.tick(f.ctx,f.callback)
def actions(f):return [f.actions[i] for i in range(1,len(f.actions)+1)]
def key(hand,name):return f'OculusTouch_{hand}_{name}'
def akey(hand):return key(hand,'A_Click' if hand=='Right' else 'X_Click')
def release(f,module,hand='Right'):
    f.down[akey(hand)]=False;f.down[key(hand,'Thumbstick_Click')]=False
    f.analog[key(hand,'Grip_Axis')]=0;f.analog[key(hand,'Trigger_Axis')]=0;tick(f,module)
def combo(f,module,hand='Right'):
    f.analog[key(hand,'Grip_Axis')]=1;tick(f,module)
    f.analog[key(hand,'Trigger_Axis')]=1;return tick(f,module)


def Demo_edges_and_repeat():
    f,m,_=fixture();tick(f,m)
    f.down[akey('Right')]=True;tick(f,m);tick(f,m)
    assert actions(f)==['menu']
    release(f,m);f.down[key('Right','Thumbstick_Click')]=True;tick(f,m);tick(f,m)
    assert actions(f)==['menu','cycle']
    release(f,m);combo(f,m);tick(f,m)
    assert actions(f)==['menu','cycle','toggle']
    release(f,m);combo(f,m)
    assert actions(f)==['menu','cycle','toggle','toggle']
    f,m,_=fixture();f.ctx.in_pov=False;f.ctx.singlehand_mode='free:Hclosed';tick(f,m);combo(f,m)
    assert actions(f)==['toggle']
    return {'A_menu_and_stick_cycle_are_press_edges':True,
            'same_hand_Grip_Trigger_enters_or_leaves_from_current_POV_state':True}


def selected_hand_and_native_buttons():
    f,m,_=fixture('Left');tick(f,m)
    f.down[akey('Left')]=True;tick(f,m);release(f,m,'Left');combo(f,m,'Left')
    assert actions(f)==['menu','toggle']
    assert set(f.queries.keys())=={akey('Left'),key('Left','Thumbstick_Click'),key('Left','Grip_Axis'),key('Left','Trigger_Axis'),key('Left','Thumbstick_X'),key('Left','Thumbstick_Y')}
    f.down[key('Left','Y_Click')]=True;f.down[key('Right','A_Click')]=True
    f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Trigger_Axis')]=1
    tick(f,m);assert actions(f)==['menu','toggle']
    return {'Left_mirrors_menu_to_X_and_uses_only_left_combo_and_stick':True,
            'B_Y_and_other_hand_are_not_polled':True}


def state_recovery_and_trigger_scope():
    for change in ('mode','tracking','menu','nonH','consumer'):
        f,m,_=fixture();tick(f,m);f.analog[key('Right','Grip_Axis')]=1;tick(f,m)
        if change=='mode':f.ctx.singlehand_mode='new-participant'
        elif change=='tracking':f.ctx.singlehand_tracked=False
        elif change=='menu':f.ctx.menu_open=True;f.ctx.singlehand_mode='pov:open'
        elif change=='nonH':f.ctx.in_h_mode=False
        else:f.ready=False
        f.analog[key('Right','Trigger_Axis')]=1;tick(f,m)
        assert actions(f)==[],(change,actions(f))
        if change not in ('mode','menu','consumer'):assert f.scope==False,change
        f.ctx.singlehand_tracked=True;f.ctx.menu_open=False;f.ctx.in_h_mode=True;f.ready=True
        if change=='consumer':f.ctx.singlehand_identity='recovered'
        f.ctx.singlehand_mode='pov:restored';tick(f,m)
        assert actions(f)==[]
        release(f,m);combo(f,m);assert actions(f)==['toggle']
        assert f.creates==(2 if change=='consumer' else 1)
        assert f.closes==(1 if change=='consumer' else 0)
    return {'mode_menu_tracking_Hscope_and_consumer_loss_disarm_combo':True,
            'ordinary_scope_recovery_requires_release_and_consumer_loss_requires_new_lifecycle':True,
            'Trigger_chord_disabled_outside_closed_tracked_Hscope':True}


def initial_hold_failure_and_exception():
    f,m,_=fixture();f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Trigger_Axis')]=1
    tick(f,m);tick(f,m);assert actions(f)==[]
    release(f,m);combo(f,m);assert actions(f)==['toggle']
    f,m,_=fixture();f.prepared=False;tick(f,m);combo(f,m)
    assert actions(f)==[] and f.creates==1
    f,m,_=fixture();tick(f,m);f.scope_failure=True;combo(f,m)
    assert actions(f)==[]
    f,m,lua=fixture();tick(f,m)
    callback=lua.eval('function(ctx,action) error("engine changed then callback threw") end')
    f.down[akey('Right')]=True;result=m.tick(f.ctx,callback)
    assert result.changed==True and result.error is not None
    return {'initial_held_combo_requires_release':True,
            'missing_preparation_or_scope_readback_prevents_commands':True,
            'callback_throw_retains_changed_to_force_main_reobservation':True}


def reset_shared_consumer_and_discard():
    f,m,lua=fixture();tick(f,m)
    shared=m.grip_consumer(f.ctx.pc,'touch',lua.table_from({'hand':'Right'}))
    assert shared.prepared==True and shared.ready()==True
    shared.close();assert f.closes==0
    m.reset(f.ctx);assert f.closes==0;tick(f,m);assert f.creates==1
    f.ctx.singlehand_identity='new-local-Pawn';tick(f,m)
    assert f.creates==2 and f.closes==1
    assert shared.ready()==False
    m.discard();assert f.closes==2
    return {'Grip_shares_current_generation_consumer_and_its_close_is_noop':True,
            'reset_retains_context_and_identity_discard_close_only_owned_context':True}


def native_context_shape_and_gate():
    f,m,_=fixture(native=True);tick(f,m)
    assert len(f.mappings)==9 and f.adds==1
    mapped=[f.mappings[i] for i in range(1,10)]
    assert mapped[0].Key.KeyName.text==key('Right','Grip_Axis')
    assert mapped[0].Action.bConsumeInput==False and mapped[0].Action.ValueType==1
    gate_action=mapped[0].Action;assert len(gate_action.Triggers)==1
    gate_down=gate_action.Triggers[1]
    consumed_grips=[entry for entry in mapped if entry.Key.KeyName.text.endswith('Grip_Axis') and entry.Action.bConsumeInput==True]
    assert {entry.Key.KeyName.text for entry in consumed_grips}=={key('Right','Grip_Axis')}
    assert all(entry.Action.ValueType==1 and len(entry.Action.Triggers)==0 for entry in consumed_grips)
    trigger=next(entry.Action for entry in mapped if entry.Key.KeyName.text==key('Right','Trigger_Axis'))
    assert trigger.bConsumeInput==True and trigger.ValueType==1 and len(trigger.Triggers)==2
    chord=next(trigger.Triggers[i] for i in (1,2) if trigger.Triggers[i].ChordAction is not None)
    down=next(trigger.Triggers[i] for i in (1,2) if trigger.Triggers[i].ActuationThreshold is not None)
    assert chord.ChordAction.address==gate_action.address and abs(down.ActuationThreshold-0.01)<1e-6
    bools=[entry for entry in mapped if entry.Action.ValueType==0]
    assert {entry.Key.KeyName.text for entry in bools}=={akey('Right'),key('Right','Thumbstick_Click')}
    assert all(entry.Action.bConsumeInput==True and len(entry.Action.Triggers)==0 for entry in bools)
    assert abs(gate_down.ActuationThreshold-0.8)<1e-6
    f.ctx.menu_open=True;f.ctx.singlehand_mode='pov:open';tick(f,m)
    assert abs(gate_down.ActuationThreshold-1.1)<1e-6
    f.ctx.menu_open=False;f.ctx.singlehand_mode='pov:closed';release(f,m)
    assert abs(gate_down.ActuationThreshold-0.8)<1e-6
    chord.ChordAction=f.ctx.pc;combo(f,m)
    assert actions(f)==[] and m.readiness().consumer_ready==False
    m.discard();assert f.removes==1
    assert f.interface_calls.AddMappingContext==1 and f.interface_calls.RemoveMappingContext==1
    assert f.interface_calls.HasMappingContext>1
    return {'actual_native_constructor_creates_nine_expected_primary_only_mappings_and_consumption_flags':True,
            'Trigger_has_reflected_ChordAction_and_Down_threshold_readback':True,
            'menu_gate_changes_0_8_to_1_1_and_restores_without_context_readd':True,
            'external_ChordAction_mutation_is_detected':True}


def native_construction_failure_rollback():
    for failure in ('bad_map','bad_consume','bad_threshold','add_throw'):
        f,m,_=fixture(native=True);f[failure]=True;tick(f,m);combo(f,m)
        assert actions(f)==[] and f.active_context is None,failure
        assert f.creates==1
        if failure=='add_throw':assert f.removes==1
    f,m,_=fixture(native=True);tick(f,m);f.reject_scope=True;combo(f,m)
    assert actions(f)==[] and f.active_context is None and f.removes==1
    return {'MapKey_consume_trigger_threshold_readback_and_after_Add_exceptions_fail_closed':True,
            'later_scope_threshold_write_readback_failure_removes_owned_context':True,
            'only_owned_context_rolled_back_and_no_per_frame_reallocation':True}


def callable_FName_contract():
    f,m,lua=fixture(native=True)
    lua.globals().constructor_fixture=f
    lua.execute('FName=function(value)return constructor_fixture.name(value)end')
    tick(f,m);combo(f,m)
    assert f.adds==1 and actions(f)==['toggle']
    f,m,lua=fixture(native=True)
    lua.globals().constructor_fixture=f
    lua.execute('FName=setmetatable({},{__call=function(_,value)return constructor_fixture.name(value:lower())end})')
    tick(f,m);assert f.adds==1 and m.readiness().consumer_ready==True
    rejected=('nil','{}','function()return nil end','function()return false end',
              'function(value)return value end','function()return {} end',
              'function()return {ToString=function()return "WrongName" end}end',
              'function()error("constructor failed")end')
    for constructor in rejected:
        f,m,lua=fixture(native=True);lua.execute('FName='+constructor)
        result=tick(f,m);combo(f,m)
        assert result.error is not None and not m.readiness().consumer_ready,constructor
        assert f.creates==0 and f.adds==0 and not list(f.queries.keys()) and actions(f)==[],constructor
    return {'default_callable_table_and_ordinary_function_supported':True,
            'case_insensitive_Name_semantics_keep_original_object':True,
            'uncallable_or_invalid_Name_rejected_before_mapping_polling_and_actions':True}


def h_mappings(f,hand):
    mapped=[f.mappings[i] for i in range(1,len(f.mappings)+1)]
    names={key(hand,'Thumbstick_X'),key(hand,'Thumbstick_Y'),key(hand,'Trigger_Axis'),key(hand,'Thumbstick_2D')}
    result=[v for v in mapped if v.Key.KeyName.text in names and len(v.Action.Triggers)==1
            and v.Action.Triggers[1].ChordAction is None]
    assert len(result)==4
    assert {v.Key.KeyName.text for v in result}==names
    assert all(v.Action.ValueType==(2 if v.Key.KeyName.text.endswith('Thumbstick_2D') else 1)
               and v.Action.bConsumeInput is True for v in result)
    return result


def h_off_threshold(mapping):
    return 1.5 if mapping.Key.KeyName.text.endswith('Thumbstick_2D') else 1.1


def h_scope_native_keys_and_pass_through_gates():
    rejected=[]
    for hand in ('Right','Left'):
        f,m,_=fixture(hand,native=True)
        f.ctx.h_controls_scope_ready=True;tick(f,m)
        protected=h_mappings(f,hand)
        assert all(abs(v.Action.Triggers[1].ActuationThreshold-(h_off_threshold(v) if v.Key.KeyName.text.endswith('Trigger_Axis') else .01))<1e-6 for v in protected)
        assert m.readiness().h_controls_scope is True
        names={f.mappings[i].Key.KeyName.text for i in range(1,len(f.mappings)+1)}
        opposite='Left' if hand=='Right' else 'Right'
        assert key(opposite,'Thumbstick_X') not in names and key(opposite,'Thumbstick_Y') not in names
        assert key(opposite,'Thumbstick_2D') not in names
        assert key(opposite,'Trigger_Axis') not in names
        assert key(opposite,'Grip_Axis') not in names
        assert key(hand,'B_Click' if hand=='Right' else 'Y_Click') not in names
        assert set(f.queries.keys())=={akey(hand),key(hand,'Thumbstick_Click'),key(hand,'Grip_Axis'),key(hand,'Trigger_Axis'),key(hand,'Thumbstick_X'),key(hand,'Thumbstick_Y')}
    for gate in ('menu_open','menu_visible','nonH','dance','unknown_dance','tracking','hand_tracking',
                 'singlehand_allowed','scope_missing','scope_false','scope_not_bool'):
        f,m,_=fixture(native=True);f.ctx.h_controls_scope_ready=True;tick(f,m)
        if gate=='menu_open':f.ctx.menu_open=True
        elif gate=='menu_visible':f.ctx.menu_visible=True
        elif gate=='nonH':f.ctx.in_h_mode=False
        elif gate=='dance':f.ctx.in_dance=True
        elif gate=='unknown_dance':f.ctx.in_dance=None
        elif gate=='tracking':f.ctx.tracking=False
        elif gate=='hand_tracking':f.ctx.singlehand_tracked=False
        elif gate=='singlehand_allowed':f.ctx.singlehand_allowed=False
        elif gate=='scope_missing':f.ctx.h_controls_scope_ready=None
        elif gate=='scope_false':f.ctx.h_controls_scope_ready=False
        else:f.ctx.h_controls_scope_ready='true'
        tick(f,m)
        native_only=gate in ('nonH','dance','unknown_dance','tracking','hand_tracking','singlehand_allowed')
        if native_only:
            assert f.active_context is None and f.removes==1 and m.readiness().experiment_scope is False,gate
        else:
            assert all(abs(v.Action.Triggers[1].ActuationThreshold-h_off_threshold(v))<1e-6 for v in h_mappings(f,'Right')),gate
            axis2d=next(v for v in h_mappings(f,'Right') if v.Action.ValueType==2)
            assert axis2d.Action.Triggers[1].ActuationThreshold>math.hypot(1.01,1.01)
            assert f.active_context is not None and f.removes==0,gate
        assert m.readiness().h_controls_scope is False and f.adds==1,gate
        rejected.append(gate)
    return {'primary_Left_and_Right_X_Y_actions_Axis1D_plain_Trigger_remains_off_outside_UI':True,
            'combined_Thumbstick_2D_Axis2D_matches_original_Default_physical_key':True,
            'no_secondary_axis_or_Trigger_and_no_B_Y_consumption_or_polling':True,
            'idle_dance_preview_tracking_and_unknown_state_physically_remove_the_context':rejected,
            'disabled_2D_threshold_exceeds_full_diagonal_magnitude_including_1_01_per_axis':True,
            'closed_tracked_H_scope_uses_0_01_without_readding_context':True,
            'threshold_contract_mocks_do_not_prove_physical_menu_or_idle_native_dispatch':True}


def h_scope_fire_release_and_reentry():
    for action in ('toggle','cycle','menu'):
        f,m,_=fixture(native=True);f.ctx.h_controls_scope_ready=True;tick(f,m)
        if action=='toggle':combo(f,m)
        elif action=='cycle':f.down[key('Right','Thumbstick_Click')]=True;tick(f,m)
        else:f.down[akey('Right')]=True;tick(f,m)
        assert actions(f)==[action]
        assert all(abs(v.Action.Triggers[1].ActuationThreshold-(h_off_threshold(v) if action=='menu' or v.Key.KeyName.text.endswith('Trigger_Axis') else .01))<1e-6
                   for v in h_mappings(f,'Right'))
        assert m.readiness().h_controls_scope==(action!='menu')
    f,m,_=fixture(native=True)
    f.ctx.h_controls_scope_ready=True
    f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Trigger_Axis')]=1
    tick(f,m);tick(f,m)
    assert actions(f)==[] and m.readiness().h_controls_scope is True
    release(f,m);combo(f,m);assert actions(f)==['toggle']
    f.ctx.menu_open=True;f.ctx.singlehand_mode='H:menu';tick(f,m)
    f.ctx.menu_open=False;f.ctx.singlehand_mode='H:closed';tick(f,m);tick(f,m)
    assert actions(f)==['toggle'] and m.readiness().h_controls_scope is True
    release(f,m);combo(f,m);assert actions(f)==['toggle','toggle']
    return {'camera_toggle_and_cycle_keep_H_axes_but_do_not_consume_plain_Trigger':True,
            'menu_fire_immediately_disables_H_consumption_for_native_UI_Trigger':True,
            'initial_hold_and_menu_mode_reentry_cannot_fire_combo_until_primary_release':True,
            'H_protection_can_resume_without_firing_the_still_held_combo':True}


def h_scope_factory_echo_and_legacy_compatibility():
    f,m,_=fixture();f.legacy_scope=True;result=tick(f,m)
    assert result.error is not None and f.closes==1 and actions(f)==[]
    for failure in ('missing_positive','wrong_positive'):
        f,m,_=fixture();tick(f,m)
        if failure=='missing_positive':f.legacy_scope=True
        else:f.bad_h_echo=True
        f.ctx.h_controls_scope_ready=True
        result=tick(f,m)
        assert result.error is not None and f.closes==1 and not m.readiness().consumer_ready
        assert not m.readiness().h_controls_scope and actions(f)==[]
        tick(f,m);assert f.creates==1
    f,m,_=fixture();tick(f,m);f.bad_h_echo=True
    f.ctx.menu_open=True # force a real scope transition, not an unchanged write
    result=tick(f,m)
    assert result.error is not None and f.closes==1
    return {'legacy_factory_without_experiment_scope_echo_is_rejected':True,
            'requested_H_scope_requires_positive_second_boolean_readback':True,
            'wrong_false_scope_echo_is_also_rejected_to_protect_native_menu':True,
            'failed_scope_does_not_retry_construction_or_fire_actions':True}


def h_scope_native_readback_and_lifecycle():
    f,m,_=fixture(native=True);f.ctx.h_controls_scope_ready=True;tick(f,m)
    protected=h_mappings(f,'Right');created=len(f.objects)
    for _ in range(20):tick(f,m)
    assert f.adds==1 and f.removes==0 and len(f.objects)==created
    m.reset();assert f.removes==1 and f.active_context is None and not m.readiness().h_controls_scope
    tick(f,m);assert f.adds==2 and m.readiness().h_controls_scope
    tick_nil=m.tick(None,f.callback)
    assert tick_nil.error is None and f.removes==2 and f.active_context is None and not m.readiness().h_controls_scope
    tick(f,m);assert f.adds==3
    f.ctx.singlehand_identity='replacement';tick(f,m)
    assert f.adds==4 and f.removes==3
    m.discard();m.discard();assert f.removes==4 and not m.readiness().h_controls_scope
    f,m,_=fixture(native=True);tick(f,m);f.reject_h_scope=True;f.ctx.h_controls_scope_ready=True
    result=tick(f,m)
    assert result.error is not None and f.active_context is None and f.removes==1 and actions(f)==[]
    f,m,_=fixture(native=True);f.ctx.h_controls_scope_ready=True;tick(f,m)
    h_mappings(f,'Right')[0].Action.Triggers[1].ActuationThreshold=.5
    tick(f,m)
    assert not m.readiness().consumer_ready and not m.readiness().h_controls_scope and actions(f)==[]
    return {'one_active_experiment_context_is_idempotent_across_twenty_frames':True,
            'reset_and_unknown_context_remove_the_experiment_context':True,
            'identity_replacement_and_discard_remove_only_the_owned_generations_once':True,
            'H_Down_threshold_write_failure_rolls_back_context':True,
            'external_H_trigger_threshold_mutation_loses_readiness_before_actions':True}


def reflected_interface_contract():
    for name in ('AddMappingContext','RemoveMappingContext','HasMappingContext'):
        f,m,_=fixture(native=True)
        f.missing_interface='/Script/EnhancedInput.EnhancedInputSubsystemInterface:'+name
        result=tick(f,m)
        assert result.error is not None and f.creates==0 and f.adds==0 and not list(f.queries.keys())
    return {'noncallable_subsystem_members_are_default_in_all_native_cases':True,
            'reflected_UFunctions_receive_exact_subsystem_and_cover_add_query_cleanup':True,
            'missing_interface_entrypoint_refused_before_construction_or_polling':True}


def opposite_native_controls_and_camera_owner_guard():
    for hand in ('Right','Left'):
        opposite='Left' if hand=='Right' else 'Right'
        f,m,_=fixture(hand,native=True);tick(f,m)
        names=[f.mappings[i].Key.KeyName.text for i in range(1,len(f.mappings)+1)]
        assert len(names)==9 and all(n.startswith('OculusTouch_'+hand+'_') for n in names)
        assert names.count(key(hand,'Grip_Axis'))==2 # nonconsuming combo gate + primary translation consumer
        f.analog[key(opposite,'Grip_Axis')]=float('nan')
        f.analog[key(opposite,'Trigger_Axis')]=1;f.down[akey(opposite)]=True
        f.ctx.pawn.GrabIndex=1 if opposite=='Left' else 2
        owner=f.ctx.pawn.GrabIndex;f.ctx.singlehand_camera_allowed=False
        combo(f,m,hand)
        f.analog[key(hand,'Grip_Axis')]=0;f.analog[key(hand,'Trigger_Axis')]=0;tick(f,m)
        f.down[key(hand,'Thumbstick_Click')]=True;tick(f,m)
        assert actions(f)==[] and f.ctx.pawn.GrabIndex==owner
        assert not any(n.startswith('OculusTouch_'+opposite+'_') for n in f.queries.keys())
        f.down[key(hand,'Thumbstick_Click')]=False;tick(f,m)
        f.down[akey(hand)]=True;tick(f,m)
        assert actions(f)==['menu'] and f.ctx.pawn.GrabIndex==owner
        f.down[akey(hand)]=False;release(f,m,hand)
        f.ctx.pawn.GrabIndex=0;f.ctx.singlehand_camera_allowed=True
        tick(f,m)
        combo(f,m,hand);assert actions(f)==['menu','toggle']
        release(f,m,hand);f.down[key(hand,'Thumbstick_Click')]=True;tick(f,m)
        assert actions(f)==['menu','toggle','cycle']
    for permission in (False,'true',1):
        f,m,_=fixture();f.ctx.singlehand_camera_allowed=permission
        tick(f,m);combo(f,m);assert actions(f)==[]
    return {'Right_preset_leaves_every_Left_native_key_unmapped_and_Left_preset_mirrors':True,
            'opposite_Grip_and_Trigger_not_polled_even_when_held_or_malformed':True,
            'native_other_hand_drag_owner_preserved_camera_combo_and_cycle_blocked_menu_still_available':True,
            'native_release_and_fresh_primary_release_resume_toggle_and_cycle':True,
            'explicit_camera_permission_is_strict_boolean_legacy_absence_keeps_prior_contract':True}


def menu_trigger_scope_and_shared_frame_budget():
    f,m,lua=fixture();tick(f,m)
    shared=m.grip_consumer(f.ctx.pc,'touch',lua.table_from({'hand':'Right'}))
    calls=f.scope_calls;ready_calls=f.ready_calls
    for _ in range(60):
        tick(f,m);assert shared.ready()
    assert f.scope_calls==calls and f.ready_calls==ready_calls+60
    # A native primary-only Trigger mapping is actively consumed while the
    # matching visible menu is routed manually; pose axes remain native.
    f,m,_=fixture(native=True);tick(f,m)
    f.ctx.menu_open=True;f.ctx.menu_visible=True;f.ctx.menu_click_route_ready=True
    f.ctx.singlehand_mode='menu:Right';tick(f,m)
    assert m.readiness().menu_click_scope and not m.readiness().h_controls_scope
    entries=h_mappings(f,'Right')
    for entry in entries:
        threshold=entry.Action.Triggers[1].ActuationThreshold
        expected=.01 if entry.Key.KeyName.text.endswith('Trigger_Axis') else (1.5 if entry.Action.ValueType==2 else 1.1)
        assert abs(threshold-expected)<1e-6
    f.ctx.menu_click_route_ready=False;tick(f,m)
    assert not m.readiness().menu_click_scope
    f,m,_=fixture();f.legacy_scope=True;f.ctx.menu_open=True;f.ctx.menu_visible=True;f.ctx.menu_click_route_ready=True
    result=tick(f,m)
    assert result.error is not None and not m.readiness().menu_click_scope
    return {'stable_scope_not_rewritten_over_sixty_frames':True,
            'shared_Grip_does_not_repeat_native_action_audit_in_same_frame':True,
            'primary_menu_Trigger_only_consumed_with_positive_scope_echo':True,
            'menu_routing_loss_disables_consumption_and_legacy_consumers_cannot_dispatch':True}


def idle_rotation_does_not_consume_stick_and_ui_has_priority():
    for hand in ('Right','Left'):
        f,m,_=fixture(hand,native=True)
        f.ctx.in_h_mode=False;f.ctx.view_rotation_allowed=True;f.ctx.view_movement_allowed=True
        for x,y in ((0,1),(1,0),(1,1),(0,0)):
            f.analog[key(hand,'Thumbstick_X')]=x;f.analog[key(hand,'Thumbstick_Y')]=y;tick(f,m)
            assert not m.readiness().view_rotation_scope and not m.readiness().turn_axes_scope
            assert f.active_context is None and f.adds==0 and len(f.mappings)==0
        f.ctx.in_dance=True;tick(f,m)
        assert f.active_context is None and f.adds==0 and len(f.mappings)==0
        f.ctx.in_dance=False;f.ctx.in_h_mode=True;f.ctx.native_trigger_priority=True;tick(f,m)
        assert f.active_context is None and f.adds==0 and len(f.mappings)==0
        f.ctx.native_trigger_priority=False
        f.ctx.in_h_mode=True;tick(f,m)
        assert f.active_context is not None and f.adds==1
        assert m.readiness().view_rotation_scope and not m.readiness().turn_axes_scope
        f.analog[key(hand,'Grip_Axis')]=1
        for x,y,on in ((0,1,True),(1,1,True),(.7,.9,True),(.9,.2,True),(0,0,False)):
            f.analog[key(hand,'Thumbstick_X')]=x;f.analog[key(hand,'Thumbstick_Y')]=y;tick(f,m)
            assert m.readiness().turn_axes_scope==on
            for v in h_mappings(f,hand):
                eligible=v.Key.KeyName.text.endswith('Thumbstick_X') or v.Key.KeyName.text.endswith('Thumbstick_Y') or v.Key.KeyName.text.endswith('Thumbstick_2D')
                expected=.01 if eligible and on else h_off_threshold(v)
            assert abs(v.Action.Triggers[1].ActuationThreshold-expected)<1e-6
        f.analog[key(hand,'Grip_Axis')]=0;f.ctx.grip_active=True
        f.analog[key(hand,'Thumbstick_X')]=.9;f.analog[key(hand,'Thumbstick_Y')]=.2;tick(f,m)
        assert m.readiness().turn_axes_scope and m.readiness().view_grip and f.ctx.view_grip_down==True
        f.ctx.grip_active=False;f.analog[key(hand,'Thumbstick_X')]=0;tick(f,m)
        assert not m.readiness().view_grip and f.ctx.view_grip_down==False
        f.analog[key(hand,'Thumbstick_X')]=1;f.analog[key(hand,'Trigger_Axis')]=.3;tick(f,m)
        assert not m.readiness().turn_axes_scope
        f.ctx.menu_click_route_ready=True;f.ctx.menu_pointer_pressed=True;f.ctx.ui_trigger_hover=True;tick(f,m)
        assert m.readiness().menu_click_scope and not m.readiness().view_rotation_scope
        for v in h_mappings(f,hand):
            expected=.01 if v.Key.KeyName.text.endswith('Trigger_Axis') else h_off_threshold(v)
            assert abs(v.Action.Triggers[1].ActuationThreshold-expected)<1e-6
    return {'idle_dance_and_deployment_preview_have_no_BetterVR_context_or_mappings':True,
            'H_Grip_X_or_Y_consumes_both_continuous_view_axes':True,
            'translation_owner_keeps_turn_chord_when_raw_Grip_snapshot_is_zero':True,
            'neutral_and_held_Trigger_do_not_enable_turn_axes':True,
            'owned_UI_click_scope_alone_enables_plain_Trigger':True}


def turn_axes_positive_echo_and_lifecycle():
    f,m,_=fixture();f.ctx.view_rotation_allowed=True;f.ctx.view_movement_allowed=True;tick(f,m)
    f.bad_axes_echo=True;f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Thumbstick_X')]=1
    r=tick(f,m);assert r.error and f.closes==1 and not m.readiness().turn_axes_scope
    f,m,_=fixture(native=True);f.ctx.view_rotation_allowed=True;f.ctx.view_movement_allowed=True
    f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Thumbstick_X')]=1;tick(f,m)
    creates=f.creates;adds=f.adds
    for _ in range(20):tick(f,m)
    assert f.creates==creates and f.adds==adds and m.readiness().turn_axes_scope
    f.ctx.native_trigger_priority=None;tick(f,m);assert not m.readiness().view_rotation_scope and not m.readiness().turn_axes_scope
    return {'new_fifth_scope_requires_positive_axis_readback':True,'stable_turn_axis_scope_never_rebuilds_context':True,'unknown_native_preview_scope_keeps_turn_axes_off':True}


def unknown_ui_blocks_camera_scopes_but_keeps_menu_access():
    for hand in ('Right','Left'):
        f,m,_=fixture(hand,native=True)
        f.ctx.view_rotation_allowed=True;f.ctx.view_movement_allowed=True;f.ctx.h_controls_scope_ready=True
        f.ctx.ui_trigger_hover=None
        release(f,m,hand);combo(f,m,hand)
        assert actions(f)==[] and not m.readiness().armed
        assert not m.readiness().h_controls_scope and m.readiness().view_rotation_scope
        f.ctx.ui_trigger_hover=False;tick(f,m)
        assert actions(f)==[] # Held on recovery cannot become a new POV command.
        release(f,m,hand);combo(f,m,hand)
        assert actions(f)==['toggle']
        release(f,m,hand);f.ctx.ui_trigger_hover=None;f.down[akey(hand)]=True
        tick(f,m);assert actions(f)==['toggle','menu']
    return {'unknown_hover_blocks_primary_POV_combo_H_pose_but_stick_permission_is_separate':True,
            'known_false_recovery_requires_release_and_first_A_X_menu_remains_available':True}


def existing_pointer_capture_retains_ui_consumption_without_new_camera_actions():
    for hand in ('Right','Left'):
        f,m,_=fixture(hand,native=True)
        f.ctx.menu_click_route_ready=True;f.ctx.menu_pointer_pressed=True
        f.ctx.ui_trigger_hover=True;f.ctx.view_rotation_allowed=False
        release(f,m,hand);f.analog[key(hand,'Trigger_Axis')]=1;tick(f,m)
        creates=f.creates;adds=f.adds;scope_calls=f.scope_calls
        # The adapter has an owned press, so hover false/unknown retain the
        # same UI scope. This bool is not inferred from arbitrary raw holds.
        for hover in (False,None,False):
            f.ctx.ui_trigger_hover=hover;tick(f,m)
            assert m.readiness().menu_click_scope and not m.readiness().view_rotation_scope
            assert not m.readiness().h_controls_scope and actions(f)==[]
            assert f.creates==creates and f.adds==adds and f.scope_calls==scope_calls
            for entry in h_mappings(f,hand):
                off=1.5 if entry.Action.ValueType==2 else 1.1
                expected=.01 if entry.Key.KeyName.text.endswith('Trigger_Axis') else off
                assert abs(entry.Action.Triggers[1].ActuationThreshold-expected)<1e-6
        f.ctx.menu_pointer_pressed=False;f.ctx.menu_click_route_ready=False
        f.ctx.ui_trigger_hover=False;tick(f,m)
        assert not m.readiness().menu_click_scope and actions(f)==[]
    return {'owned_capture_retains_primary_UI_Trigger_consumption_across_hover_loss_and_unknown':True,
            'no_new_POV_command_no_axis_consumption_no_context_rebuild_or_scope_rewrite':True}


def deadzone_zero_default_and_grip_stick_level():
    f,m,lua=fixture()
    f.config.view_rotation=lua.table_from({'deadzone':0})
    f.ctx.view_rotation_allowed=True;f.ctx.view_movement_allowed=True
    tick(f,m);assert not m.readiness().turn_axes_scope
    f.analog['OculusTouch_Right_Grip_Axis']=1;f.analog['OculusTouch_Right_Thumbstick_X']=0
    tick(f,m);assert not m.readiness().turn_axes_scope
    f.analog['OculusTouch_Right_Thumbstick_X']=0.05
    tick(f,m);assert m.readiness().turn_axes_scope
    f2,m2,_=fixture()
    f2.ctx.view_rotation_allowed=True;f2.ctx.view_movement_allowed=True
    tick(f2,m2);f2.analog['OculusTouch_Right_Grip_Axis']=1;f2.analog['OculusTouch_Right_Thumbstick_X']=0.3
    tick(f2,m2);assert m2.readiness().turn_axes_scope
    f3,m3,lua3=fixture()
    f3.ctx.view_rotation_allowed=True;f3.ctx.view_movement_allowed=True
    lua3.execute('local f=...; f.ctx.view_level=function() return {changed=true,pitch=0} end',f3)
    tick(f3,m3)
    f3.analog['OculusTouch_Right_Grip_Axis']=1;f3.down['OculusTouch_Right_Thumbstick_Click']=True
    tick(f3,m3);assert actions(f3)==['level']
    f3.analog['OculusTouch_Right_Grip_Axis']=0;f3.down['OculusTouch_Right_Thumbstick_Click']=False
    tick(f3,m3);f3.down['OculusTouch_Right_Thumbstick_Click']=True
    tick(f3,m3);assert actions(f3)==['level','cycle']
    return {'zero_deadzone_accepted_without_error':True,'default_deadzone_aligned_to_0_25':True,'grip_stick_click_fires_level_without_blocking_cycle':True}


cases=[]
for name,fn in [('deadzone_zero_default_and_grip_stick_level',deadzone_zero_default_and_grip_stick_level),
                ('Demo_A_combo_stick_press_edges',Demo_edges_and_repeat),
                ('selected_hand_and_B_Y_native_preservation',selected_hand_and_native_buttons),
                ('state_recovery_and_Trigger_scope',state_recovery_and_trigger_scope),
                ('initial_hold_failure_and_callback_exception',initial_hold_failure_and_exception),
                ('reset_shared_Grip_consumer_and_discard',reset_shared_consumer_and_discard),
                ('actual_native_nine_primary_mapping_Chord_constructor',native_context_shape_and_gate),
                ('actual_native_constructor_failure_rollback',native_construction_failure_rollback),
                ('callable_FName_and_invalid_constructor_contract',callable_FName_contract),
                ('H_scope_primary_axis_Trigger_keys_and_native_pass_through_gates',h_scope_native_keys_and_pass_through_gates),
                ('H_scope_camera_fire_menu_and_primary_release_reentry',h_scope_fire_release_and_reentry),
                ('H_scope_positive_echo_and_legacy_factory_compatibility',h_scope_factory_echo_and_legacy_compatibility),
                ('H_scope_native_readback_context_idempotence_and_cleanup',h_scope_native_readback_and_lifecycle),
                ('reflected_interface_with_TrivialObject_members',reflected_interface_contract),
                ('opposite_native_Grip_pass_through_and_camera_owner_guard',opposite_native_controls_and_camera_owner_guard),
                ('menu_Trigger_scope_and_shared_frame_budget',menu_trigger_scope_and_shared_frame_budget),
                ('idle_native_and_H_Grip_stick_consumption',idle_rotation_does_not_consume_stick_and_ui_has_priority),
                ('turn_axes_positive_echo_and_lifecycle',turn_axes_positive_echo_and_lifecycle),
                ('unknown_hover_camera_scope_fail_closed_menu_available',unknown_ui_blocks_camera_scopes_but_keeps_menu_access),
                ('existing_owned_UI_capture_retains_Trigger_consumption',existing_pointer_capture_retains_ui_consumption_without_new_camera_actions)]:
    try:cases.append({'name':name,'passed':True,'details':fn()})
    except Exception as exc:
        cases.append({'name':name,'passed':False,'error':str(exc),'traceback':traceback.format_exc()})
unchanged=SOURCE_PATH.read_bytes()==SOURCE
result={'scope':'actual final Demo-style singlehand.lua via Lupa; prepared candidate consumer plus native reflected construction/readback/rollback mocks',
        'passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
        'source_sha256':{'singlehand.lua':hashlib.sha256(SOURCE).hexdigest()},
        'source_unchanged_during_verification':unchanged,
        'limits':'Reflection and factory mocks check contract/state logic only. They do not prove real Enhanced Input consumption, original native Trigger dispatch, game or headset behavior.'}
(ROOT/'singlehand-verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
raise SystemExit(0 if result['passed'] else 1)
