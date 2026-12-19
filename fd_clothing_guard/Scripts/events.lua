-- AS UFunctions with Func=nil cannot use RegisterHook. Bind original button
-- delegates to isolated native widgets whose zero-argument function IS hookable.
-- Bridges never enter a widget tree or access purchase/account records.
local M={}
-- Install persistent native hooks on the startup Lua stack. Settings observers
-- and wardrobe observers share the receiver hook and subscribe after startup.
local function event_hub()
    if not _G.FD_CLOTHING_EVENT_HUB then
        _G.FD_CLOTHING_EVENT_HUB={routes={},listeners={},installed={},pool={},allocated=0,generation=1}
    end
    local hub=_G.FD_CLOTHING_EVENT_HUB
    hub.pool=hub.pool or {}
    hub.allocated=hub.allocated or 0
    hub.generation=hub.generation or 1
    return hub
end
function M.reset(log)
    local hub=event_hub()
    hub.routes={}
    hub.listeners={}
    hub.generation=hub.generation+1
    if log then log('event hub cleared for hot-reload; generation='..tostring(hub.generation)..' pooled_bridges='..tostring(hub.allocated)) end
    return hub.generation
end
function M.prepare(log)
    local hub=event_hub()
    local function install(name,register,callback)
        if hub.installed[name] then return end
        if type(register)~='function' then return end
        local okay,problem=pcall(register,callback)
        if okay then hub.installed[name]=true
        else log('startup event registration unavailable '..name..': '..tostring(problem)) end
    end
    local path='/Script/UMG.Widget:ForceLayoutPrepass'
    install('bridge',function(callback)
        local pre,post=RegisterHook(path,function() end,callback)
        assert(pre and post,'native bridge hook not retained')
    end,function(remote)
        local okay,object=pcall(function()
            local value=remote:get()
            if value and value:IsValid() then return value end
        end)
        if not okay or not object then return end
        local callback=hub.routes[object:GetAddress()]
        if callback then callback(remote) end
    end)
    for _,name in ipairs({'LoadMapPostHook','BeginPlayPostHook','local H action'}) do
        local register
        if name=='LoadMapPostHook' then register=RegisterLoadMapPostHook
        elseif name=='BeginPlayPostHook' then register=RegisterBeginPlayPostHook
        else register=function(callback)
                local pre,post=RegisterHook('/Script/Paralogue.RoomManagerBase:OnLocalPlayerActionChanged',callback)
                assert(pre~=nil or post~=nil,'local action hook not retained')
            end
        end
        install(name,register,function(...)
            for _,listener in ipairs(hub.listeners[name] or {}) do listener(...) end
        end)
    end
    return hub
end
function M.open(log,on_click,on_reload,on_avatar,on_dress_state,is_local_avatar,on_preview_ready,on_lobby_materials,on_room_costume)
    local hub=event_hub()
    local my_generation=hub.generation
    local bridges,bound,failed={},{},{}
    local avatars,avatar_ready={},{}
    local avatar_attempts={}
    local avatar_managers={}
    local ready=false
    local reported={}
    local local_h_active=false
    local pending_performer
    local path='/Script/UMG.Widget:ForceLayoutPrepass'
    local function report(key,why)
        if not reported[key] then reported[key]=true;log(key..': '..tostring(why)) end
    end
    local function avatar_owned(avatar)
        if type(is_local_avatar)~='function' then return false end
        local okay,result=pcall(is_local_avatar,avatar)
        return okay and result==true
    end
    local function attempt_avatar(action,avatar)
        if not on_avatar or not avatar_owned(avatar) then return false end
        local address=avatar:GetAddress()
        local role
        pcall(function() role=avatar.AvatarData.RoleId end)
        if type(role)~='number' then role=nil end
        local state=avatar_attempts[address]
        if not state or state.role~=role then
            state={role=role,count=0,next_at=0};avatar_attempts[address]=state
            avatar_ready[address]=nil
        end
        local now=os.time()
        if state.count>=3 or now<state.next_at then return false end
        state.count=state.count+1;state.next_at=now+2
        local okay,accepted=pcall(on_avatar,action,avatar)
        if okay and accepted~=false then
            avatar_ready[address]=true
            state.count=0;state.next_at=now+2
            return true
        end
        if not okay then report('local avatar restore unavailable',accepted) end
        if state.count==3 then report('local avatar retry paused '..address,'three attempts exhausted; awaiting role or map lifecycle') end
        return false
    end
    local function callback(remote)
        if hub.generation~=my_generation then return end
        local okay,problem=xpcall(function()
            local okay_obj,object=pcall(function()
                local value=remote:get()
                if value and value:IsValid() then return value end
            end)
            if not okay_obj or not object then return end
            local binding=bridges[object:GetAddress()]
            if binding and binding.lobby_materials then
                if on_lobby_materials then on_lobby_materials(binding.owner,binding.actor,binding.effect) end
            elseif binding and binding.dress_state then
                if binding.owner:IsValid() and binding.ui:IsValid() and on_dress_state then
                    on_dress_state(binding.owner,binding.ui)
                end
            elseif binding and binding.room_costume then
                if binding.owner:IsValid() and binding.ui:IsValid() and on_room_costume then
                    on_room_costume(binding.owner,binding.ui,binding.action)
                end
            elseif binding and binding.customization then
                if binding.ui:IsValid() then binding.refresh(binding.ui) end
            elseif binding and binding.dance then
                if binding.owner:IsValid() and on_reload then
                    on_reload(binding.action,binding.owner)
                end
            elseif binding and binding.lifecycle then
                if binding.owner:IsValid() and on_reload then on_reload(binding.action) end
            elseif binding and binding.room then
                if binding.owner:IsValid() and on_reload then
                    local selected=binding.owner.FemaleSelectIndex
                    local changed=selected~=binding.selected
                    binding.selected=selected
                    -- OnChangeFemaleCharacter broadcasts this original event
                    -- even when the first experiment participant retains index
                    -- zero. The manager updates targetFemale immediately after
                    -- the broadcast, so the bounded lifecycle wakes consume the
                    -- completed target without adding an idle poll. In H mode a
                    -- preset-slot click can also broadcast it; the restore token
                    -- makes those extra click-driven passes no-ops.
                    if changed or binding.owner.InHMode==true then
                        on_reload(changed and 'H female changed' or 'H female selected')
                    end
                end
            elseif binding and binding.experiment then
                -- Same event gate as TCode: remote experiments cannot start
                -- local experiment work while the local player's action is idle.
                if binding.owner:IsValid() and on_reload then
                    local okay,is_local=pcall(function() return binding.owner.IsMyHPerformer==true end)
                    if okay and is_local then
                        if local_h_active then
                            -- A_HPerformer.OnRep_CardID broadcasts EventOnPlaying
                            -- only after GenerateCharacter, PlayAnim and ClientInit.
                            -- This is the first bounded point where the final visible
                            -- experiment actors have replaced the preview/source role.
                            pending_performer=nil
                            on_reload('local H performer playing',binding.owner)
                        else
                            -- Local/unowned experiments can broadcast EventOnPlaying
                            -- immediately before OnLocalPlayerActionChanged(2). Cache
                            -- only the reference without scheduling work in idle; the
                            -- matching action-enter transition flushes it immediately.
                            pending_performer={owner=binding.owner,at=os.time()}
                        end
                    end
                end
            elseif binding and binding.preview then
                if binding.owner:IsValid() and on_preview_ready then on_preview_ready(binding.owner) end
            elseif binding and binding.avatar then
                if binding.owner:IsValid() and on_avatar and avatar_owned(binding.owner) then
                    local address=binding.owner:GetAddress()
                    -- ApplyDeferredAnimInstanceClasses normally broadcasts
                    -- OnSetAvatarDataFinished immediately before
                    -- OnAvatarInitialized. The second bridge is a fallback for
                    -- experiment actors that expose only the latter callback.
                    if binding.action=='initialized' and avatar_ready[address] then return end
                    local action=binding.action=='female_changed' and 'female_changed' or 'ready'
                    attempt_avatar(action,binding.owner)
                end
            elseif binding and binding.ui:IsValid() and binding.button:IsValid() then
                -- This is the exact original UI and button, never a counter
                -- correlated with whatever role happens to be displayed later.
                on_click(binding.action,binding.ui,binding.button)
            end
        end,debug.traceback)
        if not okay then log('button bridge error; native upload guards kept: '..tostring(problem)) end
    end
    local function initialize()
        if ready then return true end
        if not hub.installed.bridge then report('native_hook_failed','startup bridge unavailable');return false end
        ready=true;log('native button delegate bridge hook installed; AS Func=0 callbacks are not hooked')
        return true
    end
    local function bridge(source,address,label,entry)
        assert(source,'original '..label..' delegate unavailable')
        local old=bound[address]
        if old and old.bridge:IsValid() then
            for k,v in pairs(entry) do old[k]=v end
            local bindings=source:GetBindings() or {}
            for _,item in ipairs(bindings) do
                if item.Object and item.Object:IsValid() and item.Object:GetAddress()==old.bridge:GetAddress()
                    and item.FunctionName:ToString()=='ForceLayoutPrepass' then return true end
            end
            source:Add(old.bridge,'ForceLayoutPrepass')
            return true
        end
        local pooled=hub.pool[address]
        if pooled then
            local ok_valid,is_valid=pcall(function() return pooled:IsValid() end)
            if ok_valid and is_valid then
                entry.bridge=pooled;bridges[pooled:GetAddress()]=entry
                hub.routes[pooled:GetAddress()]=callback
                local present=false
                for _,item in ipairs(source:GetBindings() or {}) do
                    if item.Object and item.Object:IsValid() and item.Object:GetAddress()==pooled:GetAddress()
                        and item.FunctionName:ToString()=='ForceLayoutPrepass' then present=true;break end
                end
                if not present then source:Add(pooled,'ForceLayoutPrepass') end
                bound[address]=entry
                return true
            else
                hub.pool[address]=nil
            end
        end
        assert(hub.allocated<128,'button/event bridge instance limit reached; no more observers created')
        local class=StaticFindObject('/Script/UMG.Button')
        local outer=class and class:IsValid() and class:GetOuter()
        assert(class and class:IsValid() and outer and outer:IsValid(),'native bridge class/outer unavailable')
        local root=(EInternalObjectFlags or {}).RootSet
        assert(type(root)=='number' and root>0,'engine RootSet flag unavailable')
        local native=StaticConstructObject(class,outer,0,0,root)
        hub.allocated=hub.allocated+1
        assert(native and native:IsValid() and native:HasAnyInternalFlags(root),'native bridge not rooted; no binding installed')
        local library=StaticFindObject('/Script/Engine.Default__KismetSystemLibrary')
        local prime=StaticFindObject('/Script/Engine.KismetSystemLibrary:K2_TimerExists')
        assert(library and library:IsValid() and prime and prime:IsValid(),
            'engine weak-reference query unavailable; delegate Add skipped')
        local exists=prime(library,native,'ForceLayoutPrepass')
        assert(type(exists)=='boolean','engine weak-reference query did not complete; delegate Add skipped')
        log('engine weak reference prepared before '..label..' binding; no timer created')
        hub.pool[address]=native
        entry.bridge=native;bridges[native:GetAddress()]=entry
        hub.routes[native:GetAddress()]=callback
        source:Add(native,'ForceLayoutPrepass')
        local found=false
        for _,item in ipairs(source:GetBindings() or {}) do
            if item.Object and item.Object:IsValid() and item.Object:GetAddress()==native:GetAddress()
                and item.FunctionName:ToString()=='ForceLayoutPrepass' then found=true end
        end
        assert(found,'original '..label..' delegate did not retain native bridge')
        bound[address]=entry
        return true
    end
    local function bind(ui,field,action,delegate_name,direct_button)
        local button=ui[field]
        if not button or not button:IsValid() then return false end
        delegate_name=delegate_name or (action=='save' and 'SavePreset' or 'LoadPreset')
        -- Desktop dispatches UICostume's logical delegates. VR does not, so
        -- bind the actual native UButton.OnClicked multicast instead.
        local click_field=type(direct_button)=='string' and direct_button or 'OnClicked'
        local source=direct_button and button[click_field] or ui[delegate_name]
        local label=direct_button and (field..'.'..click_field) or delegate_name
        local address=tostring(ui:GetAddress())..':'..label
        bridge(source,address,label,{ui=ui,button=button,action=action})
        log('original UI '..label..' delegate connected to isolated local '..action)
        return true
    end
    local function bind_avatar(avatar)
        if not avatar or not avatar:IsValid() or not avatar_owned(avatar) or not initialize() then return false end
        local object_address=avatar:GetAddress()
        avatars[object_address]=avatar
        local connected=false
        local function connect(field,action)
            local address=tostring(object_address)..':'..field
            if failed[address] then return end
            -- Delegate fields differ between room avatar subclasses. Isolate
            -- each attempt so a reflected TrivialObject cannot prevent the two
            -- valid lifecycle delegates from being observed.
            local okay,result=pcall(function()
                return bridge(avatar[field],address,field,{
                    avatar=true,owner=avatar,action=action})
            end)
            if okay and result then connected=true
            else
                failed[address]=true
                report('avatar '..field..' delegate unavailable',result)
            end
        end
        connect('OnSetAvatarDataFinished','ready')
        connect('OnAvatarInitialized','initialized')
        connect('EventOnFemaleChanged','female_changed')
        -- Some experiment actors finish avatar initialization before their
        -- BeginPlay observer is attached. Consume the same ready path once
        -- when the reflected initialized flag is already true.
        if not avatar_ready[object_address] and avatar.bAvatarHasInitialized==true and on_avatar then
            attempt_avatar('ready',avatar)
        end
        return connected or avatar_ready[object_address]==true
    end
    local function bind_login(login)
        if not initialize() or not login or not login:IsValid() then return false end
        local okay,result=pcall(function()
            local source=login.EventLoginComplete
            local address=tostring(login:GetAddress())..':EventLoginComplete'
            bridge(source,address,'EventLoginComplete',{
                lifecycle=true,owner=login,action='Desktop login complete'})
            return true
        end)
        if not okay then report('Desktop login delegate unavailable',result);return false end
        return result
    end
    local function bind_hall(manager)
        if not initialize() or not manager or not manager:IsValid() then return false end
        local okay,result=pcall(function()
            local source=manager.EventChangeCharacter
            local address=tostring(manager:GetAddress())..':EventChangeCharacter'
            bridge(source,address,'EventChangeCharacter',{
                lifecycle=true,owner=manager,action='hall character changed'})
            return true
        end)
        if not okay then report('hall character delegate unavailable',result);return false end
        return result
    end
    local function bind_dress_state(manager)
        if not on_dress_state then return end
        local function field(object,key)
            local okay,value=pcall(function() return object[key] end)
            if okay then return value end
        end
        local root=field(manager,'NewWidget')
        if not root or not root:IsValid() then return end
        for _,child in ipairs({'UI_InGame_Costume','UI_InGame_Customize'}) do
            local ui=field(root,child)
            if ui and ui:IsValid() then
                for _,spec in ipairs({{'EventDressSelecterChange','OnChangeDressState'},
                    {'EventChangeSpecialDressState','ChangeSpecialDressStateInCustomManager'},
                    {'EventSetAllNude','SetAllClothNude'}, {'EventResetClothState','ResetAllClothState'}}) do
                    local source=field(ui,spec[1])
                    if source then
                        local has_bindings,existing=pcall(function() return source:GetBindings() end)
                        if has_bindings and type(existing)=='table' then
                            local okay,problem=pcall(function()
                                -- Observe only the UI delegate actually bound to
                                -- this manager by its original SetNewCustomWidget.
                                local owned=false
                                for _,item in ipairs(existing) do
                                    if item.Object and item.Object:IsValid()
                                        and item.Object:GetAddress()==manager:GetAddress()
                                        and item.FunctionName:ToString()==spec[2] then owned=true end
                                end
                                if not owned then return end
                                local key=tostring(ui:GetAddress())..':dress-state:'..spec[1]
                                bridge(source,key,spec[1],{dress_state=true,owner=manager,ui=ui})
                            end)
                            if not okay then report('experiment state event '..spec[1],problem) end
                        end
                    end
                end
            end
        end
    end
    local function bind_room_costume(manager)
        if not on_room_costume then return end
        local function field(object,key)
            local okay,value=pcall(function() return object[key] end)
            if okay then return value end
        end
        local candidates={}
        local root=field(manager,'NewWidget')
        if root and root:IsValid() then
            local child=field(root,'UI_InGame_Costume')
            if child and child:IsValid() then candidates[#candidates+1]=child end
        end
        local custom_w=field(manager,'CustomWidget')
        if custom_w and custom_w:IsValid() then candidates[#candidates+1]=custom_w end
        local seen={}
        for _,ui in ipairs(candidates) do
            local ui_addr=ui:GetAddress()
            if not seen[ui_addr] then
                seen[ui_addr]=true
                for _,spec in ipairs({
                    {'EventSavePreset','SavePreset','save'},
                    {'EventLoadPreset','LoadPreset','load'},
                    {'EventClickSlot','CheckSlot','slot'},
                    {'EventSuitChange','OnSuitChange','equip'},
                    {'EventEquipSparePartsInCostume','ChangeParts','equip'},
                    {'EventEquipSpecialType','EquipSpecialType','equip'},
                }) do
                    local source=field(ui,spec[1])
                    if source then
                        local has_bindings,existing=pcall(function() return source:GetBindings() end)
                        if has_bindings and type(existing)=='table' then
                            local okay,problem=pcall(function()
                                local owned=false
                                for _,item in ipairs(existing) do
                                    if item.Object and item.Object:IsValid()
                                        and item.Object:GetAddress()==manager:GetAddress()
                                        and item.FunctionName:ToString()==spec[2] then owned=true end
                                end
                                if not owned then return end
                                local key=tostring(ui_addr)..':room-costume:'..spec[1]
                                bridge(source,key,'UI_InGame_Costume.'..spec[1],{
                                    room_costume=true,owner=manager,ui=ui,action=spec[3]})
                            end)
                            if not okay then report('room costume event '..spec[1],problem) end
                        end
                    end
                end
            end
        end
    end
    local function bind_room(manager)
        if not initialize() or not manager or not manager:IsValid() then return false end
        -- Recheck the manager's own pawn on existing bounded lifecycle wakes.
        -- A pawn created before possession needs no observer on every replica.
        local okay,owner=pcall(function() return manager.PlayerAvatar end)
        if okay and owner and owner:IsValid() and avatar_owned(owner) then
            local address=owner:GetAddress()
            local manager_address=manager:GetAddress()
            if avatar_managers[address]~=manager_address then
                avatar_managers[address]=manager_address
                -- A newly available local manager is real new evidence, not
                -- another failure-driven timer. Resume a parked local avatar.
                avatar_attempts[address]=nil
            end
            bind_avatar(owner)
        end
        local target_ok,target=pcall(function() return manager.targetFemale end)
        if target_ok and target and target:IsValid() then bind_avatar(target) end
        bind_dress_state(manager)
        bind_room_costume(manager)
        local okay,result=pcall(function()
            local source=manager.EventChangeRoomPresetSlot
            local address=tostring(manager:GetAddress())..':EventChangeRoomPresetSlot'
            bridge(source,address,'EventChangeRoomPresetSlot',{
                room=true,owner=manager,selected=manager.FemaleSelectIndex})
            return true
        end)
        if not okay then report('H female change delegate unavailable',result);return false end
        return result
    end
    local function bind_h_performer(performer)
        if not initialize() or not performer or not performer:IsValid() then return false end
        local okay,result=pcall(function()
            local source=performer.EventOnPlaying
            local address=tostring(performer:GetAddress())..':EventOnPlaying'
            bridge(source,address,'EventOnPlaying',{
                experiment=true,owner=performer})
            return true
        end)
        if not okay then report('local H performer completion delegate unavailable',result);return false end
        return result
    end
    local function bind_dance(manager)
        if not initialize() or not manager or not manager:IsValid() then return false end
        local okay,result=pcall(function()
            for _,spec in ipairs({{'EventPlayerJoinDance','local dance joined'},
                {'EventPlayerExitDance','local dance exited'}}) do
                bridge(manager[spec[1]],tostring(manager:GetAddress())..':'..spec[1],spec[1],
                    {dance=true,owner=manager,action=spec[2]})
            end
            return true
        end)
        if not okay then report('local dance lifecycle delegates unavailable',result);return false end
        return result
    end
    local function lifecycle(name,register,callback)
        if not hub.installed[name] then report(name,'startup hook unavailable');return end
        hub.listeners[name]=hub.listeners[name] or {}
        table.insert(hub.listeners[name],function(...)
            if hub.generation~=my_generation then return end
            return callback(...)
        end)
        log(name..' local restore signal installed')
    end
    -- A settings-only observer creates no map, action or actor observers.
    if type(on_reload)=='function' then
    lifecycle('LoadMapPostHook',RegisterLoadMapPostHook,function()
        local_h_active=false
        pending_performer=nil
        avatars={};avatar_ready={};avatar_attempts={};avatar_managers={}
        on_reload('map loaded')
    end)
    -- MotionBridge's validated local-player gate uses this exact native game
    -- event. Callback parameter slot 3 is the new action enum: 2 is H, 4 is
    -- dummy H and 0 is idle. Enter once per transition, after deployment has
    -- selected the local experiment and before its active Montage begins.
    lifecycle('local H action',nil,function(_, ...)
            local parameter=select(3,...)
            local okay,value=pcall(function() return parameter and parameter:get() end)
            local action=tonumber(okay and value or parameter)
            if action==2 or action==4 then
                if not local_h_active then
                    local_h_active=true
                    on_reload('local H action entered',action)
                    if pending_performer and os.time()-pending_performer.at<=2
                        and pending_performer.owner and pending_performer.owner:IsValid() then
                        local ok_local,is_local=pcall(function() return pending_performer.owner.IsMyHPerformer==true end)
                        local performer=pending_performer.owner
                        pending_performer=nil
                        if ok_local and is_local then
                            on_reload('local H performer playing',performer)
                        end
                    else
                        pending_performer=nil
                    end
                end
            elseif action==0 then
                pending_performer=nil
                if local_h_active then
                    local_h_active=false
                    on_reload('local H action exited',action)
                end
            end
        end)
    lifecycle('BeginPlayPostHook',RegisterBeginPlayPostHook,function(remote)
        local okay,object=pcall(function()
            local value=remote:get()
            if value and value:IsValid() then return value end
        end)
        if not okay or not object then return end
        local worked,relevant=pcall(function()
            local class=object:GetClass()
            for _=1,32 do
                if not class or not class:IsValid() then return false end
                local name=class:GetFullName()
                -- Preview managers and character actors can be rebuilt by an
                -- ordinary outfit change. Only actual room-manager creation
                -- is a restore lifecycle boundary; map loading is handled by
                -- the separate hook above.
                if name:find('ChangeRoomManager',1,true) then return 'hall' end
                if name:find('CustomManager',1,true) then return 'room' end
                if name:find('A_DanceManager',1,true) then return 'dance' end
                class=class:GetSuperStruct()
            end
            return false
        end)
        if worked and relevant then
            if relevant=='hall' then bind_hall(object) end
            if relevant=='room' then bind_room(object) end
            if relevant=='dance' then bind_dance(object) end
            on_reload('room manager BeginPlay')
        end
        local login_checked,is_login=pcall(function()
            local class=object:GetClass()
            for _=1,32 do
                if not class or not class:IsValid() then return false end
                if class:GetFullName():find('LoginManager',1,true) then return true end
                class=class:GetSuperStruct()
            end
            return false
        end)
        if login_checked and is_login then bind_login(object) end
        local avatar_checked,is_avatar=pcall(function()
            local class=object:GetClass()
            for _=1,32 do
                if not class or not class:IsValid() then return false end
                if class:GetFullName():find('AvatarPawn',1,true) then return true end
                class=class:GetSuperStruct()
            end
            return false
        end)
        if avatar_checked and is_avatar and avatar_owned(object) then
            bind_avatar(object)
            on_reload('avatar BeginPlay')
        end
        local performer_checked,is_performer=pcall(function()
            local class=object:GetClass()
            for _=1,32 do
                if not class or not class:IsValid() then return false end
                if class:GetFullName():find('HPerformer',1,true) then return true end
                class=class:GetSuperStruct()
            end
            return false
        end)
        if performer_checked and is_performer then bind_h_performer(object) end
    end)
    -- If isolation became ready after the login actor was created, attach to
    -- the existing zero-parameter completion event. The current world scan in
    -- wardrobe startup handles an already-completed login immediately.
    if type(FindAllOf)=='function' then
        local okay,logins=pcall(FindAllOf,'A_LoginManager')
        if okay and logins then for _,login in pairs(logins) do
            if login and login:IsValid() and not login:GetFullName():find('Default__',1,true) then bind_login(login) end
        end end
        local hall_okay,halls=pcall(FindAllOf,'A_ChangeRoomManager')
        if hall_okay and halls then for _,hall in pairs(halls) do
            if hall and hall:IsValid() and not hall:GetFullName():find('Default__',1,true) then bind_hall(hall) end
        end end
        local room_okay,rooms=pcall(FindAllOf,'A_CustomManager')
        if room_okay and rooms then for _,room in pairs(rooms) do
            if room and room:IsValid() and not room:GetFullName():find('Default__',1,true) then bind_room(room) end
        end end
        local dance_okay,dancers=pcall(FindAllOf,'A_DanceManager')
        if dance_okay and dancers then for _,manager in pairs(dancers) do
            if manager and manager:IsValid() and not manager:GetFullName():find('Default__',1,true) then bind_dance(manager) end
        end end
        for _,class in ipairs({'A_HPerformer','A_HPerformer_Single','A_LabBedHPerformer','A_DummyHPerformer'}) do
            local performer_okay,performers=pcall(FindAllOf,class)
            if performer_okay and performers then for _,performer in pairs(performers) do
                if performer and performer:IsValid() and not performer:GetFullName():find('Default__',1,true) then
                    bind_h_performer(performer)
                end
            end end
        end
    end
    end
    local function bind_customization(ui,refresh)
        if type(RegisterHook)~='function' or type(StaticFindObject)~='function'
            or type(StaticConstructObject)~='function' then return false end
        if not initialize() or not ui or not ui:IsValid() then return false end
        local okay,result=pcall(function()
            local function field(object,key)
                local okay,value=pcall(function() return object[key] end)
                if okay then return value end
            end
            -- One native receiver per settings widget, shared by all sources.
            -- Keep OnSliderChange untouched: tattoos validate its real managers.
            local key=tostring(ui:GetAddress())..':customization'
            local source=field(ui,'EventChangeFemaleCharacter')
            if not source then return false end
            bridge(source,key,'settings character event',{customization=true,ui=ui,refresh=refresh})
            local receiver=bound[key].bridge
            local function attach(event)
                if not event then return end
                for _,item in ipairs(event:GetBindings() or {}) do
                    if item.Object and item.Object:IsValid() and item.Object:GetAddress()==receiver:GetAddress()
                        and item.FunctionName:ToString()=='ForceLayoutPrepass' then return end
                end
                event:Add(receiver,'ForceLayoutPrepass')
            end
            for _,name in ipairs({'EventResetDefault','EventChangeHiraColor'}) do attach(field(ui,name)) end
            for _,name in ipairs({'Button_HairColor','Button_HighlightColor','Button_NailColorCustom','Button_ToeNailColorCustom',
                'Button_PubicHairVisible','Button_TattooVisible','Button_TattooGlowing','Button_CloseColorPick',
                'Button_PubicHairColor','Button_TattooColor','Button_TattooGlowingColor'}) do
                local button=field(ui,name)
                if button and button:IsValid() then attach(button.OnClicked) end
            end
            for _,name in ipairs({'WG_Selecter_TattooStyle','WG_Selecter_PubicHair'}) do
                local selector=field(ui,name)
                if selector and selector:IsValid() then
                    for _,name in ipairs({'Button_Left','Button_Right','VR_Button_Left','VR_Button_Right'}) do
                        local button=field(selector,name)
                        if button and button:IsValid() then attach(button.OnClicked) end
                    end
                end
            end
            if not bound[key].reported then
                bound[key].reported=true
                log('LOCAL settings buttons/character delegates connected; shared native receiver; no timer')
            end
            return true
        end)
        if not okay then report('settings original delegates unavailable',result);return false end
        return result
    end
    return {bind_lobby_materials=function(manager,actor,effect)
        if not on_lobby_materials or not initialize() or not manager or not manager:IsValid()
            or not actor or not actor:IsValid() or not effect or not effect:IsValid() then return false end
        local okay,result=pcall(function()
            return bridge(effect.OnPlayFinished,tostring(effect:GetAddress())..':lobby-materials',
                'Alet lobby OnPlayFinished',{lobby_materials=true,owner=manager,actor=actor,effect=effect})
        end)
        if not okay then report('Alet lobby effect delegate unavailable',result);return false end
        return result
    end,bind_customization=bind_customization,bind_preview=function(manager)
        if not on_preview_ready or not initialize() or not manager or not manager:IsValid() then return false end
        local okay,result=pcall(function()
            return bridge(manager.EventChangeCharacterApplied,tostring(manager:GetAddress())..':preview-ready',
                'EventChangeCharacterApplied',{preview=true,owner=manager})
        end)
        if not okay then report('preview completed delegate unavailable',result);return false end
        return result
    end,bind_component=function(ui)
        if not initialize() or not ui or not ui:IsValid() then return false end
        local okay,result=pcall(function()
            local sources={}
            local diagnostics={}
            for _,spec in ipairs({{'Btn_Save','save'},{'Btn_Reset','load'}}) do
                local button=ui[spec[1]]
                if not button or not button:IsValid() then return false end
                for _,field in ipairs({'EventClicked','OnClicked'}) do
                    local worked,original=pcall(function()
                        local source=button[field]
                        if not source then return false end
                        for _,item in ipairs(source:GetBindings() or {}) do
                            if item.Object and item.Object:IsValid() and item.Object:GetAddress()==ui:GetAddress() then
                                return true
                            end
                        end
                        return false
                    end)
                    if worked and original then sources[spec[1]]=field;break end
                    diagnostics[#diagnostics+1]=spec[1]..'.'..field..'='..tostring(original)
                end
                -- Append after the original typed handler so its complete
                -- preset arguments have reached the native local capture.
                if not sources[spec[1]] then
                    report('component button source '..tostring(ui:GetAddress()),table.concat(diagnostics,'; '))
                    return false
                end
            end
            for _,spec in ipairs({{'Btn_Save','save'},{'Btn_Reset','load'}}) do
                local field=sources[spec[1]]
                local label=spec[1]..'.'..field
                local address=tostring(ui:GetAddress())..':'..label
                local first=bound[address]==nil
                if first or not bound[address].bridge:IsValid() then
                    bind(ui,spec[1],spec[2],nil,field)
                    log('component wardrobe '..label..' bound after original handler')
                end
            end
            for _,name in ipairs({'Equip','Unequip','Preview','ChangeColor','ModifyColor','EventChangeColor',
                'EventChangeClothColor','EventFullDressSelecterChange','EventResetAllClothState'}) do
                pcall(function()
                    local source=ui[name]
                    if source then
                        local bindings=source:GetBindings()
                        if type(bindings)=='table' then
                            local label=tostring(ui:GetAddress())..':'..name
                            bridge(source,label,name,{ui=ui,button=ui.Btn_Save,action='auto'})
                        end
                    end
                end)
            end
            return true
        end)
        if not okay then report('component wardrobe delegates unavailable',result);return false end
        return result
    end,bind=function(ui)
        if not initialize() then return false end
        local okay,result=pcall(function()
            local save=bind(ui,'Btn_Save','save')
            local load=bind(ui,'Btn_Reset','load')
            -- ProcessEvent forwards the delegate's parameter buffer; this
            -- native zero-argument observer reads none of it. The original
            -- typed handler runs first and updates the manager. Capture that
            -- exact resulting role before a following role-switch event.
            for _,name in ipairs({'Equip','Unequip','preview'}) do
                if ui[name] then bind(ui,'Btn_Save','auto',name) end
            end
            return save and load
        end)
        if not okay then report('original button delegates unavailable',result);return false end
        return result
    end,bind_vr=function(ui)
        if not initialize() then return false end
        local okay,result=pcall(function()
            local save=bind(ui,'Btn_Save','save','SavePreset',true)
            local load=bind(ui,'Btn_Reset','load','LoadPreset',true)
            for _,name in ipairs({'Equip','Unequip','preview','EventFullDressSelecterChange','EventResetAllClothState'}) do
                if ui[name] then bind(ui,'Btn_Save','auto',name) end
            end
            return save and load
        end)
        if not okay then report('VR button delegates unavailable',result);return false end
        return result
    end,bind_avatar=bind_avatar,bind_login=bind_login,bind_hall=bind_hall,bind_room=bind_room,
        bind_h_performer=bind_h_performer,retry_avatars=function()
        for address,avatar in pairs(avatars) do
            if avatar_ready[address] then
                -- Keep only the small success marker; no periodic object work.
            elseif not avatar or not avatar:IsValid() then
                avatars[address]=nil
                avatar_attempts[address]=nil;avatar_managers[address]=nil
            elseif avatar_attempts[address] and avatar_attempts[address].count>=3 then
                -- Park until a role event, new local manager or map lifecycle.
                -- No ownership checks or work are repeated for exhausted rows.
            elseif not avatar_owned(avatar) then
                avatars[address]=nil;avatar_attempts[address]=nil;avatar_ready[address]=nil
            elseif avatar.bAvatarHasInitialized==true and on_avatar then
                attempt_avatar('ready',avatar)
            end
        end
    end}
end
return M
