-- Translation-only Grip replacement. The two owned consuming Grip mappings
-- remain across menu/POV transitions; no Trigger/joystick/native grab is replayed.
-- Single-hand mode reserves both native Grip keys, but reads/animates only the
-- selected controller. The unused hand cannot end a drag or block release.
local M={}
local function valid(o)
    local okay,value=pcall(function()return o~=nil and o:IsValid() end)
    return okay and value==true
end
local function same(a,b)
    if not valid(a) or not valid(b) then return false end
    local okay,value=pcall(function()return a:GetAddress()==b:GetAddress() end)
    return okay and value==true
end
function M.open(math3d,config,log)
    local options=config.grip_controls or {}
    log=log or function()end
    local identity,pc,pawn,binding,attempted,consumer_ready
    local selected_hand
    local reason='waiting for a verified local Grip context'
    local logic={armed=false,hands={Left=false,Right=false}}
    local keys
    local function report(message)
        if selected_hand then
            message=message:gsub('both Grips',selected_hand..' Grip'):gsub('all Grips',selected_hand..' Grip')
        end
        if reason~=message then reason=message;log('GRIP CONTROLS: '..message) end
    end
    local function configured_hand()
        local single=config.singlehand
        if single==nil then return nil end -- older config keeps the dual-hand contract
        assert(type(single)=='table','invalid single-hand configuration')
        if single.enabled~=true then return nil end
        local hand=single.hand
        if hand==nil then hand='Right' end
        assert(hand=='Right' or hand=='Left','invalid selected Grip hand')
        return hand
    end
    local function clear(mode)
        logic={mode=mode,armed=false,hands={Left=false,Right=false}}
    end
    local function close_binding()
        if binding then
            local own=binding;binding=nil
            local okay,problem=pcall(own.close)
            if not okay then report('own Grip consumer cleanup failed: '..tostring(problem)) end
        end
        consumer_ready=false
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
        assert(options.experimental_native_mapping==true,'native Grip consumption is an unverified experiment')
        assert(type(StaticConstructObject)=='function','transient UObject construction unavailable')
        local function find(path)
            local value=StaticFindObject(path)
            assert(valid(value),'reflection object unavailable: '..path)
            return value
        end
        local context_class=find('/Script/EnhancedInput.InputMappingContext')
        local action_class=find('/Script/EnhancedInput.InputAction')
        local subsystem_class=find('/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem')
        local library=find('/Script/Engine.Default__SubsystemBlueprintLibrary')
        local getter=find('/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController')
        find('/Script/EnhancedInput.InputMappingContext:MapKey')
        -- Call reflected interface functions with their explicit subsystem owner.
        local add_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:AddMappingContext')
        local remove_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:RemoveMappingContext')
        local has_context=find('/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext')
        local subsystem=getter(library,controller,subsystem_class)
        assert(valid(subsystem),'local Enhanced Input subsystem unavailable')
        local priority=options.mapping_priority or 20000
        assert(math3d.finite(priority) and priority>=1000 and priority<2147483647
            and priority%1==0,'invalid Grip mapping priority')
        local context=StaticConstructObject(context_class,controller,0,0,0)
        assert(valid(context),'transient Grip context construction failed')
        local added=false
        local actions={}
        local function remove()
            -- This exact newly allocated context is the only removable object.
            if added and valid(subsystem) and valid(context) then
                remove_context(subsystem,context,{bIgnoreAllPressedKeysUntilRelease=true,
                    bForceImmediately=true,bNotifyUserSettings=false})
                assert(has_context(subsystem,context,{})~=true,'own Grip context was not removed')
            end
            added=false
        end
        local okay,problem=pcall(function()
            for _,hand in ipairs({'Left','Right'}) do
                local action=StaticConstructObject(action_class,context,0,0,0)
                assert(valid(action),'transient Grip action construction failed')
                action.ValueType=1;action.bConsumeInput=true
                assert(action.ValueType==1 and action.bConsumeInput==true,'consuming Grip action settings did not retain values')
                assert(action.Triggers~=nil and #action.Triggers==0,'Grip action must have no trigger objects')
                local mapped=context:MapKey(action,keys[hand])
                assert(mapped and same(mapped.Action,action),'Grip MapKey did not retain the expected action')
                actions[#actions+1]=action
            end
            -- Mark before the engine call, so an exception after Add still removes.
            added=true
            add_context(subsystem,context,priority,{bIgnoreAllPressedKeysUntilRelease=true,
                bForceImmediately=true,bNotifyUserSettings=false})
            assert(has_context(subsystem,context,{})==true,'owned Grip context is not active')
        end)
        if not okay then pcall(remove);error('Grip consumer preparation failed: '..tostring(problem)) end
        return {profile='touch',prepared=true,ready=function()
            if not valid(controller) or not valid(subsystem) or not valid(context)
                or has_context(subsystem,context,{})~=true then return false end
            for _,action in ipairs(actions) do
                if not valid(action) or action.ValueType~=1 or action.bConsumeInput~=true
                    or action.Triggers==nil or #action.Triggers~=0 then return false end
            end
            return true
        end,close=remove}
    end
    local function prepare(ctx)
        if binding then return true end
        if attempted then report('consumer preparation failed; no repeated construction in this lifecycle');return false end
        local available=options.consumer_available
        if type(available)=='function' then
            local okay,ready=pcall(available,ctx)
            if not okay then attempted=true;error('shared Grip consumer availability failed: '..tostring(ready))end
            if ready~=true then report('waiting for the shared experiment Grip consumer');return false end
        end
        attempted=true
        assert((options.profile or 'touch')=='touch','only the explicit Touch Grip profile is implemented')
        keys={Left=key('OculusTouch_Left_Grip_Axis'),Right=key('OculusTouch_Right_Grip_Axis')}
        local factory=options.consumer_factory
        if type(factory)~='function' then factory=native_consumer end
        local value=factory(ctx.pc,'touch',{prefix='OculusTouch',grip='Grip_Axis',grip_analog=true})
        local prepared=type(value)=='table' and value.prepared==true and options.experimental_native_mapping==true
        local verified=type(value)=='table' and value.verified==true
            and value.build_verified==true and value.device_verified==true
        if type(value)~='table' or not (prepared or verified) or value.profile~='touch'
            or type(value.ready)~='function' or type(value.close)~='function' then
            if type(value)=='table' and type(value.close)=='function' then pcall(value.close) end
            error('Grip consumer proof/ready/close contract is unavailable')
        end
        binding=value
        return true
    end
    local function vector_length(v)
        return math.sqrt(v.X*v.X+v.Y*v.Y+v.Z*v.Z)
    end
    local function sample(ctx,hand)
        local value=ctx.grip_sample(hand)
        assert(type(value)=='table','invalid Grip sample')
        return {position=math3d.vec(value.position),parent=math3d.transform(value.parent),
            pawn=math3d.transform(value.pawn),eye=math3d.vec(value.eye),tracked=value.tracked==true}
    end
    local function disarm(message)
        logic.owner=nil;logic.armed=false;report(message)
    end
    local function movement(ctx,down,edges,released,result)
        if ctx.singlehand_suppress_grip==true then
            disarm('single-hand action active; release both Grips before recovery');return
        end
        if ctx.tracking~=true then disarm('tracking unavailable; release both Grips before recovery');return end
        if type(ctx.menu_open)~='boolean' then disarm('unknown menu gate; release both Grips');return end
        if ctx.menu_open then disarm('menu open; release both Grips after menu closes');return end
        if ctx.grip_allowed~=true then
            local detail=ctx.view_movement_reason or ctx.grip_error
            disarm('Grip movement gate is not ready'..(detail and (': '..tostring(detail)) or '')..'; release both Grips')
            return
        end
        assert(type(ctx.grip_sample)=='function' and type(ctx.grip_move)=='function','Grip sampling/movement callbacks unavailable')
        if released then logic.owner=nil;logic.armed=true;report('ready after both Grips released');return end
        local hand=logic.owner
        if hand and not down[hand] then
            disarm('owned Grip released; waiting for both Grips to release');return
        end
        if not hand then
            if not logic.armed then
                if ctx.grip_reanchor==true and selected_hand and down[selected_hand] then
                    local current=sample(ctx,selected_hand)
                    if not current.tracked then disarm('selected controller tracking unavailable; release both Grips');return end
                    logic.owner=selected_hand;logic.armed=false
                    logic.position=current.position;logic.expected_pawn=current.pawn;logic.expected_parent=current.parent
                    result.grabbing=true;report('translation-only '..selected_hand..' Grip re-anchored');return
                end
                report('waiting for all Grips to release');return
            end
            if selected_hand then hand=edges[selected_hand] and selected_hand or nil
            else hand=edges.Left and 'Left' or edges.Right and 'Right' or nil end
            if not hand then return end
            local current=sample(ctx,hand)
            if not current.tracked then disarm('selected controller tracking unavailable; release both Grips');return end
            logic.owner=hand;logic.armed=false
            logic.position=current.position;logic.expected_pawn=current.pawn;logic.expected_parent=current.parent
            result.grabbing=true;report('translation-only '..hand..' Grip owned');return
        end
        local current=sample(ctx,hand)
        if not current.tracked then disarm('owned controller tracking lost; release both Grips');return end
        if not math3d.close(current.pawn,logic.expected_pawn) then
            disarm('external Pawn transform change; release both Grips');return
        end
        if not math3d.close(current.parent,logic.expected_parent) then
            disarm('external parent tracking frame change; release both Grips');return
        end
        local gain=ctx.grip_gain
        if gain==nil then gain=options.translation_gain or 1 end
        local max_step=options.max_step_cm or 25
        local max_jump=options.max_hand_jump_cm or max_step
        assert(math3d.finite(gain) and gain>0,'invalid Grip translation gain')
        assert(math3d.finite(max_step) and max_step>0,'invalid Grip maximum step')
        assert(math3d.finite(max_jump) and max_jump>0,'invalid Grip maximum hand jump')
        local raw_delta={X=(current.position.X-logic.position.X)*current.parent.Scale3D.X,
            Y=(current.position.Y-logic.position.Y)*current.parent.Scale3D.Y,
            Z=(current.position.Z-logic.position.Z)*current.parent.Scale3D.Z}
        assert(vector_length(raw_delta)<=max_jump,'Grip step exceeds maximum; release both Grips')
        local delta=math3d.rotate(current.parent.Rotation,raw_delta)
        delta={X=-gain*delta.X,Y=-gain*delta.Y,Z=-gain*delta.Z}
        local step_length=vector_length(delta)
        if step_length>max_step then
            local factor=max_step/step_length
            delta={X=delta.X*factor,Y=delta.Y*factor,Z=delta.Z*factor}
        end
        result.grabbing=true
        if vector_length(delta)>0.000001 then
            local old=math3d.vec(current.pawn.Translation)
            local proposed={X=old.X+delta.X,Y=old.Y+delta.Y,Z=old.Z+delta.Z}
            -- Re-observation is required even if a callback throws after a write.
            result.moved=true
            local actual=math3d.vec(ctx.grip_move(old,proposed))
            local actual_delta={X=actual.X-old.X,Y=actual.Y-old.Y,Z=actual.Z-old.Z}
            assert(vector_length(actual_delta)<=max_step+0.01,'actual Grip movement exceeds maximum')
            result.moved=vector_length(actual_delta)>0.000001
            logic.expected_pawn=current.pawn;logic.expected_pawn.Translation=actual
            -- Only own Pawn translation may translate the tracking parent.
            logic.expected_parent=current.parent
            for _,axis in ipairs({'X','Y','Z'}) do
                logic.expected_parent.Translation[axis]=logic.expected_parent.Translation[axis]+actual_delta[axis]
            end
        end
        -- A blocked collision consumes this sample; no deferred movement debt.
        logic.position=current.position
        report('translation-only '..hand..' Grip owned')
    end
    local function tick(ctx,result)
        if options.enabled~=true then close_binding();clear();report('Grip replacement disabled');return end
        if config.gesture and config.gesture.enabled==true then
            close_binding();clear();report('conflict: Grip replacement and Grip+Trigger gesture cannot both be enabled');return
        end
        local selected=configured_hand()
        if selected~=selected_hand then selected_hand=selected;clear() end
        if not ctx or type(ctx.grip_identity)~='string' or ctx.grip_identity==''
            or not valid(ctx.pc) or not valid(ctx.pawn) then
            clear();consumer_ready=false;report('waiting for a verified local Grip context');return
        end
        if identity~=ctx.grip_identity or not same(pc,ctx.pc) or not same(pawn,ctx.pawn) then
            close_binding();identity=ctx.grip_identity;pc=ctx.pc;pawn=ctx.pawn;attempted=false;clear()
        end
        if not prepare(ctx) then return end
        local okay,ready=pcall(binding.ready)
        consumer_ready=okay and ready==true
        if not consumer_ready then disarm('consumer lost readiness; release both Grips before recovery');return end
        if logic.mode~=ctx.grip_mode then
            clear(ctx.grip_mode);report('mode changed; waiting for all Grips to release')
        end
        assert(type(ctx.grip_mode)=='string' and ctx.grip_mode~='','unknown Grip mode identity')
        local single_opts=config.singlehand or {}
        local press=options.press_threshold or single_opts.press_threshold or 0.8
        local release=options.release_threshold or single_opts.release_threshold or 0.25
        assert(math3d.finite(press) and math3d.finite(release) and release>=0
            and release<press and press<=1,'invalid Grip thresholds')
        local values,down,edges={},{},{}
        local read_hands=selected_hand and {selected_hand} or {'Left','Right'}
        for _,hand in ipairs(read_hands) do
            local value=ctx.pc:GetInputAnalogKeyState(keys[hand])
            assert(math3d.finite(value) and value>=-0.01 and value<=1.01,'invalid Grip analog sample')
            value=math.max(0,math.min(1,value));values[hand]=value
            down[hand]=(logic.hands[hand] and value>release) or value>=press
            edges[hand]=down[hand] and not logic.hands[hand]
        end
        logic.hands=down
        local released
        if selected_hand then released=values[selected_hand]<=release
        else released=values.Left<=release and values.Right<=release end
        movement(ctx,down,edges,released,result)
        -- Cosmetic fist values are independent of translation/menu ownership.
        if ctx.tracking==true and type(ctx.menu_open)=='boolean' then
            assert(type(ctx.grip_clench)=='function','Grip clench callback unavailable')
            ctx.grip_clench(values.Left,values.Right)
        end
    end
    return {
        tick=function(ctx)
            local result={moved=false,grabbing=false}
            local okay,problem=pcall(tick,ctx,result)
            if not okay then
                disarm('invalid/native Grip interface: '..tostring(problem)..'; release both Grips before recovery')
                result.grabbing=false;result.error=tostring(problem)
            end
            return result
        end,
        reset=function()clear();report('reset; waiting for all Grips to release')end,
        discard=function()
            close_binding();identity=nil;pc=nil;pawn=nil;keys=nil;attempted=false;clear()
            report('discarded own Grip consumer and old lifecycle references')
        end,
        readiness=function()
            return {active=binding~=nil and consumer_ready==true,consumer_ready=consumer_ready==true,
                armed=logic.armed==true,grabbing=logic.owner~=nil,hand=logic.owner,
                selected_hand=selected_hand,singlehand=selected_hand~=nil,
                experimental=options.experimental_native_mapping==true,reason=reason}
        end,
    }
end
return M
