-- Controller gestures use an opt-in transient Enhanced Input chord context.
-- Actual consumption and comfort still require a Touch headset A/B test.
-- Raw polling alone could also fire Playtest UI/Grab/HBlend actions.
-- HandLeft/HandRight are visual UObject components, not input-state structs.
local M={}
local profiles={
    touch={prefix='OculusTouch',grip='Grip_Axis',grip_analog=true},
    vive={prefix='Vive',grip='Grip_Click',grip_analog=false},
    mixed_reality={prefix='MixedReality',grip='Grip_Click',grip_analog=false},
    index_trackpad={prefix='ValveIndex',grip='Trackpad_Force',grip_analog=true},
}
M.profiles=profiles
local function finite(v) return type(v)=='number' and v==v and math.abs(v)<math.huge end
function M.open(config,log)
    log=log or function() end
    local options=config.gesture or {}
    local state={reason='controller gesture is disabled',active=false,armed=false}
    local binding
    local attempts=0
    local function report(reason)
        if state.reason~=reason then log('GESTURE: '..reason) end
        state.reason=reason
    end
    local function close_binding()
        if binding then
            local old=binding;binding=nil
            local ok,err=pcall(old.close)
            if not ok then log('GESTURE cleanup failed: '..tostring(err)) end
        end
        state.active=false;state.armed=false;state.key=nil;state.pc=nil
    end
    local function key(name)
        local okay,value=pcall(function()
            local result=FName(name)
            assert(result~=nil and result:ToString():lower()==name:lower(),'invalid FName result')
            return result
        end)
        assert(okay,'FName reflection constructor unavailable: '..tostring(value))
        return {KeyName=value} -- /Script/InputCore.Key.KeyName = NameProperty
    end
    local function valid(object) return object and object:IsValid() end
    local function same(a,b) return valid(a) and valid(b) and a:GetAddress()==b:GetAddress() end
    local function native_consumer(pc,profile_name,profile)
        assert(options.experimental_native_mapping==true,'native gesture mapping is an optional unverified experiment')
        assert(profile_name=='touch','only the confirmed Oculus Touch controller candidate is implemented')
        assert(attempts<8,'native mapping preparation limit reached; restart to retry')
        attempts=attempts+1
        local function find(path)
            local value=StaticFindObject(path)
            assert(valid(value),'reflection object unavailable: '..path)
            return value
        end
        local classes={context=find('/Script/EnhancedInput.InputMappingContext'),
            action=find('/Script/EnhancedInput.InputAction'),chord=find('/Script/EnhancedInput.InputTriggerChordAction'),
            down=find('/Script/EnhancedInput.InputTriggerDown')}
        local subsystem_class=find('/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem')
        local library=find('/Script/Engine.Default__SubsystemBlueprintLibrary')
        local getter=find('/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController')
        local subsystem=getter(library,pc,subsystem_class)
        assert(valid(subsystem),'current local player Enhanced Input subsystem unavailable')
        -- Validate rollback and query entry points before any input mutation.
        find('/Script/EnhancedInput.InputMappingContext:MapKey')
        local add_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:AddMappingContext')
        local remove_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:RemoveMappingContext')
        local has_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext')
        local context=StaticConstructObject(classes.context,pc,0,0,0)
        assert(valid(context),'transient InputMappingContext construction failed')
        local added=false
        local function remove()
            -- Remove only this newly allocated context; native game mappings stay.
            if added and valid(subsystem) and valid(context) then
                remove_context(subsystem,context,{bIgnoreAllPressedKeysUntilRelease=true,bForceImmediately=true,bNotifyUserSettings=false})
                assert(has_context(subsystem,context,{})~=true,'native input context cleanup did not remove the candidate')
            end
            added=false
        end
        local objects={context};local expected={}
        local function construct(class,outer)
            local value=StaticConstructObject(class,outer,0,0,0)
            assert(valid(value),'transient input object construction failed')
            objects[#objects+1]=value;return value
        end
        local function set_triggers(action,list)
            -- This assignment is capability checked; unsupported UE4SS array
            -- conversion aborts before AddMappingContext, with a concrete reason.
            action.Triggers=list
            local actual=action.Triggers
            assert(#actual==#list,'UE4SS action Triggers array write is unsupported')
            local retained={}
            if type(actual.ForEach)=='function' then
                -- ForEach traverses UE storage order, independent of wrapper's
                -- numeric subscript base; callback parameters are remote values.
                actual:ForEach(function(_,element)retained[#retained+1]=element:get() end)
            else
                assert(type(actual)=='table','Triggers has neither a native ForEach interface nor a Lua array')
                for _,value in ipairs(actual) do retained[#retained+1]=value end
            end
            assert(#retained==#list,'action Triggers enumeration is incomplete')
            for i,value in ipairs(list) do assert(same(retained[i],value),'action Triggers array did not retain object') end
        end
        local priority=options.mapping_priority or 10000
        assert(type(priority)=='number' and priority>=1000 and priority<2147483647 and priority%1==0,'invalid gesture mapping priority')
        local okay,problem=pcall(function()
            for _,hand in ipairs({'Left','Right'}) do
                local grip=construct(classes.action,context)
                grip.ValueType=1;grip.bConsumeInput=false
                assert(grip.ValueType==1 and grip.bConsumeInput==false,'grip action settings did not retain values')
                local grip_down=construct(classes.down,grip)
                grip_down.ActuationThreshold=options.press_threshold or 0.8
                set_triggers(grip,{grip_down})
                local trigger=construct(classes.action,context)
                trigger.ValueType=1;trigger.bConsumeInput=true
                assert(trigger.ValueType==1 and trigger.bConsumeInput==true,'consuming trigger action settings did not retain values')
                local chord=construct(classes.chord,trigger)
                chord.ChordAction=grip
                assert(same(chord.ChordAction,grip),'same-hand ChordAction reflection write failed')
                local down=construct(classes.down,trigger)
                down.ActuationThreshold=options.press_threshold or 0.8
                set_triggers(trigger,{chord,down})
                local grip_key=key(profile.prefix..'_'..hand..'_'..profile.grip)
                local trigger_key=key(profile.prefix..'_'..hand..'_Trigger_Axis')
                local gm=context:MapKey(grip,grip_key)
                assert(gm and same(gm.Action,grip),'Grip MapKey did not return the expected action')
                local tm=context:MapKey(trigger,trigger_key)
                assert(tm and same(tm.Action,trigger),'Trigger MapKey did not return the expected action')
                expected[#expected+1]={action=trigger,chord=chord,grip=grip}
            end
            -- Mark first so a throw after an engine-side add still rolls back.
            added=true
            add_context(subsystem,context,priority,{bIgnoreAllPressedKeysUntilRelease=true,bForceImmediately=true,bNotifyUserSettings=false})
            local found_priority={}
            assert(has_context(subsystem,context,found_priority)==true,'new chord InputMappingContext is not active')
        end)
        if not okay then pcall(remove);error('transient chord mapping preparation failed: '..tostring(problem)) end
        return {profile=profile_name,prepared=true,objects=objects,context=context,
            ready=function()
                if not added or not valid(pc) or not valid(context) or not valid(subsystem) then return false end
                if has_context(subsystem,context,{})~=true then return false end
                for _,item in ipairs(expected) do
                    if not same(item.chord.ChordAction,item.grip) or item.action.bConsumeInput~=true then return false end
                end
                return true
            end,close=remove}
    end
    local function sample(pc,k,analog,was_down)
        if analog then
            local v=pc:GetInputAnalogKeyState(k)
            assert(finite(v),'input analog value is invalid')
            assert(v>=-0.01 and v<=1.01,'input analog value is outside the mapped range')
            local press=options.press_threshold or 0.8
            local release=options.release_threshold or 0.25
            assert(finite(press) and finite(release) and 0<=release and release<press and press<=1,'invalid gesture thresholds')
            return was_down and v>release or v>=press
        end
        local v=pc:IsInputKeyDown(k)
        assert(type(v)=='boolean','input key state is not boolean')
        return v
    end
    local function activate(ctx)
        local profile=profiles[options.profile]
        if not profile then report('choose an explicit supported controller profile');return false end
        local keys={}
        local built,problem=pcall(function()
            for _,hand in ipairs({'Left','Right'}) do
                keys[hand]={grip=key(profile.prefix..'_'..hand..'_'..profile.grip),
                    trigger=key(profile.prefix..'_'..hand..'_Trigger_Axis')}
            end
        end)
        if not built then report('input key reflection unavailable: '..tostring(problem));return false end
        local factory=options.consumer_factory
        if type(factory)~='function' and options.experimental_native_mapping==true then factory=native_consumer end
        if type(factory)~='function' then
            report('inactive: native chord consumption and reflection container writes are unverified; use keyboard shortcuts')
            return false
        end
        local ok,result=pcall(factory,ctx.pc,options.profile,profile)
        if not ok then report('native chord consumer unavailable: '..tostring(result));return false end
        local prepared=type(result)=='table' and result.prepared==true and options.experimental_native_mapping==true
        local verified=type(result)=='table' and result.verified==true and result.build_verified==true and result.device_verified==true
        if type(result)~='table' or not (prepared or verified) or result.profile~=options.profile
            or type(result.ready)~='function' or type(result.close)~='function' then
            if type(result)=='table' and type(result.close)=='function' then pcall(result.close) end
            report('inactive: native consumer has not passed build/device and single-trigger checks')
            return false
        end
        binding=result
        binding.keys=keys
        state.key=ctx.key;state.pc=ctx.pc;state.active=true;state.armed=false
        state.hands={Left={grip=false,trigger=false},Right={grip=false,trigger=false}}
        report('waiting for all grip and trigger controls to release')
        return true
    end
    return {
        tick=function(ctx,on_combo)
            if options.enabled~=true then close_binding();report('controller gesture is disabled');return false end
            if not ctx or ctx.in_h_mode~=true or ctx.menu_open~=false or not ctx.pc or not ctx.key then
                close_binding();report('inactive: requires a local H session and a confirmed closed menu');return false
            end
            if state.active and (state.key~=ctx.key or state.pc~=ctx.pc) then close_binding() end
            if not state.active and not activate(ctx) then return false end
            local okay,consumer_ready=pcall(binding.ready)
            if not okay or consumer_ready~=true then close_binding();report('native chord consumer lost readiness');return false end
            local ok,err=pcall(function()
                local profile=profiles[options.profile]
                for _,hand in ipairs({'Left','Right'}) do
                    local h=state.hands[hand];local k=binding.keys[hand]
                    h.grip=sample(ctx.pc,k.grip,profile.grip_analog,h.grip)
                    h.trigger=sample(ctx.pc,k.trigger,true,h.trigger)
                end
            end)
            if not ok then close_binding();report('inactive: raw key reading failed: '..tostring(err));return false end
            local left,right=state.hands.Left,state.hands.Right
            local released=not left.grip and not left.trigger and not right.grip and not right.trigger
            if released then state.armed=true;report('ready');return false end
            local hand=left.grip and left.trigger and 'Left' or right.grip and right.trigger and 'Right' or nil
            if hand and state.armed then
                state.armed=false -- latch before invoking the entry/recenter callback
                report('same-hand '..hand..' grip + trigger: enter or recenter once')
                local fired,problem=pcall(on_combo,ctx,hand)
                if not fired then report('gesture callback failed: '..tostring(problem)) end
                return fired
            end
            return false
        end,
        reset=function() close_binding();report('reset; waiting for valid local input context') end,
        readiness=function() return {active=state.active,armed=state.armed,experimental=options.experimental_native_mapping==true,reason=state.reason} end,
    }
end
return M
