-- New preview layouts own wardrobe controls on CostumeCom.
-- Separates:
--   1. Lobby/Preview projection (decoupled from UICostume & CheckedSlotIndex, NEVER writes storage)
--   2. Wardrobe editing (drains ordered native mutations immediately + deferred with actor/cycle binding)
--   3. Deliberate preset save/load (slot-independent, guarded against init echoes, queued when busy)
local M={}
function M.open(d)
    local busy=false
    local discovery_report
    local context_reports={}
    local restored={} -- [manager_addr] = key..'|'..actor_addr..'|rev:'..rev
    local lobby_rebuilt={} -- [manager_addr] = key..'|'..actor_addr..'|rev:'..rev
    local ready_cycles={}
    local ready_pending={}
    local deferred_drain_pending={}
    local pending_actions={}
    local function read(o,k)
        local okay,value=pcall(function() return o[k] end)
        if okay then return value end
    end
    local function valid(o)
        local okay,value=pcall(function() return o and o:IsValid() end)
        return okay and value==true
    end
    local function integer(n,lo,hi)
        return type(n)=='number' and n%1==0 and n>=lo and n<=hi
    end
    local authority=d.authority
    if not authority then
        local revs={}
        local consumed={}
        authority={
            key_for=function(role,name)
                local key='role-id:'..tostring(role)
                if type(name)=='string' and #name>0 and not d.storage.get(key) and d.storage.get('role:'..name) then
                    return 'role:'..name
                end
                return key
            end,
            revision=function(key)
                if revs[key] then return revs[key] end
                if d.storage.get(key)~=nil then revs[key]=1;return 1 end
                return 0
            end,
            current=function(key) return d.storage.get(key) end,
            has_slot=function(key,slot) return d.storage.get(key,slot)~=nil end,
            drain_native=function(status)
                if not status and d.guarded then
                    local ok,fresh=d.guarded('operation')
                    if not ok then return false,nil,{} end
                    status=fresh
                end
                if not status then return true,nil,{} end
                local committed=d.overlay.ingest(status) or {}
                local changed={}
                for k,p in pairs(committed) do
                    revs[k]=(revs[k] or 1)+1
                    changed[k]={profile=p,rev=revs[k]}
                end
                return true,status,changed
            end,
            save_preset_from_capture=function(role,name,slot,status)
                local profile,sequence=d.overlay.preset_capture(status,name,slot)
                assert(profile and sequence~=(consumed[name..':'..slot] or 0),
                    'no fresh preset arguments from original save handler; existing slots kept')
                d.overlay.ingest(status)
                local key='role-id:'..tostring(role)
                if not d.storage.get(key) and d.storage.get('role:'..name) then key='role:'..name end
                assert(d.storage.put_slot and d.storage.put_slot(key,slot,profile) or d.storage.put(key,profile,slot),
                    'cannot commit local preset')
                consumed[name..':'..slot]=sequence
                return profile,sequence
            end,
            activate_preset=function(role,name,slot,status)
                if status then d.overlay.ingest(status) end
                local key='role-id:'..tostring(role)
                if not d.storage.get(key) and d.storage.get('role:'..name) then key='role:'..name end
                local profile=assert(d.storage.get(key,slot),'no local preset in selected slot')
                assert(d.storage.put_current and d.storage.put_current(key,profile) or d.storage.put(key,profile),
                    'cannot persist loaded preset')
                revs[key]=(revs[key] or 1)+1
                d.publish()
                return profile,revs[key]
            end,
            publish=function() d.publish() end,
        }
    end
    local function component(manager)
        local com=read(manager,'CostumeCom')
        if valid(com) then return com end
    end
    local function ui_of(manager)
        local com=component(manager)
        local ui=com and read(com,'UICostume')
        if valid(ui) then return ui,com end
        return nil,com
    end
    local function each_preview(callback)
        local seen={}
        local found,linked,panels=0,0,0
        local function visit(manager,from_hall)
            if not valid(manager) or manager:GetFullName():find('Default__',1,true) then return end
            local address=manager:GetAddress()
            if seen[address] then return end
            seen[address]=true;found=found+1
            local com=component(manager)
            if not com then return end
            local world=manager:GetWorld()
            if not valid(world) then return end
            local owner_fn=read(com,'GetOwner')
            if owner_fn~=nil then
                local okay,owner=pcall(function() return com:GetOwner() end)
                if okay and valid(owner) and owner:GetAddress()~=address then return end
            end
            local ui=read(com,'UICostume')
            if not valid(ui) then ui=nil else panels=panels+1 end
            if from_hall then linked=linked+1 end
            callback(manager,ui,com)
        end
        for _,class in ipairs({'A_PreviewCharacterManager','A_VR_PreviewCharacterManager'}) do
            for _,manager in pairs(d.objects.find(class) or {}) do
                visit(manager,false)
            end
        end
        for _,hall in pairs(d.objects.find('A_ChangeRoomManager') or {}) do
            if valid(hall) and not hall:GetFullName():find('Default__',1,true) then
                visit(read(hall,'previewCharacterManager'),true)
            end
        end
        local report='managers='..found..' panels='..panels..' via_lobby='..linked
        if report~=discovery_report then discovery_report=report;d.log('COMPONENT wardrobe discovery '..report) end
    end
    local function hall_for(manager)
        local world=valid(manager) and manager:GetWorld()
        if not valid(world) then return nil,nil end
        local world_addr=world:GetAddress()
        for _,hall in pairs(d.objects.find('A_ChangeRoomManager') or {}) do
            if valid(hall) and not hall:GetFullName():find('Default__',1,true)
                and valid(hall:GetWorld()) and hall:GetWorld():GetAddress()==world_addr then
                local preview=read(hall,'previewCharacterManager')
                if valid(preview) and preview:GetAddress()==manager:GetAddress() then
                    return hall,read(read(hall,'DisplayedRole'),'ID')
                end
            end
        end
        return nil,nil
    end
    local function hall_displayed_role(manager)
        local hall,id=hall_for(manager)
        return id,hall~=nil
    end
    -- A_PreviewCharacterManager:OnRolePresetEquipped diffs GetRoleWornClothes against
    -- manager.Wear.EquippedClothing and builds SuitID/DIYState from Wear. Calling it
    -- before the Wardrobe populates manager.Wear (ClothingList > 0) produces an empty
    -- SuitID=0 / DIYState={0} and strips the lobby character naked!
    local function wear_ready(manager)
        if read(manager,'CharacterUIIsOpened')~=true then return false end
        local wear=read(manager,'Wear')
        if not valid(wear) then return false end
        local list=read(wear,'ClothingList')
        if list==nil then return false end
        local count=0
        if d.arrays then
            pcall(function() d.arrays.each(list,function() count=count+1 end) end)
        elseif type(list)=='table' then
            count=#list
        else
            local ok,n=pcall(function() return list:GetArrayNum() end)
            if ok and type(n)=='number' then count=n end
        end
        return count>0
    end
    local function restore_context(manager,ui)
        local vr=manager:GetFullName():find('A_VR_PreviewCharacterManager',1,true)~=nil
        if vr then return nil,'VR uses standing-room lifecycle' end
        local actor=read(manager,'Character')
        if not valid(actor) then return nil,'preview character unavailable' end
        local open=read(manager,'CharacterUIIsOpened')==true
        local hall_role,has_hall=hall_displayed_role(manager)
        local role
        if has_hall then role=hall_role
        elseif open and valid(ui) then role=read(ui,'CurrRole')
        else return nil,'closed preview role source unavailable' end
        if not integer(role,0,2147483647) then return nil,'preview role unavailable' end
        local name=d.overlay.name(role)
        if type(name)~='string' or #name==0 then return nil,'role catalogue unavailable' end
        local key=authority.key_for(role,name)
        return {key=key,role_id=role,role_name=name,open=open,character=actor}
    end
    local function ui_context(manager,ui,com)
        if not valid(ui) then return nil,'wardrobe UI unavailable' end
        local open=read(manager,'CharacterUIIsOpened')==true
        if not open then return nil,'wardrobe closed' end
        local vr=manager:GetFullName():find('A_VR_PreviewCharacterManager',1,true)~=nil
        if vr then return d.vr_context(manager) end
        if read(manager,'IsActived')==false then return nil,'preview inactive' end
        local actor=read(manager,'Character')
        if not valid(actor) then return nil,'preview character unavailable' end
        local role=read(ui,'CurrRole')
        local hall_role,has_hall=hall_displayed_role(manager)
        if has_hall and hall_role~=role then return nil,'displayed role mismatch' end
        if not integer(role,0,2147483647) then return nil,'wardrobe role unavailable' end
        local name=d.overlay.name(role)
        if type(name)~='string' or #name==0 then return nil,'role catalogue unavailable' end
        local slot=read(com,'CheckedSlotIndex')
        if not integer(slot,0,2) then return nil,'preset slot unavailable' end
        local key=authority.key_for(role,name)
        return {key=key,role_id=role,role_name=name,slot=slot,open=true,character=actor}
    end
    local function refresh(manager,ui,com)
        if not valid(ui) then return nil end
        local value,reason=ui_context(manager,ui,com)
        local address=manager:GetAddress()
        local report=value and ('ready role='..value.key..' slot='..value.slot) or tostring(reason)
        if report~=context_reports[address] then
            local was_ready=type(context_reports[address])=='string' and context_reports[address]:find('^ready ')~=nil
            context_reports[address]=report;d.log('COMPONENT wardrobe context '..report)
            if was_ready and not value and d.on_wardrobe_closed then
                d.on_wardrobe_closed()
            end
        end
        if value then
            d.notifications.context(manager)
            for _,field in ipairs({'IsSaveBtnCD','IsLoadBtnCD'}) do
                if read(ui,field)==true then ui[field]=false end
            end
            d.presets.apply(ui,value.slot,authority.has_slot(value.key,value.slot),false)
            if d.on_wardrobe_open then d.on_wardrobe_open() end
        end
        return value
    end
    local function apply_projection(manager,value,profile)
        if value.vr_room then return d.vr_load(value,profile) end
        local path='/Script/Angelscript.A_PreviewCharacterManager:OnRolePresetEquipped'
        local operation=StaticFindObject(path)
        assert(valid(operation),'preview preset callback unavailable')
        local material_state=d.materials and d.materials.arm(manager,value,profile)
        d.overlay.override(value.key,profile)
        local okay,problem=pcall(function()
            authority.publish()
            d.notifications.quiet(manager,operation,value.role_name)
        end)
        d.overlay.override(value.key,nil)
        authority.publish()
        if d.materials then d.materials.applied(material_state,okay) end
        if not okay then error(problem) end
        return profile
    end
    local function token_for(value,rev)
        return value.key..'|'..tostring(value.character:GetAddress())..'|rev:'..tostring(rev or authority.revision(value.key))
    end
    local flush_pending_actions
    local function restore_ready(manager)
        if busy or not d.suit_component or not valid(manager) then return false end
        local address=manager:GetAddress()
        if ready_pending[address] then return false end
        local ui=ui_of(manager)
        local value=restore_context(manager,ui)
        if not value then return false end
        local suit=d.suit_component(manager,value.character)
        if not valid(suit) or read(suit,'InitSuitCompleted')~=true then return false end
        if d.guarded then
            local ok=authority.drain_native()
            if not ok then return false end
        end
        local rev=authority.revision(value.key)
        local identity=token_for(value,rev)
        if restored[address]==identity then return true end
        local profile=authority.current(value.key)
        if not profile then restored[address]=identity;return true end
        local matched=d.suit_matches and d.suit_matches(suit,profile)
        if matched==true then
            restored[address]=identity
            d.notifications.context(manager)
            d.log('COMPONENT AVATAR READY -> ALREADY MATCHED role='..value.key..' rev='..tostring(rev))
            return true
        end
        -- Never call A_PreviewCharacterManager:OnRolePresetEquipped while Wear is unpopulated
        -- (e.g. Lobby first entry / re-entry before Wardrobe opens): WearDiff skips all slots
        -- and applies SuitID=0 / empty DIYState, stripping the character naked!
        if not wear_ready(manager) then
            if matched==false and not value.open and lobby_rebuilt[address]~=identity then
                local hall,hall_role=hall_for(manager)
                local using_id=read(manager,'UsingRoleID')
                local in_title=valid(hall) and hall:GetFullName():find('/Game/Core/Map/Title.Title',1,true)~=nil
                if in_title and hall_role==value.role_id
                    and (not integer(using_id,0,2147483647) or using_id==value.role_id) then
                    local rebuild=StaticFindObject('/Script/Angelscript.A_ChangeRoomManager:StartChangeCharacter_Delayed')
                    if valid(rebuild) then
                        lobby_rebuilt[address]=identity
                        busy=true
                        local okay,problem=pcall(function()
                            authority.publish()
                            rebuild(hall)
                        end)
                        busy=false
                        if okay then
                            d.notifications.context(manager)
                            d.log('LOBBY AVATAR MISMATCH -> SAFE REBUILD REQUESTED role='..value.key..' rev='..tostring(rev))
                        else
                            lobby_rebuilt[address]=nil
                            d.log('LOBBY AVATAR SAFE REBUILD FAILED; local file kept: '..tostring(problem))
                        end
                        if flush_pending_actions then flush_pending_actions() end
                        return okay
                    end
                end
            end
            return false
        end
        restored[address]=identity;busy=true
        local okay,problem=pcall(apply_projection,manager,value,profile)
        busy=false
        if okay then
            d.notifications.context(manager)
            d.log('COMPONENT AVATAR READY -> LOCAL RESTORE DISPATCHED role='..value.key..' rev='..tostring(rev))
        else
            restored[address]=nil
            d.log('COMPONENT AVATAR READY restore failed; local file kept: '..tostring(problem))
        end
        if flush_pending_actions then flush_pending_actions() end
        return okay
    end
    local function avatar_ready(manager)
        if busy or not valid(manager) then return false end
        local actor=read(manager,'Character')
        if not valid(actor) then return false end
        local address=manager:GetAddress()
        local cycle=(ready_cycles[address] or 0)+1
        ready_cycles[address]=cycle
        ready_pending[address]=cycle
        local actor_address=actor:GetAddress()
        local ui=ui_of(manager)
        local selected=restore_context(manager,ui)
        restored[address]=nil
        local function finish()
            if ready_cycles[address]~=cycle or not valid(manager) then return end
            ready_pending[address]=nil
            local current=read(manager,'Character')
            if not valid(current) or current:GetAddress()~=actor_address then return end
            local page=ui_of(manager)
            local selection=restore_context(manager,page)
            if selected and (not selection or selected.key~=selection.key) then return end
            restore_ready(manager)
        end
        if d.defer then d.defer(finish) else finish() end
        return true
    end
    -- Deferred auto-drain bound to exact originating actor, role key, world, and cycle.
    local function schedule_auto_drain(manager,ui,com,origin_actor_addr,origin_key,origin_cycle,origin_world_addr)
        local address=manager:GetAddress()
        if deferred_drain_pending[address] then return end
        deferred_drain_pending[address]=true
        local function run()
            deferred_drain_pending[address]=nil
            if not valid(manager) then return end
            local w=manager:GetWorld()
            if origin_world_addr and (not valid(w) or w:GetAddress()~=origin_world_addr) then return end
            local ok,_,changed=authority.drain_native()
            if not ok then return end
            if not changed or not origin_key or not changed[origin_key] then return end
            local current_actor=read(manager,'Character')
            if valid(current_actor) and origin_actor_addr
                and current_actor:GetAddress()==origin_actor_addr
                and (ready_cycles[address] or 0)==origin_cycle then
                -- Exact originating actor already reflects this edit; acknowledge it.
                restored[address]=origin_key..'|'..tostring(origin_actor_addr)..'|rev:'..tostring(changed[origin_key].rev)
            else
                -- Actor was replaced before drain finished; project new revision onto replacement!
                restored[address]=nil
                restore_ready(manager)
            end
        end
        if d.defer then d.defer(run) else run() end
    end
    local handle_action
    flush_pending_actions=function()
        if busy or #pending_actions==0 then return end
        local queue=pending_actions;pending_actions={}
        for _,item in ipairs(queue) do
            if valid(item.ui) and valid(item.button) and valid(item.manager) then
                local w=item.manager:GetWorld()
                local actor=read(item.manager,'Character')
                local com=component(item.manager)
                local cur=com and ui_context(item.manager,item.ui,com)
                if cur and valid(w) and w:GetAddress()==item.world_addr
                    and valid(actor) and actor:GetAddress()==item.actor_addr
                    and cur.key==item.key and cur.slot==item.slot
                    and (ready_cycles[item.manager:GetAddress()] or 0)==item.cycle then
                    handle_action(item.action,item.ui,item.button,nil)
                else
                    d.log('LOCAL COMPONENT PRESET queued '..tostring(item.action)..' dropped: role/slot/actor changed')
                end
            end
        end
    end
    handle_action=function(action,ui,button,status)
        local matched={}
        each_preview(function(manager,page,com)
            if page and page:GetAddress()==ui:GetAddress() then matched[#matched+1]={manager,com} end
        end)
        if #matched==0 then return false end
        assert(#matched==1,'ambiguous wardrobe component owner')
        local manager,com=matched[1][1],matched[1][2]
        local address=manager:GetAddress()
        if busy then
            local actor=read(manager,'Character')
            local val=ui_context(manager,ui,com)
            local w=manager:GetWorld()
            if action=='auto' then
                local rval=val or restore_context(manager,ui)
                schedule_auto_drain(manager,ui,com,valid(actor) and actor:GetAddress() or nil,
                    rval and rval.key or nil,ready_cycles[address] or 0,valid(w) and w:GetAddress() or nil)
            elseif val and valid(actor) and valid(w) and #pending_actions<8 then
                pending_actions[#pending_actions+1]={
                    action=action,ui=ui,button=button,manager=manager,
                    key=val.key,slot=val.slot,actor_addr=actor:GetAddress(),
                    world_addr=w:GetAddress(),cycle=ready_cycles[address] or 0,
                }
            end
            return true
        end
        local expected=read(ui,action=='load' and 'Btn_Reset' or 'Btn_Save')
        if not valid(expected) or expected:GetAddress()~=button:GetAddress() then return true end
        local value,reason=ui_context(manager,ui,com)
        if not value then d.log('LOCAL COMPONENT PRESET waiting: '..tostring(reason));return true end
        if action=='load' then
            -- Guard against programmatic/init-window reset echoes during actor spawn.
            -- Note: do NOT check Btn_Reset:GetIsEnabled() here because the game's original
            -- handler runs BEFORE our bridge and immediately disables Btn_Reset!
            if ready_pending[address]~=nil then
                d.log('LOCAL COMPONENT PRESET load ignored during actor initialization window')
                return true
            end
        end
        local origin_cycle=(ready_cycles[address] or 0)+1
        ready_cycles[address]=origin_cycle
        ready_pending[address]=nil
        busy=true
        local okay,problem=pcall(function()
            if action=='auto' then
                local ok,_,changed=authority.drain_native(status)
                local actor_addr=valid(value.character) and value.character:GetAddress() or nil
                local w=manager:GetWorld()
                if ok and not value.vr_room and changed and changed[value.key] and actor_addr then
                    restored[address]=token_for(value,changed[value.key].rev)
                end
                schedule_auto_drain(manager,ui,com,actor_addr,value.key,origin_cycle,valid(w) and w:GetAddress() or nil)
            elseif action=='save' then
                -- Save writes ONLY the selected slot; never marks the actor restored without verifying.
                authority.save_preset_from_capture(value.role_id,value.role_name,value.slot,status)
                d.log('COMPONENT UI -> LOCAL PRESET SAVED role='..value.key..' slot='..value.slot)
                d.notifications.context(manager)
                d.notifications.preset_saved(value.key..'|'..value.slot)
            elseif action=='load' then
                local profile,rev=authority.activate_preset(value.role_id,value.role_name,value.slot,status)
                apply_projection(manager,value,profile)
                if not value.vr_room then restored[address]=token_for(value,rev) end
                d.log('COMPONENT UI -> LOCAL PRESET LOADED role='..value.key..' slot='..value.slot..' rev='..tostring(rev))
                d.notifications.context(manager)
                d.notifications.preset_loaded(value.key..'|'..value.slot)
            end
        end)
        busy=false
        refresh(manager,ui,com)
        if (action=='save' or action=='load') and d.defer then
            d.defer(function() if valid(manager) and valid(ui) and valid(com) then refresh(manager,ui,com) end end)
        end
        if not okay then d.log('LOCAL COMPONENT PRESET '..action..' FAILED; saved slots kept: '..tostring(problem)) end
        flush_pending_actions()
        return true
    end
    return {
        supports=function(manager) return component(manager)~=nil end,
        avatar_ready=avatar_ready,
        restore_ready=restore_ready,
        tick=function(events)
            local count=0
            each_preview(function(manager,ui,com)
                if d.notifications and valid(read(manager,'WidgetCharacter')) then
                    d.notifications.context(manager)
                end
                if ui then events.bind_component(ui) end
                if events.bind_preview then events.bind_preview(manager) end
                restore_ready(manager)
                if ui and refresh(manager,ui,com) then count=count+1 end
            end)
            return count
        end,
        action=handle_action,
    }
end
return M
