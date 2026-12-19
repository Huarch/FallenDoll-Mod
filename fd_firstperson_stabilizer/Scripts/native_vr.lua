-- Public native VR component and semantic input contracts. No object scans.
local M={}
local functions,classes={},{}
local function valid(o)
    local okay,value=pcall(function()return o and o:IsValid()end)
    return okay and value==true
end
local function read(o,key)
    local okay,value=pcall(function()return o[key]end)
    if okay then return value end
end
local function same(a,b)return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end
local function class(path)
    if type(StaticFindObject)~='function' then return nil end
    local value=classes[path]
    if not valid(value)then value=StaticFindObject(path);classes[path]=value end
    return value
end
local function owned(owner,field,name)
    local value=read(owner,field)
    if not valid(value) then return nil end
    local kind=class('/Script/Angelscript.'..name)
    if valid(kind) and value:IsA(kind)
        and same(value:GetOwner(),owner) and same(value:GetWorld(),owner:GetWorld()) then return value end
end
local function number(n)return type(n)=='number' and n==n and math.abs(n)<math.huge end
local function signature(fn,expected)
    local count=0
    fn:ForEachProperty(function(p)
        count=count+1
        assert(expected[p:GetFName():ToString()]==p:GetClass():GetFName():ToString(),
            'native VR callback parameter changed')
    end)
    local wanted=0;for _ in pairs(expected)do wanted=wanted+1 end
    assert(count==wanted,'native VR callback parameter count changed')
end
function M.callback(owner,modern,legacy,legacy_owner)
    local key=owner..':'..modern
    local entry=functions[key]
    if entry and valid(entry.fn)then return entry.call end
    local fn=StaticFindObject(key)
    local call
    if valid(fn) and type(fn.ForEachProperty)=='function' then
        signature(fn,{})
        call=function(receiver)return fn(receiver)end
    else
        fn=legacy and StaticFindObject((legacy_owner or owner)..':'..legacy)
        assert(valid(fn),'native VR input callback unavailable: '..key)
        call=function(receiver)return fn(receiver,{},0,0,nil)end
    end
    functions[key]={fn=fn,call=call}
    return call
end
function M.grab_index(pawn)
    local component=owned(pawn,'Locomotion','U_VRLocomotionCom')
    if component then return read(component,'GrabIndex') end
    local value=read(pawn,'GrabIndex')
    if type(value)=='number'then return value end
end
function M.move_speed(pawn)
    local component=owned(pawn,'Locomotion','U_VRLocomotionCom')
    if component then return read(component,'MoveSpeed') end
    local value=read(pawn,'MoveSpeed')
    if number(value)then return value end
end
function M.clench(pawn,left,right)
    for _,entry in ipairs({{value=left,old='L_LowerClench',rig='L_Rig'},
        {value=right,old='R_LowerClench',rig='R_Rig'}})do
        if entry.value~=nil then
            assert(number(entry.value) and entry.value>=0 and entry.value<=1,'invalid native hand clench')
            local rig=owned(pawn,entry.rig,'U_VRHandRigCom')
            if rig then
                if entry.value==0 then
                    M.callback('/Script/Angelscript.U_VRHandRigCom','OnGripReset')(rig)
                else
                    local key='/Script/Angelscript.U_VRHandRigCom:OnGripValue'
                    local fn=functions[key] and functions[key].fn
                    if not valid(fn)then
                        fn=StaticFindObject(key);assert(valid(fn),'native grip display callback unavailable')
                        signature(fn,{X='FloatProperty',Y='FloatProperty'});functions[key]={fn=fn}
                    end
                    -- Current signed callback only consumes X for lower clench;
                    -- Y is unused. It does not change the independent trigger.
                    fn(rig,entry.value,0)
                end
            else
                assert(number(read(pawn,entry.old)),'native hand rig owner unavailable')
                pawn[entry.old]=entry.value
            end
        end
    end
end
function M.hide_mode(performer)
    local component=owned(performer,'VisibilityCom','U_HPerformerVisibilityCom')
    if component then
        local value=read(component,'IsxHideModeT')
        if type(value)=='boolean'then return value end
        return nil
    end
    local value=read(performer,'IsxHideModeT')
    if type(value)=='boolean'then return value end
end
return M
