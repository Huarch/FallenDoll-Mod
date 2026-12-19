-- Demo stick semantics: X changes animation blend, negative Y increases speed.
-- The adapter replays reflected native callbacks; this module never writes actors.
local M={}
local function finite(v)return type(v)=='number' and v==v and math.abs(v)<math.huge end
function M.open(config,log)
    local o=config.pose_controls or {};log=log or function()end
    local dead=o.deadzone or .5;local rate=o.rate or 1
    local cross_dead=o.cross_axis_deadzone or 0
    local invert_y=o.invert_speed_y==true
    assert(o.invert_speed_y==nil or type(o.invert_speed_y)=='boolean','invalid pose speed inversion flag')
    assert(finite(cross_dead) and cross_dead>=0 and cross_dead<1,'invalid pose cross-axis deadzone')
    -- Only the former shipped default migrates. Explicit per-axis rates and
    -- other saved common rates remain user choices; do not mutate their table.
    if rate==.3 then rate=1 end
    local blend_rate=o.blend_rate or rate;local speed_rate=o.speed_rate or rate
    local maxdt=o.max_dt or .1;local gap=o.max_gap or .25
    assert(finite(dead) and dead>0 and dead<1,'invalid pose stick deadzone')
    assert(finite(rate) and rate>0 and rate<=3,'invalid pose adjustment rate')
    assert(finite(blend_rate) and blend_rate>0 and blend_rate<=3,'invalid pose blend rate')
    assert(finite(speed_rate) and speed_rate>0 and speed_rate<=3,'invalid pose speed rate')
    assert(finite(maxdt) and finite(gap) and maxdt>0 and maxdt<=gap and gap<=1,'invalid pose clock limits')
    local identity,mode,last,armed,active,reason=nil,nil,nil,false,false,'waiting for H pose context'
    local speed_last,speed_pending,speed_direction=nil,0,0
    local function axis(v)
        local amount=math.max(0,(math.min(1,math.abs(v))-dead)/(1-dead))
        return v<0 and -amount or amount
    end
    local function bounded(v)return math.max(-.1,math.min(.1,v))end
    local gesture
    local function number(v)return finite(v) and string.format('%.4f',v) or 'unknown'end
    local function diagnostic(why)
        if not gesture then return end
        local d=gesture.latest or {}
        log('POSE GESTURE: '..why..' X='..tostring(gesture.x)..' Y='..tostring(gesture.y)
            ..' blend='..number(gesture.before)..'->'..number(d.after)
            ..' requested='..number(gesture.requested)..' callbacks='..tostring(gesture.callbacks)
            ..' clamped='..tostring(gesture.clamped)..' CardID='..tostring(d.card_id or 'unknown')
            ..' AnimID='..tostring(d.anim_id or 'unknown')
            ..' autoBlend='..tostring(d.auto_blend)..' autoAble='..tostring(d.auto_blend_able)
            ..' blendToNor='..tostring(d.blend_to_normal)..' autoTarget='..number(d.auto_target)
            ..' participants='..tostring(d.participants or 'unknown')
            ..'; performer readback is not visual montage validation')
    end
    local function finish(why)diagnostic(why);gesture=nil end
    local function report(r)if reason~=r then reason=r;log('POSE CONTROLS: '..r)end end
    local function clear_speed(forget_budget)
        speed_pending=0;speed_direction=0
        if forget_budget then speed_last=nil end
    end
    local function clear(r)finish(r);armed=false;active=false;last=nil;clear_speed(true);report(r)end
    local function tick(ctx)
        local result={changed=false,active=false}
        local okay,problem=pcall(function()
            if o.enabled==false then clear('disabled');return end
            if not ctx or ctx.pose_allowed~=true then clear(ctx and ctx.pose_reason or 'H pose scope unavailable');return end
            assert(type(ctx.pose_identity)=='string' and type(ctx.pose_mode)=='string','invalid pose identity/mode')
            if identity~=ctx.pose_identity or mode~=ctx.pose_mode then
                identity=ctx.pose_identity;mode=ctx.pose_mode;clear('scope changed; return stick to neutral')
            end
            local now=ctx.pose_time;assert(finite(now) and now>=0,'invalid native pose clock')
            assert(type(ctx.pose_sample)=='function' and type(ctx.pose_apply)=='function','pose callbacks unavailable')
            local s=ctx.pose_sample()
            assert(type(s)=='table' and finite(s.x) and finite(s.y) and math.abs(s.x)<=1.01 and math.abs(s.y)<=1.01
                and finite(s.grip) and finite(s.trigger) and s.grip>=-.01 and s.trigger>=-.01
                and s.grip<=1.01 and s.trigger<=1.01,'invalid selected pose input')
            if s.grip>.25 or s.trigger>.25 then clear('Grip/Trigger held; return stick to neutral');return end
            if last and (now<last or now-last>gap)then clear('pose clock reversed/gapped; return stick to neutral');return end
            if math.abs(s.x)<dead and math.abs(s.y)<dead then
                finish('stick released')
                armed=true;active=false;last=now;clear_speed();report('ready after selected stick neutral');return
            end
            if not armed then last=now;report('waiting for selected stick neutral');return end
            local elapsed=math.max(0,now-(last or now))
            -- Demo applies blend from axis events without a repeat timer. Apply
            -- each fresh sample, retaining a frame-rate-independent scalar
            -- rate rather than reproducing Demo's FPS-dependent .01.
            local dt=math.min(maxdt,elapsed);last=now
            if dt==0 then return end
            local ex,ey=s.x,s.y
            if cross_dead>dead and math.abs(ex)>=dead and math.abs(ey)>=dead then
                if math.abs(ex)>=math.abs(ey) and math.abs(ey)<cross_dead then ey=0
                elseif math.abs(ey)>math.abs(ex) and math.abs(ex)<cross_dead then ex=0 end
            end
            local dx=bounded(axis(ex)*blend_rate*dt)
            local velocity=(invert_y and axis(ey) or -axis(ey))*speed_rate
            local direction=velocity==0 and 0 or (velocity<0 and -1 or 1)
            local dy=0
            if direction==0 then clear_speed()else
                -- The native speed slider also saves player data. Keep its
                -- repeat calls at 30 Hz, but respond on the initial active frame.
                -- Ordinary neutral/deadzone does not reset the save budget.
                -- Never apply an earlier direction after reversal/release.
                if direction~=speed_direction then speed_pending=0;speed_direction=direction end
                -- Drop excess at the callback bound; never replay it later.
                speed_pending=bounded(speed_pending+velocity*dt)
                if not speed_last or now-speed_last+1e-9>=1/30 then
                    dy=speed_pending;speed_pending=0;speed_last=now
                end
            end
            active=true;result.active=true
            if dx==0 and dy==0 then return end
            local changed=ctx.pose_apply(dx,dy)
            assert(type(changed)=='table' and type(changed.blend_changed)=='boolean'
                and type(changed.speed_changed)=='boolean','invalid native pose callback result')
            result.changed=changed.blend_changed or changed.speed_changed
            if not gesture then gesture={x=math.abs(s.x)<dead and 'neutral' or (s.x>0 and '+' or '-'),
                y=math.abs(s.y)<dead and 'neutral' or (s.y>0 and '+' or '-'),
                requested=0,callbacks=0,clamped=0,logged=false}end
            local d=changed.blend_diagnostic
            if type(d)=='table' then
                if gesture.before==nil then gesture.before=d.before end
                gesture.latest=d;gesture.requested=gesture.requested+dx
                if changed.blend_changed then gesture.callbacks=gesture.callbacks+1 end
                if d.clamped==true then gesture.clamped=gesture.clamped+1 end
            end
            if not gesture.logged then gesture.logged=true;diagnostic('stick active')end
            report(changed.reason or 'selected stick adjusts H pose/speed')
        end)
        if not okay then result.error=tostring(problem);clear('pose error: '..result.error)end
        return result
    end
    return {tick=tick,reset=function()clear('reset; return stick to neutral')end,
        discard=function()identity=nil;mode=nil;clear('discarded; return stick to neutral')end,
        readiness=function()return {active=active,armed=armed,reason=reason}end}
end
return M
