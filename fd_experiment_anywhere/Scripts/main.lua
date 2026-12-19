-- Independent Playtest scene candidate. The native helper owns the scoped
-- confirmation override; no AngelScript UFunction is invoked or hooked here.
local tag='[FD-ExperimentAnywhere] '
local function log(text) print(tag..tostring(text)..'\n') end
local source=debug.getinfo(1,'S').source:gsub('^@','')
local directory=assert(source:match('^(.*[/\\])'),'Mod script directory unavailable')
local dll=directory..'fd_experiment_anywhere_v04.dll'
local host=_G.FD_EXPERIMENT_ANYWHERE_HOST
local is_reload=host~=nil and host.installed==true
if not host then
    host={installed=false,generation=1,card_signals=false,active=nil,native=nil,last_reload_token=nil}
    _G.FD_EXPERIMENT_ANYWHERE_HOST=host
end
local my_generation=host.generation
local function read_reload_token()
    local f=io.open(directory..'reload-trigger.txt','rb')
    if not f then return nil end
    local raw=f:read(128);f:close()
    if type(raw)~='string' or #raw==0 then return nil end
    return raw:gsub('%s+$','')
end
local last_report
local function report(text)
    if text~=last_report then last_report=text;log(text) end
end
local function valid(object)
    local okay,result=pcall(function() return object and object:IsValid() end)
    return okay and result==true
end
local function address(object)
    if not valid(object) then return 0 end
    local okay,result=pcall(function() return object:GetAddress() end)
    if okay and type(result)=='number' and result>0 and result==math.floor(result) then return result end
    return 0
end
local function actual(object)
    if not valid(object) then return false end
    local okay,name=pcall(function() return object:GetFullName() end)
    return okay and type(name)=='string' and not name:find('Default__',1,true)
end
local launch_vr
local function detect_mode()
    if launch_vr~=nil then return launch_vr end
    local okay,system=pcall(StaticFindObject,'/Script/Engine.Default__KismetSystemLibrary')
    if okay and valid(system) then
        local read,command=pcall(function()return system:GetCommandLine()end)
        if read and type(command)~='string' and command then
            read,command=pcall(function()return command:ToString()end)
        end
        if read and type(command)=='string' then
            local requested=false
            for part in command:lower():gmatch('%S+') do
                local token=part:gsub('^"',''):gsub('"$','')
                if token=='-nohmd' or token=='-novr' then launch_vr=false;return false end
                if token=='-vr' then requested=true end
            end
            if requested then launch_vr=true;return true end
        end
    end
    for _,path in ipairs({'/Script/XRBase.Default__HeadMountedDisplayFunctionLibrary','/Script/HeadMountedDisplay.Default__HeadMountedDisplayFunctionLibrary'}) do
        local found,xr=pcall(StaticFindObject,path)
        if found and valid(xr) then
            local called,enabled=pcall(function()return xr:IsHeadMountedDisplayEnabled()end)
            if called and type(enabled)=='boolean' then launch_vr=enabled;return enabled end
        end
    end
    -- The native scene must still be a valid local manager before binding.
    launch_vr=false;return false
end
local function world_of(object)
    if not valid(object) then return nil end
    local okay,world=pcall(function() return object:GetWorld() end)
    if okay and valid(world) then return world end
end
local function load(symbol)
    local okay,fn,problem=pcall(package.loadlib,dll,symbol)
    if okay and type(fn)=='function' then return fn end
    return nil,okay and problem or fn
end
if type(package)~='table' or type(package.loadlib)~='function'
    or type(LoopAsync)~='function' or type(ExecuteInGameThread)~='function'
    or type(StaticFindObject)~='function' or type(FindAllOf)~='function' then
    report('DISABLED: required UE4SS/native loading APIs unavailable');return
end
local initialize,bind,probe,refresh,initial
local stopped=false
local identity
if host.native then
    initialize=host.native.initialize;bind=host.native.bind
    probe=host.native.probe;refresh=host.native.refresh
    initial=host.native.initial;identity=host.native.identity
end
local function status(native)
    -- The synchronous helper must create this call's response. An old ready
    -- file must never satisfy initialization or bind if native status I/O fails.
    local status_path=directory..'scene-status.txt'
    local previous=io.open(status_path,'rb')
    if previous then
        previous:close()
        local removed,why=os.remove(status_path)
        if not removed then return nil,'old native status removal failed: '..tostring(why) end
    end
    local okay,problem=pcall(native)
    if not okay then return nil,'native call failed: '..tostring(problem) end
    local stream=io.open(status_path,'rb')
    if not stream then return nil,'native status missing' end
    local data=stream:read('*a');stream:close()
    local pid,created,ready,confirm,moves,reason=(data or ''):match(
        '^FD_SCENE_1 (%d+) (%x+) ([01]) (%d+) (%d+) ([%w_]+)%s*$')
    if not pid or tonumber(pid)<1 then return nil,'native status invalid' end
    local token=pid..':'..created:lower()
    if identity and token~=identity then return nil,'native process identity changed' end
    identity=token
    return {pid=pid,created=created,ready=ready=='1',reason=reason,
        confirmations=tonumber(confirm),moves=tonumber(moves)}
end
local function load_native()
    if initial then return true end
    local load_error,bind_error,probe_error,refresh_error
    initialize,load_error=load('scene_init')
    bind,bind_error=load('scene_bind')
    probe,probe_error=load('scene_probe')
    refresh,refresh_error=load('scene_refresh')
    if not initialize or not bind or not probe or not refresh then
        stopped=true
        report('DISABLED: native helper unavailable: '..tostring(load_error or bind_error or probe_error or refresh_error))
        return false
    end
    local current,problem=status(initialize)
    if not current or (current.reason~='waiting_for_bind' and current.reason~='ready') then
        stopped=true;report('DISABLED: '..tostring(problem or current.reason));return false
    end
    initial=current
    host.native={initialize=initialize,bind=bind,probe=probe,refresh=refresh,initial=initial,identity=identity}
    return true
end
local paths={
    '/Script/Angelscript.A_ClientHPreviewManager',
    '/Script/Angelscript.A_ClientHPreviewGroup',
    false,false,false,
    '/Script/Engine.Default__KismetSystemLibrary',
    '/Script/Angelscript.A_ClientHPreviewManager:ReceiveTick',
    false,false,false,
    '/Script/Engine.Actor:K2_GetActorLocation',
    '/Script/Engine.PlayerCameraManager:GetCameraRotation',
    '/Script/Engine.Actor:K2_SetActorLocation',
    '/Script/Engine.KismetSystemLibrary:LineTraceSingle',
    '/Script/Engine.SceneComponent:K2_GetComponentLocation',
    '/Script/Paralogue.SelectMoodPoseUIBase',
    '/Script/UMG.Image',
    '/Script/UMG.Widget:GetParent',
    '/Script/UMG.Widget:GetVisibility',
    '/Script/UMG.Widget:SetVisibility',
    '/Script/Angelscript.U_UI_SelectMoodPose',
    '/Script/Engine.HitResult',
    '/Script/Angelscript.A_ClientHPreviewGroup:EnableCanSelectPos',
}
local slots,functions={},{}
local static_ready=false
local published
local published_selection
local selection_refreshed_at
local selection_refresh_error
local selection_reported=false
local native_ready=false
local deployment_ready=false
local deployment_reason=nil
local placement_retry=false
local placement_retry_at=nil
local entries={}
local child_bindings={}
local selection_snapshot
local card_check_budget=4
local stable_token,stable_count
local card_signals=host.card_signals==true
if not is_reload and type(NotifyOnNewObject)=='function' then
    -- Register from the Mod's startup thread ONCE per process. The callback dispatches
    -- to host.active so in-process Lua hot-reloads never stack duplicate notifications.
    local okay=pcall(NotifyOnNewObject,'/Script/Angelscript.U_UI_SelectMoodPose',function()
        local active=host.active
        if active and active.on_card_created then active.on_card_created() end
    end)
    card_signals=okay
    host.card_signals=okay
end
local function objects(class)
    local now=os.time()
    local entry=entries[class]
    -- World/map reset and invalid objects refresh actor bindings. Stable world
    -- managers need no periodic full-object scan. New card construction
    -- invalidates their list; older runtimes retain bounded two-second discovery.
    local lifetime=false
    if class=='U_UI_SelectMoodPose' and not card_signals then lifetime=2 end
    if entry and next(entry.objects)==nil and class~='U_UI_SelectMoodPose' then lifetime=1 end
    if entry and now>=entry.time and (lifetime==false or now-entry.time<lifetime) then
        -- Native serial checks guard stale card pointers immediately. The
        -- bounded observer below discovers invalid cards; do not walk the
        -- complete card cache simply to validate it again on every tick.
        if class=='U_UI_SelectMoodPose' and card_signals then return entry.objects end
        local alive=true
        for _,object in pairs(entry.objects) do if not valid(object) then alive=false;break end end
        if alive then return entry.objects end
    end
    local okay,list=pcall(FindAllOf,class)
    if not okay then entries[class]=nil;return nil end
    if list==nil then list={} end
    if type(list)~='table' then entries[class]=nil;return nil end
    entries[class]={time=now,objects=list}
    return list
end
local function resolve()
    if static_ready then return true end
    local vr=detect_mode()
    -- New input managers expose one named deployment event per launch mode.
    -- An unavailable input path in the other mode cannot block this mode.
    paths[8]=not vr and '/Script/Angelscript.A_ClientHPreviewManager:OnInputPlace' or false
    paths[9]=vr and '/Script/Angelscript.A_VR_HPreviewManager:OnVRPlace' or false
    paths[10]=false
    for index,path in ipairs(paths) do
        if path and not valid(slots[index]) then
            local okay,object=pcall(StaticFindObject,path)
            if not okay or not valid(object) then return false,path end
            slots[index]=object
        end
    end
    local extra={library='/Script/Engine.Default__GameplayStatics',
        pawn='/Script/Engine.GameplayStatics:GetPlayerPawn',
        camera='/Script/Engine.GameplayStatics:GetPlayerCameraManager',
        group_class='/Script/UMG.CanvasPanel'}
    for key,path in pairs(extra) do
        local okay,object=pcall(StaticFindObject,path)
        if not okay or not valid(object) then return false,path end
        functions[key]=object
    end
    static_ready=true
    return true
end
local function publish(manager,camera,pawn)
    if not initial then return not manager,'native helper not loaded' end
    local values={}
    for index=1,#paths do values[index]=address(slots[index]) end
    values[3],values[4],values[5]=address(manager),address(camera),address(pawn)
    local payload=string.format('FD_SCENE_2 %s %s %d\n',initial.pid,initial.created,#paths)
    for _,value in ipairs(values) do payload=payload..string.format('%x\n',value) end
    local now=os.time()
    local retrying=placement_retry and manager~=nil and (not placement_retry_at or now-placement_retry_at>=2)
    if payload==published and not retrying then return true end
    if payload~=published then
        -- Windows rename cannot replace an existing file. Publish a closed complete
        -- temporary file; the helper reads only in the synchronous bind call below.
        local temporary=directory..'scene-bind.pending'
        local stream,problem=io.open(temporary,'wb')
        if not stream then return false,'bind file unavailable: '..tostring(problem) end
        local wrote=stream:write(payload);local closed=stream:close()
        if not wrote or not closed then return false,'bind file incomplete' end
        os.remove(directory..'scene-bind.txt')
        local renamed,why=os.rename(temporary,directory..'scene-bind.txt')
        if not renamed then return false,'bind publication failed: '..tostring(why) end
    end
    local current,status_error=status(bind)
    local active=values[3]~=0 and values[4]~=0 and values[5]~=0
    if not current or (active and not current.ready)
        or (not active and (current.ready or current.reason~='idle')) then
        native_ready=false;deployment_ready=false;deployment_reason=nil;placement_retry=false;placement_retry_at=nil
        return false,status_error or current.reason
    end
    published=payload;native_ready=active and current.ready
    deployment_reason=native_ready and current.reason or nil
    deployment_ready=native_ready and current.reason=='ready'
    placement_retry=native_ready and current.reason=='ready_placement_retry'
    placement_retry_at=placement_retry and now or nil
    return true
end
local function reset()
    entries={};child_bindings={};selection_snapshot=nil;published=nil;published_selection=nil;selection_refreshed_at=nil;selection_refresh_error=nil;stable_token=nil;stable_count=0;deployment_ready=false;deployment_reason=nil;placement_retry=false;placement_retry_at=nil
    if static_ready and initial and not stopped then
        local okay,problem=publish(nil,nil,nil)
        if not okay then report('waiting: '..tostring(problem)) end
    end
end
local function image_child(image,group,name)
    if not actual(image) or not valid(group) then return false end
    local okay,result=pcall(function()
        local full=image:GetFullName()
        return type(full)=='string' and full:match('[%.: ]([^%.: ]+)$')==name
            and address(image:GetClass())==address(slots[17])
            and valid(image.Slot) and address(image.Slot.Parent)==address(group)
    end)
    return okay and result==true
end
local function visual_children(card)
    local pointer=address(card)
    local okay,group,lock=pcall(function() return card.LockGroup,card.img_Lock end)
    if not okay or not actual(group) then child_bindings[pointer]=nil;return 0,0 end
    local typed,is_panel=pcall(function() return address(group:GetClass())==address(functions.group_class) end)
    if not typed or not is_panel then child_bindings[pointer]=nil;return 0,0 end
    local group_address=address(group)
    -- Read the reflected panel slots, rather than dispatching GetChildAt and
    -- GetParent through ProcessEvent (and every installed Mod's callbacks).
    -- GetArrayNum and array indexing are UE4SS readers, not game UFunctions.
    local scanned,children,signature=pcall(function()
        local panel_slots=group.Slots
        local count=panel_slots:GetArrayNum()
        if type(count)~='number' or count~=math.floor(count) or count<0 or count>64 then
            error('panel slot count exceeds bound')
        end
        local result,parts={},{}
        for index=1,count do
            local slot=panel_slots[index]
            if not valid(slot) or address(slot.Parent)~=group_address then error('invalid panel slot') end
            local child=slot.Content
            if not valid(child) or address(child.Slot)~=address(slot) then error('invalid panel content') end
            result[#result+1]=child
            parts[#parts+1]=string.format('%x:%x',address(slot),address(child))
        end
        return result,table.concat(parts,',')
    end)
    if not scanned then child_bindings[pointer]=nil;return 0,0 end
    local entry=child_bindings[pointer]
    if entry and entry.card==card and entry.group_address==group_address
        and entry.signature==signature
        and image_child(entry.lock,group,'img_Lock')
        and image_child(entry.mask,group,'NotOpen_1')
        and address(lock)==address(entry.lock) then
        return address(entry.lock),address(entry.mask)
    end
    -- A changed slot list invalidates the binding immediately, including pooled
    -- cards whose mask is replaced while the panel object remains alive.
    local found_lock,mask
    for _,child in ipairs(children) do
        if image_child(child,group,'img_Lock') then
            if found_lock then found_lock=false;break end
            found_lock=child
        elseif image_child(child,group,'NotOpen_1') then
            if mask then mask=false;break end
            mask=child
        end
    end
    if found_lock and mask and address(found_lock)==address(lock) then
        child_bindings[pointer]={card=card,group_address=group_address,signature=signature,lock=found_lock,mask=mask}
        return address(found_lock),address(mask)
    end
    child_bindings[pointer]=nil
    -- Incomplete UI bindings must not disable the existing placement/selection.
    return 0,0
end
local function publish_selection(world)
    if not initial or not native_ready or not valid(world) then return false end
    local world_address=address(world)
    local widgets=objects('U_UI_SelectMoodPose')
    if not widgets then return false,'pose widget query unavailable' end
    local snapshot=selection_snapshot
    if not snapshot or snapshot.world~=world_address or snapshot.widgets~=widgets then
        local pointers,seen,cards={},{},{}
        for _,widget in pairs(widgets) do
            if actual(widget) and address(world_of(widget))==world_address then
                local pointer=address(widget)
                if pointer~=0 and not seen[pointer] then
                    seen[pointer]=true;pointers[#pointers+1]=pointer;cards[pointer]=widget
                    if #pointers>2048 then return false,'selection widget count exceeds native bound' end
                end
            end
        end
        for pointer in pairs(child_bindings) do if not seen[pointer] then child_bindings[pointer]=nil end end
        table.sort(pointers)
        snapshot={world=world_address,widgets=widgets,pointers=pointers,cards=cards,visuals={},cursor=1,changed=true}
        -- Initial bindings are resolved once. Stable polling below is bounded;
        -- increasing the card catalogue no longer increases each tick's work.
        for _,pointer in ipairs(pointers) do
            local lock,mask=visual_children(cards[pointer])
            snapshot.visuals[pointer]={lock,mask}
        end
        selection_snapshot=snapshot
    else
        local count=#snapshot.pointers
        for _=1,math.min(count,card_check_budget) do
            local pointer=snapshot.pointers[snapshot.cursor]
            if not valid(snapshot.cards[pointer]) then
                entries.U_UI_SelectMoodPose=nil;selection_snapshot=nil
                return publish_selection(world)
            end
            if address(world_of(snapshot.cards[pointer]))~=world_address then
                selection_snapshot=nil
                return publish_selection(world)
            end
            local lock,mask=visual_children(snapshot.cards[pointer])
            local old=snapshot.visuals[pointer]
            if old[1]~=lock or old[2]~=mask then snapshot.changed=true end
            snapshot.visuals[pointer]={lock,mask}
            snapshot.cursor=snapshot.cursor%count+1
        end
    end
    local pointers=snapshot.pointers
    local now=os.time()
    local payload=snapshot.payload
    if snapshot.changed or not payload then
        local parts={string.format('FD_SCENE_2 %s %s %d\n',initial.pid,initial.created,#pointers)}
        for _,pointer in ipairs(pointers) do
            local children=snapshot.visuals[pointer]
            parts[#parts+1]=string.format('%x %x %x\n',pointer,children[1],children[2])
        end
        payload=table.concat(parts);snapshot.payload=payload;snapshot.changed=false
    end
    if payload==published_selection and selection_refreshed_at
        and now>=selection_refreshed_at
        and (selection_refresh_error==nil or now-selection_refreshed_at<2) then
        return selection_refresh_error==nil,selection_refresh_error
    end
    if payload~=published_selection then
        local temporary=directory..'scene-selection.pending'
        local stream,problem=io.open(temporary,'wb')
        if not stream then return false,'selection file unavailable: '..tostring(problem) end
        local wrote=stream:write(payload);local closed=stream:close()
        if not wrote or not closed then return false,'selection file incomplete' end
        os.remove(directory..'scene-selection.txt')
        local renamed,why=os.rename(temporary,directory..'scene-selection.txt')
        if not renamed then return false,'selection publication failed: '..tostring(why) end
        published_selection=payload
    end
    -- Publish changed bindings only. Native SetLock and exact-card ProcessEvent
    -- callbacks already correct the game's updates to known/pool-reused cards.
    -- A failed export retries with a bounded delay; no periodic batch refresh.
    selection_refreshed_at=now
    -- This zero-argument export performs class/ownership/scene checks itself.
    -- It produces no scene-status response and never invokes AS from Lua.
    local okay,reason=pcall(refresh)
    if not okay then
        selection_refresh_error='native selection refresh failed: '..tostring(reason)
        return false,selection_refresh_error
    end
    selection_refresh_error=nil
    if #pointers>0 and not selection_reported then
        selection_reported=true
        log(string.format('panel observer submitted %d current-world widgets; native ownership checks retained',#pointers))
    end
    return true
end
local function current_world()
    local selected
    for _,instance in pairs(objects('U_GlobalInstance') or {}) do
        if actual(instance) then
            local world=world_of(instance)
            if world then
                if selected and address(selected)~=address(world) then return nil end
                selected=world
            end
        end
    end
    return selected
end
local function observe()
    if stopped then return end
    local resolved,path=resolve()
    if not resolved then report('waiting for reflection: '..tostring(path));return end
    local world=current_world()
    local manager,camera,pawn
    if world then
        local world_address=address(world)
        for _,candidate in pairs(objects('A_ClientHPreviewManager') or {}) do
            if actual(candidate) and address(world_of(candidate))==world_address then
                if manager then manager=nil;break end -- ambiguous scene: retain original behavior
                manager=candidate
            end
        end
        if manager then
            -- These two engine functions have native Func pointers. The AS
            -- Tick/input UFunctions above are addresses for the helper only.
            local okay,p,c=pcall(function()
                return functions.pawn(functions.library,world,0),functions.camera(functions.library,world,0)
            end)
            if okay and actual(p) and actual(c) and address(world_of(p))==world_address
                and address(world_of(c))==world_address then pawn=p;camera=c
            else manager=nil end
        end
    end
    if manager then
        local token=table.concat({address(world),address(manager),address(camera),address(pawn)},':')
        if token~=stable_token then
            stable_token=token;stable_count=1;child_bindings={};selection_snapshot=nil;published_selection=nil;selection_refreshed_at=nil;selection_refresh_error=nil
            local cleared,problem=publish(nil,nil,nil)
            if not cleared then report('waiting: '..tostring(problem));return end
            report('waiting for a stable local experiment preview scene');return
        end
        stable_count=stable_count+1
        if stable_count<2 then return end
        if not load_native() then return end
    else
        stable_token=nil;stable_count=0
        if not initial then report('idle: native helper deferred until an active local preview scene');return end
    end
    local okay,problem=publish(manager,camera,pawn)
    if not okay then report('waiting: '..tostring(problem));return end
    if native_ready and manager then
        local refreshed,why=publish_selection(world)
        if placement_retry then report('card scene restrictions enabled; retrying placement hook after transient memory pressure')
        elseif not deployment_ready then
            if deployment_reason=='ready_confirmation_unavailable' then report('card scene restrictions enabled; placement hook unavailable; original deployment checks retained')
            else report('card scene restrictions enabled; placement waiting for verified private script layout') end
        elseif refreshed then report('native scene candidate bound; original placement hints retained')
        else report('native scene candidate bound; panel observation waiting: '..tostring(why)) end
    else report('idle: native experiment observer has no local preview binding') end
end
local ticks=0
local runtime={
    generation=my_generation,
    on_card_created=function()
        entries.U_UI_SelectMoodPose=nil
        child_bindings={};published_selection=nil;selection_snapshot=nil
    end,
    reset=reset,
    tick=function()
        if stopped or host.generation~=my_generation then return end
        ticks=ticks+1
        if initial and ticks%5==0 then
            local current,problem=status(probe)
            if not current or current.reason:find('^unsupported_') then
                reset();stopped=true;report('DISABLED: '..tostring(problem or current.reason));return
            end
            if not current.ready then published=nil;native_ready=false end
        end
        observe()
    end,
    is_stopped=function() return stopped end,
}
if is_reload then
    -- Hot-reload return: caller swaps host.active without re-installing any hooks or loops.
    return runtime
end
host.active=runtime
host.installed=true
host.last_reload_token=read_reload_token()
local pending=false
local function queue(callback)
    if pending then return end
    local active=host.active
    if active and active.is_stopped and active.is_stopped() then return end
    pending=true
    local queued,problem=pcall(ExecuteInGameThread,function()
        local okay,why=xpcall(callback,debug.traceback)
        pending=false
        if not okay then
            -- A failed observer cannot retain a previous scene's actor binding.
            local cur=host.active
            if cur and cur.reset then pcall(cur.reset) end
            report('waiting: '..tostring(why))
        end
    end)
    if not queued then pending=false;report('waiting for game thread: '..tostring(problem)) end
end
local function reload_runtime(reason)
    if type(loadfile)~='function' then return false end
    local chunk,parse_err=loadfile(directory..'main.lua')
    if not chunk then
        log('HOT RELOAD ABORTED (main.lua parse error); previous runtime kept: '..tostring(parse_err))
        return false
    end
    local prev=host.active
    local prev_gen=host.generation
    if prev and prev.reset then pcall(prev.reset) end
    host.generation=prev_gen+1
    local okay,next_rt=xpcall(chunk,debug.traceback)
    if not okay or type(next_rt)~='table' or type(next_rt.tick)~='function' then
        host.generation=prev_gen
        host.active=prev
        log('HOT RELOAD FAILED; previous runtime restored: '..tostring(next_rt))
        return false
    end
    host.active=next_rt
    log('HOT RELOAD COMPLETE gen='..tostring(host.generation)..' reason='..tostring(reason or 'trigger'))
    return true
end
host.reload=function(reason)
    queue(function() reload_runtime(reason or 'manual') end)
end
_G.FD_EXPERIMENT_ANYWHERE_HOT_RELOAD=host.reload
if type(RegisterLoadMapPostHook)=='function' then
    local okay,problem=pcall(RegisterLoadMapPostHook,function()
        local active=host.active
        if active and active.reset then active.reset() end
    end)
    if not okay then report('map lifecycle observer unavailable: '..tostring(problem)) end
end
-- Startup-only native preparation reserves memory, without scene hooks or
-- actor discovery. Deployment hooks still require a verified local binding.
load_native()
LoopAsync(1000,function()
    local token=read_reload_token()
    if token and token~=host.last_reload_token then
        host.last_reload_token=token
        queue(function() reload_runtime(token) end)
        return false
    end
    queue(function()
        local active=host.active
        if active and active.tick then active.tick() end
    end)
    return false
end)
log('v1.0.12 startup observer armed (in-process Lua hot-reload via reload-trigger.txt); scoped post-evaluation collision override; bounded hook-memory retry; runtime scene capabilities checked; mode-specific deployment events; native VR placement preserved; card discovery='..(card_signals and 'construction signals' or 'two-second fallback')..'; steady child-check budget=4; changed-bindings-only refresh; default enabled; no shortcuts')
