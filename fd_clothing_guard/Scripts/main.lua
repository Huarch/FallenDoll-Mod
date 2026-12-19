-- Native guard plus automatic isolated wardrobe. One Lua state owns the handshake.
local tag='[FD-ClothingGuard] '
local function log(message) print(tag..tostring(message)..'\n') end
local source=debug.getinfo(1,'S').source:gsub('^@','')
local directory=assert(source:match('^(.*[/\\])'),'guard directory unavailable')
local json=dofile(directory..'json.lua')
-- Persistent event callbacks must be registered before queued game-thread work.
dofile(directory..'events.lua').prepare(log)
-- NotifyOnNewObject must be registered on the startup Lua thread, before
-- start_local runs on the game thread. Empty UI results stay cached until an
-- actual settings-widget construction or existing map/character invalidation.
local settings_discovery
local pose_catalogue_discovery
local pose_catalogue_complete=false
local wake_catalogue=function() end
local auto_discovery
local wake_auto=function() end
local wake_state_panels=function() end
local wake_local=function() end
local function wake_after(milliseconds)
    if type(ExecuteWithDelay)=='function' then
        pcall(ExecuteWithDelay,milliseconds,function() wake_local() end)
    end
end
local function settle_wakes()
    -- These are bounded lifecycle passes. They let a manager/avatar that is
    -- already present when native isolation becomes ready finish the same
    -- three-sample validation used by normal construction events.
    wake_after(1);wake_after(500);wake_after(1000);wake_after(2000)
end
if type(NotifyOnNewObject)=='function' then
    local cache=dofile(directory..'object_cache.lua').open(false,false)
    local okay=pcall(NotifyOnNewObject,'/Script/Engine.DataTable',function()
        if pose_catalogue_complete then return end
        cache.invalidate()
        if type(ExecuteWithDelay)=='function' then
            pcall(ExecuteWithDelay,500,function() wake_catalogue() end)
            pcall(ExecuteWithDelay,1000,function() wake_catalogue() end)
        end
    end)
    if okay then pose_catalogue_discovery=cache end
    for _,class in ipairs({'/Script/Angelscript.U_UI_InGame_Costume','/Script/Angelscript.U_UI_InGame_Customize'}) do
        pcall(NotifyOnNewObject,class,function()
            -- These widgets may finish construction after their manager.
            -- Only attach state delegates; do not restore clothing here.
            if type(ExecuteWithDelay)=='function' then
                for _,delay in ipairs({1,500,1000}) do pcall(ExecuteWithDelay,delay,function() wake_state_panels() end) end
            end
        end)
    end
    local auto_cache=dofile(directory..'object_cache.lua').open(false,false)
    local watched=0
    for _,class in ipairs({'/Script/Angelscript.U_UI_MenuH','/Script/Angelscript.U_VR_UI_MenuH','/Script/Angelscript.A_ClientHController'}) do
        local okay=pcall(NotifyOnNewObject,class,function()
            auto_cache.invalidate();wake_auto()
            if type(ExecuteWithDelay)=='function' then
                pcall(ExecuteWithDelay,500,function() wake_auto() end)
                pcall(ExecuteWithDelay,1000,function() wake_auto() end)
            end
        end)
        if okay then watched=watched+1 end
    end
    if watched==3 then auto_discovery=auto_cache end
    local cache=dofile(directory..'object_cache.lua').open(false,false)
    local okay=pcall(NotifyOnNewObject,'/Script/Angelscript.U_UI_InGame_ColorSetting',function()
        cache.invalidate();wake_local();wake_after(500);wake_after(1000)
    end)
    if okay then settings_discovery=cache end
    for _,class in ipairs({'/Script/Angelscript.U_UICostume','/Script/Angelscript.A_PreviewCharacterManager',
        '/Script/Angelscript.A_VR_PreviewCharacterManager','/Script/Angelscript.U_PreviewCharacterCostumeCom'}) do
    pcall(NotifyOnNewObject,class,function()
        -- Construction is an event, not a lifecycle reset. The two delayed
        -- wakes provide the three stable samples required before applying a
        -- saved outfit, while the manager is still active. They are one-shot
        -- initialization passes and never become an idle gameplay loop.
        if type(ExecuteWithDelay)=='function' then
            for _,delay in ipairs({1,500,1000}) do
                pcall(ExecuteWithDelay,delay,function() wake_local(nil,true) end)
            end
        end
    end)
    end
end
local compatible,compatibility_error=dofile(directory..'compatibility.lua').check('clothing')
if not compatible then log('DISABLED: '..tostring(compatibility_error));return end
local dll=directory..'fd_clothing_guard_v05.dll'
local last_status, process_identity
local isolation_ready=false
local serial=0
local overlay_payload
local function read(path)
    local file=io.open(path,'rb'); if not file then return nil end
    local data=file:read('*a');file:close();return data
end
local function request(native)
    serial=serial+1
    local nonce=tostring(os.time())..'-'..tostring(serial)..'-'..tostring({}):gsub('[^%w]','')
        ..'-'..tostring(math.random(0,2147483647))..'-'..tostring(math.random(0,2147483647))
    -- The synchronous native call must produce this exact request nonce.
    -- Old status files from another process cannot satisfy this check.
    local file,error=io.open(directory..'guard-request.txt','wb')
    if not file then return nil,'challenge write failed: '..tostring(error) end
    local written=file:write(nonce); local closed=file:close()
    if not written or not closed then return nil,'challenge write incomplete' end
    if overlay_payload then
        local stream,problem=io.open(directory..'wardrobe-overlay.bin','wb')
        if not stream then return nil,'read overlay open failed: '..tostring(problem) end
        local bytes='FDOVL007'..string.pack('<I4',#nonce)..nonce..overlay_payload
        local wrote=stream:write(bytes);local flushed=stream:flush();local closed=stream:close()
        if not wrote or not flushed or not closed then return nil,'read overlay write failed' end
    end
    local okay,why=pcall(native)
    if not okay then return nil,'native call failed: '..tostring(why) end
    local data=read(directory..'guard-response.json')
    if not data then return nil,'native status missing' end
    local decoded,status=pcall(json.decode,data)
    if not decoded or type(status)~='table' or status.schema~=1 or status.nonce~=nonce then
        return nil,'native status invalid or stale'
    end
    if status.version~='0.6.0-interface-v2' or status.abi~='fd-local-native-v2' or status.mode~='block_all_clothing_calls'
        or type(status.pid)~='number' or status.pid<1 or status.pid~=math.floor(status.pid)
        or type(status.process_created)~='string' or not status.process_created:match('^%d+$') then
        return nil,'native status identity invalid'
    end
    if status.ready==true then
        if overlay_payload and status.overlay_nonce~=nonce then return nil,'native read overlay rejected this request' end
        if status.abi~='fd-local-native-v2' then
            return nil,'native interface contract mismatch'
        end
        for _,method in ipairs({'ClothesEquip','ClothesModifyColor','ClothesSavePreset','ClothesEquipPreset'}) do
            local count=(status.blocked or {})[method]
            if type(count)~='number' or count<0 or count~=math.floor(count) then
                return nil,'native method status invalid'
            end
        end
    end
    local identity=tostring(status.pid)..':'..tostring(status.process_created)
    if process_identity and identity~=process_identity then return nil,'native process identity changed' end
    process_identity=identity
    return status
end
local function report(status,error)
    isolation_ready=status~=nil and status.ready==true
    local text
    if not status then text='DISABLED: '..tostring(error)
    elseif status.ready~=true then text='DISABLED: '..tostring(status.error)
    else
        local counts=status.blocked or {}
        text=string.format('four native guards active; blocked equip=%d color=%d save_preset=%d equip_preset=%d',
            counts.ClothesEquip or 0,counts.ClothesModifyColor or 0,counts.ClothesSavePreset or 0,counts.ClothesEquipPreset or 0)
        local reads=status.reads or {}
        text=text..string.format('; read overlays roles=%d worn=%d color=%d owned=%d all_owned=%d',status.read_overlay_roles or 0,reads.worn or 0,reads.color or 0,reads.owned or 0,reads.all_owned or 0)
    end
    if text~=last_status then last_status=text;log(text) end
end
if type(package)~='table' or type(package.loadlib)~='function' then
    log('DISABLED: native library loading unavailable');return
end
local initialize,error=package.loadlib(dll,'luaopen_fd_clothing_guard')
if not initialize then log('DISABLED: '..tostring(error));return end
local status,why=request(initialize);report(status,why)
if not status then return end
local probe,probe_error=package.loadlib(dll,'fd_clothing_guard_probe')
if not probe then log('status probe unavailable: '..tostring(probe_error));return end
local cached_status=status
local published_payload=overlay_payload
local function guarded(mode)
    if mode=='cached' and cached_status and cached_status.ready==true
        and overlay_payload==published_payload then
        return true,cached_status
    end
    local current,current_error=request(probe)
    report(current,current_error)
    cached_status=current;published_payload=overlay_payload
    return current and current.ready==true,current
end
local notifications=dofile(directory..'notifications.lua').open(log,directory)
if notifications.set_process and status then notifications.set_process(status.pid,status.process_created) end
_G.FD_CLOTHING_RUNTIME_GEN=(_G.FD_CLOTHING_RUNTIME_GEN or 0)+1
local wardrobe,attempted_local
local local_experiments_started=false
local reloadable_modules={
    'events.lua','notifications.lua','suit_state.lua','outfit_state.lua','storage.lua',
    'overlay.lua','presets.lua','owned.lua','controller.lua','component_presets.lua',
    'lobby_materials.lua','room_sync.lua','dance.lua','wardrobe.lua','catalogue.lua',
    'poses.lua','appearance.lua','customization.lua','tattoos.lua','auto_mode.lua',
}
local function read_reload_token()
    local f=io.open(directory..'reload-trigger.txt','rb')
    if not f then return nil end
    local raw=f:read(128);f:close()
    if type(raw)~='string' or #raw==0 then return nil end
    return raw:gsub('%s+$','')
end
local last_reload_token=read_reload_token()
local unlocks={tick=function() end}
local appearance={tick=function() end}
local auto_mode={tick=function() end}
local pending,running=false,false
local pending_at,queue_generation=0,0
local pending_jobs={wardrobe=false,discover=false,reasons={},catalogue=false,auto=false,state_panels=false,callbacks={}}
local function has_pending_jobs()
    return pending_jobs.wardrobe or pending_jobs.discover or #pending_jobs.reasons>0
        or pending_jobs.catalogue or pending_jobs.auto or pending_jobs.state_panels
        or #pending_jobs.callbacks>0
end
local function flush_queue()
    local now=os.time()
    if pending then
        if running then return end
        if now>=pending_at and now-pending_at<10 then return end
        log('game thread callback did not complete; renewing local work queue')
    end
    queue_generation=queue_generation+1
    local generation=queue_generation
    pending_at=now
    pending=true
    local queued,queue_error=pcall(ExecuteInGameThread,function()
        if generation~=queue_generation then return end
        running=true
        local jobs=pending_jobs
        pending_jobs={wardrobe=false,discover=false,reasons={},catalogue=false,auto=false,state_panels=false,callbacks={}}
        local function safe(label,fn)
            local worked,problem=xpcall(fn,debug.traceback)
            if not worked then log('local '..label..' error; disk save kept: '..tostring(problem)) end
        end
        for _,cb in ipairs(jobs.callbacks) do safe('callback',cb) end
        if (jobs.catalogue or jobs.wardrobe) and wardrobe and not pose_catalogue_complete then
            safe('catalogue',function()
                unlocks.tick()
                pose_catalogue_complete=unlocks.ready~=nil and unlocks.ready()
            end)
        end
        if jobs.state_panels and wardrobe and wardrobe.bind_state_panels then
            safe('state-panels',function() wardrobe.bind_state_panels() end)
        end
        if jobs.discover and wardrobe and wardrobe.discover then
            safe('discover',function() wardrobe.discover() end)
        end
        if wardrobe and wardrobe.invalidate then
            for _,reason in ipairs(jobs.reasons) do
                safe('invalidate',function() wardrobe.invalidate(reason) end)
            end
        end
        if jobs.wardrobe and wardrobe then
            safe('wardrobe',function() wardrobe.tick() end)
            safe('appearance',function() appearance.tick() end)
            safe('auto-mode',function() auto_mode.tick() end)
        elseif jobs.auto then
            safe('auto-mode',function() auto_mode.tick() end)
        end
        if wardrobe and (jobs.wardrobe or jobs.catalogue) then
            safe('notifications',function()
                notifications.tick(isolation_ready and unlocks.ready~=nil and unlocks.ready()
                    and appearance.ready~=nil and appearance.ready())
            end)
        end
        running=false
        pending=false
        if has_pending_jobs() then flush_queue() end
    end)
    if not queued then pending=false;log('game thread queue failed: '..tostring(queue_error)) end
end
local function queue(callback)
    if type(callback)=='function' then pending_jobs.callbacks[#pending_jobs.callbacks+1]=callback end
    flush_queue()
end
wake_local=function(reason,discover)
    pending_jobs.wardrobe=true
    if discover then pending_jobs.discover=true end
    if reason then pending_jobs.reasons[#pending_jobs.reasons+1]=reason end
    flush_queue()
end
wake_catalogue=function()
    if pose_catalogue_complete then return end
    pending_jobs.catalogue=true
    flush_queue()
end
wake_auto=function()
    pending_jobs.auto=true
    flush_queue()
end
wake_state_panels=function()
    pending_jobs.state_panels=true
    flush_queue()
end
local function open_local_modules(is_reload)
    if is_reload then
        local fresh_notice=dofile(directory..'notifications.lua').open(log,directory)
        if fresh_notice.set_process and cached_status then
            fresh_notice.set_process(cached_status.pid,cached_status.process_created)
        end
        notifications=fresh_notice
    end
    local okay,result=pcall(function()
        return dofile(directory..'wardrobe.lua').open(directory,json,guarded,log,function(payload) overlay_payload=payload end,notifications,
            function()
                if appearance.invalidate then appearance.invalidate() end
                if auto_mode.invalidate then auto_mode.invalidate() end
                wake_local()
                -- Login, map and Avatar lifecycle events get bounded settle
                -- passes. They are not repeating idle checks.
                settle_wakes()
            end)
    end)
    if not okay then log('local wardrobe unavailable; native guard remains active: '..tostring(result));return false end
    wardrobe=result
    -- Native isolation can become ready after login or after the wardrobe was
    -- constructed. Process existing objects immediately instead of waiting
    -- for another window construction or the ten-second recovery pass.
    if wardrobe.invalidate then wardrobe.invalidate(is_reload and 'hot reload' or 'local modules ready') else settle_wakes() end
    local unlock_ok,unlock_controller=pcall(function() return dofile(directory..'poses.lua').open(directory,json,log,pose_catalogue_discovery) end)
    if unlock_ok then unlocks=unlock_controller else log('pose/role candidate unavailable: '..tostring(unlock_controller)) end
    pose_catalogue_complete=unlocks.ready~=nil and unlocks.ready()
    if not local_experiments_started then
        local play_ok,play_error=pcall(function()
            return dofile(directory..'local_experiments.lua').open(directory,log)
        end)
        if play_ok then local_experiments_started=true
        else log('local experiment playback unavailable: '..tostring(play_error)) end
    end
    local appearance_ok,appearance_controller=pcall(function() return dofile(directory..'appearance.lua').open(directory,json,log,settings_discovery) end)
    if appearance_ok then appearance=appearance_controller else log('appearance candidate unavailable: '..tostring(appearance_controller)) end
    local auto_ok,auto_controller=pcall(function()
        return dofile(directory..'auto_mode.lua').open(directory,log,function() return guarded('cached') end,auto_discovery)
    end)
    if auto_ok then auto_mode=auto_controller;auto_mode.tick() else log('automatic-mode local UI unavailable: '..tostring(auto_controller)) end
    return true
end
local function start_local()
    if attempted_local then return end
    attempted_local=true
    if not open_local_modules(false) then return end
    log('v0.8.92 candidate loaded; zero-spike steady-state idle (no 10s GameThread disk/DLL/FindAllOf spikes) + in-process Lua hot-reload + in-room UI_InGame_Costume preset save/load + safe Lobby projection + U_TopTipQueue room-toast silencing; single per-role outfit authority (outfit_state.lua) + schema v2 ordered native mutation stream; startup-only single process notification; settings discovery='..(settings_discovery and 'construction signals' or 'viewport/poll fallback'))
end
local function reload_local(reason)
    if not attempted_local or not isolation_ready then return false end
    for _,name in ipairs(reloadable_modules) do
        local chunk,err=loadfile(directory..name)
        if not chunk then
            log('HOT RELOAD ABORTED ('..name..' parse error); previous runtime kept: '..tostring(err))
            return false
        end
    end
    local prev_wardrobe,prev_notifications,prev_unlocks,prev_appearance,prev_auto=
        wardrobe,notifications,unlocks,appearance,auto_mode
    local prev_gen=_G.FD_CLOTHING_RUNTIME_GEN or 0
    _G.FD_CLOTHING_RUNTIME_GEN=prev_gen+1
    local ok_reset,reset_err=pcall(function() dofile(directory..'events.lua').reset(log) end)
    if not ok_reset then
        _G.FD_CLOTHING_RUNTIME_GEN=prev_gen
        log('HOT RELOAD ABORTED (event hub reset failed): '..tostring(reset_err))
        return false
    end
    if not open_local_modules(true) then
        wardrobe,notifications,unlocks,appearance,auto_mode=
            prev_wardrobe,prev_notifications,prev_unlocks,prev_appearance,prev_auto
        log('HOT RELOAD FAILED; restored previous references')
        return false
    end
    if wardrobe.discover then pcall(wardrobe.discover) end
    pcall(wardrobe.tick)
    pcall(appearance.tick,true)
    pcall(auto_mode.tick)
    log('HOT RELOAD COMPLETE gen='..tostring(_G.FD_CLOTHING_RUNTIME_GEN)..' reason='..tostring(reason or 'trigger'))
    return true
end
_G.FD_CLOTHING_HOT_RELOAD=function(reason)
    queue(function() reload_local(reason or 'manual') end)
end
if status.ready~=true then
    log('POSE/ROLE not initialized for this process: waiting for verified clothing isolation; previous pose-response files are stale')
end
if status.ready==true then
    queue(function()
        start_local()
    end)
end
-- The native guard can report a clean, retryable startup rollback while the
-- process is still loading modules. During that bounded recovery window only,
-- ask once per second whether its own backoff permits another attempt. The
-- native side limits attempts and returns retryable=false at the terminal
-- state. This loop then stops and never becomes gameplay maintenance.
local startup_retry_active=status.ready~=true and status.retryable==true
local startup_retry_done=not startup_retry_active
if startup_retry_active then
    LoopAsync(1000,function()
        if startup_retry_done or wardrobe then return true end
        queue(function()
            if wardrobe then startup_retry_done=true;return end
            local ready,current=guarded()
            if ready then
                start_local()
                startup_retry_done=true
            elseif not current or current.retryable~=true then
                startup_retry_done=true
            end
        end)
        return startup_retry_done
    end)
end
-- Ten-second recovery ONLY when startup/transitions are not yet settled.
-- In steady-state idle (all guards ready, 636-card catalogue loaded, startup toast done,
-- wardrobe closed, no unsettled transitions), return immediately OFF GameThread so zero
-- disk I/O, DLL probes, or FindAllOf scans ever cause frame-time spikes (LookAt/physics resets).
LoopAsync(10000,function()
    if wardrobe and isolation_ready and pose_catalogue_complete
        and appearance.ready~=nil and appearance.ready()
        and (not notifications.is_idle or notifications.is_idle())
        and (not wardrobe.is_idle or wardrobe.is_idle())
        and overlay_payload==published_payload then
        return false
    end
    queue(function()
        if not wardrobe then
            if startup_retry_active and not startup_retry_done then return end
            local ready=guarded()
            if ready then start_local() end
            if not wardrobe then return end
        end
        if not pose_catalogue_complete then
            unlocks.tick()
            pose_catalogue_complete=unlocks.ready~=nil and unlocks.ready()
        end
        wardrobe.tick()
        appearance.tick(false)
        auto_mode.tick()
        notifications.tick(isolation_ready and unlocks.ready~=nil and unlocks.ready()
            and appearance.ready~=nil and appearance.ready())
    end)
    return false
end)
-- Lightweight off-game-thread hot-reload trigger watcher (file read only; zero UE calls when unchanged).
if type(LoopAsync)=='function' then
    LoopAsync(1500,function()
        local token=read_reload_token()
        if token and token~=last_reload_token then
            last_reload_token=token
            queue(function() reload_local(token) end)
        end
        return false
    end)
end
log('startup observer armed; local mutations wait for verified guards; no shortcuts')
