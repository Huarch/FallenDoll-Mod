-- Demo-style selected Trigger view rotation. No HMD/Scene write or recenter.
local M={}
local function finite(n)return type(n)=='number' and n==n and math.abs(n)<math.huge end
local function valid(o)
    local ok,v=pcall(function()return o~=nil and o:IsValid()end);return ok and v==true
end
local function same(a,b)return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end
local function delta(a,b)return (a-b+180)%360-180 end
function M.open(config,log)
    local options=config.view_rotation or {};log=log or function()end
    local function option(name,alias,fallback)
        local value=options[name]
        if value==nil and alias then value=options[alias]end
        if value==nil then return fallback end
        return value
    end
    assert(options.enabled==nil or type(options.enabled)=='boolean','invalid view rotation enable flag')
    local gain=option('gain','yaw_gain',2)
    local max_delta=option('max_tracking_step_degrees','max_controller_delta_degrees',30)
    local max_step=option('max_step_degrees','max_turn_step_degrees',15)
    local max_gap=option('max_sample_gap_seconds',nil,0.2)
    local press=option('press_threshold',nil,0.8);local release=option('release_threshold',nil,0.25)
    assert(finite(gain) and gain>0 and gain<=4,'invalid view rotation gain')
    assert(finite(max_delta) and max_delta>0 and max_delta<=30,'invalid controller yaw step')
    assert(finite(max_step) and max_step>0 and max_step<=15,'invalid view turn step')
    assert(finite(max_gap) and max_gap>0 and max_gap<=1,'invalid view rotation sample gap')
    assert(finite(press) and finite(release) and release>=0 and release<press and press<=1,'invalid view Trigger thresholds')
    local identity,mode,pc,pawn,hand,keys
    local armed,active=false,false
    local previous_yaw,expected_pawn_yaw,previous_time
    local reason
    local function report(v)if reason~=v then reason=v;log('VIEW ROTATION: '..v)end end
    local function clear(message)
        armed=false;active=false;previous_yaw=nil;expected_pawn_yaw=nil;previous_time=nil
        if message then report(message)end
    end
    local function key(name)
        local ok,value=pcall(function()
            local v=FName(name)
            assert(v~=nil and v:ToString():lower()==name:lower(),'invalid FName result')
            return v
        end)
        assert(ok,'view rotation FKey unavailable: '..tostring(value));return {KeyName=value}
    end
    local function analog(k)
        local value=pc:GetInputAnalogKeyState(k)
        assert(finite(value) and value>=-0.01 and value<=1.01,'invalid selected controller analog value')
        return math.max(0,math.min(1,value))
    end
    local function sample(ctx)
        assert(type(ctx.view_rotation_sample)=='function','view rotation pose callback unavailable')
        local pose=ctx.view_rotation_sample()
        assert(type(pose)=='table' and finite(pose.yaw) and finite(pose.pawn_yaw)
            and type(pose.tracked)=='boolean','invalid selected controller rotation pose')
        return pose
    end
    local function tick(ctx,result)
        if options.enabled==false then clear('disabled');return end
        if not ctx or type(ctx.view_rotation_identity)~='string' or ctx.view_rotation_identity==''
            or not valid(ctx.pc) or not valid(ctx.pawn) then clear('waiting for local view context');return end
        local selected=config.singlehand and config.singlehand.enabled==true and config.singlehand.hand or 'Right'
        if selected==nil then selected='Right'end
        assert(selected=='Right' or selected=='Left','invalid primary view rotation hand')
        if identity~=ctx.view_rotation_identity or hand~=selected or not same(pc,ctx.pc) or not same(pawn,ctx.pawn)then
            identity=ctx.view_rotation_identity;pc=ctx.pc;pawn=ctx.pawn;hand=selected;keys=nil;mode=nil
            clear('local view binding changed; release selected Trigger')
        end
        assert(type(ctx.view_rotation_mode)=='string' and ctx.view_rotation_mode~='','unknown view rotation mode')
        if mode~=ctx.view_rotation_mode then mode=ctx.view_rotation_mode;clear('mode changed; release selected Trigger')end
        if not keys then
            local prefix='OculusTouch_'..hand..'_'
            local built={trigger=key(prefix..'Trigger_Axis'),grip=key(prefix..'Grip_Axis')}
            keys=built
        end
        local trigger,grip=analog(keys.trigger),analog(keys.grip)
        if ctx.view_rotation_allowed~=true or ctx.view_movement_allowed~=true or ctx.ui_trigger_hover~=false
            or ctx.in_dance==true or ctx.menu_open~=false or ctx.tracking~=true then
            clear('view rotation paused: '..tostring(ctx.view_rotation_reason or ctx.view_movement_reason or 'H camera/menu/tracking is not ready'))
            return
        end
        if grip>release then clear('Grip held; release selected Trigger before rotating');return end
        local now=ctx.view_rotation_time
        assert(finite(now) and now>=0,'native view rotation clock unavailable')
        if trigger<=release then
            active=false;armed=true;previous_yaw=nil;expected_pawn_yaw=nil;previous_time=nil
            report('ready after selected Trigger release');return
        end
        if not active then
            if not armed then report('waiting for selected Trigger release');return end
            if trigger<press then return end
            local pose=sample(ctx)
            if not pose.tracked then clear('selected controller tracking lost; release Trigger');return end
            active=true;armed=false;previous_yaw=pose.yaw;expected_pawn_yaw=pose.pawn_yaw;previous_time=now
            result.active=true;report('selected Trigger view rotation active');return
        end
        local pose=sample(ctx)
        if not pose.tracked then clear('selected controller tracking lost; release Trigger');return end
        if now<=previous_time or now-previous_time>max_gap then clear('sample clock stalled/reversed/gapped; release Trigger');return end
        if math.abs(delta(pose.pawn_yaw,expected_pawn_yaw))>0.05 then clear('external Pawn yaw changed; release Trigger');return end
        local change=delta(pose.yaw,previous_yaw)
        if math.abs(change)>max_delta then clear('controller yaw step exceeds tracked limit; release Trigger');return end
        local turn=math.max(-max_step,math.min(max_step,change*gain))
        result.active=true
        if math.abs(turn)>0.000001 then
            assert(type(ctx.view_turn)=='function','view turn callback unavailable')
            result.moved=true -- preserve this after a callback throws after mutation
            assert(ctx.view_turn(turn)==true,'native view turn failed')
            expected_pawn_yaw=(pose.pawn_yaw+turn+180)%360-180
        else expected_pawn_yaw=pose.pawn_yaw end
        previous_yaw=pose.yaw;previous_time=now -- no queued yaw debt after a clamp
        report('selected Trigger view rotation active')
    end
    return {
        tick=function(ctx)
            local result={moved=false,active=false};local ok,problem=pcall(tick,ctx,result)
            if not ok then clear('view rotation interface unavailable: '..tostring(problem));result.active=false;result.error=tostring(problem)end
            return result
        end,
        reset=function()clear('reset; release selected Trigger')end,
        discard=function()identity=nil;mode=nil;pc=nil;pawn=nil;hand=nil;keys=nil;clear('old view rotation references discarded')end,
        readiness=function()return {active=active,armed=armed,hand=hand,reason=reason}end,
    }
end
return M
