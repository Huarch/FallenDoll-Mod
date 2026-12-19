-- Open the original local automatic-mode switch without changing favor or AutoMode.
local M={}
function M.open(directory,log,verify,discovery)
    local objects=discovery or dofile(directory..'object_cache.lua').open(10)
    local originals,reported,signatures={},{},{}
    local function read(object,key)
        local okay,value=pcall(function() return object[key] end)
        if okay then return value end
    end
    local function valid(object) return object and object:IsValid() end
    local function same(a,b) return valid(a) and valid(b) and a:GetAddress()==b:GetAddress() end
    local function text(value)
        if type(value)=='string' then return value end
        if value then local okay,s=pcall(function() return value:ToString() end);if okay then return s end end
    end
    local function signature(fn,param)
        if not valid(fn) then return false end
        local key=fn:GetAddress()
        if signatures[key] then return true end
        local count,matched=0,false
        fn:ForEachProperty(function(p)
            count=count+1
            if text(p:GetFName())==param and text(p:GetClass():GetFName())=='BoolProperty' then matched=true end
        end)
        if count~=1 or not matched then return false end
        signatures[key]=true;return true
    end
    local function owned(ui)
        local world=ui:GetWorld()
        if not valid(world) then return false end
        local matched=0
        for _,controller in pairs(objects.find('A_ClientHController') or {}) do
            if valid(controller) and not controller:GetFullName():find('Default__',1,true)
                and same(controller:GetWorld(),world) and same(read(controller,'HWidgetNew'),ui) then
                local performer=read(controller,'MyHPerformer')
                if valid(performer) and read(performer,'IsMyHPerformer')==true
                    and same(performer:GetWorld(),world) then matched=matched+1 end
            end
        end
        return matched==1
    end
    local function apply(ui)
        if not valid(ui) or ui:GetFullName():find('Default__',1,true) or not ui:IsVisible() or not owned(ui) then return end
        local toggle=read(ui,'toggleMode')
        local checkbox=valid(toggle) and read(toggle,'checkboxMain') or nil
        if not valid(checkbox) then return end
        local lock=read(toggle,'IsLock')
        if type(lock)~='boolean' then return end
        local enabled=checkbox:GetIsEnabled()
        if type(enabled)~='boolean' then return end
        local address=ui:GetAddress()
        if not originals[address] then
            originals[address]={ui=ui,toggle=toggle,checkbox=checkbox,enabled=enabled,lock=lock}
        end
        if lock or not enabled then
            local fn=StaticFindObject('/Script/Angelscript.U_UI_MenuH:SetAutoModeButtonEnable')
            if valid(fn) then
                assert(signature(fn,'IsEnable'),'automatic-mode UI signature unavailable')
                fn(ui,true)
            else
                -- Playtest 0.9.1+ AOT strips SetAutoModeButtonEnable from UFunction reflection.
                -- Unlock the verified native toggle and checkbox controls directly.
                local unlock_fn=StaticFindObject('/Script/Angelscript.U_UISimpleToggle:SetUnlock')
                if valid(unlock_fn) then
                    assert(signature(unlock_fn,'In_IsLock'),'automatic-mode toggle signature unavailable')
                    unlock_fn(toggle,false)
                else
                    toggle.IsLock=false
                end
                checkbox:SetIsEnabled(true)
            end
            assert(checkbox:GetIsEnabled()==true and read(toggle,'IsLock')==false,'automatic-mode original UI did not unlock')
            if not reported[address] then
                reported[address]=true
                log('LOCAL automatic-mode switch unlocked; original toggle/playback retained; real favor unchanged')
            end
        end
    end
    local function restore()
        for _,state in pairs(originals) do
            if valid(state.toggle) and valid(state.checkbox) then
                pcall(function()
                    local fn=StaticFindObject('/Script/Angelscript.U_UISimpleToggle:SetUnlock')
                    if valid(fn) then
                        if signature(fn,'In_IsLock') then fn(state.toggle,state.lock) end
                    else
                        state.toggle.IsLock=state.lock
                    end
                    state.checkbox:SetIsEnabled(state.enabled)
                end)
            end
        end
        originals={};reported={}
    end
    return {invalidate=function() objects.invalidate() end,tick=function()
        if not verify() then restore();return end
        local seen={}
        for _,kind in ipairs({'U_UI_MenuH','U_VR_UI_MenuH'}) do
            for _,ui in pairs(objects.find(kind) or {}) do
                if valid(ui) and not seen[ui:GetAddress()] then
                    seen[ui:GetAddress()]=true
                    local okay,problem=pcall(apply,ui)
                    if not okay and reported['error']~=tostring(problem) then
                        reported['error']=tostring(problem);log('LOCAL automatic-mode waiting: '..tostring(problem))
                    end
                end
            end
        end
        for address,state in pairs(originals) do
            if not valid(state.ui) then originals[address]=nil;reported[address]=nil end
        end
    end}
end
return M
