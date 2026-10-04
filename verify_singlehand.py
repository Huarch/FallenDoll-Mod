"""Execute final Demo-style singlehand.lua with reflected Enhanced Input mocks."""
import hashlib
import json
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SOURCE_PATH=ROOT/'fd_firstperson_stabilizer/Scripts/singlehand.lua'
SOURCE=SOURCE_PATH.read_bytes()
FIXTURE=r'''
local f={down={},analog={},queries={},actions={},ready=true,prepared=true,creates=0,closes=0,
 scope=false,scope_calls=0,mappings={},objects={},adds=0,removes=0,classes={}}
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
   ready=function()return f.ready end,close=function()f.closes=f.closes+1 end,
   set_scope=function(enabled)f.scope=enabled;f.scope_calls=f.scope_calls+1;return f.scope_failure~=true end}
end
f.ctx={pc=pc,pawn=pawn,key='world:pc:pawn',singlehand_identity='one',singlehand_mode='pov:closed',
 singlehand_allowed=true,singlehand_tracked=true,in_pov=true,in_h_mode=true,
 tracking=true,menu_open=false,in_dance=false,menu_allowed=true,menu_ready=true,grip_allowed=true}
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
 local o=object(class.kind);f.objects[#f.objects+1]=o
 if class.kind=='/Script/EnhancedInput.InputTriggerDown'then
  setmetatable(o,{__index=function(t,k)if k=='ActuationThreshold'then return rawget(t,'threshold_value')end end,
   __newindex=function(t,k,v)
    if k=='ActuationThreshold'then rawset(t,'threshold_value',(f.bad_threshold or f.reject_scope) and 0 or v)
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
    assert actions(f)==['menu','cycle','recenter']
    release(f,m);combo(f,m)
    assert actions(f)==['menu','cycle','recenter','recenter']
    f,m,_=fixture();f.ctx.in_pov=False;f.ctx.singlehand_mode='free:Hclosed';tick(f,m);combo(f,m)
    assert actions(f)==['enter']
    return {'A_menu_and_stick_cycle_are_press_edges':True,
            'same_hand_Grip_Trigger_enters_or_repeatedly_recenters_without_exit':True}


def selected_hand_and_native_buttons():
    f,m,_=fixture('Left');tick(f,m)
    f.down[akey('Left')]=True;tick(f,m);release(f,m,'Left');combo(f,m,'Left')
    assert actions(f)==['menu','recenter']
    assert set(f.queries.keys())=={akey('Left'),key('Left','Thumbstick_Click'),key('Left','Grip_Axis'),key('Left','Trigger_Axis')}
    f.down[key('Left','Y_Click')]=True;f.down[key('Right','A_Click')]=True
    f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Trigger_Axis')]=1
    tick(f,m);assert actions(f)==['menu','recenter']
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
        if change!='mode':assert f.scope==False,change
        f.ctx.singlehand_tracked=True;f.ctx.menu_open=False;f.ctx.in_h_mode=True;f.ready=True
        f.ctx.singlehand_mode='pov:restored';tick(f,m)
        assert actions(f)==[]
        release(f,m);combo(f,m);assert actions(f)==['recenter']
        assert f.creates==1 and f.closes==0
    return {'mode_menu_tracking_Hscope_and_consumer_loss_disarm_combo':True,
            'recovery_requires_release_without_rebuilding_context':True,
            'Trigger_chord_disabled_outside_closed_tracked_Hscope':True}


def initial_hold_failure_and_exception():
    f,m,_=fixture();f.analog[key('Right','Grip_Axis')]=1;f.analog[key('Right','Trigger_Axis')]=1
    tick(f,m);tick(f,m);assert actions(f)==[]
    release(f,m);combo(f,m);assert actions(f)==['recenter']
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
    assert len(f.mappings)==6 and f.adds==1
    mapped=[f.mappings[i] for i in range(1,7)]
    assert mapped[0].Key.KeyName.text==key('Right','Grip_Axis')
    assert mapped[0].Action.bConsumeInput==False and mapped[0].Action.ValueType==1
    gate_action=mapped[0].Action;assert len(gate_action.Triggers)==1
    gate_down=gate_action.Triggers[1]
    consumed_grips=[entry for entry in mapped if entry.Key.KeyName.text.endswith('Grip_Axis') and entry.Action.bConsumeInput==True]
    assert {entry.Key.KeyName.text for entry in consumed_grips}=={key('Left','Grip_Axis'),key('Right','Grip_Axis')}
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
    return {'actual_native_constructor_creates_six_expected_mappings_and_consumption_flags':True,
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
    assert f.adds==1 and actions(f)==['recenter']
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


def reflected_interface_contract():
    for name in ('AddMappingContext','RemoveMappingContext','HasMappingContext'):
        f,m,_=fixture(native=True)
        f.missing_interface='/Script/EnhancedInput.EnhancedInputSubsystemInterface:'+name
        result=tick(f,m)
        assert result.error is not None and f.creates==0 and f.adds==0 and not list(f.queries.keys())
    return {'noncallable_subsystem_members_are_default_in_all_native_cases':True,
            'reflected_UFunctions_receive_exact_subsystem_and_cover_add_query_cleanup':True,
            'missing_interface_entrypoint_refused_before_construction_or_polling':True}


cases=[]
for name,fn in [('Demo_A_combo_stick_press_edges',Demo_edges_and_repeat),
                ('selected_hand_and_B_Y_native_preservation',selected_hand_and_native_buttons),
                ('state_recovery_and_Trigger_scope',state_recovery_and_trigger_scope),
                ('initial_hold_failure_and_callback_exception',initial_hold_failure_and_exception),
                ('reset_shared_Grip_consumer_and_discard',reset_shared_consumer_and_discard),
                ('actual_native_six_mapping_Chord_constructor',native_context_shape_and_gate),
                ('actual_native_constructor_failure_rollback',native_construction_failure_rollback),
                ('callable_FName_and_invalid_constructor_contract',callable_FName_contract),
                ('reflected_interface_with_TrivialObject_members',reflected_interface_contract)]:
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
