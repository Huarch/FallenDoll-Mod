-- One startup decision; no scans, polling or tracking queries.
local M={}
local function find(path)
    local okay,value=pcall(StaticFindObject,path)
    if okay and value then
        local valid,alive=pcall(function()return value:IsValid()end)
        if valid and alive then return value end
    end
end
function M.detect()
    local system=find('/Script/Engine.Default__KismetSystemLibrary')
    local command
    if system then
        local okay,value=pcall(function()return system:GetCommandLine()end)
        if okay then
            if type(value)=='string' then command=value
            elseif value then
                local converted,text=pcall(function()return value:ToString()end)
                if converted and type(text)=='string' then command=text end
            end
        end
    end
    local vr=false
    for token in (command or ''):lower():gmatch('%S+') do
        local argument=token:gsub('^"',''):gsub('"$','')
        if argument=='-nohmd' or argument=='-novr' then return false,'Desktop launch flag' end
        if argument=='-vr' then vr=true end
    end
    if vr then return true,'VR launch flag' end
    for _,path in ipairs({'/Script/XRBase.Default__HeadMountedDisplayFunctionLibrary',
                          '/Script/HeadMountedDisplay.Default__HeadMountedDisplayFunctionLibrary'}) do
        local xr=find(path)
        if xr then
            local okay,enabled=pcall(function()return xr:IsHeadMountedDisplayEnabled()end)
            if okay and type(enabled)=='boolean' then
                return enabled,enabled and 'native HMD enabled' or 'native HMD disabled'
            end
        end
    end
    return false,'VR startup unconfirmed; discovery and controls remain inactive'
end
return M
