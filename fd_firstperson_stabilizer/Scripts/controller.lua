-- One calibration per POV entry or selected participant change, never per HMD move.
local M={}
function M.open(math3d,config,log)
    local state
    local function report(message) log(message) end
    local function apply(ctx,pose,reason)
        ctx.write_scene(pose)
        local actual=ctx.read_scene()
        assert(math3d.close(actual,pose),'Scene transform did not retain the requested pose')
        report(string.format('%s binding=%s scene=(%.3f,%.3f,%.3f) yaw=%.3f',reason,ctx.key,pose.Translation.X,pose.Translation.Y,pose.Translation.Z,math3d.yaw_degrees(pose.Rotation)))
    end
    local function calibrate(ctx,reason)
        if not state.baseline then report('WAIT: enter observed without a pre-entry Scene snapshot; exit POV once before retrying');return false end
        if not ctx.tracking then report('WAIT: current HMD tracking is unavailable');return false end
        if ctx.target_key==nil then report('WAIT: no valid original POV participant');return false end
        local eye,heading=ctx.pawn_location,ctx.pawn_yaw
        if reason=='MANUAL RECENTER' then
            if ctx.target_anchor then eye,heading=ctx.target_anchor()
            elseif ctx.target_position then eye=ctx.target_position end
        end
        local solved,centered=pcall(math3d.center,ctx.parent_pose,eye,heading,ctx.head_pose,state.baseline.Scale3D,config.max_tracking_cm)
        if not solved then
            state.calibrated=false;state.target=nil
            local scale=ctx.parent_pose and ctx.parent_pose.Scale3D or {}
            local captured,value=pcall(math3d.vec,scale)
            state.blocked_target=ctx.target_key;state.blocked_scale=captured and value or nil
            report(string.format('CALIBRATION WAIT: native POV placement retained; parent_scale=(%s,%s,%s); %s',
                tostring(scale.X),tostring(scale.Y),tostring(scale.Z),tostring(centered)))
            return false
        end
        apply(ctx,centered,reason)
        state.written=centered;state.target=ctx.target_key;state.calibrated=true
        state.blocked_target=nil;state.blocked_scale=nil
        state.anchor=ctx.target_position and math3d.vec(ctx.target_position) or nil;state.follow_suspended=false
        state.follow_parent=ctx.parent_pose and math3d.transform(ctx.parent_pose) or nil
        return true
    end
    local function same_blocked_calibration(ctx)
        if not state or state.blocked_target~=ctx.target_key or state.blocked_scale==nil
            or ctx.parent_pose==nil or ctx.parent_pose.Scale3D==nil then return false end
        local okay,current=pcall(math3d.vec,ctx.parent_pose.Scale3D)
        if not okay then return false end
        for _,axis in ipairs({'X','Y','Z'})do
            if math.abs(current[axis]-state.blocked_scale[axis])>0.000001 then return false end
        end
        return true
    end
    local function follow(ctx)
        if config.follow_target_position~=true or not ctx.tracking or not ctx.target_position or not state.anchor or state.follow_suspended then return end
        local current=ctx.read_scene()
        if not state.follow_parent or not math3d.close(ctx.parent_pose,state.follow_parent) then
            state.follow_suspended=true;report('FOLLOW paused: Pawn/origin parent moved; explicit recenter required');return
        end
        if not math3d.close(current,state.written) then
            state.follow_suspended=true;report('FOLLOW paused: another origin transform superseded this Mod');return
        end
        local goal=ctx.target_position
        local delta={X=goal.X-state.anchor.X,Y=goal.Y-state.anchor.Y,Z=goal.Z-state.anchor.Z}
        local distance=math.sqrt(delta.X*delta.X+delta.Y*delta.Y+delta.Z*delta.Z)
        if distance>(config.max_follow_step_cm or 25) then
            state.follow_suspended=true;report('FOLLOW paused: target jumped; recenter explicitly before following again');return
        end
        state.anchor=math3d.vec(goal)
        if distance<0.000001 then return end
        local local_delta=math3d.inverse_vector(ctx.parent_pose,delta)
        local next_pose=math3d.transform(state.written)
        for _,axis in ipairs({'X','Y','Z'}) do next_pose.Translation[axis]=next_pose.Translation[axis]+local_delta[axis] end
        ctx.write_scene(next_pose)
        assert(math3d.close(ctx.read_scene(),next_pose),'target-follow Scene write did not retain the requested pose')
        state.written=next_pose
        -- Position follow retains the entry-time rotation and tracking baseline.
        -- Do not log or recenter HMD each animation frame.
    end
    local function native_reenter(ctx)
        if not ctx.tracking or not ctx.head_pose or not state.written then return false end
        local current=ctx.read_scene()
        if math3d.close(current,state.written) then return false end
        local h=ctx.head_pose.Translation
        local signature={Translation={X=h.X,Y=h.Y,Z=-h.Z},Rotation=state.written.Rotation,Scale3D=state.written.Scale3D}
        -- The original Enter writes location even if bInPOV is already true.
        -- Ordinary headset movement leaves Scene untouched. Only accept its
        -- observed signature, with a small tolerance for adjacent-frame sampling.
        local adjusted={Translation=signature.Translation,Rotation=current.Rotation,Scale3D=current.Scale3D}
        if not math3d.close(adjusted,signature) then return false end
        for _,axis in ipairs({'X','Y','Z'}) do
            if math.abs(current.Translation[axis]-signature.Translation[axis])>2 then return false end
        end
        return true
    end
    return {
        reset=function() state=nil end,
        is_calibrated=function(ctx)
            return ctx~=nil and ctx.in_dance~=true and ctx.in_pov==true and ctx.tracking==true and state~=nil
                and state.key==ctx.key and state.calibrated==true and state.target~=nil
                and state.target==ctx.target_key and state.written~=nil
                and math3d.close(ctx.read_scene(),state.written)
        end,
        step=function(ctx)
            if not ctx then
                if state and state.from_free==true then state=nil end
                return
            end
            if ctx.menu_only==true then
                -- Free VR can exist before a local HManager is owned. Capture
                -- only its proven pre-entry origin, without any camera writes.
                if ctx.baseline_ready~=true or type(ctx.origin_identity)~='string'
                    or type(ctx.read_scene)~='function' then
                    if state and state.from_free==true then state=nil end
                    return
                end
                local okay,baseline=pcall(function()return math3d.transform(ctx.read_scene())end)
                if not okay then
                    if state and state.from_free==true then state=nil end
                    report('WAIT: free origin snapshot unavailable');return
                end
                if state and state.from_free~=true then
                    if not state.in_pov or not state.baseline or not state.written
                        or state.origin_identity~=ctx.origin_identity then return end
                    -- Manager ownership may end during native Leave. The
                    -- proven free camera can restore only this same origin,
                    -- and only an unsuperseded native reset/our last write.
                    if math3d.close(baseline,math3d.identity()) or math3d.close(baseline,state.written) then
                        if type(ctx.restore_scene)~='function' then
                            report('WAIT: free origin restore callback unavailable');return
                        end
                        local restored,problem=pcall(function()
                            assert(ctx.restore_scene(baseline,state.baseline)==true,'free origin restore rejected')
                            local actual=math3d.transform(ctx.read_scene())
                            assert(math3d.close(actual,state.baseline),'free origin restore did not retain the original pose')
                            return actual
                        end)
                        if not restored then
                            state=nil;report('RESTORE unavailable: '..tostring(problem));return
                        end
                        baseline=problem;report('RESTORE: verified free origin after native POV ownership ended')
                    else
                        report('RESTORE skipped: another origin transform superseded the native exit reset')
                    end
                end
                state={key=ctx.key,origin_identity=ctx.origin_identity,from_free=true,
                    in_pov=false,baseline=baseline,calibrated=false}
                return
            end
            if ctx.in_dance==true then
                if state and state.from_free==true then state=nil end
                return
            end
            if not state or state.key~=ctx.key then
                local baseline=state and state.from_free==true and state.in_pov==false
                    and type(ctx.origin_identity)=='string' and ctx.origin_identity==state.origin_identity
                    and state.baseline or nil
                state={key=ctx.key,origin_identity=ctx.origin_identity,in_pov=ctx.in_pov,baseline=baseline,calibrated=false}
                if baseline then state.in_pov=false end
                if ctx.in_pov and not baseline then report('WAIT: Mod attached during POV; exit once to capture the original origin') end
            end
            if not ctx.in_pov then
                if state.in_pov and state.baseline and state.written then
                    local current=ctx.read_scene()
                    -- Do not overwrite an unrelated origin edit from another Mod.
                    if math3d.close(current,math3d.identity()) or math3d.close(current,state.written) then
                        apply(ctx,state.baseline,'RESTORE')
                    else report('RESTORE skipped: another origin transform superseded the native exit reset') end
                end
                state.baseline=ctx.read_scene();state.in_pov=false;state.calibrated=false;state.written=nil;state.target=nil
                state.blocked_target=nil;state.blocked_scale=nil
                return
            end
            local entering=not state.in_pov
            state.in_pov=true
            if entering then
                state.calibrated=false;state.target=nil
                calibrate(ctx,'ENTER')
            elseif state.baseline and (not state.calibrated or ctx.target_key~=state.target)
                and not same_blocked_calibration(ctx) then
                calibrate(ctx,state.calibrated and 'PARTICIPANT CHANGE' or 'ENTER RETRY')
            elseif state.calibrated and native_reenter(ctx) then
                calibrate(ctx,'NATIVE REENTER')
            elseif state.calibrated then
                follow(ctx)
            end
        end,
        recenter=function(ctx)
            if not ctx or ctx.in_dance==true or not ctx.in_pov or not state or state.key~=ctx.key then report('RECENTER ignored: no matching active VR POV session');return false end
            return calibrate(ctx,'MANUAL RECENTER')
        end,
    }
end
return M
