local source=debug.getinfo(1,'S').source:gsub('^@','')
local directory=assert(source:match('^(.*[/\\])'),'Mod directory unavailable')
local previous
local function log(message)
    -- Deduplicate waiting/errors. No file writes or object enumeration each frame.
    if message~=previous then previous=message;print('[FD-VRFirstPerson] '..tostring(message)..'\n') end
end
local function resolve_config_path()
    local path=directory..'config.lua'
    local probe=type(io)=='table' and type(io.open)=='function' and io.open(path,'rb')
    if probe then probe:close();return path end
    local fallback=type(io)=='table' and type(io.open)=='function' and io.open(directory..'config.default.lua','rb')
    if fallback then fallback:close();return directory..'config.default.lua' end
    return path
end
local function read_reload_token()
    if type(io)~='table' or type(io.open)~='function' then return nil end
    local f=io.open(directory..'reload-trigger.txt','rb')
    if not f then return nil end
    local raw=f:read(128);f:close()
    if type(raw)~='string' or #raw==0 then return nil end
    return raw:gsub('%s+$','')
end
local config=dofile(resolve_config_path())
if config.enabled~=true then log('Disabled in config.lua');return end
local reloadable_modules={
    'math3d.lua','controller.lua','adapter.lua','native_vr.lua','input.lua','tracking.lua',
    'pov_controls.lua','view_rotation.lua','pose_adapter.lua','pose_controls.lua',
    'pov_visibility_adapter.lua','pov_visibility.lua','singlehand.lua','grip_controls.lua',
    'dance_menu.lua','touch_adapter.lua','touch_feedback.lua',
}
local function initialize()
local vr_mode,mode_reason=dofile(directory..'launch_mode.lua').detect()
if not vr_mode then log('v0.6.19 inactive: '..mode_reason..'; no VR scans, frame loops or shortcuts');return end
log('VR startup confirmed: '..mode_reason)
if EngineTickAvailable~=true or type(LoopInGameThreadAfterFrames)~='function' then
    log('DISABLED: frame-based game-thread API unavailable; no asynchronous camera writes');return
end
local function inactive()
    return {tick=function()return {moved=false,changed=false,active=false}end,
        reset=function()end,discard=function()end}
end
local function optional(label,init_fn,fallback)
    local okay,value=pcall(init_fn)
    if okay and type(value)=='table' then return value,true end
    log(label..' DISABLED: '..tostring(value));return fallback,false
end
local function open_runtime(initial_config)
    local cfg=initial_config or dofile(resolve_config_path())
    local math3d=dofile(directory..'math3d.lua')
    local controller=dofile(directory..'controller.lua').open(math3d,cfg,log)
    local adapter=dofile(directory..'adapter.lua').open(math3d,cfg,log)
    local input=dofile(directory..'input.lua').open(cfg,log)
    local tracking=dofile(directory..'tracking.lua').open(cfg,log)
    local controls=dofile(directory..'pov_controls.lua').open(cfg,log)
    local rotation,rotation_available=optional('VIEW ROTATION',function()
        return dofile(directory..'view_rotation.lua').open(cfg,log)
    end,inactive())
    local pose_modules=optional('POSE CONTROLS',function()
        return {adapter=dofile(directory..'pose_adapter.lua').open(cfg,log),
            controls=dofile(directory..'pose_controls.lua').open(cfg,log)}
    end,{adapter={context=function(ctx)
        if ctx then ctx.pose_allowed=false;ctx.pose_reason='pose module initialization failed' end
        return ctx
    end,discard=function()end},controls=inactive()})
    local visibility_modules=optional('POV VISIBILITY',function()
        return {adapter=dofile(directory..'pov_visibility_adapter.lua').open(cfg,log),
            controls=dofile(directory..'pov_visibility.lua').open(cfg,log)}
    end,{adapter={context=function()return nil end,discard=function()end},controls=inactive()})
    local singlehand=dofile(directory..'singlehand.lua').open(cfg,log)
    if cfg.singlehand and cfg.singlehand.enabled==true then
        -- One context owns native Grip blocking and the same-hand Trigger chord.
        -- Translation polls raw tracking through its own state machine only.
        cfg.grip_controls.consumer_factory=singlehand.grip_consumer
        cfg.grip_controls.consumer_available=function()
            local state=singlehand.readiness()
            return state.consumer_ready==true and state.experiment_scope==true
        end
    end
    local grip=dofile(directory..'grip_controls.lua').open(math3d,cfg,log)
    local dance=dofile(directory..'dance_menu.lua').open(cfg,log)
    local touch,touch_adapter
    if cfg.touch_feedback and cfg.touch_feedback.enabled==true then
        local okay,problem=pcall(function()
            touch_adapter=dofile(directory..'touch_adapter.lua').open(cfg,log)
            touch=dofile(directory..'touch_feedback.lua').open(cfg,log)
        end)
        if not okay then touch=nil;touch_adapter=nil;log('TOUCH DISABLED: '..tostring(problem))end
    end
    return {
        config=cfg,math3d=math3d,controller=controller,adapter=adapter,input=input,
        tracking=tracking,controls=controls,rotation=rotation,rotation_available=rotation_available,
        pose_adapter=pose_modules.adapter,pose=pose_modules.controls,
        visibility_adapter=visibility_modules.adapter,visibility=visibility_modules.controls,
        singlehand=singlehand,grip=grip,dance=dance,touch=touch,touch_adapter=touch_adapter,
        controller_problem=nil,
    }
end
local runtime_gen=1
local rt=open_runtime(config)
local function guarded(action)
    local ok,problem=xpcall(action,debug.traceback)
    if not ok then log('WAIT: '..tostring(problem)) end
end
local discovery_dirty=true
local function reset()
    -- Old-world component pointers are discarded, never restored into a new map.
    if rt.touch then rt.touch.discard();rt.touch_adapter.discard()end
    rt.rotation.discard();rt.pose.discard();rt.pose_adapter.discard()
    rt.visibility.discard();rt.visibility_adapter.discard()
    rt.singlehand.discard();rt.grip.discard();rt.dance.discard();rt.controls.reset(nil);rt.tracking.discard();rt.input.reset();rt.controller.reset();rt.adapter.reset()
    discovery_dirty=true
end
local function reload_runtime(reason)
    if type(loadfile)=='function' then
        local cfg_path=resolve_config_path()
        local cfg_chunk,cfg_err=loadfile(cfg_path)
        if not cfg_chunk then
            log('HOT RELOAD ABORTED (config parse error); previous runtime kept: '..tostring(cfg_err))
            return false
        end
        for _,name in ipairs(reloadable_modules) do
            local chunk,err=loadfile(directory..name)
            if not chunk then
                log('HOT RELOAD ABORTED ('..name..' parse error); previous runtime kept: '..tostring(err))
                return false
            end
        end
    end
    local prev=rt
    pcall(reset)
    local okay,next_rt=xpcall(function() return open_runtime(nil) end,debug.traceback)
    if not okay or type(next_rt)~='table' then
        rt=prev
        log('HOT RELOAD FAILED; previous runtime restored: '..tostring(next_rt))
        return false
    end
    rt=next_rt
    config=rt.config
    runtime_gen=runtime_gen+1
    discovery_dirty=true
    previous=nil
    log('HOT RELOAD COMPLETE gen='..tostring(runtime_gen)..' reason='..tostring(reason or 'trigger'))
    return true
end
local function dispatch_reload(reason)
    if type(ExecuteInGameThread)=='function' then
        if EngineTickAvailable==true and type(EGameThreadMethod)=='table' and EGameThreadMethod.EngineTick~=nil then
            ExecuteInGameThread(function() reload_runtime(reason) end,EGameThreadMethod.EngineTick)
        else
            ExecuteInGameThread(function() reload_runtime(reason) end)
        end
    else
        reload_runtime(reason)
    end
end
_G.FD_VR_FIRSTPERSON_HOT_RELOAD=dispatch_reload
local last_reload_token=read_reload_token()
if type(LoopAsync)=='function' then
    LoopAsync(1500,function()
        local token=read_reload_token()
        if token and token~=last_reload_token then
            last_reload_token=token
            dispatch_reload(token)
        end
        return false
    end)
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
LoopInGameThreadWithDelay(1000,function() guarded(function()rt.adapter.refresh();discovery_dirty=false end);return false end)
local function controller_calibrated(ctx)
    local okay,value=pcall(rt.controller.is_calibrated,ctx)
    if okay then return value==true end
    local message=tostring(value)
    if rt.controller_problem~=message then
        rt.controller_problem=message
        log('CONTROLLER WAIT: native camera state retained; '..message)
    end
    return false
end
local function prepared(ctx)
    local cfg=rt.config
    ctx=rt.adapter.observe_menu(ctx)
    if not ctx then return nil end
    ctx.calibrated=controller_calibrated(ctx)
    ctx.tracking_ready=rt.tracking.ready(ctx)
    ctx=rt.adapter.input_context(ctx)
    if not ctx then return nil end
    if not rt.rotation_available or (cfg.view_rotation and cfg.view_rotation.enabled==false) then
        ctx.view_rotation_allowed=false;ctx.view_rotation_reason='view rotation module disabled'
    end
    ctx=rt.pose_adapter.context(ctx)
    if ctx.native_trigger_priority~=false then
        ctx.pose_allowed=false;ctx.pose_reason='native preview owns interaction or preview state is unknown'
    end
    ctx.h_controls_scope_ready=ctx.in_h_mode==true and ctx.pose_allowed==true
    -- H stick axes now belong to animation controls. Never also snap-turn POV.
    ctx.pose_stick_owned=ctx.h_controls_scope_ready==true
    ctx.stick_view_owned=ctx.in_h_mode==true and rt.rotation_available
        and cfg.singlehand and cfg.singlehand.enabled==true
        and not (cfg.view_rotation and cfg.view_rotation.enabled==false)
    ctx.grip_active=rt.grip.readiness().grabbing==true
    ctx.singlehand_suppress_grip=rt.singlehand.readiness().suppress_grip==true
    ctx.before_menu=function()rt.grip.reset(ctx);rt.rotation.reset();rt.pose.reset() end
    ctx.menu_toggle=function(right)rt.grip.reset(ctx);rt.rotation.reset();rt.pose.reset();return rt.dance.toggle(ctx,right) end
    return ctx
end
local function consumed(ctx)
    if not ctx then return nil end
    local readiness=rt.singlehand.readiness()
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
        rt.controller.step(ctx)
        if ctx then ctx.calibrated=controller_calibrated(ctx) end
    end)
    if okay then rt.controller_problem=nil;return end
    if ctx then ctx.calibrated=false end
    local message=tostring(problem)
    if rt.controller_problem~=message then
        rt.controller_problem=message
        log('CONTROLLER WAIT: native camera state retained; '..message)
    end
end
LoopInGameThreadAfterFrames(1,function()
    guarded(function()
        local cfg=rt.config
        if discovery_dirty then rt.adapter.refresh();discovery_dirty=false end
        local ctx=rt.adapter.observe_menu(rt.adapter.observe())
        controller_frame(ctx)
        rt.tracking.tick(ctx and (ctx.menu_only~=true or ctx.baseline_ready==true) and ctx or nil)
        ctx=prepared(ctx)
        rt.dance.tick(ctx)
        local input_changed=false
        rt.singlehand.tick(ctx,function(_,action)
            if rt.touch then rt.touch.reset()end
            input_changed=true -- re-observe even if an interface fails after mutation
            rt.grip.reset(ctx);rt.controls.reset(ctx);rt.rotation.reset();rt.pose.reset()
            local current=prepared(rt.adapter.observe())
            if not current then return false end
            if action=='menu' then
                if current.in_dance then return rt.dance.toggle(current,cfg.singlehand.hand=='Right') end
                if current.menu_ready~=true then return false end
                return rt.adapter.menu_command(current,cfg.singlehand.hand=='Right')
            end
            if current.in_dance then
                if action=='cycle' and not rt.dance.active() then return rt.adapter.dance_command(current) end
                return false
            end
            if action=='level' then return type(rt.rotation.level)=='function' and rt.rotation.level(current)==true or false end
            if action=='recenter' then return rt.controller.recenter(current) end
            return rt.adapter.command(current,action)
        end)
        if input_changed then
            ctx=rt.adapter.observe_menu(rt.adapter.observe())
            controller_frame(ctx)
            rt.tracking.tick(ctx and (ctx.menu_only~=true or ctx.baseline_ready==true) and ctx or nil)
            ctx=prepared(ctx)
        elseif ctx then ctx.singlehand_suppress_grip=rt.singlehand.readiness().suppress_grip==true end
        ctx=consumed(ctx)
        if ctx and type(rt.adapter.menu_trigger_tick)=='function' then
            local readiness=rt.singlehand.readiness()
            ctx.menu_click_consumer_ready=readiness.consumer_ready==true and readiness.menu_click_scope==true
            local clicked=rt.adapter.menu_trigger_tick(ctx)
            if clicked and clicked.changed then ctx=consumed(prepared(rt.adapter.observe())) end
            if ctx and clicked and clicked.pressed==true then ctx.singlehand_suppress_grip=true end
        end
        local turned=rt.rotation.tick(ctx)
        if turned.started then rt.grip.reset(ctx);rt.pose.reset() end
        if turned.moved then
            if rt.touch then rt.touch.reset()end
            ctx=consumed(prepared(rt.adapter.observe()))
        end
        if ctx and turned.grip_suppressed==true then ctx.singlehand_suppress_grip=true end
        if ctx and turned.resume_grip==true then ctx.grip_reanchor=true end
        rt.pose.tick(ctx)
        local result=rt.controls.tick(ctx)
        if rt.touch and (result.moved or result.menu_requested)then rt.touch.reset()end
        if result.menu_requested then rt.grip.reset(ctx) end
        if result.moved or result.menu_requested then ctx=consumed(prepared(rt.adapter.observe())) end
        local movement=rt.grip.tick(ctx)
        if movement.moved then ctx=consumed(prepared(rt.adapter.observe())) end
        rt.input.tick(ctx,function()
            if rt.touch then rt.touch.reset()end
            if ctx then
                rt.grip.reset(ctx)
                rt.controls.reset(ctx)
                ctx=prepared(rt.adapter.observe())
                if not ctx then return end
                if ctx.in_pov then rt.controller.recenter(ctx) else rt.adapter.command(ctx,'enter') end
            end
        end)
        -- Native POV entry/cycle/leave may overwrite whole-actor hidden flags.
        -- Apply the current local performer setting after this frame's commands.
        -- Visibility failures must not interrupt controls or touch feedback.
        local visibility_ok,visibility_problem=pcall(function()
            -- Always sample after all camera commands. Native entry/cycle/leave
            -- may replace ViewTarget and whole-actor hidden flags in this frame.
            local current=rt.adapter.observe_menu(rt.adapter.observe())
            -- Keep character visibility independent of menu, pointer and input
            -- reflection. Only normalize its explicit H/dance ownership gates.
            current=rt.adapter.visibility_context(current)
            rt.visibility.tick(rt.visibility_adapter.context(current))
        end)
        if not visibility_ok then rt.visibility.discard();log('VISIBILITY WAIT: '..tostring(visibility_problem))end
        if rt.touch then
            -- Feedback fails independently: an unsupported native query or
            -- reaction must never disable camera stabilization or VR controls.
            local okay,problem=pcall(function()
                if ctx then ctx.grip_active=rt.grip.readiness().grabbing==true end
                rt.touch.tick(rt.touch_adapter.context(ctx))
            end)
            if not okay then rt.touch.discard();log('TOUCH WAIT: '..tostring(problem))end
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
                rt.adapter.refresh()
                local ctx=rt.adapter.observe()
                if rt.touch then rt.touch.reset()end
                ctx=prepared(ctx)
                rt.grip.reset(ctx)
                rt.controls.reset(ctx)
                ctx=prepared(rt.adapter.observe())
                if action=='menu' and ctx and ctx.in_dance==true then rt.dance.toggle(ctx,true);return end
                if action=='recenter' then rt.controller.recenter(ctx) else rt.adapter.command(ctx,action) end
            end)
        end,EGameThreadMethod.EngineTick)
    end)
end
if config.shortcuts then
    bind(config.toggle_key,'toggle');bind(config.cycle_key,'cycle');bind(config.recenter_key,'recenter')
    bind(config.menu_key,'menu')
end
    log('v0.6.19 VR-only startup; independent view clock retained (in-process Lua hot-reload via reload-trigger.txt). Idle, deployment preview and dance use original Playtest controls. Experiment: Grip translate, Grip+stick continuous yaw/pitch (HMD-aligned, auto-level on exit, Grip+stick-click manual level), stick pose/speed, A menu, Grip+Trigger enter/leave POV, stick-click participant view; B/Y remain native. No keyboard required.')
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
