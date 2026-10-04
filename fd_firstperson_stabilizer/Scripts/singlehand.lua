-- Demo-style Touch controls. This module alone owns the shared context.
-- B/Y stay native. Stick axes/Trigger pass through outside scoped H controls.
-- The opposite controller, including its native Grip, has no owned mappings.
-- Headset consumption validation is pending.
local M={}
local function finite(v)return type(v)=='number' and v==v and math.abs(v)<1e12 end
local function valid(o)
    local ok,v=pcall(function()return o~=nil and o:IsValid()end);return ok and v==true
end
local function same(a,b)
    if not valid(a) or not valid(b)then return false end
    local ok,v=pcall(function()return a:GetAddress()==b:GetAddress()end);return ok and v==true
end
function M.open(config,log)
    local options=config.singlehand or {};log=log or function()end
    local identity,pc,pawn,hand,binding,attempted,keys
    local consumer_ready=false;local reason='waiting for a verified single-hand VR context'
    local h_controls_scope=false
    local menu_click_scope=false
    local view_rotation_scope=false
    local applied_scope,applied_h,applied_menu,applied_view,applied_turn_axes
    local turn_axes_scope=false
    local logic={}
    local function report(v)if reason~=v then reason=v;log('SINGLE HAND: '..v)end end
    local function clear(mode)
        logic={mode=mode,button_armed=false,combo_armed=false,a=false,stick=false,grip=false,
            trigger=false,holding=false,suppress_grip=false}
    end
    clear()
    local function close_binding()
        if binding then
            local old=binding;binding=nil
            local ok,e=pcall(old.close);if not ok then report('own single-hand consumer cleanup failed: '..tostring(e))end
        end
        consumer_ready=false
        h_controls_scope=false
        menu_click_scope=false;view_rotation_scope=false
        applied_scope=nil;applied_h=nil;applied_menu=nil;applied_view=nil;applied_turn_axes=nil;turn_axes_scope=false
    end
    local function scope(enabled,h_enabled,menu_enabled,view_enabled,turn_axes_active)
        if not binding then return false end
        h_enabled=h_enabled==true
        menu_enabled=menu_enabled==true
        view_enabled=view_enabled==true
        turn_axes_active=view_enabled and turn_axes_active==true
        -- Native ready() has already checked the retained thresholds this frame.
        -- Do not rewrite the same reflected trigger properties on every tick.
        if applied_scope==enabled and applied_h==h_enabled and applied_menu==menu_enabled and applied_view==view_enabled
            and applied_turn_axes==turn_axes_active then return true end
        local ok,v,h_retained,menu_retained,view_retained,axes_retained=pcall(binding.set_scope,enabled,h_enabled,menu_enabled,view_enabled,turn_axes_active)
        -- Legacy consumers can still provide the original chord-only scope.
        -- A new H-control request must positively confirm its separate gate.
        if not ok or v~=true or (h_enabled and h_retained~=true)
            or (h_retained~=nil and h_retained~=h_enabled)
            or (menu_enabled and menu_retained~=true)
            or (menu_retained~=nil and menu_retained~=menu_enabled)
            or (view_enabled and view_retained~=true)
            or (view_retained~=nil and view_retained~=view_enabled)
            or (turn_axes_active and axes_retained~=true)
            or (axes_retained~=nil and axes_retained~=turn_axes_active) then
            close_binding();error('single-hand scope did not retain the requested chord/H-control gate threshold')
        end
        h_controls_scope=h_enabled;menu_click_scope=menu_enabled;view_rotation_scope=view_enabled
        turn_axes_scope=turn_axes_active
        applied_scope=enabled;applied_h=h_enabled;applied_menu=menu_enabled;applied_view=view_enabled
        applied_turn_axes=turn_axes_active;return true
    end
    local function key(name)
        local okay,value=pcall(function()
            local result=FName(name)
            assert(result~=nil and result:ToString():lower()==name:lower(),'invalid FName result')
            return result
        end)
        assert(okay,'FName/FKey constructor unavailable: '..tostring(value))
        return {KeyName=value}
    end
    local function native_consumer(controller)
        assert(options.experimental_native_mapping==true,'native single-hand consumption is an unverified experiment')
        assert(type(StaticConstructObject)=='function','transient UObject construction unavailable')
        local function find(path)
            local value=StaticFindObject(path);assert(valid(value),'reflection object unavailable: '..path);return value
        end
        local c={context=find('/Script/EnhancedInput.InputMappingContext'),action=find('/Script/EnhancedInput.InputAction'),
            down=find('/Script/EnhancedInput.InputTriggerDown'),chord=find('/Script/EnhancedInput.InputTriggerChordAction')}
        local sc=find('/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem')
        local lib=find('/Script/Engine.Default__SubsystemBlueprintLibrary')
        local getter=find('/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController')
        find('/Script/EnhancedInput.InputMappingContext:MapKey')
        -- Interface members on the subsystem may be noncallable TrivialObjects.
        local add_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:AddMappingContext')
        local remove_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:RemoveMappingContext')
        local has_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext')
        local subsystem=getter(lib,controller,sc);assert(valid(subsystem),'local Enhanced Input subsystem unavailable')
        local priority=options.mapping_priority or options.priority or 30000
        assert(finite(priority) and priority>=1000 and priority<2147483647 and priority%1==0,'invalid single-hand mapping priority')
        local context=StaticConstructObject(c.context,controller,0,0,0)
        assert(valid(context),'transient single-hand context construction failed')
        local added=false;local objects={context};local expected={}
        local function remove()
            if added and valid(subsystem) and valid(context)then
                remove_context(subsystem,context,{bIgnoreAllPressedKeysUntilRelease=true,bForceImmediately=true,bNotifyUserSettings=false})
                assert(has_context(subsystem,context,{})~=true,'own single-hand context was not removed')
            end
            added=false
        end
        local function construct(class,outer)
            local v=StaticConstructObject(class,outer,0,0,0);assert(valid(v),'transient single-hand input object construction failed')
            objects[#objects+1]=v;return v
        end
        local function retained(action,list)
            local actual=action.Triggers;if actual==nil or #actual~=#list then return false end
            local values={}
            if type(actual.ForEach)=='function'then
                actual:ForEach(function(_,e)values[#values+1]=e:get()end)
            else
                if type(actual)~='table'then return false end
                for _,v in ipairs(actual)do values[#values+1]=v end
            end
            if #values~=#list then return false end
            for i,v in ipairs(list)do if not same(values[i],v)then return false end end
            return true
        end
        local function action(kind,consume)
            local v=construct(c.action,context);v.ValueType=kind;v.bConsumeInput=consume
            assert(v.ValueType==kind and v.bConsumeInput==consume,'single-hand action settings did not retain values')
            assert(retained(v,{}),'new single-hand action must have empty Triggers')
            local item={action=v,kind=kind,consume=consume,triggers={}};expected[#expected+1]=item
            return v,item
        end
        local function set_triggers(a,item,list)
            a.Triggers=list;assert(retained(a,list),'single-hand Triggers array did not retain objects');item.triggers=list
        end
        local function map(a,k)
            local v=context:MapKey(a,k);assert(v and same(v.Action,a),'single-hand MapKey did not retain the expected action')
        end
        local gate,gate_down,chord,trigger_down;local threshold=1.1
        local h_downs={};local h_active=false;local menu_active=false;local view_active=false;local turn_axes=false
        local ok,problem=pcall(function()
            local item;gate,item=action(1,false)
            gate_down=construct(c.down,gate);gate_down.ActuationThreshold=threshold
            assert(finite(gate_down.ActuationThreshold) and math.abs(gate_down.ActuationThreshold-threshold)<1e-5,'Grip gate threshold write failed')
            set_triggers(gate,item,{gate_down})
            -- The nonconsuming gate precedes the duplicate consuming Grip key.
            map(gate,keys.grip)
            map(action(1,true),keys.grip)
            local trigger,ti=action(1,true)
            chord=construct(c.chord,trigger);chord.ChordAction=gate
            assert(same(chord.ChordAction,gate),'same-hand ChordAction reflection write failed')
            trigger_down=construct(c.down,trigger);trigger_down.ActuationThreshold=0.01
            assert(finite(trigger_down.ActuationThreshold) and math.abs(trigger_down.ActuationThreshold-0.01)<1e-5,'Trigger threshold write failed')
            set_triggers(trigger,ti,{chord,trigger_down});map(trigger,keys.trigger)
            map(action(0,true),keys.a);map(action(0,true),keys.stick)
            for _,entry in ipairs({{key=keys.x,kind=1,off=1.1,view=true},{key=keys.y,kind=1,off=1.1},
                {key=keys.trigger,kind=1,off=1.1,menu=true},{key=keys.xy,kind=2,off=1.5,view=true}})do
                -- Default input uses the combined 2D key. Its inactive gate
                -- must exceed sqrt(2), including full diagonal axis values.
                local h_action,hi=action(entry.kind,true)
                local down=construct(c.down,h_action);down.ActuationThreshold=entry.off
                assert(finite(down.ActuationThreshold) and math.abs(down.ActuationThreshold-entry.off)<1e-5,
                    'H-control threshold initialization failed')
                set_triggers(h_action,hi,{down});map(h_action,entry.key)
                h_downs[#h_downs+1]={trigger=down,off=entry.off,menu=entry.menu==true,view=entry.view==true}
            end
            added=true -- roll back even if Add throws after its engine-side effect
            add_context(subsystem,context,priority,{bIgnoreAllPressedKeysUntilRelease=true,bForceImmediately=true,bNotifyUserSettings=false})
            assert(has_context(subsystem,context,{})==true,'owned single-hand context is not active')
        end)
        if not ok then pcall(remove);error('single-hand consumer preparation failed: '..tostring(problem))end
        return {profile='touch',hand=hand,prepared=true,objects=objects,context=context,
            set_scope=function(enabled,h_enabled,menu_enabled,view_enabled,turn_axes_active)
                assert(type(enabled)=='boolean' and valid(gate_down),'invalid chord scope/gate')
                assert(type(h_enabled)=='boolean','invalid H-control scope')
                assert(type(menu_enabled)=='boolean','invalid menu-click scope')
                assert(type(view_enabled)=='boolean','invalid view rotation scope')
                assert(type(turn_axes_active)=='boolean','invalid turn axis scope')
                local requested=enabled and 0.8 or 1.1;gate_down.ActuationThreshold=requested
                assert(finite(gate_down.ActuationThreshold) and math.abs(gate_down.ActuationThreshold-requested)<1e-5,'chord gate threshold write did not retain value')
                for _,entry in ipairs(h_downs)do
                    local down=entry.trigger
                    local requested_h=((entry.menu and menu_enabled)
                        or (not entry.menu and (h_enabled or (entry.view and view_enabled and turn_axes_active)))) and 0.01 or entry.off
                    assert(valid(down),'H-control trigger was replaced')
                    down.ActuationThreshold=requested_h
                    assert(finite(down.ActuationThreshold) and math.abs(down.ActuationThreshold-requested_h)<1e-5,
                        'H-control threshold write did not retain value')
                end
                threshold=requested;h_active=h_enabled;menu_active=menu_enabled;view_active=view_enabled;turn_axes=turn_axes_active
                return true,h_enabled,menu_enabled,view_enabled,turn_axes_active
            end,
            ready=function()
                if not added or not valid(controller) or not valid(subsystem) or not valid(context)
                    or has_context(subsystem,context,{})~=true then return false end
                for _,item in ipairs(expected)do
                    if not valid(item.action) or item.action.ValueType~=item.kind or item.action.bConsumeInput~=item.consume
                        or not retained(item.action,item.triggers)then return false end
                end
                for _,entry in ipairs(h_downs)do
                    local down=entry.trigger
                    local expected_threshold=((entry.menu and menu_active)
                        or (not entry.menu and (h_active or (entry.view and view_active and turn_axes)))) and 0.01 or entry.off
                    if not valid(down) or not finite(down.ActuationThreshold)
                        or math.abs(down.ActuationThreshold-expected_threshold)>=1e-5 then return false end
                end
                return valid(gate_down) and valid(trigger_down) and valid(chord) and same(chord.ChordAction,gate)
                    and finite(gate_down.ActuationThreshold) and math.abs(gate_down.ActuationThreshold-threshold)<1e-5
                    and finite(trigger_down.ActuationThreshold) and math.abs(trigger_down.ActuationThreshold-0.01)<1e-5
            end,close=remove}
    end
    local function prepare(ctx)
        if binding then return true end
        if attempted then report('consumer preparation failed; no repeated construction in this lifecycle');return false end
        attempted=true;assert((options.profile or 'touch')=='touch','only the Touch single-hand profile is implemented')
        local prefix='OculusTouch_'..hand..'_'
        keys={a=key(prefix..(hand=='Right' and 'A_Click' or 'X_Click')),stick=key(prefix..'Thumbstick_Click'),
            grip=key(prefix..'Grip_Axis'),trigger=key(prefix..'Trigger_Axis'),
            x=key(prefix..'Thumbstick_X'),y=key(prefix..'Thumbstick_Y'),xy=key(prefix..'Thumbstick_2D')}
        local factory=options.consumer_factory;if type(factory)~='function'then factory=native_consumer end
        local v=factory(ctx.pc,'touch',{prefix='OculusTouch',hand=hand,grip='Grip_Axis',grip_analog=true})
        local prepared=type(v)=='table' and v.prepared==true and options.experimental_native_mapping==true
        local verified=type(v)=='table' and v.verified==true and v.build_verified==true and v.device_verified==true
        if type(v)~='table' or not(prepared or verified) or v.profile~='touch' or (v.hand~=nil and v.hand~=hand)
            or type(v.ready)~='function' or type(v.close)~='function' or type(v.set_scope)~='function'then
            if type(v)=='table' and type(v.close)=='function'then pcall(v.close)end
            error('single-hand consumer proof/ready/close/set_scope contract is unavailable')
        end
        binding=v;scope(false);return true
    end
    local function fire(ctx,action,on_action,result)
        -- Disable the chord before callbacks change mode. Preserve H Trigger
        -- protection during a camera action while the physical Trigger is held.
        -- Opening the menu must immediately return Trigger clicks to its UI.
        local keep_h=action~='menu' and h_controls_scope
        clear(ctx.singlehand_mode);scope(false,keep_h)
        assert(type(on_action)=='function','single-hand action callback unavailable')
        result.changed=true -- a callback can throw after an engine-side change
        local accepted=on_action(ctx,action);assert(type(accepted)=='boolean','single-hand action callback must return boolean')
        result.changed=accepted;result.fired=accepted;result.menu_requested=accepted and action=='menu'
        report(accepted and ('native '..action..' requested by '..hand..' hand') or ('native '..action..' declined; release controls before retrying'))
    end
    local function tick(ctx,on_action,result)
        if options.enabled~=true then close_binding();clear();report('single-hand controls disabled');return end
        if config.gesture and config.gesture.enabled==true then
            close_binding();clear();report('conflict: single-hand controls and legacy Grip+Trigger gesture cannot both be enabled');return
        end
        local selected=options.hand or 'Right';assert(selected=='Right' or selected=='Left','unsupported single-hand selection')
        if not ctx or type(ctx.singlehand_identity)~='string' or ctx.singlehand_identity=='' or not valid(ctx.pc) or not valid(ctx.pawn)then
            if binding then scope(false)end
            clear();consumer_ready=false;report('waiting for a verified single-hand VR context');return
        end
        if identity~=ctx.singlehand_identity or hand~=selected or not same(pc,ctx.pc) or not same(pawn,ctx.pawn)then
            close_binding();identity=ctx.singlehand_identity;pc=ctx.pc;pawn=ctx.pawn;hand=selected;attempted=false;clear()
        end
        if not prepare(ctx)then return end
        local ok,v=pcall(binding.ready);consumer_ready=ok and v==true
        if not consumer_ready then scope(false);clear();report('consumer lost readiness; release selected controls before recovery');return end
        if ctx.tracking~=true or ctx.singlehand_tracked~=true then
            scope(false);clear();report('tracking unavailable; release selected controls before recovery');return
        end
        assert(type(ctx.singlehand_mode)=='string' and ctx.singlehand_mode~='','unknown single-hand mode identity')
        if logic.mode~=ctx.singlehand_mode then clear(ctx.singlehand_mode);report('mode changed; release selected controls')end
        local press=options.press_threshold or 0.8;local release=options.release_threshold or 0.25
        assert(finite(press) and finite(release) and release>=0 and release<press and press<=1,'invalid single-hand thresholds')
        local a=ctx.pc:IsInputKeyDown(keys.a);local stick=ctx.pc:IsInputKeyDown(keys.stick)
        local grip=ctx.pc:GetInputAnalogKeyState(keys.grip);local trigger=ctx.pc:GetInputAnalogKeyState(keys.trigger)
        assert(type(a)=='boolean' and type(stick)=='boolean','single-hand digital state is not boolean')
        assert(finite(grip) and grip>=-0.01 and grip<=1.01 and finite(trigger) and trigger>=-0.01 and trigger<=1.01,'invalid single-hand analog sample')
        local a_edge=a and not logic.a;local stick_edge=stick and not logic.stick
        logic.a=a;logic.stick=stick;logic.grip=logic.grip and grip>release or grip>=press
        logic.trigger=logic.trigger and trigger>release or trigger>=press
        logic.holding=grip>release or trigger>release;logic.suppress_grip=trigger>release
        local x=ctx.pc:GetInputAnalogKeyState(keys.x);local y=ctx.pc:GetInputAnalogKeyState(keys.y)
        assert(finite(x) and finite(y) and math.abs(x)<=1.01 and math.abs(y)<=1.01,'invalid selected stick sample')
        ctx.view_axis_x=x;ctx.view_axis_y=y;ctx.view_axis_grip=grip
        local turn_dead=(config.view_rotation and config.view_rotation.deadzone) or .6
        assert(finite(turn_dead) and turn_dead>0 and turn_dead<=1,'invalid view stick deadzone')
        local horizontal=math.abs(x)>=turn_dead and math.abs(x)>math.abs(y)
            and trigger<=release and (ctx.in_h_mode~=true or logic.grip)
        local closed=ctx.menu_open==false and ctx.menu_visible~=true
        local camera_permission=ctx.singlehand_allowed==true
        if ctx.singlehand_camera_allowed~=nil then camera_permission=ctx.singlehand_camera_allowed==true end
        local camera_ready=camera_permission and ctx.in_h_mode==true and ctx.in_dance~=true and closed
            and ctx.ui_trigger_hover==false and ctx.menu_click_route_ready~=true
        scope(camera_ready,camera_ready and ctx.in_dance==false and ctx.h_controls_scope_ready==true,
            ctx.menu_click_route_ready==true,
            camera_permission and ctx.in_h_mode==true and ctx.view_rotation_allowed==true and ctx.view_movement_allowed==true
                and ctx.native_trigger_priority==false and ctx.menu_pointer_pressed~=true and closed,horizontal)
        local buttons_armed=logic.button_armed
        if not a and not stick then logic.button_armed=true end
        if grip<=release and trigger<=release then logic.combo_armed=true end
        -- A can open the menu while Grip is held, even in uncalibrated POV.
        if buttons_armed and a_edge then
            if ctx.menu_ready==true then fire(ctx,'menu',on_action,result)
            else clear(ctx.singlehand_mode);report('menu not ready; release selected controls')end
            return
        end
        if camera_ready and logic.combo_armed and logic.grip and logic.trigger then
            fire(ctx,ctx.in_pov==true and 'recenter' or 'enter',on_action,result);return
        end
        if not camera_ready then logic.combo_armed=false end
        if buttons_armed and stick_edge then
            if closed and camera_permission and (ctx.in_pov==true or ctx.in_dance==true)
                and grip<=release and trigger<=release then fire(ctx,'cycle',on_action,result)
            else clear(ctx.singlehand_mode);report('view cycle gate/menu/Grip is not ready')end
            return
        end
        report(logic.button_armed and (camera_ready and logic.combo_armed or not camera_ready) and 'ready' or 'waiting for selected controls to release')
    end
    return {
        tick=function(ctx,on_action)
            local result={changed=false,menu_requested=false,fired=false};local ok,e=pcall(tick,ctx,on_action,result)
            if not ok then
                if binding then pcall(scope,false)end
                clear();result.error=tostring(e);report('single-hand controls paused: '..result.error)
            end
            return result
        end,
        reset=function()if binding then pcall(scope,false)end;clear();report('reset; release selected controls')end,
        discard=function()
            close_binding();identity=nil;pc=nil;pawn=nil;hand=nil;keys=nil;attempted=false;clear();report('discarded own single-hand input context')
        end,
        grip_consumer=function(controller,profile)
            assert(profile=='touch' and binding and consumer_ready and same(controller,pc),'shared single-hand Grip consumer is not ready for this controller')
            local own=binding
            return {profile='touch',prepared=true,ready=function()
                if binding~=own or not consumer_ready or not same(controller,pc)then return false end
                -- singlehand.tick already validated this exact shared generation
                -- this frame. Grip must not enumerate its nine actions again.
                return true
            end,close=function()end}
        end,
        readiness=function()
            return {active=consumer_ready,consumer_ready=consumer_ready,reason=reason,hand=hand,
                h_controls_scope=h_controls_scope,
                menu_click_scope=menu_click_scope,
                view_rotation_scope=view_rotation_scope,
                turn_axes_scope=turn_axes_scope,
                armed=logic.combo_armed,button_armed=logic.button_armed,holding=logic.holding==true,
                suppress_grip=logic.suppress_grip==true,experimental=options.experimental_native_mapping==true}
        end,
    }
end
return M
