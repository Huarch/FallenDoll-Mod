-- Local-only appearance adapter. Loaded by the same Lua state as the native guard.
-- Coordinates one authoritative per-role outfit state (outfit_state.lua) and five
-- read-only projection lanes:
--   1. New CostumeCom Lobby/Wardrobe      (component_presets.lua + lobby_materials.lua)
--   2. Legacy Desktop/VR wardrobe preview (controller.lua + context/ui_action below)
--   3. Standing Room & Experiment         (room_sync.lua Lanes 1 & 2)
--   4. In-game Dress-State adjustments    (room_sync.lua Lane 3)
--   5. Legacy Lobby & Dance               (room_sync.lua Lane 4 + dance.lua)
local M={}
function M.open(directory,json,guarded,log,publish,notifications,on_lifecycle)
notifications=notifications or dofile(directory..'notifications.lua').open(log)
local arrays=dofile(directory..'arrays.lua')
local objects=dofile(directory..'object_cache.lua').open(false,false)
local storage=dofile(directory..'storage.lua').open(directory..'../outfits.json',json,log)
local suit=dofile(directory..'suit_state.lua').open(arrays,log)
local controller
local context
local overlay=dofile(directory..'overlay.lua').open(storage,json,publish,log,directory)
local authority=dofile(directory..'outfit_state.lua').open({
    storage=storage,overlay=overlay,guarded=guarded,log=log,directory=directory,
})
-- Publish initial saved outfits once without installing a reentrant storage listener.
local function publish_local() authority.publish() end
local local_owned=dofile(directory..'owned.lua').open(log,arrays)
local local_presets=dofile(directory..'presets.lua').open(log,arrays)
local integer,text=suit.integer,suit.text
local function equivalent(a,b)
    if type(a)~=type(b) then return false end
    if type(a)=='number' then return math.abs(a-b)<0.0001 end
    if type(a)~='table' then return a==b end
    for k,v in pairs(a) do if not equivalent(v,b[k]) then return false end end
    for k in pairs(b) do if a[k]==nil then return false end end
    return true
end
local function read(o,key)
    if key=='UICostume' or key=='CheckedSlotIndex' then
        local okay,com=pcall(function() return o.CostumeCom end)
        if okay and com then
            local worked,value=pcall(function() if com:IsValid() then return com[key] end end)
            if worked and value~=nil then return value end
        end
    end
    local ok,value=pcall(function() return o[key] end)
    if ok then return value end
end
local function array(o,field,callback)
    local a=read(o,field)
    if a==nil then return end
    arrays.each(a,callback)
end
local function finite(n)
    return type(n)=='number' and n==n and n>-1e10 and n<1e10
end
local function catalog(manager)
    local available,selected,types={}, {}, {}
    array(manager,'ClothingList',function(group)
        array(group,'Clothing',function(row)
            array(row,'Inclusion',function(part)
                local good,kind=read(part,'GoodID'),read(part,'Type')
                if integer(good,1,2147483647) and integer(kind,0,18) then
                    available[good]=kind; types[kind]=true
                    if read(part,'IsPreviewing')==true then selected[kind]={good=good,type=kind,preview=true,source=part}
                    elseif read(part,'IsEquipped')==true and not (selected[kind] and selected[kind].preview) then
                        selected[kind]={good=good,type=kind,source=part}
                    end
                end
            end)
        end)
    end)
    return available,selected,types
end
local function snapshot(manager,observed,character)
    local available,selected
    if observed then available,selected=observed.available,observed.selected
    else available,selected=catalog(manager) end
    if next(available)==nil then return nil end
    local parts={}
    for kind=0,18 do
        local part=selected[kind]
        if part then
            local value={type=kind,good=part.good}
            local stat=read(part.source,'Stat')
            if integer(stat,1,2) then value.stat=stat end
            parts[#parts+1]=value
        end
    end
    local colors_by_type={}
    for _,field in ipairs({'EquippedClothesColors','PreviewClothesColors'}) do
        array(manager,field,function(row)
            local part=read(row,'ApparelPart')
            if not integer(part,0,255) then return end
            local indices,colors,roughness={}, {}, {}
            array(row,'CustomColorIndex',function(n) indices[#indices+1]=n end)
            array(row,'CustomColor',function(c)
                colors[#colors+1]={R=read(c,'R'),G=read(c,'G'),B=read(c,'B'),A=read(c,'A')}
            end)
            array(row,'CustomColorRoughness',function(n) roughness[#roughness+1]=n end)
            local values={}
            for i,index in ipairs(indices) do
                local color,gloss=colors[i],roughness[i]
                if integer(index,0,1024) and color and finite(color.R) and finite(color.G)
                    and finite(color.B) and finite(color.A) then
                    values[#values+1]={index=index,color=color,roughness=finite(gloss) and gloss or nil}
                end
            end
            colors_by_type[part]={part=part,values=values}
        end)
    end
    local colors={}
    for part=0,255 do if colors_by_type[part] then colors[#colors+1]=colors_by_type[part] end end
    local flags={}
    local com=suit.component(manager,character)
    if com then
        for _,field in ipairs({'ApplyColorToAll','ApplyGlossinessToAll','CustomClothColor'}) do
            local value=suit.flag(com,field)
            if type(value)=='boolean' then flags[field]=value end
        end
    end
    return {parts=parts,colors=colors,flags=flags}
end
local function validate(profile,available)
    if type(profile)~='table' or type(profile.parts)~='table' or #profile.parts>19
        or type(profile.colors)~='table' or #profile.colors>256 then return false end
    local seen={}
    for _,part in ipairs(profile.parts) do
        if type(part)~='table' or not integer(part.good,1,2147483647)
            or not integer(part.type,0,18) or (part.stat~=nil and not integer(part.stat,0,2))
            or available[part.good]~=part.type or seen[part.type] then return false end
        seen[part.type]=true
    end
    for _,group in ipairs(profile.colors) do
        if type(group)~='table' or not integer(group.part,0,255) or type(group.values)~='table'
            or #group.values>128 then return false end
        for _,value in ipairs(group.values) do
            if type(value)~='table' or not integer(value.index,0,1024) or type(value.color)~='table'
                or not finite(value.color.R) or not finite(value.color.G) or not finite(value.color.B)
                or not finite(value.color.A) or (value.roughness~=nil and not finite(value.roughness)) then return false end
        end
    end
    if type(profile.flags)~='table' then return false end
    for k,v in pairs(profile.flags) do
        if not ({ApplyColorToAll=true,ApplyGlossinessToAll=true,CustomClothColor=true})[k]
            or type(v)~='boolean' then return false end
    end
    return true
end
local function load_local(manager,profile)
    assert(guarded(),'native clothing guard not ready; no restore attempted')
    assert(local_owned.apply(manager,read(manager,'UICostume')),'local clothing catalogue unavailable')
    local available=catalog(manager)
    assert(validate(profile,available),'saved outfit is invalid or its clothing is unavailable; file kept')
    local operation=StaticFindObject('/Script/Angelscript.A_PreviewCharacterManager:OnRolePresetEquipped')
    assert(operation and operation:IsValid(),'public restore callback unavailable')
    local value=assert(context(manager),'restore role not ready')
    assert(type(value.role_name)=='string' and #value.role_name>0,'restore role name unavailable')
    overlay.override(value.key,profile)
    local okay,problem=pcall(function() publish_local();notifications.quiet(manager,operation,value.role_name) end)
    overlay.override(value.key,nil)
    if not okay then publish_local();error(problem) end
    local actual=snapshot(manager,nil,value.character)
    assert(actual and equivalent(actual.parts,profile.parts),'local restore state does not match; automatic save paused')
    for name,expected in pairs(profile.flags) do
        if value.component then
            assert(actual.flags[name]==expected,'restored color flag does not match: '..name)
        end
    end
    for _,group in ipairs(profile.colors) do
        local match
        for _,observed in ipairs(actual.colors) do if observed.part==group.part then match=observed end end
        for _,value in ipairs(group.values) do
            local found
            for _,observed in ipairs(match and match.values or {}) do
                if observed.index==value.index then found=observed end
            end
            assert(found and equivalent(found.color,value.color)
                and (value.roughness==nil or equivalent(found.roughness,value.roughness)),
                'restored color does not match; automatic save paused')
        end
    end
    return actual
end
local function each(classes,actors,callback)
    local seen={}
    for _,class in ipairs(classes) do
        local found=objects.find(class)
        if found then
            for _,o in pairs(found) do
                if o and o:IsValid() then
                    local name,addr=o:GetFullName(),o:GetAddress()
                    if not seen[addr] and not name:find('Default__',1,true)
                        and (name:find('/Engine/Transient',1,true)
                            or (actors and name:find(':PersistentLevel.',1,true))) then
                        seen[addr]=true; callback(o,name,addr)
                    end
                end
            end
        end
    end
end
local managers={'A_PreviewCharacterManager','A_VR_PreviewCharacterManager'}
local function is_vr_preview_manager(manager)
    local okay,name=pcall(function() return manager:GetFullName() end)
    return okay and type(name)=='string' and name:find('A_VR_PreviewCharacterManager',1,true)~=nil
end
local function vr_selected_slot(manager,ui)
    local selected
    local plans=ui and read(ui,'Plans')
    if plans then
        array(ui,'Plans',function(plan)
            local index=read(plan,'ClientIndex')
            if read(plan,'IsChecked')==true and integer(index,0,2) then
                assert(selected==nil or selected==index,'multiple VR preset slots selected')
                selected=index
            end
        end)
    end
    if selected~=nil then return selected end
    local slot=read(manager,'CheckedSlotIndex')
    if integer(slot,0,2) then return slot end
    return 0
end
context=function(manager)
    local active=read(manager,'IsActived')
    local vr=is_vr_preview_manager(manager)
    if active==false and not vr then return nil,'manager inactive' end
    local ui=read(manager,'UICostume')
    local character=read(manager,'Character')
    if not character or not character:IsValid() then
        character=nil
        if not vr then return nil,'Character absent' end
    end
    local open=read(manager,'CharacterUIIsOpened')==true
    local role,role_name
    local world=manager:GetWorld()
    if not world or not world:IsValid() then return nil,'manager world unavailable' end
    local world_address=world:GetAddress()
    local matched=0
    if vr then
        local rooms=objects.find('A_VR_RoomManager')
        if rooms then
            for _,room in pairs(rooms) do
                if room and room:IsValid() and not room:GetFullName():find('Default__',1,true)
                    and room:GetWorld():GetAddress()==world_address then
                    local avatar=read(room,'PlayerAvatar')
                    local data=avatar and avatar:IsValid() and read(avatar,'AvatarData') or nil
                    local id=read(data,'RoleId')
                    if avatar and avatar:IsValid() and read(avatar,'bAvatarHasInitialized')==true
                        and integer(id,0,2147483647) then
                        character=avatar;role=id;matched=matched+1
                    end
                end
            end
        end
        if matched==0 then return nil,'VR operating PlayerAvatar unavailable' end
    else
        local rooms=objects.find('ChangeRoomManagerBase')
        if rooms then
            for _,room in pairs(rooms) do
                if room and room:IsValid() and not room:GetFullName():find('Default__',1,true)
                    and room:GetWorld():GetAddress()==world_address then
                    local okay,displayed=pcall(function() return room.DisplayedRole end)
                    local id=okay and displayed and read(displayed,'ID')
                    if integer(id,0,2147483647) then
                        role=id;matched=matched+1
                        role_name=text(read(displayed,'Name')) or role_name
                    end
                end
            end
        end
    end
    if matched>1 then return nil,'multiple displayed-role sources' end
    local component=suit.component(manager,character)
    if matched==0 then
        if not open or not ui or not ui:IsValid() then return nil,'native role source absent while UI closed' end
        local actor=read(ui,'Character')
        if character and (not actor or not actor:IsValid() or actor:GetAddress()~=character:GetAddress()) then
            return nil,'UI Character does not match preview actor'
        end
        role=read(ui,'CurrRole')
    elseif open and not vr then
        if not ui or not ui:IsValid() or read(ui,'CurrRole')~=role then return nil,'UI/native role mismatch' end
    end
    if not integer(role,0,2147483647) then return nil,'role ID unreadable' end
    role_name=role_name or overlay.name(role)
    local available,selected=catalog(manager)
    if not next(available) then return nil,'ClothingList empty or unreflected' end
    local ids={}
    for id,kind in pairs(available) do ids[#ids+1]=tostring(id)..':'..tostring(kind) end
    table.sort(ids)
    local slot=read(manager,'CheckedSlotIndex')
    if not integer(slot,0,100) then slot=0 end
    local key=authority.key_for(role,role_name)
    local identity=character and character:GetAddress() or ui:GetAddress()
    return {key=key,role_id=role,role_name=role_name,open=open,slot=slot,character=character,component=component,
        catalog={available=available,selected=selected},
        token=key..'|'..identity..'|'..tostring(component and component:GetAddress() or 0)
            ..'|'..tostring(open)..'|'..table.concat(ids,',')}
end
local function vr_room_context(manager)
    if not is_vr_preview_manager(manager) or read(manager,'CharacterUIIsOpened')~=true then
        return nil,'VR wardrobe closed'
    end
    local ui=read(manager,'UICostume')
    if not ui or not ui:IsValid() then return nil,'VR wardrobe UI unavailable' end
    local world=manager:GetWorld()
    if not world or not world:IsValid() then return nil,'VR wardrobe world unavailable' end
    local world_address=world:GetAddress()
    local custom,avatar
    local matched=0
    for _,candidate in pairs(objects.find('A_CustomManager') or {}) do
        if candidate and candidate:IsValid() and not candidate:GetFullName():find('Default__',1,true)
            and candidate:GetWorld():GetAddress()==world_address then
            local owner=read(candidate,'PlayerAvatar')
            if owner and owner:IsValid() and read(owner,'bAvatarHasInitialized')==true then
                custom=candidate;avatar=owner;matched=matched+1
            end
        end
    end
    if matched~=1 then return nil,matched==0 and 'VR initialized CustomManager unavailable' or 'multiple VR CustomManagers' end
    local role=read(read(avatar,'AvatarData'),'RoleId')
    if not integer(role,0,2147483647) then return nil,'VR operating role ID unreadable' end
    local role_name=overlay.name(role)
    if type(role_name)~='string' or #role_name==0 then return nil,'VR operating role name unavailable' end
    local component=suit.component(nil,avatar)
    if not component or not component:IsValid() or read(component,'InitSuitCompleted')~=true then
        return nil,'VR operating suit is not initialized'
    end
    local slot=vr_selected_slot(manager,ui)
    local key=authority.key_for(role,role_name)
    return {key=key,role_id=role,role_name=role_name,open=true,slot=slot,character=avatar,component=component,
        room_manager=custom,preview_manager=manager,ui=ui,vr_room=true,
        token=key..'|'..avatar:GetAddress()..'|'..component:GetAddress()}
end
-- Forward-declare room_sync BEFORE registering authority listeners so closures capture the local!
local ui_ready={}
local vr_action_reason
local component_presets
local lobby_materials
local room_sync
local reload_reasons={}
-- Route all legacy controller writes through outfit_state so there is strictly ONE current writer.
local controller_storage={
    get=storage.get,
    original=storage.original,
    seed_original=function(key,snap) return storage.seed_original(key,snap,true) end,
    put=function(key,snap,slot)
        local role_id=tonumber(tostring(key):match('^role%-id:(%d+)$'))
        local role_name=role_id and overlay.name(role_id) or tostring(key):match('^role:(.+)$')
        if not role_id and role_name then role_id=overlay.id(role_name) end
        -- Never substitute role ID 0 for an unresolved legacy role name!
        if role_id==nil and (type(role_name)~='string' or #role_name==0) then return false end
        if slot~=nil then
            local ok=pcall(authority.save_preset_profile,role_id,role_name,slot,snap)
            return ok
        end
        local ok=pcall(authority.commit_current,role_id,role_name,snap,'legacy_controller')
        return ok
    end,
}
controller=dofile(directory..'controller.lua').open(controller_storage,load_local,log)
authority.on_change(function(key,rev,origin)
    local cur=authority.current(key)
    if cur then controller.synchronize(key,cur) end
    if room_sync and room_sync.in_experiment()
        and (origin=='native_equip' or origin=='native_color' or origin=='experiment_dress_state') then
        room_sync.acknowledge_experiment_origin(key,rev)
    end
end)
local color_part={[0]=9,[1]=9,[2]=10,[3]=0,[4]=2,[5]=1,[6]=3,[7]=4,[8]=5,[9]=6,
    [10]=7,[11]=8,[12]=11,[13]=12,[14]=13,[15]=9,[16]=9,[17]=14,[18]=15}
local function original_preset(manager,value)
    assert(type(value.role_name)=='string' and #value.role_name>0,'original preset role identity unavailable')
    local available=catalog(manager)
    local proxies=FindAllOf('RolesSystemProxy') or {}
    local found,found_owner
    for _,proxy in pairs(proxies) do
        if proxy and proxy:IsValid() and not proxy:GetFullName():find('Default__',1,true) then
            local okay,rows=pcall(function() return proxy:GetClothesPresetPlans(value.role_name) end)
            if okay and rows then
                arrays.each(rows,function(plan)
                    if read(plan,'Index')==value.slot then
                        assert(not found,'ambiguous original preset source/slot')
                        found=plan;found_owner=rows
                    end
                end)
            end
        end
    end
    assert(found and found_owner,'no readable original or local preset in this slot')
    local profile={parts={},colors={},flags={}}
    local by_type={}
    array(found,'WornClothes',function(row)
        local id=read(row,'ID')
        assert(integer(id,1,2147483647) and available[id]~=nil,'original preset clothing unavailable')
        local kind=available[id]
        assert(not by_type[kind],'duplicate clothing part in original preset')
        local item={type=kind,good=id}
        local stat=read(row,'Stat')
        if integer(stat,1,2) then item.stat=stat end
        by_type[kind]=item
    end)
    for kind=0,18 do if by_type[kind] then profile.parts[#profile.parts+1]=by_type[kind] end end
    local native=read(found,'ClothesColors')
    assert(native,'original preset colors unavailable; refusing an incomplete restore')
    local rows=read(native,'Colors') or read(native,'ClothesColors') or native
    arrays.each(rows,function(row)
        local kind=read(row,'Type')
        local indices,colors,roughness={}, {}, {}
        array(row,'IndexArray',function(n) indices[#indices+1]=n end)
        array(row,'ColorArray',function(c)
            colors[#colors+1]={R=read(c,'R'),G=read(c,'G'),B=read(c,'B'),A=read(c,'A')}
        end)
        array(row,'RoughnessArray',function(n) roughness[#roughness+1]=n end)
        if #indices>0 then
            assert(color_part[kind]~=nil,'unsupported original color part')
            local group={part=color_part[kind],values={}}
            for i,index in ipairs(indices) do
                group.values[#group.values+1]={index=index,color=colors[i],roughness=roughness[i]}
            end
            profile.colors[#profile.colors+1]=group
        end
    end)
    for native_name,field in pairs({bApplyToAll='ApplyColorToAll',
            bApplyGlossinessToAll='ApplyGlossinessToAll',bCustomClothColor='CustomClothColor'}) do
        local flag=read(native,native_name)
        if flag==nil then flag=read(found,native_name) end
        if flag~=nil then assert(type(flag)=='boolean','original preset color flag invalid');profile.flags[field]=flag end
    end
    assert(validate(profile,available),'original preset has invalid reflected data; save kept')
    assert(storage.seed_original_preset(value.key,value.slot,profile,true),'cannot archive original preset')
    return profile
end
local gameplay_library,player_pawn_reader
local function local_avatar(avatar)
    if not avatar or not avatar:IsValid() then return false end
    local world=avatar:GetWorld()
    if not world or not world:IsValid() then return nil end
    local okay,pawn=pcall(function()
        if not gameplay_library or not gameplay_library:IsValid() then
            gameplay_library=StaticFindObject('/Script/Engine.Default__GameplayStatics')
        end
        if not player_pawn_reader or not player_pawn_reader:IsValid() then
            player_pawn_reader=StaticFindObject('/Script/Engine.GameplayStatics:GetPlayerPawn')
        end
        if not gameplay_library or not gameplay_library:IsValid()
            or not player_pawn_reader or not player_pawn_reader:IsValid() then return end
        return player_pawn_reader(gameplay_library,avatar,0)
    end)
    if okay and pawn and pawn:IsValid() then
        if pawn:GetAddress()==avatar:GetAddress() then return true end
        for _,manager in pairs(objects.find('A_CustomManager') or {}) do
            if manager and manager:IsValid() then
                local owner,target=read(manager,'PlayerAvatar'),read(manager,'targetFemale')
                local manager_world=manager:GetWorld()
                if owner and owner:IsValid() and owner:GetAddress()==pawn:GetAddress()
                    and read(manager,'InHMode')==true and target and target:IsValid()
                    and target:GetAddress()==avatar:GetAddress()
                    and manager_world and manager_world:IsValid()
                    and manager_world:GetAddress()==world:GetAddress() then return true end
            end
        end
        return false
    end
    local controlled,value=pcall(function() return avatar:IsLocallyControlled() end)
    if controlled and value==true then return true end
    local ctrl=read(avatar,'Controller')
    if controlled and value==false and ctrl and ctrl:IsValid() then return false end
    return nil
end
local function update_local_buttons(manager,value,addr,force)
    if not value.open or not storage.writable() then return end
    if not force and not ui_ready[addr] then return end
    local ui=read(manager,'UICostume')
    local_presets.apply(ui,value.slot,authority.has_slot(value.key,value.slot),true)
end
local function perform_vr_preset(value,action,status)
    if not value then return end
    vr_action_reason=nil
    local _,_,changed=authority.drain_native(status)
    if action=='auto' then
        if changed and changed[value.key] then log('VR LOCAL AUTO SAVED after clothing event role='..value.key) end
        return
    end
    if action=='save' then
        local current=authority.current(value.key)
        if not current then log('VR preset save has no local outfit role='..value.key);return end
        local ok,err=pcall(authority.save_preset_profile,value.role_id,value.role_name,value.slot,current)
        if ok then
            log('VR NATIVE UI -> LOCAL PRESET SAVED role='..value.key..' slot='..value.slot)
            notifications.context(value.room_manager)
            notifications.preset_saved(value.key..'|'..value.slot)
        else log('VR preset save failed: '..tostring(err)) end
        return
    end
    if not authority.has_slot(value.key,value.slot) then
        log('VR LOCAL PRESET not available role='..value.key..' slot='..value.slot);return
    end
    local okay,result=pcall(function()
        local profile,rev=authority.activate_preset(value.role_id,value.role_name,value.slot,status)
        return room_sync.load_standing_room(value,profile,rev)
    end)
    if not okay then log('VR NATIVE PRESET LOAD FAILED; local saves kept: '..tostring(result));return end
    controller.reset()
    log('VR NATIVE UI -> LOCAL PRESET LOADED role='..value.key..' slot='..value.slot)
    notifications.context(value.room_manager)
    notifications.preset_loaded(value.key..'|'..value.slot)
end
local function ui_action(action,ui,button)
    objects.invalidate()
    local ready,status=guarded('operation')
    if not ready then return end
    if component_presets and component_presets.action(action,ui,button,status) then return end
    each(managers,true,function(manager,_,addr)
        local page=read(manager,'UICostume')
        if not page or not page:IsValid() or page:GetAddress()~=ui:GetAddress() then return end
        local expected=read(ui,action=='load' and 'Btn_Reset' or 'Btn_Save')
        if not expected or not expected:IsValid() or expected:GetAddress()~=button:GetAddress() then return end
        local value,reason
        if is_vr_preview_manager(manager) then value,reason=vr_room_context(manager)
        else value,reason=context(manager) end
        if not value and is_vr_preview_manager(manager) and reason~=vr_action_reason then
            vr_action_reason=reason;log('VR preset button waiting: '..tostring(reason))
        end
        if not value or not value.open then return end
        if value.vr_room then perform_vr_preset(value,action,status);return end
        if action=='auto' then
            if not controller.can_save(addr,value.token) then return end
            local current=snapshot(manager,nil,value.character)
            if current then
                local ok,saved=pcall(authority.commit_current,value.role_id,value.role_name,current,'legacy_auto')
                if ok then
                    controller.capture(addr,value,saved)
                    log('LOCAL AUTO SAVED after clothing event role='..value.key)
                end
            end
            return
        end
        if action=='save' then
            if controller.save_blocked(addr,value.token) then
                log('preset save blocked after a verified restore failure; local presets kept');return
            end
            local current=snapshot(manager,nil,value.character)
            if current then
                local ok,saved=pcall(authority.save_preset_profile,value.role_id,value.role_name,value.slot,current)
                if ok then
                    controller.capture(addr,value,saved)
                    log('ORIGINAL UI -> LOCAL PRESET SAVED role='..value.key..' slot='..value.slot)
                    notifications.context(manager)
                    notifications.preset_saved(value.key..'|'..value.slot)
                    update_local_buttons(manager,value,addr,true)
                else
                    log('preset save failed: '..tostring(saved))
                end
            else
                log('preset save failed; current outfit unavailable or local storage is read-only')
            end
        else
            local fallback
            if not authority.has_slot(value.key,value.slot) then
                local okay,result=pcall(original_preset,manager,value)
                if not okay then
                    log('LOCAL PRESET not available role='..value.key..' slot='..value.slot..'; current outfit kept: '..tostring(result))
                    update_local_buttons(manager,value,addr)
                    return
                end
                fallback=result
            end
            local saved=authority.slot(value.key,value.slot) or fallback
            local okay,result=pcall(function() return load_local(manager,saved) end)
            if not okay then
                controller.block(addr,value)
                log('UI PRESET LOAD FAILED; original/local saves kept: '..tostring(result));return
            end
            local ok,err=pcall(authority.commit_current,value.role_id,value.role_name,result,'legacy_preset_load_slot_'..tostring(value.slot))
            if ok then
                controller.reset()
                log('ORIGINAL UI -> LOCAL PRESET LOADED role='..value.key..' slot='..value.slot)
                notifications.context(manager)
                notifications.preset_loaded(value.key..'|'..value.slot)
            else
                controller.block(addr,value)
                log('UI preset load not persisted; automatic overwrite paused: '..tostring(err))
            end
        end
    end)
end
local dance=dofile(directory..'dance.lua').open(log,guarded,arrays,suit.component,function(manager,role)
    if not storage.get('role-id:'..tostring(role)) then return nil,'no local current outfit role='..tostring(role) end
    if room_sync and not room_sync.standing_matches_revision(role) then
        return nil,'standing avatar waiting for latest outfit revision role='..tostring(role)
    end
    local result,count=nil,0
    local observed={}
    each({'A_CustomManager'},true,function(custom)
        local avatar=read(custom,'PlayerAvatar')
        local world=custom:GetWorld()
        local source_role=avatar and avatar:IsValid() and read(read(avatar,'AvatarData'),'RoleId')
        local owned=avatar and avatar:IsValid() and local_avatar(avatar)
        observed[#observed+1]='role='..tostring(source_role)..' owned='..tostring(owned)
        if world and world:IsValid() and world:GetAddress()==manager:GetWorld():GetAddress()
            and avatar and avatar:IsValid() and owned==true
            and source_role==role then result=avatar;count=count+1 end
    end)
    if count==1 then return result end
    return nil,'operating avatar matches='..tostring(count)..'; '..table.concat(observed,'; ')
end,function(role)
    local name=overlay.name(role)
    return authority.revision(authority.key_for(role,name))
end)
local function request_reload(reason,token)
    if reason=='local dance joined' then dance.request(token)
    elseif reason=='local dance exited' or reason=='map loaded' then dance.reset() end
    local should_wake=room_sync and room_sync.on_lifecycle(reason,token)
    if reason=='local H action exited' and not should_wake then return end
    objects.invalidate();overlay.invalidate(true)
    reload_reasons[#reload_reasons+1]=reason
    if on_lifecycle then on_lifecycle(reason) end
end
local events=dofile(directory..'events.lua').open(log,ui_action,request_reload,
    function(action,avatar) if room_sync then return room_sync.on_avatar_event(action,avatar) end end,
    function(manager,ui) if room_sync then room_sync.save_dress_state(manager,ui) end end,
    local_avatar,
    function(manager) if component_presets then component_presets.avatar_ready(manager) end end,
    function(manager,actor,effect) if lobby_materials then lobby_materials.complete(manager,actor,effect) end end,
    function(manager,ui,action) if room_sync then room_sync.on_room_costume(manager,ui,action) end end)
local runtime_gen=_G.FD_CLOTHING_RUNTIME_GEN or 0
local function defer_lobby(callback)
    local function guarded_cb()
        if (_G.FD_CLOTHING_RUNTIME_GEN or 0)~=runtime_gen then return end
        return callback()
    end
    if type(ExecuteWithDelay)=='function' then
        ExecuteWithDelay(1,function() ExecuteInGameThread(guarded_cb) end)
    else ExecuteInGameThread(guarded_cb) end
end
lobby_materials=dofile(directory..'lobby_materials.lua').open({storage=storage,equal=equivalent,
    suit_component=suit.component,log=log,defer=defer_lobby,
    bind=function(manager,actor,effect) return events.bind_lobby_materials(manager,actor,effect) end})
room_sync=dofile(directory..'room_sync.lua').open({
    suit=suit,authority=authority,objects=objects,storage=storage,overlay=overlay,guarded=guarded,
    notifications=notifications,controller=controller,presets=local_presets,arrays=arrays,
    events=events,each=each,managers=managers,is_vr_preview=is_vr_preview_manager,
    local_avatar=local_avatar,log=log,
    on_external_change=function(reason) request_reload(reason) end,
    supports_component=function(preview) return component_presets and component_presets.supports(preview) end,
})
local wardrobe_watch_armed=false
local function watch_wardrobe_close()
    if wardrobe_watch_armed or type(ExecuteWithDelay)~='function' then return end
    wardrobe_watch_armed=true
    local function poll()
        wardrobe_watch_armed=false
        if (_G.FD_CLOTHING_RUNTIME_GEN or 0)~=runtime_gen then return end
        local still_open=false
        each(managers,true,function(preview)
            if not is_vr_preview_manager(preview) and read(preview,'CharacterUIIsOpened')==true then
                still_open=true
            end
        end)
        if still_open then
            wardrobe_watch_armed=true
            pcall(ExecuteWithDelay,350,function()
                if type(ExecuteInGameThread)=='function' then ExecuteInGameThread(poll) else poll() end
            end)
        else
            -- Wardrobe just closed: wake immediately so standing room syncs in <500ms!
            if on_lifecycle then on_lifecycle('wardrobe closed') end
        end
    end
    pcall(ExecuteWithDelay,350,function()
        if type(ExecuteInGameThread)=='function' then ExecuteInGameThread(poll) else poll() end
    end)
end
component_presets=dofile(directory..'component_presets.lua').open({
    authority=authority,objects=objects,storage=storage,overlay=overlay,guarded=guarded,
    publish=publish_local,notifications=notifications,presets=local_presets,arrays=arrays,
    log=log,vr_context=vr_room_context,vr_load=room_sync.load_standing_room,
    suit_component=suit.component,suit_matches=suit.matches_profile,
    defer=defer_lobby,materials=lobby_materials,
    on_wardrobe_open=watch_wardrobe_close,
    on_wardrobe_closed=function() if on_lifecycle then on_lifecycle('wardrobe closed') end end,
})
local waiting_reported=false
local reasons={}
local next_guard_check=0
local function tick(action)
    local overlay_changed=overlay.refresh()
    local has_reload=#reload_reasons>0
    local needs_op=has_reload or action=='operation' or overlay_changed
        or wardrobe_watch_armed or (room_sync and not room_sync.is_idle())
    local mode=needs_op and 'operation' or 'cached'
    local ready,status=guarded(mode)
    if not ready then return end
    if mode=='operation' then
        authority.drain_native(status)
    end
    local observe_action=action
    if has_reload then
        controller.reload()
        log('local restore requested after '..table.concat(reload_reasons,', '))
        reload_reasons={}
        observe_action='lifecycle'
    end
    events.retry_avatars()
    local modern_count=component_presets.tick(events)
    local seen,count={},modern_count
    each(managers,true,function(manager,_,addr)
        if component_presets.supports(manager) then return end
        seen[addr]=true
        if is_vr_preview_manager(manager) then
            local ui=read(manager,'UICostume')
            ui_ready[addr]=ui and ui:IsValid() and events.bind_vr(ui) or false
            if ui_ready[addr] then
                local value=vr_room_context(manager)
                if value then
                    notifications.context(value.room_manager)
                    events.bind_avatar(value.character)
                    local_presets.apply(ui,value.slot,authority.has_slot(value.key,value.slot),false)
                end
            end
            reasons[addr]=nil;return
        end
        local okay,value,reason=pcall(context,manager)
        if not okay then reason=tostring(value);value=nil end
        if not value and reasons[addr]~=reason then
            reasons[addr]=reason
            log('context waiting '..manager:GetFullName()..': '..tostring(reason)
                ..'; IsActived='..tostring(read(manager,'IsActived'))
                ..'; CharacterUIIsOpened='..tostring(read(manager,'CharacterUIIsOpened')))
        elseif value then reasons[addr]=nil end
        if value then count=count+1 end
        local ui=read(manager,'UICostume')
        if value then notifications.context(manager);local_owned.apply(manager,ui,value.catalog.available) end
        controller.observe(addr,value,value and snapshot(manager,value.catalog,value.character),manager,observe_action)
        ui_ready[addr]=value and value.open and ui and ui:IsValid() and events.bind(ui) or false
        if value then
            update_local_buttons(manager,value,addr)
            if value.open and read(ui,'IsShowUnownedCloth')==false then
                local f=StaticFindObject('/Script/Angelscript.U_UICostume:EventBind_Button_ShowCloth_OnClicked')
                if f and f:IsValid() then f(ui) end
            end
        end
    end)
    controller.forget_missing(seen)
    room_sync.tick()
    dance.tick()
    if count==0 and not waiting_reported then
        local found=0
        for _ in pairs(seen) do found=found+1 end
        log('waiting for preview context; manager instances='..found..'; individual reasons logged above')
    end
    waiting_reported=count==0
end
return {
    tick=function(action) tick(action) end,
    invalidate=request_reload,
    discover=function() objects.invalidate() end,
    is_idle=function()
        if #reload_reasons>0 or wardrobe_watch_armed then return false end
        if room_sync and not room_sync.is_idle() then return false end
        if dance and dance.is_idle and not dance.is_idle() then return false end
        return true
    end,
    bind_state_panels=function()
        each({'A_CustomManager'},true,function(manager) events.bind_room(manager) end)
    end,
}
end
return M
