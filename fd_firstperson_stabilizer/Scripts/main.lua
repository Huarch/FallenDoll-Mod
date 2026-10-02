local source=debug.getinfo(1,'S').source:gsub('^@','')
local directory=assert(source:match('^(.*[/\\])'),'Mod directory unavailable')
local previous
local function log(message)
    -- Deduplicate waiting/errors. No file writes or object enumeration each frame.
    if message~=previous then previous=message;print('[FD-VRFirstPerson] '..tostring(message)..'\n') end
end
local config=dofile(directory..'config.lua')
if config.enabled~=true then log('Disabled in config.lua');return end
if EngineTickAvailable~=true or type(LoopInGameThreadAfterFrames)~='function' then
    log('DISABLED: frame-based game-thread API unavailable; no asynchronous camera writes');return
end
local math3d=dofile(directory..'math3d.lua')
local controller=dofile(directory..'controller.lua').open(math3d,config,log)
local adapter=dofile(directory..'adapter.lua').open(math3d,config,log)
local input=dofile(directory..'input.lua').open(config,log)
local tracking=dofile(directory..'tracking.lua').open(config,log)
local controls=dofile(directory..'pov_controls.lua').open(config,log)
local dance=dofile(directory..'dance_menu.lua').open(config,log)
local function guarded(action)
    local ok,problem=xpcall(action,debug.traceback)
    if not ok then log('WAIT: '..tostring(problem)) end
end
local function reset()
    -- Old-world component pointers are discarded, never restored into a new map.
    dance.discard();controls.reset(nil);tracking.discard();input.reset();controller.reset();adapter.reset()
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
LoopInGameThreadWithDelay(1000,function() guarded(adapter.refresh);return false end)
local function prepared(ctx)
    ctx=adapter.observe_menu(ctx)
    if not ctx then return nil end
    ctx.calibrated=controller.is_calibrated(ctx)
    ctx.tracking_ready=tracking.ready(ctx)
    ctx=adapter.input_context(ctx)
    ctx.menu_toggle=function(right)return dance.toggle(ctx,right) end
    return ctx
end
LoopInGameThreadAfterFrames(1,function()
    guarded(function()
        local ctx=adapter.observe()
        controller.step(ctx)
        if ctx then ctx.calibrated=controller.is_calibrated(ctx) end
        tracking.tick(ctx)
        ctx=prepared(ctx)
        dance.tick(ctx)
        local result=controls.tick(ctx)
        if result.moved or result.menu_requested then ctx=prepared(adapter.observe()) end
        input.tick(ctx,function()
            if ctx then
                controls.reset(ctx)
                ctx=prepared(adapter.observe())
                if not ctx then return end
                if ctx.in_pov then controller.recenter(ctx) else adapter.command(ctx,'enter') end
            end
        end)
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
                ctx=prepared(ctx)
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
log('v0.2.0 candidate loaded. Native Playtest VR; POV repair/Grip/menu and local dance wardrobe transaction. Ctrl+F7 toggle, Ctrl+F8 cycle, Ctrl+F9 recenter, Ctrl+F4 menu. Headset result unverified.')
