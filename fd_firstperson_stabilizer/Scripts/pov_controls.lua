local native=(function()
    local src=debug.getinfo(1,'S').source
    if src:sub(1,1)=='@' then
        local dir=src:sub(2):match('^(.*[/\\])')
        if dir then return dofile(dir..'native_vr.lua') end
    end
    return dofile('fd_firstperson_stabilizer/Scripts/native_vr.lua')
end)()
-- Restore the native Touch view controls that IMC_Default removal drops in POV.
-- Calls original Pawn methods; never writes Camera/HMD pose or game input maps.
-- Legacy menu uses stick click. Singlehand owns A/X menu and stick-click cycle.
local M={}
local function finite(v) return type(v)=='number' and v==v and math.abs(v)<math.huge end
local function valid(object)
    local ok,result=pcall(function()return object and object:IsValid() end)
    return ok and result==true
end
function M.open(config,log)
    local options=config.pov_controls or {}
    log=log or function()end
    local state
    local single=config.singlehand and config.singlehand.enabled==true
    local primary
    if single then primary=config.singlehand.hand;if primary==nil then primary='Right' end end
    local read_hands=single and {primary} or {'Left','Right'}
    local last_reason
    local function aligned(ctx)
        return ctx and ctx.in_pov==true and ctx.in_h_mode==true and ctx.in_dance~=true
            and ctx.calibrated==true and ctx.tracking_ready==true and ctx.tracking==true
    end
    local function report(reason)
        if last_reason~=reason then last_reason=reason;log('POV CONTROLS: '..reason) end
    end
    local function end_owned(ctx)
        if not state or not state.owned then return end
        local index=state.owned;state.owned=nil
        -- A map/Pawn/participant change never writes back through old references.
        if ctx and ctx.key==state.key and ctx.pawn==state.pawn and valid(ctx.pawn)
            and native.grab_index(ctx.pawn)==index then
            assert(type(ctx.stop_grab)=='function' and ctx.stop_grab()==true,'native grab completion adapter unavailable')
            assert(native.grab_index(ctx.pawn)==0,'native GrabEnd did not release owned POV drag')
        end
    end
    local function visibility(ctx,required)
        if not state then return end
        local owned=state.visible
        if not ctx or ctx.key~=state.key or ctx.pawn~=state.pawn or not valid(ctx.pawn)
            or ctx.in_pov~=true then
            -- Native Leave unhides the Pawn. Never re-hide it after POV exit.
            state.visible=nil;return
        end
        required=required and aligned(ctx)
        if owned and ctx.pawn.bHidden~=false then
            state.visible=nil;state.visibility_superseded=true;return
        end
        if state.visibility_superseded then return end
        if required then
            assert(type(ctx.pawn.bHidden)=='boolean','native Pawn bHidden is not reflected as bool')
            if ctx.pawn.bHidden==true then
                ctx.pawn:SetActorHiddenInGame(false)
                assert(ctx.pawn.bHidden==false,'native POV Pawn could not show its hands/rays')
                state.visible=true
            end
        elseif owned then
            state.visible=nil
            -- Restore only our false value, only inside the same native POV.
            if ctx.pawn.bHidden==false then ctx.pawn:SetActorHiddenInGame(true) end
        end
    end
    local function key(name)
        local okay,value=pcall(function()
            local result=FName(name)
            assert(result~=nil and result:ToString():lower()==name:lower(),'invalid FName result')
            return result
        end)
        assert(okay,'FKey/FName constructor unavailable: '..tostring(value))
        return {KeyName=value}
    end
    local keys
    local function prepare_keys()
        if keys then return end
        assert((options.profile or 'touch')=='touch','POV controls require the confirmed Oculus Touch profile')
        local prepared={}
        for _,hand in ipairs({'Left','Right'}) do
            local prefix='OculusTouch_'..hand..'_'
            prepared[hand]={grip=key(prefix..'Grip_Axis'),menu=key(prefix..'Thumbstick_Click')}
        end
        assert(not single or primary=='Left' or primary=='Right','invalid selected hand')
        prepared.turn=key('OculusTouch_'..(primary or 'Right')..'_Thumbstick_X')
        keys=prepared -- Publish only a completely constructed key set.
    end
    local function analog(ctx,k)
        local value=ctx.pc:GetInputAnalogKeyState(k)
        assert(finite(value) and value>=-1.01 and value<=1.01,'invalid native analog key sample')
        return value
    end
    local function tracked(pawn,hand)
        if options.require_controller_tracking==false then return true end
        local controller
        if hand=='Left' then controller=pawn.L_MC_Hand else controller=pawn.R_MC_Hand end
        return valid(controller) and controller:IsTracked()==true
    end
    local function tick(ctx)
        local result={moved=false,grabbing=false,menu_requested=false}
        if options.enabled==false then end_owned(ctx);visibility(ctx,false);state=nil;report('disabled');return result end
        if not ctx or not ctx.key or not valid(ctx.pc) or not valid(ctx.pawn) then
            state=nil;report('waiting for a verified local native VR context');return result
        end
        if not state or state.key~=ctx.key or state.pawn~=ctx.pawn or state.pc~=ctx.pc
            or state.target~=ctx.target_key then
            if state and state.key==ctx.key and state.pawn==ctx.pawn then end_owned(ctx);visibility(ctx,false) end
            state={key=ctx.key,pawn=ctx.pawn,pc=ctx.pc,target=ctx.target_key,owned=nil,
                turn_armed=false,
                hands={Left={grip=false,grip_armed=false,menu=false,menu_armed=false},
                       Right={grip=false,grip_armed=false,menu=false,menu_armed=false}}}
        end
        local h_pov=ctx.in_pov==true and ctx.in_h_mode==true and ctx.in_dance~=true
        local dance=ctx.in_dance==true and ctx.menu_allowed==true and type(ctx.menu_toggle)=='function'
        if not h_pov and not dance then
            end_owned(ctx);visibility(ctx,false);state=nil;report('inactive outside native H-POV or verified local dance menu');return result
        end
        if state.blocked then report('inactive after a native interface failure; leave POV before retrying');return result end
        if ctx.tracking~=true or type(ctx.menu_open)~='boolean' then
            end_owned(ctx);visibility(ctx,ctx.menu_open==true);report('waiting for valid tracking and known menu state');return result
        end
        if not aligned(ctx) then end_owned(ctx) end
        visibility(ctx,ctx.menu_open or state.owned~=nil or ctx.grip_active==true or ctx.ui_trigger_hover==true)
        prepare_keys()
        local press=options.grip_press_threshold or 0.8
        local release=options.grip_release_threshold or 0.25
        assert(finite(press) and finite(release) and 0<=release and release<press and press<=1,'invalid grip thresholds')
        local changes={}
        for _,hand in ipairs(read_hands) do
            local h=state.hands[hand]
            local value=analog(ctx,keys[hand].grip)
            assert(value>=-0.01,'grip input cannot be negative')
            local down=h.grip and value>release or value>=press
            local menu=ctx.pc:IsInputKeyDown(keys[hand].menu)
            assert(type(menu)=='boolean','native Thumbstick_Click key state is not boolean')
            changes[hand]={grip=down and not h.grip,menu=menu and not h.menu}
            h.grip=down;h.menu=menu
            if not down then h.grip_armed=true end
            if not menu then h.menu_armed=true end
        end
        -- An entry while already held does nothing until that control releases.
        if options.menu~=false and not single then
            for _,hand in ipairs({'Left','Right'}) do
                local h=state.hands[hand]
                if changes[hand].menu and h.menu_armed then
                    h.menu_armed=false;end_owned(ctx)
                    if type(ctx.before_menu)=='function' then ctx.before_menu() end
                    if dance then result.menu_requested=ctx.menu_toggle(hand=='Right')==true
                    elseif type(ctx.menu_command)=='function' then result.menu_requested=ctx.menu_command(hand=='Right')==true
                    else report('native menu input wrapper unavailable');return result end
                    report('native menu requested by '..hand..' thumbstick click')
                    return result -- menu state/visibility can change synchronously
                end
            end
        end
        if not aligned(ctx) then
            state.turn_armed=false
            end_owned(ctx);visibility(ctx,false)
            for _,h in pairs(state.hands)do if h.grip then h.grip_armed=false end end
            report('view movement paused: calibration/shared tracking is not ready');return result
        end
        -- The native operation flag belongs to Avatar/role interaction. The
        -- dedicated adapter authorizes view-only movement independently.
        local movement_allowed
        if ctx.view_movement_allowed~=nil then movement_allowed=ctx.view_movement_allowed==true
        else movement_allowed=ctx.pawn.bOperateDisabled==false end -- conservative legacy contexts
        if ctx.menu_open or not movement_allowed then
            state.turn_armed=false
            end_owned(ctx)
            visibility(ctx,ctx.menu_open)
            -- Held grips must release after the menu closes before dragging again.
            for _,h in pairs(state.hands)do if h.grip then h.grip_armed=false end end
            local reason=ctx.menu_open and 'menu is active' or ctx.view_movement_reason or 'legacy operation gate is not ready'
            report('view movement paused: '..tostring(reason));return result
        end
        if single and ctx.singlehand_suppress_grip==true then
            state.turn_armed=false;end_owned(ctx)
            return result
        end
        -- A third-party restoration of Default would already dispatch Grabing.
        -- Unknown mapping state also disables raw Grip replay to prevent doubles.
        local custom_grip=config.grip_controls and config.grip_controls.enabled==true
        if not custom_grip and options.grip~=false and ctx.default_input_active==false then
            end_owned(ctx)
            if state.hands.Left.grip or state.hands.Right.grip then
                report('legacy native Grip replay unsupported; enable the dedicated Grip controller')
            end
        elseif state.owned then
            end_owned(ctx);visibility(ctx,false)
        end
        if options.turn==true and ctx.stick_view_owned~=true and ctx.pose_stick_owned~=true and ctx.default_input_active==false and not state.owned and ctx.grip_active~=true
            and not state.hands.Left.grip and not state.hands.Right.grip
            and native.grab_index(ctx.pawn)==0 and tracked(ctx.pawn,primary or 'Right') then
            local x=analog(ctx,keys.turn)
            local threshold=options.turn_deadzone or 0.6
            assert(finite(threshold) and threshold>0 and threshold<1,'invalid turn deadzone')
            if math.abs(x)<0.25 then state.turn_armed=true end
            if math.abs(x)>=threshold and state.turn_armed then
                state.turn_armed=false -- held or directly reversed sticks cannot repeat
                if custom_grip then
                    assert(type(ctx.pov_turn)=='function','POV snap-turn adapter unavailable')
                    local degrees=options.snap_turn_degrees or 30
                    assert(finite(degrees) and degrees>0 and degrees<=90,'invalid snap-turn angle')
                    assert(ctx.pov_turn(x<0 and -degrees or degrees)==true,'POV snap turn failed')
                else report('legacy native turn helper is not reflected; enable the dedicated Grip controller');return result end
                result.moved=true;report('native POV thumbstick turn')
            end
        else
            state.turn_armed=false
        end
        return result
    end
    return {
        tick=function(ctx)
            local ok,result=pcall(tick,ctx)
            if ok then return result end
            pcall(end_owned,ctx)
            pcall(visibility,ctx,false)
            if state then state.blocked=true end
            report('native input interface unavailable: '..tostring(result))
            return {moved=false,grabbing=false,menu_requested=false,error=tostring(result)}
        end,
        reset=function(ctx)end_owned(ctx);visibility(ctx,false);state=nil;last_reason=nil end,
        readiness=function()return {active=state~=nil and not state.blocked,grabbing=state and state.owned~=nil,reason=last_reason}end,
    }
end
return M
