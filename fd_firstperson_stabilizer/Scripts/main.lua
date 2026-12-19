local source=debug.getinfo(1,'S').source:gsub('^@','')
local directory=assert(source:match('^(.*[/\\])'),'Mod directory unavailable')
local previous
local function log(message)
    -- Deduplicate waiting/errors. No file writes or object enumeration each frame.
    if message~=previous then previous=message;print('[FD-VRFirstPerson] '..tostring(message)..'\n') end
end
local config_path=directory..'config.lua'
local config_probe=type(io)=='table' and type(io.open)=='function' and io.open(config_path,'rb')
if config_probe then config_probe:close()
else
    local fallback=type(io)=='table' and type(io.open)=='function' and io.open(directory..'config.default.lua','rb')
    if fallback then fallback:close();config_path=directory..'config.default.lua' end
end
local config=dofile(config_path)
if config.enabled~=true then log('Disabled in config.lua');return end
local function initialize()
local vr_mode,mode_reason=dofile(directory..'launch_mode.lua').detect()
if not vr_mode then log('v0.6.19 inactive: '..mode_reason..'; no VR scans, frame loops or shortcuts');return end
log('VR startup confirmed: '..mode_reason)
if EngineTickAvailable~=true or type(LoopInGameThreadAfterFrames)~='function' then
    log('DISABLED: frame-based game-thread API unavailable; no asynchronous camera writes');return
end
local math3d=dofile(directory..'math3d.lua')
local controller=dofile(directory..'controller.lua').open(math3d,config,log)
local adapter=dofile(directory..'adapter.lua').open(math3d,config,log)
local input=dofile(directory..'input.lua').open(config,log)
local tracking=dofile(directory..'tracking.lua').open(config,log)
local controls=dofile(directory..'pov_controls.lua').open(config,log)
local function inactive()
    return {tick=function()return {moved=false,changed=false,active=false}end,
        reset=function()end,discard=function()end}
end
local function optional(label,initialize,fallback)
    local okay,value=pcall(initialize)
    if okay and type(value)=='table' then return value,true end
    log(label..' DISABLED: '..tostring(value));return fallback,false
end
local rotation,rotation_available=optional('VIEW ROTATION',function()
    return dofile(directory..'view_rotation.lua').open(config,log)
end,inactive())
local pose_modules=optional('POSE CONTROLS',function()
    return {adapter=dofile(directory..'pose_adapter.lua').open(config,log),
        controls=dofile(directory..'pose_controls.lua').open(config,log)}
end,{adapter={context=function(ctx)
    if ctx then ctx.pose_allowed=false;ctx.pose_reason='pose module initialization failed' end
    return ctx
end,discard=function()end},controls=inactive()})
local pose_adapter,pose=pose_modules.adapter,pose_modules.controls
local visibility_modules=optional('POV VISIBILITY',function()
    return {adapter=dofile(directory..'pov_visibility_adapter.lua').open(config,log),
        controls=dofile(directory..'pov_visibility.lua').open(config,log)}
end,{adapter={context=function()return nil end,discard=function()end},controls=inactive()})
local visibility_adapter,visibility=visibility_modules.adapter,visibility_modules.controls
local singlehand=dofile(directory..'singlehand.lua').open(config,log)
if config.singlehand and config.singlehand.enabled==true then
    -- One context owns native Grip blocking and the same-hand Trigger chord.
    -- Translation polls raw tracking through its own state machine only.
    config.grip_controls.consumer_factory=singlehand.grip_consumer
    config.grip_controls.consumer_available=function()
        local state=singlehand.readiness()
        return state.consumer_ready==true and state.experiment_scope==true
    end
end
local grip=dofile(directory..'grip_controls.lua').open(math3d,config,log)
local dance=dofile(directory..'dance_menu.lua').open(config,log)
local touch,touch_adapter
if config.touch_feedback and config.touch_feedback.enabled==true then
    local okay,problem=pcall(function()
        touch_adapter=dofile(directory..'touch_adapter.lua').open(config,log)
        touch=dofile(directory..'touch_feedback.lua').open(config,log)
    end)
    if not okay then touch=nil;touch_adapter=nil;log('TOUCH DISABLED: '..tostring(problem))end
end
local function guarded(action)
    local ok,problem=xpcall(action,debug.traceback)
    if not ok then log('WAIT: '..tostring(problem)) end
end
local discovery_dirty=true
local function reset()
    -- Old-world component pointers are discarded, never restored into a new map.
    if touch then touch.discard();touch_adapter.discard()end
    rotation.discard();pose.discard();pose_adapter.discard()
    visibility.discard();visibility_adapter.discard()
    singlehand.discard();grip.discard();dance.discard();controls.reset(nil);tracking.discard();input.reset();controller.reset();adapter.reset()
    discovery_dirty=true
end
if type(RegisterLoadMapPostHook)=='function' then RegisterLoadMapPostHook(reset) end
if type(RegisterBeginPlayPostHook)=='function' then
    RegisterBeginPlayPostHook(function(remote)
        guarded(function()
            local actor=remote:get()
            if actor and actor:IsValid() and actor:IsA(StaticFindObject('/Script/Angelscript.A_VR_MainPawn')) then reset() end
        end)
    end)
end
-- Construction callbacks only request discovery; no early UObject inspection.
-- A newly spawned local Pawn/manager is picked up at the next game frame,
-- instead of waiting for the one-second fallback discovery loop.
if type(NotifyOnNewObject)=='function' then
    for _,name in ipairs({'A_VR_MainPawn','A_VR_HManager','A_VR_Actor_MainMenu'})do
        NotifyOnNewObject('/Script/Angelscript.'..name,function()discovery_dirty=true end)
    end
end
LoopInGameThreadWithDelay(1000,function() guarded(function()adapter.refresh();discovery_dirty=false end);return false end)
local controller_problem
local function controller_calibrated(ctx)
    local okay,value=pcall(controller.is_calibrated,ctx)
    if okay then return value==true end
    local message=tostring(value)
    if controller_problem~=message then
        controller_problem=message
        log('CONTROLLER WAIT: native camera state retained; '..message)
    end
    return false
end
local function prepared(ctx)
    ctx=adapter.observe_menu(ctx)
    if not ctx then return nil end
    ctx.calibrated=controller_calibrated(ctx)
    ctx.tracking_ready=tracking.ready(ctx)
    ctx=adapter.input_context(ctx)
    if not ctx then return nil end
    if not rotation_available or (config.view_rotation and config.view_rotation.enabled==false) then
        ctx.view_rotation_allowed=false;ctx.view_rotation_reason='view rotation module disabled'
    end
    ctx=pose_adapter.context(ctx)
    if ctx.native_trigger_priority~=false then
        ctx.pose_allowed=false;ctx.pose_reason='native preview owns interaction or preview state is unknown'
    end
    ctx.h_controls_scope_ready=ctx.in_h_mode==true and ctx.pose_allowed==true
    -- H stick axes now belong to animation controls. Never also snap-turn POV.
    ctx.pose_stick_owned=ctx.h_controls_scope_ready==true
    ctx.stick_view_owned=ctx.in_h_mode==true and rotation_available
        and config.singlehand and config.singlehand.enabled==true
        and not (config.view_rotation and config.view_rotation.enabled==false)
    ctx.grip_active=grip.readiness().grabbing==true
    ctx.singlehand_suppress_grip=singlehand.readiness().suppress_grip==true
    ctx.before_menu=function()grip.reset(ctx);rotation.reset();pose.reset() end
    ctx.menu_toggle=function(right)grip.reset(ctx);rotation.reset();pose.reset();return dance.toggle(ctx,right) end
    return ctx
end
local function consumed(ctx)
    if not ctx then return nil end
    local readiness=singlehand.readiness()
    -- Re-observation must never grant a control whose native input gate is off.
    if readiness.h_controls_scope~=true then ctx.pose_allowed=false;ctx.pose_stick_owned=false end
    if readiness.view_rotation_scope~=true then ctx.view_rotation_allowed=false end
    ctx.stick_axes_consumed=readiness.turn_axes_scope==true or readiness.h_controls_scope==true
    if readiness.turn_axes_scope==true then ctx.pose_allowed=false;ctx.pose_stick_owned=false end
    if ctx.menu_pointer_pressed==true then ctx.singlehand_suppress_grip=true end
    return ctx
end
local function controller_frame(ctx)
    local okay,problem=pcall(function()
        controller.step(ctx)
        if ctx then ctx.calibrated=controller_calibrated(ctx) end
    end)
    if okay then controller_problem=nil;return end
    if ctx then ctx.calibrated=false end
    local message=tostring(problem)
    if controller_problem~=message then
        controller_problem=message
        log('CONTROLLER WAIT: native camera state retained; '..message)
    end
end
LoopInGameThreadAfterFrames(1,function()
    guarded(function()
        if discovery_dirty then adapter.refresh();discovery_dirty=false end
        local ctx=adapter.observe_menu(adapter.observe())
        controller_frame(ctx)
        tracking.tick(ctx and (ctx.menu_only~=true or ctx.baseline_ready==true) and ctx or nil)
        ctx=prepared(ctx)
        dance.tick(ctx)
        local input_changed=false
        singlehand.tick(ctx,function(_,action)
            if touch then touch.reset()end
            input_changed=true -- re-observe even if an interface fails after mutation
            grip.reset(ctx);controls.reset(ctx);rotation.reset();pose.reset()
            local current=prepared(adapter.observe())
            if not current then return false end
            if action=='menu' then
                if current.in_dance then return dance.toggle(current,config.singlehand.hand=='Right') end
                if current.menu_ready~=true then return false end
                return adapter.menu_command(current,config.singlehand.hand=='Right')
            end
            if current.in_dance then
                if action=='cycle' and not dance.active() then return adapter.dance_command(current) end
                return false
            end
            if action=='level' then return type(rotation.level)=='function' and rotation.level(current)==true or false end
            if action=='recenter' then return controller.recenter(current) end
            return adapter.command(current,action)
        end)
        if input_changed then
            ctx=adapter.observe_menu(adapter.observe())
            controller_frame(ctx)
            tracking.tick(ctx and (ctx.menu_only~=true or ctx.baseline_ready==true) and ctx or nil)
            ctx=prepared(ctx)
        elseif ctx then ctx.singlehand_suppress_grip=singlehand.readiness().suppress_grip==true end
        ctx=consumed(ctx)
        if ctx and type(adapter.menu_trigger_tick)=='function' then
            local readiness=singlehand.readiness()
            ctx.menu_click_consumer_ready=readiness.consumer_ready==true and readiness.menu_click_scope==true
            local clicked=adapter.menu_trigger_tick(ctx)
            if clicked and clicked.changed then ctx=consumed(prepared(adapter.observe())) end
            if ctx and clicked and clicked.pressed==true then ctx.singlehand_suppress_grip=true end
        end
        local turned=rotation.tick(ctx)
        if turned.started then grip.reset(ctx);pose.reset() end
        if turned.moved then
            if touch then touch.reset()end
            ctx=consumed(prepared(adapter.observe()))
        end
        if ctx and turned.grip_suppressed==true then ctx.singlehand_suppress_grip=true end
        if ctx and turned.resume_grip==true then ctx.grip_reanchor=true end
        pose.tick(ctx)
        local result=controls.tick(ctx)
        if touch and (result.moved or result.menu_requested)then touch.reset()end
        if result.menu_requested then grip.reset(ctx) end
        if result.moved or result.menu_requested then ctx=consumed(prepared(adapter.observe())) end
        local movement=grip.tick(ctx)
        if movement.moved then ctx=consumed(prepared(adapter.observe())) end
        input.tick(ctx,function()
            if touch then touch.reset()end
            if ctx then
                grip.reset(ctx)
                controls.reset(ctx)
                ctx=prepared(adapter.observe())
                if not ctx then return end
                if ctx.in_pov then controller.recenter(ctx) else adapter.command(ctx,'enter') end
            end
        end)
        -- Native POV entry/cycle/leave may overwrite whole-actor hidden flags.
        -- Apply the current local performer setting after this frame's commands.
        -- Visibility failures must not interrupt controls or touch feedback.
        local visibility_ok,visibility_problem=pcall(function()
            -- Always sample after all camera commands. Native entry/cycle/leave
            -- may replace ViewTarget and whole-actor hidden flags in this frame.
            local current=adapter.observe_menu(adapter.observe())
            -- Keep character visibility independent of menu, pointer and input
            -- reflection. Only normalize its explicit H/dance ownership gates.
            current=adapter.visibility_context(current)
            visibility.tick(visibility_adapter.context(current))
        end)
        if not visibility_ok then visibility.discard();log('VISIBILITY WAIT: '..tostring(visibility_problem))end
        if touch then
            -- Feedback fails independently: an unsupported native query or
            -- reaction must never disable camera stabilization or VR controls.
            local okay,problem=pcall(function()
                if ctx then ctx.grip_active=grip.readiness().grabbing==true end
                touch.tick(touch_adapter.context(ctx))
            end)
            if not okay then touch.discard();log('TOUCH WAIT: '..tostring(problem))end
        end
    end)
    return false
end)
local queued=false
local function bind(key_name,action)
    local key=Key[key_name]
    if key==nil then log('Shortcut skipped: unknown key '..tostring(key_name));return end
    RegisterKeyBind(key,{ModifierKey.CONTROL},function()
        if queued then return end;queued=true
        ExecuteInGameThread(function()
            queued=false
            guarded(function()
                adapter.refresh()
                local ctx=adapter.observe()
                if touch then touch.reset()end
                ctx=prepared(ctx)
                grip.reset(ctx)
                controls.reset(ctx)
                ctx=prepared(adapter.observe())
                if action=='menu' and ctx and ctx.in_dance==true then dance.toggle(ctx,true);return end
                if action=='recenter' then controller.recenter(ctx) else adapter.command(ctx,action) end
            end)
        end,EGameThreadMethod.EngineTick)
    end)
end
if config.shortcuts then
    bind(config.toggle_key,'toggle');bind(config.cycle_key,'cycle');bind(config.recenter_key,'recenter')
    bind(config.menu_key,'menu')
end
    log('v0.6.19 VR-only startup; independent view clock retained. Idle, deployment preview and dance use original Playtest controls. Experiment: Grip translate, Grip+stick continuous yaw/pitch (HMD-aligned, auto-level on exit, Grip+stick-click manual level), stick pose/speed, A menu, Grip+Trigger enter/leave POV, stick-click participant view; B/Y remain native. No keyboard required.')
end
local function run_initialize()
    local ok,err=xpcall(initialize,debug.traceback)
    if not ok then log('STARTUP ERROR: '..tostring(err)) end
end
if type(ExecuteInGameThread)=='function' then
    if EngineTickAvailable==true and type(EGameThreadMethod)=='table' and EGameThreadMethod.EngineTick~=nil then
        ExecuteInGameThread(run_initialize,EGameThreadMethod.EngineTick)
    else
        ExecuteInGameThread(run_initialize)
    end
else
    run_initialize()
end
