-- Selected Grip+stick continuous yaw/pitch. Trigger remains native; no HMD or tracking-origin write.
local M={}
local function finite(v)return type(v)=='number' and v==v and math.abs(v)<math.huge end
local function valid(o)local ok,v=pcall(function()return o~=nil and o:IsValid()end);return ok and v==true end
local function same(a,b)return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end
function M.open(config,log)
    local o=config.view_rotation or {};log=log or function()end
    local single_opts=config.singlehand or {}
    assert(o.enabled==nil or type(o.enabled)=='boolean','invalid view rotation enable flag')
    assert(o.invert_pitch==nil or type(o.invert_pitch)=='boolean','invalid view pitch inversion flag')
    assert(o.auto_level_on_exit==nil or type(o.auto_level_on_exit)=='boolean','invalid auto-level flag')
    assert(o.resume_grip_after_center==nil or type(o.resume_grip_after_center)=='boolean','invalid resume-grip flag')
    local dead=o.deadzone
    if dead==nil then dead=.25 end
    local yaw_rate=o.yaw_degrees_per_second or 90
    local pitch_rate=o.pitch_degrees_per_second or 60
    local pitch_limit=o.pitch_limit_degrees or 90
    local invert_pitch=o.invert_pitch==true
    local auto_level=o.auto_level_on_exit~=false
    local resume_grip=o.resume_grip_after_center==true
    local resume_delay=o.resume_grip_delay
    if resume_delay==nil then resume_delay=.15 end
    local maxdt=o.max_dt or .05;local gap=o.max_gap or .25
    local press=o.grip_press_threshold or single_opts.press_threshold or .8
    local release=o.grip_release_threshold or single_opts.release_threshold or .25
    assert(finite(dead) and dead>=0 and dead<1,'invalid continuous stick deadzone')
    assert(finite(yaw_rate) and yaw_rate>0 and yaw_rate<=360,'invalid continuous yaw rate')
    assert(finite(pitch_rate) and pitch_rate>0 and pitch_rate<=180,'invalid continuous pitch rate')
    assert(finite(pitch_limit) and pitch_limit>0 and pitch_limit<=90,'invalid continuous pitch limit')
    assert(finite(resume_delay) and resume_delay>=0 and resume_delay<=2,'invalid resume-grip settle delay')
    assert(finite(maxdt) and finite(gap) and maxdt>0 and maxdt<=gap and gap<=1,'invalid continuous rotation clock limits')
    assert(finite(press) and finite(release) and release>=0 and release<press and press<=1,'invalid turn Grip thresholds')
    local identity,mode,pc,pawn,hand,keys
    local grip_down=false;local grip_owned=false;local active=false;local last;local centered_since;local pitched_identity;local was_in_h_mode=false;local pending_exit_level=false;local reason
    local function report(v)if reason~=v then reason=v;log('VIEW ROTATION: '..v)end end
    local function clear(message)
        grip_down=false;grip_owned=false;active=false;last=nil;centered_since=nil
        if message then report(message)end
    end
    local function key(name)
        local ok,v=pcall(function()local n=FName(name);assert(n~=nil and n:ToString():lower()==name:lower());return n end)
        assert(ok,'view stick FKey unavailable: '..tostring(v));return {KeyName=v}
    end
    local function analog(k)
        local v=pc:GetInputAnalogKeyState(k);assert(finite(v) and math.abs(v)<=1.01,'invalid selected stick/Grip value');return v
    end
    local function axis(v)
        local amount=math.max(0,(math.min(1,math.abs(v))-dead)/(1-dead))
        return v<0 and -amount or amount
    end
    local function tick(ctx,result)
        if o.enabled==false then clear('disabled');return end
        if not config.singlehand or config.singlehand.enabled~=true then clear('single-hand stick owner is disabled');return end
        if not ctx or type(ctx.view_rotation_identity)~='string' or ctx.view_rotation_identity==''
            or not valid(ctx.pc) or not valid(ctx.pawn)then clear('waiting for local view context');return end
        local selected=config.singlehand and config.singlehand.enabled==true and config.singlehand.hand or 'Right'
        if selected==nil then selected='Right'end
        assert(selected=='Right' or selected=='Left','invalid primary view hand')
        if identity~=ctx.view_rotation_identity or hand~=selected or not same(pc,ctx.pc) or not same(pawn,ctx.pawn)then
            identity=ctx.view_rotation_identity;pc=ctx.pc;pawn=ctx.pawn;hand=selected;mode=nil;keys=nil;pitched_identity=nil;was_in_h_mode=false;pending_exit_level=false
            clear('local view binding changed; release Grip')
        end
        assert(type(ctx.view_rotation_mode)=='string' and ctx.view_rotation_mode~='','unknown view rotation mode')
        if mode~=ctx.view_rotation_mode then mode=ctx.view_rotation_mode;clear('mode changed; release Grip')end
        if not keys then local prefix='OculusTouch_'..hand..'_';keys={x=key(prefix..'Thumbstick_X'),y=key(prefix..'Thumbstick_Y'),grip=key(prefix..'Grip_Axis')}end
        if ctx.in_h_mode==true then
            was_in_h_mode=true;pending_exit_level=false
        elseif ctx.in_h_mode==false and was_in_h_mode then
            was_in_h_mode=false
            if auto_level then pending_exit_level=true end
        end
        if auto_level and ctx.in_h_mode==false and (pitched_identity==identity or pending_exit_level) and ctx.in_dance~=true
            and ctx.tracking==true and ctx.view_movement_allowed==true and type(ctx.view_level)=='function' then
            local leveled_ok,leveled=pcall(ctx.view_level)
            if leveled_ok and type(leveled)=='table' then
                pitched_identity=nil;pending_exit_level=false
                if leveled.changed==true then
                    result.moved=true;result.leveled=true;report('horizon leveled after experiment exit')
                end
            end
        end
        if ctx.view_rotation_allowed~=true or ctx.view_movement_allowed~=true or ctx.in_dance==true
            or ctx.in_h_mode~=true or ctx.menu_open~=false or ctx.tracking~=true or ctx.native_trigger_priority~=false
            or ctx.singlehand_suppress_grip==true or ctx.menu_pointer_pressed==true then
            clear('continuous rotation paused: '..tostring(ctx.view_rotation_reason or ctx.view_movement_reason or 'native interaction/menu/tracking gate'))
            return
        end
        local x,y,grip=ctx.view_axis_x,ctx.view_axis_y,ctx.view_axis_grip
        if x==nil and y==nil and grip==nil then x=analog(keys.x);y=analog(keys.y);grip=analog(keys.grip)end
        assert(finite(x) and finite(y) and finite(grip) and math.abs(x)<=1.01 and math.abs(y)<=1.01
            and grip>=-.01 and grip<=1.01,'invalid selected stick/Grip snapshot')
        local shared=ctx.view_grip_down
        assert(shared==nil or type(shared)=='boolean','invalid shared view-turn Grip state')
        if shared==nil then grip_down=grip_down and grip>release or grip>=press else grip_down=shared end
        if not grip_down and grip<=release then grip_owned=false end
        result.grip_suppressed=grip_owned;active=grip_owned
        local now=ctx.view_rotation_time
        assert(finite(now) and now>=0,'continuous rotation clock unavailable')
        if last and (now<last or now-last>gap)then clear('rotation clock reversed/gapped; release Grip');last=now;return end
        local dt=math.min(maxdt,math.max(0,now-(last or now)));last=now
        local ax,ay=axis(x),axis(y)
        if ax==0 and ay==0 then
            if resume_grip and grip_owned and grip_down then
                if not centered_since then centered_since=now end
                if now-centered_since+1e-9>=resume_delay then
                    grip_owned=false;active=false;centered_since=nil
                    result.grip_suppressed=false;result.active=false;result.resume_grip=true
                    report('continuous rotation settled; Grip translation resumed')
                    return
                end
            else centered_since=nil end
            result.active=active;report(grip_owned and 'continuous rotation active; stick centered' or 'ready');return
        end
        centered_since=nil
        if not grip_down then active=false;result.active=false;report(('continuous rotation requires selected Grip (sample %.2f)'):format(grip));return end
        if ctx.stick_axes_consumed~=true then clear('stick consumer has not confirmed axis ownership');return end
        local started=not grip_owned;grip_owned=true;active=true
        result.started=started;result.active=true;result.grip_suppressed=true
        if dt==0 then report('continuous rotation active');return end
        assert(type(ctx.view_rotate)=='function','continuous view callback unavailable')
        result.moved=true -- preserve if the engine write completes before an exception
        local pitch_sign=invert_pitch and -1 or 1
        local changed=ctx.view_rotate(ax*yaw_rate*dt,pitch_sign*ay*pitch_rate*dt,pitch_limit)
        assert(type(changed)=='table' and type(changed.changed)=='boolean' and finite(changed.pitch),'invalid continuous view result')
        result.moved=changed.changed
        if math.abs(changed.pitch)>0.01 or (math.abs(ay)>0 and changed.changed) then pitched_identity=identity end
        report(changed.changed and 'continuous yaw/pitch' or 'continuous pitch limit reached')
    end
    return {
        tick=function(ctx)
            local result={moved=false,started=false,active=false,grip_suppressed=false,resume_grip=false,leveled=false};local ok,e=pcall(tick,ctx,result)
            if not ok then clear('continuous rotation unavailable: '..tostring(e));result.active=false;result.error=tostring(e)end
            return result
        end,
        level=function(ctx)
            if not ctx or type(ctx.view_level)~='function' then return false end
            local ok,res=pcall(ctx.view_level)
            if ok and type(res)=='table' then
                pitched_identity=nil;clear('horizon leveled')
                return res.changed==true
            end
            report('horizon level failed: '..tostring(res));return false
        end,
        reset=function()clear('reset; release Grip')end,
        discard=function()identity=nil;mode=nil;pc=nil;pawn=nil;hand=nil;keys=nil;pitched_identity=nil;was_in_h_mode=false;pending_exit_level=false;clear('old view rotation references discarded')end,
        readiness=function()return {active=active,hand=hand,reason=reason,grip_suppressed=grip_owned}end,
    }
end
return M
