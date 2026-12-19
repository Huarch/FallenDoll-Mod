-- Apply the original customization widget states locally. No favor queries or writes.
local M={}
function M.open(log,directory,verify,settings_discovery)
    directory=directory or assert(debug.getinfo(1,'S').source:gsub('^@',''):match('^(.*[/\\])'))
    local objects=settings_discovery or dofile(directory..'object_cache.lua').open(2)
    -- Menus are discovered after native viewport attachment, not periodically
    -- while an unchanged settings widget remains alive. Older runtimes retain
    -- the bounded two-second fallback if neither native signal is available.
    local viewport_signals=0
    if not settings_discovery and type(RegisterHook)=='function' then
        for _,path in ipairs({'/Script/UMG.UserWidget:AddToViewport','/Script/UMG.UserWidget:AddToPlayerScreen'}) do
            local okay,pre,post=pcall(RegisterHook,path,function() end,function() objects.invalidate() end)
            if okay and pre and post then viewport_signals=viewport_signals+1 end
        end
    end
    if viewport_signals>0 then objects=dofile(directory..'object_cache.lua').open(false,1) end
    local originals,reported,reasons={},{},{}
    local refresh_pending,refresh_reported={},{}
    local apply,restore
    local waiting_for_widget=false
    local names={alet=true,erika=true,anya=true,celia=true,elizabeth=true,juzi=true,talon=true,galatea=true,yanshi=true,ada=true}
    local last_string_problem
    local function read(o,key) local ok,v=pcall(function() return o[key] end);if ok then return v end end
    local function valid(o) return o and o:IsValid() end
    local function visibility(o)
        local value=read(o,'Visibility')
        if type(value)=='number' and value==math.floor(value) and value>=0 and value<=4 then return value end
        return o:GetVisibility()
    end
    local function render_opacity(o)
        local value=read(o,'RenderOpacity')
        if type(value)=='number' and value==value and value>=0 and value<=1 then return value end
        return o:GetRenderOpacity()
    end
    local function is_visible(o)
        local value=read(o,'Visibility')
        if type(value)=='number' and value==math.floor(value) and value>=0 and value<=4 then
            return value==0 or value==3 or value==4
        end
        return o:IsVisible()
    end
    local function role_name(value)
        if type(value)=='string' then return value end
        -- UE4SS StrProperty Get returns FString userdata, not a Lua string.
        -- Accept only the explicit conversion; never tostring an object address.
        if value~=nil then
            local okay,name=pcall(function() return value:ToString() end)
            if okay and type(name)=='string' and #name>0 then return name end
            -- Never pass unconverted userdata into a native FString parameter.
            -- UE4SS reinterprets it without checking the wrapper type; a Lua
            -- pcall cannot contain the resulting native access violation.
            local problem=not okay and tostring(name) or 'empty role name conversion; native string fallback skipped'
            if last_string_problem~=problem then last_string_problem=problem;log('CUSTOMIZATION role conversion unavailable: '..problem) end
        end
    end
    local tattoos=dofile(directory..'tattoos.lua').open(log,verify,role_name,is_visible)
    local function waiting(ui,reason)
        local address=ui:GetAddress()
        if reasons[address]~=reason then
            reasons[address]=reason
            log('CUSTOMIZATION waiting '..ui:GetFullName()..': '..reason)
        end
    end
    local function remember(o)
        local address=o:GetAddress()
        if not originals[address] then originals[address]={object=o,visibility=visibility(o),opacity=render_opacity(o),lock=read(o,'IsLock'),level=read(o,'UnlockLevel')} end
    end
    local function queue_refresh(ui)
        if not valid(ui) or type(ExecuteInGameThread)~='function' then return end
        local address=ui:GetAddress()
        if refresh_pending[address] then return end
        refresh_pending[address]=true
        local function run()
            local worked,problem=pcall(function()
                if verify and not verify() then restore();return end
                if not valid(ui) then return end
                apply(ui)
                local button=read(ui,'Button_TattooVisible')
                local selector=read(ui,'WG_Selecter_TattooStyle')
                if valid(button) and visibility(button)==0 and valid(selector) and read(selector,'IsLock')==false
                    and not refresh_reported[address] then
                    refresh_reported[address]=true
                    log('LOCAL settings original event completed -> hair/tattoo controls reopened')
                end
            end)
            refresh_pending[address]=nil
            if not worked then log('CUSTOMIZATION event refresh unavailable: '..tostring(problem)) end
        end
        -- Some typed UI events broadcast before the original handler finishes
        -- rebuilding controls. Defer past that stack even on the game thread.
        local queued=pcall(function()
            if type(ExecuteWithDelay)=='function' then
                ExecuteWithDelay(1,function()
                    local okay=pcall(ExecuteInGameThread,run)
                    if not okay then refresh_pending[address]=nil end
                end)
            else ExecuteInGameThread(run) end
        end)
        if not queued then refresh_pending[address]=nil end
    end
    local refresh_events=dofile(directory..'events.lua').open(log,function() end)
    local function visible(ui,key,on)
        local o=read(ui,key);if not valid(o) then return end
        remember(o);local target=on and 0 or 3
        if visibility(o)~=target then o:SetVisibility(target) end
    end
    local function hide_tip(ui,key)
        local o=read(ui,key);if not valid(o) then return end
        remember(o)
        if visibility(o)~=2 then o:SetVisibility(2) end
    end
    local function opacity(ui,key,on)
        local o=read(ui,key);if not valid(o) then return end
        remember(o);local target=on and 1 or 0.35
        if math.abs(render_opacity(o)-target)>0.00001 then o:SetRenderOpacity(target) end
    end
    local function option(ui,key)
        local o=read(ui,key);if not valid(o) or type(read(o,'IsLock'))~='boolean' then return end
        remember(o);if o.IsLock~=false then o.IsLock=false end
        if type(read(o,'UnlockLevel'))=='number' and o.UnlockLevel~=0 then o.UnlockLevel=0 end
        local content=read(o,'CanvasPanel_1') or read(o,'Overlay_2')
        if valid(content) then remember(content);if visibility(content)~=0 then content:SetVisibility(0) end end
        local tips=read(o,'Button_Tips');if valid(tips) then remember(tips);if visibility(tips)~=2 then tips:SetVisibility(2) end end
        if math.abs(render_opacity(o)-1)>0.00001 then o:SetRenderOpacity(1) end
    end
    local function owned_settings(ui)
        -- A nested FString can be empty/unreadable while the live UI already
        -- has its original manager. Generic controls use that manager's
        -- OnSliderChange route; they do not need to choose a role themselves.
        -- Validate every subscriber and exact UI ownership, without a scan.
        local event=read(ui,'OnSliderChange')
        if not event then return false end
        local okay,bindings=pcall(function() return event:GetBindings() end)
        if not okay or type(bindings)~='table' or #bindings==0 then return false end
        local hall=read(ui,'InHall')
        if type(hall)~='boolean' then return false end
        local world=ui:GetWorld()
        if not valid(world) then return false end
        local managers={}
        for _,binding in ipairs(bindings) do
            local manager=binding.Object
            if not valid(manager) then return false end
            local callback=role_name(binding.FunctionName)
            if callback~='OnCustomChange' then return false end
            local class=manager:GetClass();local matched=false
            for _=1,32 do
                if not valid(class) then break end
                local name=role_name(class:GetFName())
                if name==(hall and 'A_PreviewCharacterManager' or 'A_CustomManager') then matched=true;break end
                class=class:GetSuperStruct()
            end
            if not matched then return false end
            local manager_world=manager:GetWorld()
            if not valid(manager_world) or manager_world:GetAddress()~=world:GetAddress() then return false end
            local owner=read(manager,hall and 'WidgetCharacter' or 'NewWidget')
            local owned=valid(owner) and read(owner,'UI_InGame_ColorSetting') or nil
            local exact_owner=valid(owned) and owned:GetAddress()==ui:GetAddress()
            -- Playtest 0.9.1+ WBP_Character_Main hosts UI_InGame_ColorSetting under
            -- a component-managed preview without populating legacy WidgetCharacter.
            local modern_hall=hall and not valid(owner) and valid(read(manager,'CostumeCom'))
                and ui:GetFullName():find('WBP_Character_',1,true)~=nil
            if not exact_owner and not modern_hall then return false end
            managers[#managers+1]=manager
        end
        return true,managers,hall
    end
    local function manager_role_name(managers,hall,world)
        for _,manager in ipairs(managers or {}) do
            local current
            if hall then
                local character=read(manager,'Character')
                local com=valid(character) and (read(character,'CachedSuitCom') or read(character,'AC_Suit'))
                if valid(com) then current=read(com,'Data') end
            else
                current=read(manager,'CurrentSelectFemaleData')
            end
            local resolved=current and role_name(read(current,'Name'))
            if resolved and #resolved>0 then return resolved end
        end
        if hall and valid(world) and type(FindAllOf)=='function' then
            local ok,halls=pcall(FindAllOf,'A_ChangeRoomManager')
            if ok and type(halls)=='table' then
                for _,room in pairs(halls) do
                    if valid(room) and not room:GetFullName():find('Default__',1,true)
                        and valid(room:GetWorld()) and room:GetWorld():GetAddress()==world:GetAddress() then
                        local displayed=read(room,'DisplayedRole')
                        local resolved=displayed and role_name(read(displayed,'Name'))
                        if resolved and #resolved>0 then return resolved end
                    end
                end
            end
        end
    end
    local enum_names_loaded=false
    local function supported_role(name)
        local key=name:lower()
        if names[key] then return true end
        if not enum_names_loaded and type(StaticFindObject)=='function' then
            enum_names_loaded=true
            for _,path in ipairs({'/Script/Paralogue.E_EnumAvatarCharacter','/Script/Angelscript.E_EnumAvatarCharacter'}) do
                local ok,enum=pcall(StaticFindObject,path)
                if ok and valid(enum) then
                    for id=0,63 do
                        local ok_n,raw=pcall(function() return enum:GetNameByValue(id) end)
                        local s=ok_n and role_name(raw)
                        s=s and s:match('([^:]+)$')
                        if not s or s=='None' or s:match('_MAX$') then break end
                        names[s:lower()]=true
                    end
                    break
                end
            end
        end
        return names[key]==true
    end
    apply=function(ui)
        if not valid(ui) then return end
        local full=ui:GetFullName()
        if full:find('Default__',1,true) or (full:find('/Game/',1,true) and full:find(':WidgetTree.',1,true))
            or not is_visible(ui) then return end
        local data=read(ui,read(ui,'InHall')==true and 'CustomData' or 'FemaleData')
        local raw=data and read(data,'Name')
        local name=role_name(raw)
        if not name or #name==0 then
            local verified,managers,hall=owned_settings(ui)
            if not verified then waiting(ui,'active role name unavailable and original settings manager not ready; value type='..type(raw));return end
            name=manager_role_name(managers,hall,ui:GetWorld())
            if name and not supported_role(name) then name=nil end
        elseif not supported_role(name) then waiting(ui,'active role is not in the supported catalogue');return end
        reasons[ui:GetAddress()]=nil
        for _,key in ipairs({'Button_HairColor','WBP_RefreshHair','Button_HighlightColor','WBP_RefreshHighlightColor','Button_NailColorCustom','Button_ToeNailColorCustom','Button_PubicHairVisible'}) do visible(ui,key,true) end
        for _,key in ipairs({'Button_HairColorTips','Button_HighlightColorTips','Button_NailColorCustomTips','Button_ToeNailColorCustomTips','Button_NaileColorTips','Button_ToeNailColorTips','Button_PubicHairVisibleTips','Button_PubicHairColorTips'}) do hide_tip(ui,key) end
        for _,key in ipairs({'Overlay_Hair','Overlay_Highlight','Overlay_NailColorCustom','Overlay_ToeNailColorCustom','Overlay_PubicHairVisible'}) do opacity(ui,key,true) end
        local pubic=read(ui,'PubicHairVisible')==true
        visible(ui,'Button_PubicHairColor',pubic);visible(ui,'WBP_RefreshPubicHair',pubic);opacity(ui,'Overlay_PubicHair',pubic)
        for _,spec in ipairs({{'FingerNailCustom','Button_NailColor','WBP_RefreshNail','WG_Slider_FingerNailMetalic','Overlay_Nail'},{'ToeNailCustom','Button_ToenailColor','WBP_RefreshToenail','WG_Slider_ToeNailMetalic','Overlay_Toenail'}}) do
            local on=read(ui,spec[1])==true
            for i=2,4 do visible(ui,spec[i],on) end
            opacity(ui,spec[5],on);opacity(ui,spec[4],on)
        end
        -- Respect role-specific slider visibility; tattoo IDs remain local.
        option(ui,'WG_Slider_BreastSize');option(ui,'WG_Selecter_PubicHair')
        local tattoo=read(ui,'TattooVisible')==true
        visible(ui,'Button_TattooVisible',true);opacity(ui,'Overlay_TattooVisible',true)
        for _,key in ipairs({'Button_TattooVisibleTips','Button_TattooColorTips','Button_TattooGlowingColorTips'}) do hide_tip(ui,key) end
        for _,key in ipairs({'Button_TattooColor','Button_TattooGlowingColor','WBP_RefreshTattooColor','WBP_RefreshTattooGlowingColor'}) do visible(ui,key,tattoo) end
        opacity(ui,'Overlay_TattooColor',tattoo);opacity(ui,'Overlay_TattooGlowingColor',tattoo)
        option(ui,'WG_Selecter_TattooStyle')
        -- Tattoo data/ID dispatch still requires a positively identified role.
        if name then tattoos.apply(ui,data,name) end
        refresh_events.bind_customization(ui,queue_refresh)
        local address=ui:GetAddress()
        local context=name or 'verified original settings manager (role name unavailable)'
        if reported[address]~=context then reported[address]=context;log('LOCAL customization controls enabled for '..context..'; account affinity unchanged') end
    end
    restore=function()
        tattoos.restore()
        for _,v in pairs(originals) do
            if valid(v.object) then pcall(function()
                v.object:SetVisibility(v.visibility);v.object:SetRenderOpacity(v.opacity)
                if v.lock~=nil then v.object.IsLock=v.lock end
                if v.level~=nil then v.object.UnlockLevel=v.level end
            end) end
        end
        originals={};reported={};reasons={};refresh_reported={};waiting_for_widget=false
    end
    return {invalidate=function() objects.invalidate() end,tick=function(ready)
        if not ready then restore();return end
        local seen={}
        for _,class in ipairs({'U_UI_InGame_ColorSetting'}) do
            local found=objects.find(class)
            if found then for _,ui in pairs(found) do
                if valid(ui) and not seen[ui:GetAddress()] then
                    seen[ui:GetAddress()]=true
                    local worked,problem=pcall(apply,ui)
                    if not worked then log('local customization UI unavailable: '..tostring(problem)) end
                end
            end end
        end
        if next(seen)==nil and not waiting_for_widget then
            log('CUSTOMIZATION waiting for an instantiated character settings widget')
        end
        waiting_for_widget=next(seen)==nil
        for address in pairs(reasons) do if not seen[address] then reasons[address]=nil end end
    end}
end
return M
