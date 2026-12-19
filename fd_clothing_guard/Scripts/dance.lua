-- The signed dance initializer reads room appearance copies, not role-proxy
-- clothing overlays. Temporarily supply this local dancer's clothing to that
-- visual-only initializer, restoring the room copy before returning to UE.
local M={}
function M.open(log,guarded,arrays,component_for,source_for,revision_for)
    local pending,applied
    local function waiting(reason)
        if pending and pending.reason~=reason then
            pending.reason=reason;log('LOCAL DANCE waiting: '..reason)
        end
        return false
    end
    local diy={'UpperID','LowerID','ShoeID','Misc1ID','Misc2ID','Misc3ID',
        'Misc4ID','Socks','UnderUpperID','UnderLowerID','Misc5ID','Misc6ID'}
    local dress={'UpperState','LowerState','UnderUpperState','UnderLowerState',
        'SocksState','ShoeState','Misc1State','Misc2State','Misc3State',
        'Misc4State','Misc5State','Misc6State'}
    local flags={'ApplyColorToAll','ApplyGlossinessToAll','CustomClothColor'}
    local function valid(o) return o and o:IsValid() end
    local function same(a,b) return valid(a) and valid(b) and a:GetAddress()==b:GetAddress() end
    local function scalar(value)
        assert(type(value)=='number' and value==math.floor(value) and value>=0 and value<=2147483647,
            'dance clothing value unavailable')
        return value
    end
    local function fields(object,names)
        local out={};for _,key in ipairs(names) do out[key]=scalar(object[key]) end;return out
    end
    local function colors(rows)
        local out={}
        arrays.each(rows,function(row)
            local copy={ApparelPart=scalar(row.ApparelPart),FullStateMaterialIndex=row.FullStateMaterialIndex,
                HalfStateMaterialIndex=row.HalfStateMaterialIndex,CustomColorIndex={},CustomColor={},CustomColorRoughness={}}
            arrays.each(row.CustomColorIndex,function(n) copy.CustomColorIndex[#copy.CustomColorIndex+1]=n end)
            arrays.each(row.CustomColor,function(c) copy.CustomColor[#copy.CustomColor+1]={R=c.R,G=c.G,B=c.B,A=c.A} end)
            arrays.each(row.CustomColorRoughness,function(n) copy.CustomColorRoughness[#copy.CustomColorRoughness+1]=n end)
            out[#out+1]=copy
        end)
        return out
    end
    local function equal(a,b)
        if type(a)~=type(b) then return false end
        if type(a)~='table' then return a==b end
        for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
        for k in pairs(b) do if a[k]==nil then return false end end
        return true
    end
    local function read_setting(row)
        local out={SuitId=scalar(row.SuitId),DIYState=fields(row.DIYState,diy),
            SuitState=fields(row.SuitState,dress),Colors=colors(row.Colors)}
        for _,key in ipairs(flags) do assert(type(row[key])=='boolean');out[key]=row[key] end
        return out
    end
    local function write_setting(row,out,color_changed)
        -- Complete arrays are assigned before scalar fields. Never edit their
        -- native headers or retain a view as the rollback copy.
        if color_changed then row.Colors=out.Colors end
        row.SuitId=out.SuitId
        for _,key in ipairs(diy) do row.DIYState[key]=out.DIYState[key] end
        for _,key in ipairs(dress) do row.SuitState[key]=out.SuitState[key] end
        for _,key in ipairs(flags) do row[key]=out[key] end
    end
    local function attempt(manager)
        if not valid(manager) then return waiting('dance manager expired') end
        local system=manager.MyDanceSystem
        -- OnPlayerJoin sets MyDanceSystem only for the local player's ID;
        -- watching another dancer never establishes this relationship.
        if not valid(system) then return waiting('local dance system not assigned') end
        if not same(system:GetWorld(),manager:GetWorld()) then return waiting('dance manager/system world differs') end
        local actor=system.Character
        if not valid(actor) then return waiting('dance character not created') end
        local rev=revision_for and revision_for(system.CurrentRole) or 0
        local token=tostring(system:GetAddress())..'|'..tostring(actor:GetAddress())..'|r'..tostring(system.CurrentRole)..'|rev:'..tostring(rev)
        if applied==token then return true end
        if not guarded() then return waiting('clothing isolation not ready') end
        local source,source_reason=source_for(manager,system.CurrentRole)
        if not valid(source) then return waiting(source_reason or 'local clothing source unavailable') end
        if same(source,actor) then return waiting('source points to the dance character') end
        local component=component_for(nil,source)
        if not valid(component) then return waiting('operating avatar suit component unavailable') end
        if component.InitSuitCompleted~=true then return waiting('operating avatar suit not initialized') end
        local function read(object,key)
            local ok,v=pcall(function() return object[key] end)
            if ok then return v end
        end
        local display=read(component,'DisplayState')
        local color_holder=read(component,'DisplayClothColors')
        local comp_char=display and read(display,'Character')
        if type(comp_char)~='number' then comp_char=read(component,'Character') end
        if comp_char~=system.CurrentRole then
            return waiting('suit role='..tostring(comp_char)..' dance role='..tostring(system.CurrentRole))
        end
        local library=StaticFindObject('/Script/Engine.Default__GameplayStatics')
        local getter=StaticFindObject('/Script/Engine.GameplayStatics:GetGameState')
        local initialize=StaticFindObject('/Script/Angelscript.A_DanceSystem:OnPlayerRolesAdded')
        assert(valid(library) and valid(getter) and valid(initialize),'dance visual initializer unavailable')
        local state=getter(library,manager)
        assert(valid(state) and same(state:GetWorld(),manager:GetWorld()),'dance room copy unavailable')
        local row,count=nil,0
        arrays.each(state.RoomRolesList,function(player)
            if player.PlayerId~=system.PlayerId then return end
            arrays.each(player.Female,function(setting)
                if setting.RoleId==system.CurrentRole then row=setting;count=count+1 end
            end)
        end)
        if count~=1 then return waiting('room clothing matches='..tostring(count)..' player='..tostring(system.PlayerId)
            ..' role='..tostring(system.CurrentRole)) end
        local original=read_setting(row)
        local suit_source=display and type(read(display,'CurrentSuitID'))=='number' and display or component
        local color_source=color_holder and type(read(color_holder,'ApplyColorToAll'))=='boolean' and color_holder or component
        local color_rows=color_source==color_holder and color_holder.Current or component.CurrentSuitColorCustomData
        local current={SuitId=scalar(suit_source.CurrentSuitID),DIYState=fields(suit_source.DIYState,diy),
            SuitState=fields(suit_source.DataDressState,dress),Colors=colors(color_rows)}
        for _,key in ipairs(flags) do assert(type(color_source[key])=='boolean');current[key]=color_source[key] end
        -- No network, task, currency, ownership or favor writer is invoked.
        -- Exact signed Init -> CreateCharacter -> RefreshCharacter -> PlayFormStart
        -- is a local visual rebuild. Its room inputs are borrowed synchronously.
        local color_changed=not equal(original.Colors,current.Colors)
        local okay,problem=pcall(function()
            write_setting(row,current,color_changed)
            initialize(system)
        end)
        local restored,restore_problem=pcall(write_setting,row,original,color_changed)
        assert(restored,'dance room copy rollback failed: '..tostring(restore_problem))
        assert(equal(read_setting(row),original),'dance room copy rollback did not match')
        if not okay then error(problem) end
        assert(valid(system.Character),'dance visual rebuild has no character')
        applied=tostring(system:GetAddress())..'|'..tostring(system.Character:GetAddress())..'|r'..tostring(system.CurrentRole)..'|rev:'..tostring(rev)
        log('LOCAL DANCE OUTFIT rebuilt role-id:'..tostring(system.CurrentRole)..'; room clothing copy restored; visual verification pending')
        return true
    end
    return {request=function(manager)
        pending=valid(manager) and {manager=manager,attempts=0} or nil;applied=nil
    end,reset=function() pending=nil;applied=nil end,is_idle=function() return pending==nil end,tick=function()
        if not pending then return end
        local item=pending;item.attempts=item.attempts+1
        local okay,done=pcall(attempt,item.manager)
        if not okay then log('local dance clothing unavailable; existing local save kept: '..tostring(done)) end
        -- Existing lifecycle wakes are immediate, 1 ms, 500 ms, 1 s and 2 s.
        -- Three attempts exhausted the budget before the later ready passes.
        if not okay or done or item.attempts>=5 then
            if okay and not done then log('LOCAL DANCE deferred after five lifecycle passes: '..tostring(item.reason)) end
            pending=nil
        end
    end}
end
return M
