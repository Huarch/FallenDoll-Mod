-- Complete only this Mod's Alet lobby restore after the original effect ends.
-- No periodic work, actor discovery, visibility writes or outfit save writes.
local M={}
function M.open(d)
    local pending={}
    local parameters
    local operation
    local fields={[3]='SuitUpper',[4]='SuitUnderUpper',[5]='SuitLower',
        [6]='SuitUnderLower',[7]='SuitSocks',[8]='SuitShoe',
        [9]='SuitMisc1',[10]='SuitMisc2',[11]='SuitMisc3',[12]='SuitMisc4',
        [13]='SuitMisc5',[14]='SuitMisc6',[17]='SuitMisc7',[18]='SuitMisc8'}
    local function read(object,key)
        local okay,value=pcall(function()return object[key]end)
        if okay then return value end
    end
    local function valid(object)
        local okay,result=pcall(function()return object and object:IsValid()end)
        return okay and result==true
    end
    local function same(a,b)
        return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()
    end
    local function finish(state)
        local address=state.address
        if pending[address]~=state or not state.returned then return end
        if not valid(state.manager) or not valid(state.actor) or not valid(state.effect)
            or not same(read(state.manager,'Character'),state.actor)
            or not same(read(state.actor,'ChangeSuitEffect'),state.effect)
            or not d.equal(d.storage.get(state.key),state.profile) then
            pending[address]=nil;return
        end
        -- Another original transition may have started during the broadcast.
        -- Its completion can consume the same pending restore; never poll it.
        if read(state.effect,'IsPlaying')==true then return end
        pending[address]=nil
        local okay,problem=pcall(function()
            local suit=d.suit_component(state.manager,state.actor)
            if not valid(suit) then return end
            if not valid(operation) then
                operation=StaticFindObject('/Script/Engine.MeshComponent:SetScalarParameterValueOnMaterials')
                assert(valid(operation),'mesh scalar operation unavailable')
                parameters={FName('Diss_progress'),FName('Diss')}
            end
            local count=0
            local touched={}
            local function finish_mesh(field)
                if touched[field] then return end
                local mesh=read(suit,field)
                if valid(mesh) and mesh:IsVisible() and read(mesh,'bHiddenInGame')~=true then
                    touched[field]=true
                    for _,parameter in ipairs(parameters) do operation(mesh,parameter,0.0) end
                    count=count+1
                end
            end
            for _,part in ipairs(state.profile.parts) do
                -- Hidden/partial clothing states can intentionally dissolve.
                -- Only the profile's normal-wear parts receive the fade-in end.
                if (part.stat or 0)==0 then
                    if part.type==1 then
                        -- Full suits render onto SuitUpper..SuitMisc* slots depending on DataSuit.
                        for _,field in pairs(fields) do finish_mesh(field) end
                    else
                        local field=fields[part.type]
                        if field then finish_mesh(field) end
                    end
                end
            end
            d.log('ALET LOBBY local restore material finish; worn components='..count)
        end)
        if not okay then d.log('ALET LOBBY material finish skipped: '..tostring(problem)) end
    end
    local function schedule(state)
        if state.queued then return end
        state.queued=true
        d.defer(function()
            state.queued=false
            finish(state)
        end)
    end
    return {arm=function(manager,value,profile)
        if value.vr_room or value.role_name~='Alet' or not valid(value.character) then return end
        local effect=read(value.character,'ChangeSuitEffect')
        if not valid(manager) or not valid(effect) then return end
        local okay,bound=pcall(d.bind,manager,value.character,effect)
        if not okay or not bound then return end
        local state={manager=manager,actor=value.character,effect=effect,key=value.key,
            profile=profile,address=manager:GetAddress(),returned=false}
        pending[state.address]=state
        return state
    end,applied=function(state,success)
        if not state then return end
        if not success then
            if pending[state.address]==state then pending[state.address]=nil end
            return
        end
        state.returned=true
        if state.completed then schedule(state) end
    end,complete=function(manager,actor,effect)
        local state=valid(manager) and pending[manager:GetAddress()]
        if not state or not same(state.actor,actor) or not same(state.effect,effect) then return end
        state.completed=true
        if state.returned then schedule(state) end
    end}
end
return M
