-- Primary-hand contact feedback. All engine access belongs to the adapter.
-- Pulses have a finite duration; reset/discard never write through old objects.
local M={}
local function finite(v)return type(v)=='number' and v==v and math.abs(v)<math.huge end
local function vector(v)
    assert(type(v)=='table' and finite(v.X) and finite(v.Y) and finite(v.Z),'invalid world-space touch position')
    return {X=v.X,Y=v.Y,Z=v.Z}
end
local function distance(a,b)
    local dx,dy,dz=a.X-b.X,a.Y-b.Y,a.Z-b.Z
    local value=math.sqrt(dx*dx+dy*dy+dz*dz)
    assert(finite(value),'touch displacement exceeds finite range')
    return value
end
function M.open(config,log)
    log=type(log)=='function' and log or function()end
    local options,problem
    local okay,value=pcall(function()
        assert(type(config)=='table','touch configuration must be a table')
        local source=config.touch_feedback
        if source==nil then source={}end
        assert(type(source)=='table','touch_feedback configuration must be a table')
        local o={}
        local function boolean(name,default)
            local v=source[name];if v==nil then v=default end
            assert(type(v)=='boolean','invalid touch '..name);o[name]=v
        end
        local function number(name,default,minimum,maximum)
            local v=source[name];if v==nil then v=default end
            assert(finite(v) and v>=minimum and v<=maximum,'invalid touch '..name);o[name]=v
        end
        boolean('enabled',true);boolean('haptics',true);boolean('reactions',true)
        number('sample_hz',30,1,30)
        number('max_amplitude',0.35,0,0.35)
        number('enter_amplitude',0.16,0,0.35)
        number('stroke_amplitude',0.08,0,0.35)
        o.enter_amplitude=math.min(o.enter_amplitude,o.max_amplitude)
        o.stroke_amplitude=math.min(o.stroke_amplitude,o.max_amplitude)
        number('pulse_duration',0.04,0.015,0.06)
        number('stroke_hz',4,0.1,4)
        number('stroke_speed_cm_s',3,0.01,1000)
        number('reentry_cooldown',0.5,0.5,60)
        number('reaction_dwell',0.25,0.25,60)
        number('reaction_cooldown',4,4,600)
        number('max_hand_jump_cm',30,0.01,30)
        number('max_sample_gap_seconds',math.max(0.25,3/o.sample_hz),1/o.sample_hz,10)
        return o
    end)
    if okay then options=value else problem=tostring(value)end
    local identity,last_time,last_sample,previous,contact,last_pulse
    local armed=false
    local histories={}
    local reason
    local function report(message)
        if reason~=message then reason=message;pcall(log,'TOUCH FEEDBACK: '..message)end
    end
    local function clear()
        armed=false;contact=nil;previous=nil;last_sample=nil
    end
    local function fail(message)
        problem=tostring(message);clear();report('disabled: '..problem)
    end
    local function history(key,now)
        local retention=math.max(options.reentry_cooldown,options.reaction_cooldown)
        local count=0
        for k,v in pairs(histories)do
            if now-v.seen>retention then histories[k]=nil else count=count+1 end
        end
        local record=histories[key]
        if not record then
            assert(count<128,'touch target cooldown history capacity exceeded')
            record={seen=now};histories[key]=record
        end
        record.seen=now;return record
    end
    local function pulse(ctx,record,amplitude,now,result)
        if not options.haptics or amplitude==0 then return false end
        if last_pulse and now-last_pulse+1e-9<1/options.stroke_hz then return false end
        -- Record before a callback: an engine write followed by a throw must
        -- never cause a retry. The finite effect ends without cleanup writes.
        last_pulse=now;record.last_haptic=now
        result.haptic_attempted=true
        assert(ctx.touch_haptic(amplitude,options.pulse_duration)==true,'finite touch haptic was refused')
        result.haptic=true;return true
    end
    local function tick(ctx,result)
        if problem or not options.enabled or (not options.haptics and not options.reactions)then
            clear();report(problem and ('disabled: '..problem)or'disabled by configuration');return
        end
        if ctx==nil then identity=nil;clear();report('waiting for local touch context');return end
        assert(type(ctx)=='table' and type(ctx.touch_ready)=='boolean','invalid touch readiness')
        if ctx.touch_ready~=true then clear();report('waiting for safe local touch state');return end
        assert(type(ctx.touch_key)=='string' and #ctx.touch_key>0 and #ctx.touch_key<=1024,'invalid touch binding identity')
        local now=ctx.touch_time
        assert(finite(now) and now>=0,'invalid touch clock')
        assert(type(ctx.touch_sample)=='function','touch sample callback unavailable')
        if options.haptics then assert(type(ctx.touch_haptic)=='function','finite touch haptic callback unavailable')end
        if identity~=ctx.touch_key then identity=ctx.touch_key;clear();report('binding changed; waiting for no contact')end
        if last_time and now<last_time then
            last_time=now;last_pulse=nil;histories={};clear();report('touch clock reversed; waiting for no contact');return
        end
        last_time=now
        if last_sample and now-last_sample+1e-9<1/options.sample_hz then result.throttled=true;return end
        local dt=last_sample and now-last_sample or nil
        last_sample=now;result.sampled=true
        -- This callback only queries contact; it cannot start a pulse/reaction.
        -- A transient query failure discards all contact evidence. Retry reads
        -- at the existing sample budget, requiring explicit no-contact before
        -- any write. Haptic/reaction failures below remain permanent.
        local query_key=ctx.touch_key
        local sampled,sample=pcall(ctx.touch_sample)
        if not sampled then
            clear();last_sample=now;result.query_error=tostring(sample)
            report('touch query failed: '..tostring(sample)..'; waiting for no contact');return
        end
        if ctx.touch_ready~=true or ctx.touch_key~=query_key then
            clear();report('touch binding changed during query; waiting for no contact');return
        end
        if sample==nil then clear();report('touch query unavailable; waiting for no contact');return end
        assert(type(sample)=='table' and type(sample.contact)=='boolean','invalid touch contact sample')
        local hand=vector(sample.hand_position)
        vector(sample.position)
        if sample.part~=nil then
            assert(type(sample.part)=='number' and sample.part==math.floor(sample.part)
                and sample.part>=0 and sample.part<=2,'invalid touch body part')
        end
        if sample.contact then
            assert(type(sample.target_key)=='string' and #sample.target_key>0 and #sample.target_key<=1024,'invalid touch target identity')
            if options.reactions and sample.part~=nil then assert(type(ctx.touch_react)=='function','safe touch reaction callback unavailable')end
        end
        local step=previous and distance(hand,previous.hand)or 0
        if (previous and step>options.max_hand_jump_cm)or(dt and dt>options.max_sample_gap_seconds)then
            clear();previous={hand=hand};last_sample=now
            report('touch tracking discontinuity; waiting for no contact');return
        end
        local prior=previous
        previous={hand=hand}
        if sample.contact==false then
            contact=nil;armed=true;report('ready');return
        end
        if not armed then report('waiting for no contact');return end
        local record=history(sample.target_key,now)
        if not contact or contact.target_key~=sample.target_key then
            contact={target_key=sample.target_key,entered=now,part=sample.part,part_since=now,
                reaction_attempted=false,stroke_after=now+1/options.stroke_hz}
            if not record.last_haptic or now-record.last_haptic+1e-9>=options.reentry_cooldown then
                pulse(ctx,record,options.enter_amplitude,now,result)
            else
                contact.stroke_after=math.max(contact.stroke_after,record.last_haptic+options.reentry_cooldown)
            end
            report('contact');return
        end
        if contact.part~=sample.part then contact.part=sample.part;contact.part_since=now end
        if options.reactions and sample.part~=nil and not contact.reaction_attempted
            and now-contact.entered+1e-9>=options.reaction_dwell
            and now-contact.part_since+1e-9>=options.reaction_dwell
            and (not record.last_reaction or now-record.last_reaction+1e-9>=options.reaction_cooldown)then
            contact.reaction_attempted=true;record.last_reaction=now;result.reaction_attempted=true
            -- Preserve the original sample, including adapter-owned tokens and
            -- UObject references. The adapter rechecks permission immediately.
            local accepted=ctx.touch_react(sample)
            assert(type(accepted)=='boolean','safe touch reaction returned a non-boolean')
            result.reaction=accepted
        end
        if options.haptics and prior and dt and dt>0 and now+1e-9>=contact.stroke_after
            and step/dt>=options.stroke_speed_cm_s then
            if pulse(ctx,record,options.stroke_amplitude,now,result)then
                contact.stroke_after=now+1/options.stroke_hz
            end
        end
        report('contact')
    end
    if problem then report('disabled: '..problem)end
    return {
        tick=function(ctx)
            local result={sampled=false,throttled=false,haptic=false,haptic_attempted=false,
                reaction=false,reaction_attempted=false}
            local success,error_message=pcall(tick,ctx,result)
            if not success then fail(error_message)end
            if problem then result.error=problem end
            return result
        end,
        reset=function()clear();report('reset; waiting for no contact')end,
        discard=function()
            identity=nil;last_time=nil;last_pulse=nil;histories={};clear();report('discarded old touch state')
        end,
        readiness=function()
            return {active=problem==nil and options~=nil and options.enabled==true
                    and (options.haptics or options.reactions),armed=armed,contact=contact~=nil,
                key=identity,target_key=contact and contact.target_key or nil,reason=reason,error=problem}
        end,
    }
end
return M
