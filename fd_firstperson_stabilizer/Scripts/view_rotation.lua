-- Selected stick snap-turn. Trigger remains native; no HMD or tracking-origin write.
local M={}
local function finite(v)return type(v)=='number' and v==v and math.abs(v)<math.huge end
local function valid(o)local ok,v=pcall(function()return o~=nil and o:IsValid()end);return ok and v==true end
local function same(a,b)return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end
function M.open(config,log)
    local o=config.view_rotation or {};log=log or function()end
    assert(o.enabled==nil or type(o.enabled)=='boolean','invalid view rotation enable flag')
    local degrees=o.snap_turn_degrees or 30
    local dead=o.deadzone or .6;local center=o.center_threshold or .25
    local press=o.grip_press_threshold or .8;local release=o.grip_release_threshold or .25
    assert(finite(degrees) and degrees>0 and degrees<=90,'invalid snap turn angle')
    assert(finite(dead) and finite(center) and center>=0 and center<dead and dead<=1,'invalid stick turn thresholds')
    assert(finite(press) and finite(release) and release>=0 and release<press and press<=1,'invalid turn Grip thresholds')
    local identity,mode,pc,pawn,hand,keys
    local armed=false;local grip_down=false;local grip_owned=false;local active=false;local reason
    local function report(v)if reason~=v then reason=v;log('VIEW ROTATION: '..v)end end
    local function clear(message)
        armed=false;grip_down=false;grip_owned=false;active=false
        if message then report(message)end
    end
    local function key(name)
        local ok,v=pcall(function()local n=FName(name);assert(n~=nil and n:ToString():lower()==name:lower());return n end)
        assert(ok,'view stick FKey unavailable: '..tostring(v));return {KeyName=v}
    end
    local function analog(k)
        local v=pc:GetInputAnalogKeyState(k);assert(finite(v) and math.abs(v)<=1.01,'invalid selected stick/Grip value');return v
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
            identity=ctx.view_rotation_identity;pc=ctx.pc;pawn=ctx.pawn;hand=selected;mode=nil;keys=nil
            clear('local view binding changed; center selected stick')
        end
        assert(type(ctx.view_rotation_mode)=='string' and ctx.view_rotation_mode~='','unknown view rotation mode')
        if mode~=ctx.view_rotation_mode then mode=ctx.view_rotation_mode;clear('mode changed; center selected stick')end
        if not keys then local prefix='OculusTouch_'..hand..'_';keys={x=key(prefix..'Thumbstick_X'),y=key(prefix..'Thumbstick_Y'),grip=key(prefix..'Grip_Axis')}end
        if ctx.view_rotation_allowed~=true or ctx.view_movement_allowed~=true or ctx.in_dance==true
            or ctx.in_h_mode~=true
            or ctx.menu_open~=false or ctx.tracking~=true or ctx.native_trigger_priority~=false
            or ctx.singlehand_suppress_grip==true or ctx.menu_pointer_pressed==true then
            clear('stick rotation paused: '..tostring(ctx.view_rotation_reason or ctx.view_movement_reason or 'native interaction/menu/tracking gate'))
            return
        end
        local x,y,grip=ctx.view_axis_x,ctx.view_axis_y,ctx.view_axis_grip
        if x==nil and y==nil and grip==nil then x=analog(keys.x);y=analog(keys.y);grip=analog(keys.grip)end
        assert(finite(x) and finite(y) and finite(grip) and math.abs(x)<=1.01 and math.abs(y)<=1.01
            and grip>=-.01 and grip<=1.01,'invalid selected stick/Grip snapshot')
        grip_down=grip_down and grip>release or grip>=press
        if grip<=release then grip_owned=false end
        result.grip_suppressed=grip_owned;active=grip_owned
        if math.abs(x)<center then
            armed=true;result.active=active;report('ready after selected stick center');return
        end
        local horizontal=math.abs(x)>=dead and math.abs(x)>math.abs(y)
        if not horizontal then armed=false;result.active=active;report('vertical/deadzone stick belongs to native input');return end
        if not grip_down then
            armed=false;report('H view turn requires selected Grip');return
        end
        if not armed then result.active=active;report('waiting for selected stick center');return end
        if ctx.stick_axes_consumed~=true then clear('stick consumer has not confirmed axis ownership');return end
        armed=false;active=true;result.active=true
        if grip_down then grip_owned=true;result.grip_suppressed=true end
        assert(type(ctx.view_turn)=='function','view turn callback unavailable')
        result.moved=true -- preserve if callback throws after its engine-side write
        assert(ctx.view_turn(x<0 and -degrees or degrees)==true,'native stick turn was refused')
        report('selected stick snap turn')
    end
    return {
        tick=function(ctx)
            local result={moved=false,active=false,grip_suppressed=false};local ok,e=pcall(tick,ctx,result)
            if not ok then clear('stick rotation interface unavailable: '..tostring(e));result.active=false;result.error=tostring(e)end
            return result
        end,
        reset=function()clear('reset; center selected stick')end,
        discard=function()identity=nil;mode=nil;pc=nil;pawn=nil;hand=nil;keys=nil;clear('old view rotation references discarded')end,
        readiness=function()return {active=active,armed=armed,hand=hand,reason=reason,grip_suppressed=grip_owned}end,
    }
end
return M
