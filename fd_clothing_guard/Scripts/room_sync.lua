-- Unified live-world clothing projection coordinator.
-- Consumes per-role revisions from outfit_state.lua across four separated lanes:
--   1. Standing Room (Desktop + VR PlayerAvatar, reconciled by per-role revision)
--   2. Experiment    (HPerformer single + multi-female, reconciled by per-participant revision)
--   3. Dress-State   (UI_InGame_Costume / UI_InGame_Customize -> flushed before exit teardown)
--   4. Legacy Lobby  (non-CostumeCom A_ChangeRoomManager rebuild)
local M={}
function M.open(d)
    local suit=d.suit
    local authority=d.authority
    local read,valid,integer,text=suit.read,suit.valid,suit.integer,suit.text
    local standing_states={}      -- [state_key] = { token, suit, stable, applied, failed, restoring, key, rev }
    local experiment_states={}    -- [state_key] = { token, suit, stable, applied, failed, applied_revs={} }
    local lobby_states={}         -- [addr] = key..'|'..name..'|rev:'..rev
    local avatar_wait_reasons={}
    local pending_dress_runners={} -- [actor_addr] = fn (flushed synchronously on experiment exit)
    local pending_dress_deltas={}  -- [role_key] = {id, name, states, in_h, manager, actor} retained across incomplete drains
    local room_costume_busy=false
    local room_equip_drain_pending={}
    local exp={
        phase='idle', -- 'idle' | 'entering' | 'ready' | 'active'
        entry_gen=0,
        ready_gen=0,
        performer=nil,
        restoring=false,
        identities={},
    }
    local function vr_room_state_key(manager)
        local world=valid(manager) and manager:GetWorld()
        if not valid(world) then return nil end
        local world_address=world:GetAddress()
        for _,room in pairs(d.objects.find('A_VR_RoomManager') or {}) do
            if valid(room) and not room:GetFullName():find('Default__',1,true) then
                local room_world=room:GetWorld()
                if valid(room_world) and room_world:GetAddress()==world_address then
                    return 'vr-room:'..tostring(room:GetAddress())
                end
            end
        end
    end
    local function state_key_for(manager,addr)
        return vr_room_state_key(manager) or addr
    end
    local function standing_token(key,avatar,rev)
        return key..'|'..tostring(valid(avatar) and avatar:GetAddress() or 0)..'|rev:'..tostring(rev)
    end
    local function is_editing_wardrobe(world_addr,vr_only)
        local editing=false
        d.each(d.managers,true,function(preview)
            local vr=d.is_vr_preview(preview)
            if vr_only and not vr then return end
            if world_addr then
                local w=preview:GetWorld()
                if not valid(w) or w:GetAddress()~=world_addr then return end
            end
            if not vr then
                if read(preview,'CharacterUIIsOpened')==true then editing=true end
            else
                local ui=read(preview,'UICostume')
                if valid(ui) then
                    local okay,visible=pcall(function() return ui:IsVisible() end)
                    if okay and visible then editing=true end
                end
            end
        end)
        return editing
    end
    local function find_standing_manager(avatar)
        if not valid(avatar) or read(avatar,'bAvatarHasInitialized')~=true then
            return nil,'standing avatar is not initialized'
        end
        local world=avatar:GetWorld()
        if not valid(world) then return nil,'standing avatar world unavailable' end
        local world_address=world:GetAddress()
        local custom,matched=nil,0
        for _,candidate in pairs(d.objects.find('A_CustomManager') or {}) do
            if valid(candidate) and not candidate:GetFullName():find('Default__',1,true) then
                local cw=candidate:GetWorld()
                local owner=read(candidate,'PlayerAvatar')
                if valid(cw) and cw:GetAddress()==world_address
                    and valid(owner) and owner:GetAddress()==avatar:GetAddress() then
                    custom=candidate;matched=matched+1
                end
            end
        end
        if matched~=1 then
            return nil,matched==0 and 'standing CustomManager unavailable' or 'multiple standing CustomManagers'
        end
        if read(custom,'InHMode')==true then return nil,'in experiment mode' end
        local role=read(read(avatar,'AvatarData'),'RoleId')
        if not integer(role,0,2147483647) then return nil,'standing avatar role ID unreadable' end
        local role_name=d.overlay.name(role)
        if type(role_name)~='string' or #role_name==0 then return nil,'standing avatar role name unavailable' end
        local com=suit.component(nil,avatar)
        if not valid(com) or read(com,'InitSuitCompleted')~=true then
            return nil,'standing avatar suit is not initialized'
        end
        local key=authority.key_for(role,role_name)
        return {key=key,role_id=role,role_name=role_name,character=avatar,component=com,
            room_manager=custom,vr_room=true}
    end
    -- Project a profile onto the standing room manager (read-only projection; never saves).
    local function load_standing_room(value,profile,rev)
        assert(d.guarded(),'native clothing guard not ready; no room restore attempted')
        assert(value and valid(value.room_manager),'room manager restore context unavailable')
        local operation=StaticFindObject('/Script/Angelscript.A_CustomManager:OnRolePresetEquipped')
        assert(valid(operation),'reflected room outfit callback unavailable')
        local target_rev=rev or authority.revision(value.key)
        local state_key=state_key_for(value.room_manager,value.room_manager:GetAddress())
        local state={
            key=value.key,rev=target_rev,actor_addr=valid(value.character) and value.character:GetAddress() or 0,
            token=standing_token(value.key,value.character,target_rev),
            suit=suit.suit_id(value.component),stable=3,restoring=true,
        }
        standing_states[state_key]=state
        d.overlay.override(value.key,profile)
        local okay,problem=pcall(function()
            authority.publish()
            d.notifications.quiet(value.room_manager,operation,value.role_name)
        end)
        d.overlay.override(value.key,nil)
        authority.publish()
        if not okay then state.restoring=false;state.failed=true;error(problem) end
        state.suit=suit.suit_id(value.component);state.restoring=false;state.applied=true
        return profile
    end
    -- Acknowledge an in-experiment mutation on the editing participant so we never
    -- replay the user's own experiment edit back onto the active performer actor.
    local function acknowledge_experiment_origin(role_key,rev)
        if exp.phase~='active' then return end
        for _,state in pairs(experiment_states) do
            if state.applied and state.applied_revs and state.applied_revs[role_key]~=nil then
                state.applied_revs[role_key]=rev
            end
        end
    end
    -- Lane 1 fast-path: standing avatar spawn ONLY. Experiment female switches route to Lane 2.
    local function on_avatar_event(action,avatar)
        if action=='female_changed' then
            if exp.phase~='idle' then
                authority.drain_native()
                if exp.phase=='active' and valid(exp.performer) then
                    exp.ready_gen=exp.ready_gen+1
                end
            end
            return true
        end
        if action~='ready' then return false end
        if exp.phase~='idle' then return false end
        if d.local_avatar(avatar)~=true then return false end
        d.objects.invalidate();d.overlay.invalidate(true);d.overlay.refresh()
        local value,reason=find_standing_manager(avatar)
        if not value then
            if reason~='in experiment mode' then
                local address=avatar:GetAddress()
                if avatar_wait_reasons[address]~=reason then
                    avatar_wait_reasons[address]=reason
                    d.log('local avatar load waiting: '..tostring(reason))
                end
            end
            return false
        end
        avatar_wait_reasons[avatar:GetAddress()]=nil
        authority.drain_native()
        local rev=authority.revision(value.key)
        local token=standing_token(value.key,value.character,rev)
        local state_key=state_key_for(value.room_manager,value.room_manager:GetAddress())
        local state=standing_states[state_key]
        if state and state.restoring then return true end
        if state and state.token==token and state.applied then return true end
        local world_addr=avatar:GetWorld():GetAddress()
        if is_editing_wardrobe(world_addr,true) and state and state.key==value.key then
            standing_states[state_key]={key=value.key,rev=rev,token=token,suit=suit.suit_id(value.component),stable=3,applied=true}
            d.log('VR avatar initialized during visible wardrobe edit; current selection kept')
            return true
        end
        local profile=authority.current(value.key)
        if not profile then
            standing_states[state_key]={key=value.key,rev=rev,token=token,suit=suit.suit_id(value.component),stable=3,applied=true}
            return true
        end
        local okay,problem=pcall(load_standing_room,value,profile,rev)
        if okay then
            d.log('STANDING AVATAR READY -> LOCAL RESTORED role='..value.key..' rev='..tostring(rev))
        else
            standing_states[state_key]={key=value.key,rev=rev,token=token,suit=suit.suit_id(value.component),stable=3,failed=true}
            d.log('STANDING AVATAR READY RESTORE FAILED; local file kept: '..tostring(problem))
        end
        return okay
    end
    local function exact_experiment_performer(manager)
        local performer=exp.performer or (read(manager,'InHMode')==true and read(manager,'HPerformer') or nil)
        local mw=manager:GetWorld()
        local pw=valid(performer) and performer:GetWorld()
        if valid(mw) and valid(pw) and mw:GetAddress()==pw:GetAddress()
            and read(performer,'IsMyHPerformer')==true then
            return performer
        end
    end
    local function standing_needs_reconcile()
        local needed=false
        d.each({'A_CustomManager'},true,function(manager,_,addr)
            local state_key=state_key_for(manager,addr)
            local state=standing_states[state_key]
            local avatar=read(manager,'PlayerAvatar')
            if not valid(avatar) or read(avatar,'bAvatarHasInitialized')~=true then return end
            local id=read(read(avatar,'AvatarData'),'RoleId')
            if not integer(id,0,2147483647) then return end
            local name=d.overlay.name(id)
            if type(name)~='string' or #name==0 then return end
            local key=authority.key_for(id,name)
            local rev=authority.revision(key)
            if rev>0 and (not state or not state.applied or state.key~=key or state.rev~=rev) then
                needed=true
            end
        end)
        return needed
    end
    local function standing_matches_revision(role_id)
        local name=d.overlay.name(role_id)
        if type(name)~='string' or #name==0 then return false end
        local key=authority.key_for(role_id,name)
        local rev=authority.revision(key)
        if rev==0 then return true end
        local matched=false
        d.each({'A_CustomManager'},true,function(manager,_,addr)
            local st=standing_states[state_key_for(manager,addr)]
            if st and st.applied and st.key==key and st.rev==rev then matched=true end
        end)
        return matched
    end
    local function flush_pending_dress_deltas()
        local keys={}
        for k in pairs(pending_dress_deltas) do keys[#keys+1]=k end
        for _,key in ipairs(keys) do
            local delta=pending_dress_deltas[key]
            if delta then
                local committed,drain_ok,_,rev=authority.commit_dress_state(delta.id,delta.name,delta.states,nil,
                    delta.in_h and 'experiment_dress_state' or 'room_dress_state')
                if drain_ok then
                    pending_dress_deltas[key]=nil
                    if committed then
                        if delta.in_h then
                            acknowledge_experiment_origin(key,rev)
                            if exp.phase=='idle' and d.on_external_change then
                                d.on_external_change('retained experiment dress state committed')
                            end
                        elseif valid(delta.manager) and valid(delta.actor) then
                            local sk=state_key_for(delta.manager,delta.manager:GetAddress())
                            local st=standing_states[sk]
                            if st and st.key==key and st.applied then
                                st.rev=rev;st.token=standing_token(key,delta.actor,rev)
                            end
                        end
                        d.log((delta.in_h and 'EXPERIMENT' or 'ROOM')..' CLOTHING STATE -> LOCAL CURRENT SAVED role='..key..' rev='..tostring(rev))
                    end
                end
            end
        end
    end
    local function flush_pending_dress_states()
        local runners={}
        for addr,fn in pairs(pending_dress_runners) do runners[#runners+1]={addr=addr,fn=fn} end
        for _,item in ipairs(runners) do
            if pending_dress_runners[item.addr] then
                pcall(item.fn)
            end
        end
        flush_pending_dress_deltas()
    end
    local runtime_gen=_G.FD_CLOTHING_RUNTIME_GEN or 0
    local function defer_room(fn)
        local function guarded_fn()
            if (_G.FD_CLOTHING_RUNTIME_GEN or 0)~=runtime_gen then return end
            return fn()
        end
        if type(ExecuteWithDelay)=='function' and type(ExecuteInGameThread)=='function' then
            pcall(ExecuteWithDelay,1,function() pcall(ExecuteInGameThread,guarded_fn) end)
        elseif type(ExecuteInGameThread)=='function' then
            pcall(ExecuteInGameThread,guarded_fn)
        else
            pcall(guarded_fn)
        end
    end
    local function active_room_target(manager)
        if not valid(manager) then return nil end
        local world=manager:GetWorld()
        if not valid(world) then return nil end
        local performer=exact_experiment_performer(manager)
        local in_h=performer~=nil or read(manager,'InHMode')==true
        local actor,id,name
        if in_h then
            if performer then
                actor=suit.performer_female(manager,performer)
                if valid(actor) then
                    name=suit.actor_role_name(actor,d.overlay)
                    id=name and d.overlay.id(name)
                end
            else
                actor=read(manager,'targetFemale')
                name=text(read(read(manager,'CurrentSelectFemaleData'),'Name'))
                id=name and d.overlay.id(name)
                if not integer(id,0,2147483647) and valid(actor) then
                    name=suit.actor_role_name(actor,d.overlay)
                    id=name and d.overlay.id(name)
                end
            end
        else
            actor=read(manager,'PlayerAvatar')
            if not valid(actor) or d.local_avatar(actor)~=true then return nil end
            id=read(read(actor,'AvatarData'),'RoleId')
            if integer(id,0,2147483647) then name=d.overlay.name(id) end
            if type(name)~='string' or #name==0 then
                name=suit.actor_role_name(actor,d.overlay)
                id=name and d.overlay.id(name)
            end
        end
        if not valid(actor) or not integer(id,0,2147483647) or type(name)~='string' or #name==0 then return nil end
        local com=suit.component(nil,actor)
        if not valid(com) or read(com,'InitSuitCompleted')~=true then return nil end
        local key=authority.key_for(id,name)
        return {
            in_h=in_h,performer=performer,actor=actor,com=com,
            id=id,name=name,key=key,
        }
    end
    local function selected_room_slot(manager,ui)
        local slot=read(manager,'CheckedSlotIndex')
        if integer(slot,0,2) then return slot end
        local plans=valid(ui) and read(ui,'Plans')
        if plans and d.arrays then
            local found
            pcall(function()
                d.arrays.each(plans,function(plan)
                    if valid(plan) and read(plan,'IsChecked')==true then
                        local idx=read(plan,'ClientIndex')
                        if integer(idx,0,2) then found=idx end
                    end
                end)
            end)
            if found~=nil then return found end
        end
        return 0
    end
    local function refresh_room_costume_ui(manager,ui,force)
        if not valid(manager) or not valid(ui) or not d.presets then return end
        if not force then
            local ok,vis=pcall(function() return ui:IsVisible() end)
            if not ok or not vis then return end
        end
        for _,field in ipairs({'IsSaveBtnCD','IsLoadBtnCD'}) do
            if read(ui,field)==true then pcall(function() ui[field]=false end) end
        end
        local target=active_room_target(manager)
        if not target then return end
        local slot=selected_room_slot(manager,ui)
        d.presets.apply(ui,slot,authority.has_slot(target.key,slot),false)
    end
    local function apply_experiment_profile(manager,target,profile,rev)
        local operation=StaticFindObject('/Script/Angelscript.A_CustomManager:OnRolePresetEquipped')
        assert(valid(operation),'reflected room outfit callback unavailable')
        local performer=target.performer
        local original_h=read(manager,'InHMode')
        local original_performer=read(manager,'HPerformer')
        local force_h=performer~=nil and original_h~=true
        local force_performer=performer~=nil and (not valid(original_performer)
            or original_performer:GetAddress()~=performer:GetAddress())
        local changed_h,changed_performer=false,false
        local configured,configure_problem=pcall(function()
            if force_performer then manager.HPerformer=performer;changed_performer=true end
            if force_h then manager.InHMode=true;changed_h=true end
        end)
        if not configured then
            if changed_h then pcall(function() manager.InHMode=original_h end) end
            if changed_performer then pcall(function() manager.HPerformer=original_performer end) end
            error(configure_problem)
        end
        d.overlay.override(target.key,profile)
        local called,call_problem=pcall(function()
            authority.publish()
            exp.restoring=true
            d.notifications.quiet(manager,operation,target.name)
        end)
        exp.restoring=false
        d.overlay.override(target.key,nil)
        authority.publish()
        local restored,restore_problem=pcall(function()
            if changed_h then manager.InHMode=original_h end
            if changed_performer then manager.HPerformer=original_performer end
        end)
        if not restored then error('experiment manager context restore failed: '..tostring(restore_problem)) end
        if not called then error(call_problem) end
        local state_key=state_key_for(manager,manager:GetAddress())
        local st=experiment_states[state_key]
        if st and st.applied_revs then
            st.applied_revs[target.key]=rev
            st.suit=suit.suit_id(target.com)
        end
    end
    local function acknowledge_room_actor_rev(manager,target,rev)
        if not target then return end
        if target.in_h then
            acknowledge_experiment_origin(target.key,rev)
        else
            local sk=state_key_for(manager,manager:GetAddress())
            local st=standing_states[sk]
            if st and st.key==target.key and st.applied then
                st.rev=rev;st.token=standing_token(target.key,target.actor,rev)
                st.suit=suit.suit_id(target.com)
            end
        end
    end
    local function on_room_costume(manager,ui,action)
        if room_costume_busy or exp.restoring or not valid(manager) or not valid(ui) then return end
        if action=='slot' then
            refresh_room_costume_ui(manager,ui,true)
            defer_room(function()
                if valid(manager) and valid(ui) then refresh_room_costume_ui(manager,ui,true) end
            end)
            return
        end
        if action=='equip' then
            local addr=manager:GetAddress()
            local function drain_once()
                if not valid(manager) then return end
                local ok,_,changed=authority.drain_native()
                if ok and changed then
                    local target=active_room_target(manager)
                    if target and changed[target.key] then
                        acknowledge_room_actor_rev(manager,target,changed[target.key].rev)
                    end
                end
                if valid(ui) then refresh_room_costume_ui(manager,ui,false) end
            end
            drain_once()
            if not room_equip_drain_pending[addr] then
                room_equip_drain_pending[addr]=true
                defer_room(function()
                    room_equip_drain_pending[addr]=nil
                    drain_once()
                end)
            end
            return
        end
        if action~='save' and action~='load' then return end
        local ready,status=d.guarded('operation')
        if not ready then return end
        local target=active_room_target(manager)
        if not target then
            d.log('ROOM UI preset '..action..' skipped: active role target unavailable')
            return
        end
        local slot=selected_room_slot(manager,ui)
        room_costume_busy=true
        local okay,problem=pcall(function()
            if action=='save' then
                flush_pending_dress_states()
                local ok_cap=pcall(authority.save_preset_from_capture,target.id,target.name,slot,status)
                if not ok_cap then
                    -- Account slot may be locked on backend so original SavePreset skipped ClothesSavePreset;
                    -- drain native edits, sync live dress-state, and save authoritative current outfit into slot.
                    authority.drain_native(status)
                    local ok_st,states=pcall(suit.worn_states,target.com)
                    if ok_st and type(states)=='table' then
                        authority.commit_dress_state(target.id,target.name,states,status,
                            target.in_h and 'experiment_dress_state' or 'room_dress_state')
                    end
                    local current=assert(authority.current(target.key),'no local current outfit to save')
                    authority.save_preset_profile(target.id,target.name,slot,current)
                end
                d.log('ROOM UI -> LOCAL PRESET SAVED role='..target.key..' slot='..tostring(slot)
                    ..' mode='..(target.in_h and 'experiment' or 'standing'))
            else
                if not authority.has_slot(target.key,slot) then
                    d.log('ROOM UI -> LOCAL PRESET EMPTY role='..target.key..' slot='..tostring(slot))
                    return
                end
                local profile,rev=authority.activate_preset(target.id,target.name,slot,status)
                if target.in_h then
                    apply_experiment_profile(manager,target,profile,rev)
                else
                    load_standing_room({
                        key=target.key,role_id=target.id,role_name=target.name,
                        character=target.actor,component=target.com,room_manager=manager,
                    },profile,rev)
                end
                d.log('ROOM UI -> LOCAL PRESET LOADED role='..target.key..' slot='..tostring(slot)
                    ..' rev='..tostring(rev)..' mode='..(target.in_h and 'experiment' or 'standing'))
            end
        end)
        room_costume_busy=false
        refresh_room_costume_ui(manager,ui,true)
        defer_room(function()
            if valid(manager) and valid(ui) then refresh_room_costume_ui(manager,ui,true) end
        end)
        if not okay then
            d.log('ROOM UI preset '..action..' FAILED; saved slots kept: '..tostring(problem))
        end
    end
    -- Lane 1 + Lane 2 reconciliation tick.
    local function tick_room()
        flush_pending_dress_deltas()
        local seen_standing,seen_exp={},{}
        d.each({'A_CustomManager'},true,function(manager,_,addr)
            d.events.bind_room(manager)
            local room_ui=read(read(manager,'NewWidget'),'UI_InGame_Costume')
            if valid(room_ui) then refresh_room_costume_ui(manager,room_ui,true) end
            local custom_ui=read(manager,'CustomWidget')
            if valid(custom_ui) and (not valid(room_ui) or custom_ui:GetAddress()~=room_ui:GetAddress()) then
                refresh_room_costume_ui(manager,custom_ui,false)
            end
            local state_key=state_key_for(manager,addr)
            local vr=type(state_key)=='string'
            local performer=exact_experiment_performer(manager)
            local in_experiment=performer~=nil or read(manager,'InHMode')==true
            if in_experiment then
                seen_standing[state_key]=true
                seen_exp[state_key]=true
                if exp.phase=='entering' then return end
                local avatar=performer and suit.performer_female(manager,performer) or read(manager,'targetFemale')
                if not valid(avatar) then return end
                d.events.bind_avatar(avatar)
                d.notifications.context(manager)
                local id,name
                if performer then
                    name=suit.actor_role_name(avatar,d.overlay)
                    id=name and d.overlay.id(name)
                    local identity=tostring(read(avatar,'Character'))..'|'..tostring(name)..'|'..tostring(id)
                    if not exp.identities[identity] then
                        exp.identities[identity]=true
                        d.log('EXPERIMENT IDENTITY actor-character='..tostring(read(avatar,'Character'))
                            ..' name='..tostring(name)..' account-role-id='..tostring(id))
                    end
                else
                    name=text(read(read(manager,'CurrentSelectFemaleData'),'Name'))
                    id=name and d.overlay.id(name)
                end
                if not integer(id,0,2147483647) then name=nil end
                local com=suit.component(nil,avatar)
                if not valid(com) or read(com,'InitSuitCompleted')~=true then return end
                local participants={}
                local has_profile=false
                if performer then
                    for idx,female in ipairs(suit.performer_females(performer)) do
                        local f_name=suit.actor_role_name(female,d.overlay)
                        local f_id=f_name and d.overlay.id(f_name)
                        local f_key=f_id and authority.key_for(f_id,f_name) or nil
                        local f_rev=f_key and authority.revision(f_key) or 0
                        if f_key and authority.current(f_key) then has_profile=true end
                        participants[#participants+1]={idx=idx,actor=female,id=f_id,name=f_name,key=f_key,rev=f_rev}
                    end
                elseif name and id then
                    local key=authority.key_for(id,name)
                    local rev=authority.revision(key)
                    if authority.current(key) then has_profile=true end
                    participants[1]={idx=1,actor=avatar,id=id,name=name,key=key,rev=rev}
                end
                if not has_profile then return end
                local final_experiment=performer~=nil and exp.ready_gen>0
                if not final_experiment then
                    local panel=read(manager,'CustomWidget')
                    if valid(panel) then
                        local okay,visible=pcall(function() return panel:IsVisible() end)
                        if okay and visible then return end
                    end
                    if is_editing_wardrobe(nil,false) then return end
                end
                local parts_sig={}
                for _,p in ipairs(participants) do
                    parts_sig[#parts_sig+1]=tostring(p.id or -1)..'@'..tostring(p.actor:GetAddress())
                end
                local token='H:'..tostring(exp.entry_gen)..'|ready:'..tostring(exp.ready_gen)
                    ..'|'..table.concat(parts_sig,',')
                local current_suit=suit.suit_id(com)
                local state=experiment_states[state_key]
                -- Detect external revision advances on any participant even on the same actors.
                local rev_mismatch=false
                if state and state.token==token and state.applied and state.applied_revs then
                    for _,p in ipairs(participants) do
                        if p.key and p.rev>0 and state.applied_revs[p.key]~=p.rev then
                            rev_mismatch=true;break
                        end
                    end
                end
                if not state or state.token~=token or rev_mismatch then
                    experiment_states[state_key]={token=token,suit=current_suit,stable=1,applied_revs={}}
                    return
                end
                if state.suit~=current_suit then
                    state.suit=current_suit
                    if not state.applied then state.stable=1 end
                    return
                end
                state.stable=state.stable+1
                if state.stable<2 or state.applied or state.failed then return end
                -- Incomplete native drain is retryable; never mark state.failed permanently.
                if not authority.drain_native() then return end
                local okay,problem=pcall(function()
                    authority.publish()
                    local operation=StaticFindObject('/Script/Angelscript.A_CustomManager:OnRolePresetEquipped')
                    assert(valid(operation),'reflected room outfit callback unavailable')
                    local original_h=read(manager,'InHMode')
                    local original_performer=read(manager,'HPerformer')
                    local original_index=read(manager,'FemaleSelectIndex')
                    local force_h=performer~=nil and original_h~=true
                    local force_performer=performer~=nil and (not valid(original_performer)
                        or original_performer:GetAddress()~=performer:GetAddress())
                    local changed_h,changed_performer,changed_index=false,false,false
                    local configured,configure_problem=pcall(function()
                        if force_performer then manager.HPerformer=performer;changed_performer=true end
                        if force_h then manager.InHMode=true;changed_h=true end
                    end)
                    if not configured then
                        if changed_h then pcall(function() manager.InHMode=original_h end) end
                        if changed_performer then pcall(function() manager.HPerformer=original_performer end) end
                        error(configure_problem)
                    end
                    local called,call_problem=pcall(function()
                        exp.restoring=true
                        if performer and #participants>1 and integer(original_index,0,255) then
                            for _,p in ipairs(participants) do
                                if p.key and p.name and authority.current(p.key) then
                                    manager.FemaleSelectIndex=p.idx-1;changed_index=true
                                    d.notifications.quiet(manager,operation,p.name)
                                end
                            end
                        elseif name and id and authority.current(authority.key_for(id,name)) then
                            d.notifications.quiet(manager,operation,name)
                        end
                    end)
                    exp.restoring=false
                    local restored,restore_problem=pcall(function()
                        if changed_index then manager.FemaleSelectIndex=original_index end
                        if changed_h then manager.InHMode=original_h end
                        if changed_performer then manager.HPerformer=original_performer end
                    end)
                    if not restored then error('experiment manager context restore failed: '..tostring(restore_problem)) end
                    if not called then error(call_problem) end
                end)
                if okay then
                    state.applied=true;state.suit=suit.suit_id(com)
                    state.applied_revs={}
                    for _,p in ipairs(participants) do
                        if p.key then state.applied_revs[p.key]=authority.revision(p.key) end
                    end
                    exp.phase='active'
                    d.log('EXPERIMENT TARGET RESTORE REQUESTED local role=role-id:'..tostring(id)..'; standing outfit synced')
                else
                    state.failed=true
                    d.log('EXPERIMENT RESTORE FAILED; local file kept: '..tostring(problem))
                end
                return
            end
            -- Lane 1: Standing Room (Desktop + VR), reconciled by per-role revision.
            seen_standing[state_key]=true
            local avatar=read(manager,'PlayerAvatar')
            if not valid(avatar) or read(avatar,'bAvatarHasInitialized')~=true then
                if not vr then standing_states[state_key]=nil end
                return
            end
            d.events.bind_avatar(avatar)
            d.notifications.context(manager)
            local id=read(read(avatar,'AvatarData'),'RoleId')
            local name=integer(id,0,2147483647) and d.overlay.name(id)
            if type(name)~='string' or #name==0 then
                if not vr then standing_states[state_key]=nil end
                return
            end
            local key=authority.key_for(id,name)
            local profile=authority.current(key)
            local com=suit.component(nil,avatar)
            if not profile or not valid(com) or read(com,'InitSuitCompleted')~=true then
                if not vr then standing_states[state_key]=nil end
                return
            end
            local panel=read(manager,'CustomWidget')
            if valid(panel) then
                local okay,visible=pcall(function() return panel:IsVisible() end)
                if okay and visible then return end
            end
            if is_editing_wardrobe(nil,false) then return end
            local rev=authority.revision(key)
            local token=standing_token(key,avatar,rev)
            local current_suit=suit.suit_id(com)
            local avatar_addr=avatar:GetAddress()
            local state=standing_states[state_key]
            if not state or state.token~=token then
                -- If this exact standing avatar was ALREADY settled & applied and ONLY the
                -- authoritative outfit revision advanced (e.g. just closed wardrobe or exited
                -- experiment), apply immediately instead of waiting another 10s poll cycle!
                local fast_update=state and state.applied and state.key==key
                    and state.actor_addr==avatar_addr and state.rev~=rev
                state={key=key,rev=rev,actor_addr=avatar_addr,token=token,suit=current_suit,
                    stable=fast_update and 2 or 1}
                standing_states[state_key]=state
                if not fast_update then return end
            else
                if state.suit~=current_suit then
                    state.suit=current_suit
                    if not state.applied then state.stable=1 end
                    return
                end
                state.stable=state.stable+1
                if state.stable<2 or state.applied or state.failed then return end
            end
            -- Incomplete native drain is retryable; never mark state.failed permanently.
            if not authority.drain_native() then return end
            local okay,problem=pcall(function()
                authority.publish()
                local operation=StaticFindObject('/Script/Angelscript.A_CustomManager:OnRolePresetEquipped')
                assert(valid(operation),'reflected room outfit callback unavailable')
                d.notifications.quiet(manager,operation,name)
            end)
            if okay then
                local final_rev=authority.revision(key)
                state.applied=true;state.rev=final_rev;state.actor_addr=avatar_addr
                state.token=standing_token(key,avatar,final_rev)
                state.suit=suit.suit_id(com)
                d.log('ROOM RESTORE REQUESTED local role='..key..' rev='..tostring(final_rev))
            else
                state.failed=true
                d.log('ROOM RESTORE FAILED; local file kept: '..tostring(problem))
            end
        end)
        for _,room in pairs(d.objects.find('A_VR_RoomManager') or {}) do
            if valid(room) and not room:GetFullName():find('Default__',1,true) then
                seen_standing['vr-room:'..tostring(room:GetAddress())]=true
            end
        end
        for key in pairs(standing_states) do if not seen_standing[key] then standing_states[key]=nil end end
        for key in pairs(experiment_states) do if not seen_exp[key] then experiment_states[key]=nil end end
    end
    -- Lane 3: Dress-state changes inside Experiment or Standing Room.
    -- Drains native Equip/Color FIRST; pending runners flush synchronously before experiment exit.
    local function save_dress_state(manager,ui)
        if exp.restoring or not valid(ui) or not ui:IsVisible() then return end
        local root=read(manager,'NewWidget')
        if not valid(root) then return end
        local owned=false
        for _,field in ipairs({'UI_InGame_Costume','UI_InGame_Customize'}) do
            local child=read(root,field)
            if valid(child) and child:GetAddress()==ui:GetAddress() then owned=true end
        end
        if not owned then return end
        local performer=exp.performer or read(manager,'HPerformer')
        local world=manager:GetWorld()
        if not valid(world) then return end
        local in_h=exp.performer~=nil or read(manager,'InHMode')==true
        local actor
        if in_h then
            if not valid(performer) or read(performer,'IsMyHPerformer')~=true
                or performer:GetWorld():GetAddress()~=world:GetAddress() then return end
            actor=suit.performer_female(manager,performer)
        else
            actor=read(manager,'PlayerAvatar')
            if d.local_avatar(actor)~=true then return end
        end
        if not valid(actor) then return end
        local name=suit.actor_role_name(actor,d.overlay)
        local id=name and d.overlay.id(name)
        if not integer(id,0,2147483647) then return end
        local key=authority.key_for(id,name)
        local com=suit.component(nil,actor)
        -- Do NOT reject before draining native captures (first-time Equip may still be pending).
        if not d.storage.writable() or not valid(com) or read(com,'InitSuitCompleted')~=true then return end
        local address=actor:GetAddress()
        if pending_dress_runners[address] then return end
        local function run()
            if not pending_dress_runners[address] then return end
            pending_dress_runners[address]=nil
            local okay,problem=pcall(function()
                if not valid(actor) or not valid(com) or not valid(world)
                    or actor:GetWorld():GetAddress()~=world:GetAddress() then return end
                if in_h then
                    if not valid(performer) or read(performer,'IsMyHPerformer')~=true
                        or performer:GetWorld():GetAddress()~=world:GetAddress() then return end
                elseif d.local_avatar(actor)~=true then return end
                local actual_com=suit.component(nil,actor)
                if not valid(actual_com) or actual_com:GetAddress()~=com:GetAddress() then return end
                local states=suit.worn_states(com)
                local committed,drain_ok,_,rev=authority.commit_dress_state(id,name,states,nil,
                    in_h and 'experiment_dress_state' or 'room_dress_state')
                if not drain_ok then
                    -- Retain captured dress-state delta until native drain completes!
                    pending_dress_deltas[key]={id=id,name=name,states=states,in_h=in_h,manager=manager,actor=actor}
                    return
                end
                pending_dress_deltas[key]=nil
                if not committed then return end
                if in_h then
                    acknowledge_experiment_origin(key,rev)
                    if exp.phase=='idle' and d.on_external_change then
                        d.on_external_change('late experiment dress state committed')
                    end
                else
                    local sk=state_key_for(manager,manager:GetAddress())
                    local st=standing_states[sk]
                    if st and st.key==key and st.applied then
                        st.rev=rev;st.token=standing_token(key,actor,rev)
                    end
                end
                d.log((in_h and 'EXPERIMENT' or 'ROOM')..' CLOTHING STATE -> LOCAL CURRENT SAVED role='..key..' rev='..tostring(rev))
            end)
            if not okay then d.log('experiment state save failed; previous local profile kept: '..tostring(problem)) end
        end
        pending_dress_runners[address]=run
        local okay,problem=pcall(function()
            local function guarded_run()
                if (_G.FD_CLOTHING_RUNTIME_GEN or 0)~=runtime_gen then return end
                return run()
            end
            if type(ExecuteWithDelay)=='function' then
                ExecuteWithDelay(1,function() ExecuteInGameThread(guarded_run) end)
            else ExecuteInGameThread(guarded_run) end
        end)
        if not okay then pending_dress_runners[address]=nil;d.log('experiment state save dispatch unavailable: '..tostring(problem)) end
    end
    -- Lane 4: Legacy non-CostumeCom lobby character rebuild (revision-aware).
    local function tick_lobby()
        local seen={}
        for _,manager in pairs(d.objects.find('A_ChangeRoomManager') or {}) do
            if valid(manager) then
                local full=manager:GetFullName()
                if not full:find('Default__',1,true) and full:find('/Game/Core/Map/Title.Title',1,true) then
                    local address=manager:GetAddress();seen[address]=true
                    d.events.bind_hall(manager)
                    local displayed=read(manager,'DisplayedRole')
                    local id=read(displayed,'ID')
                    local name=text(read(displayed,'Name'))
                    local preview=read(manager,'previewCharacterManager')
                    local modern=valid(preview) and d.supports_component(preview)
                    local closed=not modern and valid(preview) and read(preview,'CharacterUIIsOpened')==false
                    if closed and integer(id,0,2147483647) and type(name)=='string' and #name>0 then
                        local key=authority.key_for(id,name)
                        local profile=authority.current(key)
                        local rev=authority.revision(key)
                        local token=key..'|'..name..'|rev:'..tostring(rev)
                        if profile and lobby_states[address]~=token then
                            lobby_states[address]=token
                            local operation=StaticFindObject('/Script/Angelscript.A_ChangeRoomManager:StartChangeCharacter_Delayed')
                            local okay,problem=pcall(function()
                                assert(valid(operation),'lobby rebuild callback unavailable')
                                assert(authority.drain_native(),'lobby rebuild guard unavailable')
                                authority.publish()
                                operation(manager)
                            end)
                            if okay then d.log('LOBBY CHARACTER REBUILD REQUESTED role='..key..' rev='..tostring(rev))
                            else lobby_states[address]=nil;d.log('LOBBY CHARACTER REBUILD FAILED; local file kept: '..tostring(problem)) end
                        end
                    end
                end
            end
        end
        for address in pairs(lobby_states) do if not seen[address] then lobby_states[address]=nil end end
    end
    local function on_lifecycle(reason,token)
        if reason=='local H action entered' then
            exp.phase='entering'
            exp.entry_gen=exp.entry_gen+1
            exp.ready_gen=0
            exp.performer=nil
            experiment_states={}
            return true
        elseif reason=='local H performer playing' then
            exp.phase='ready'
            exp.ready_gen=exp.ready_gen+1
            exp.performer=token
            return true
        elseif reason=='local H action exited' then
            -- Flush any deferred dress-state captures BEFORE tearing down experiment performer!
            flush_pending_dress_states()
            authority.drain_native()
            exp.phase='idle'
            exp.ready_gen=0
            exp.performer=nil
            experiment_states={}
            if standing_needs_reconcile() then
                d.log('STANDING SYNC queued: authority revision ahead of standing avatar')
                return true
            end
            return false
        elseif reason=='H female changed' then
            if exp.phase~='idle' then
                flush_pending_dress_states()
                authority.drain_native()
                if exp.phase=='active' and valid(exp.performer) then
                    exp.ready_gen=exp.ready_gen+1
                end
            end
            return true
        elseif reason=='H female selected' then
            if exp.phase~='idle' then
                flush_pending_dress_states()
                authority.drain_native()
            end
            -- Clicking preset slots in UI_InGame_Costume also broadcasts EventChangeRoomPresetSlot
            -- with unchanged FemaleSelectIndex. Never bump ready_gen once active or replay old outfit!
            return exp.phase~='active'
        elseif reason=='map loaded' then
            pending_dress_runners={}
            pending_dress_deltas={}
            exp.phase='idle'
            exp.entry_gen=0
            exp.ready_gen=0
            exp.performer=nil
            standing_states={}
            experiment_states={}
            lobby_states={}
            return true
        end
        return true
    end
    local function is_idle()
        if next(pending_dress_runners)~=nil or next(pending_dress_deltas)~=nil then return false end
        if next(room_equip_drain_pending)~=nil or room_costume_busy then return false end
        if exp.phase=='entering' or exp.phase=='ready' then return false end
        for _,st in pairs(standing_states) do
            if not st.applied and not st.failed then return false end
        end
        for _,st in pairs(experiment_states) do
            if not st.applied and not st.failed then return false end
        end
        return true
    end
    return {
        load_standing_room=load_standing_room,
        on_avatar_event=on_avatar_event,
        save_dress_state=save_dress_state,
        on_room_costume=on_room_costume,
        on_lifecycle=on_lifecycle,
        acknowledge_experiment_origin=acknowledge_experiment_origin,
        standing_matches_revision=standing_matches_revision,
        in_experiment=function() return exp.phase~='idle' end,
        is_idle=is_idle,
        tick=function()
            tick_room()
            tick_lobby()
        end,
    }
end
return M
