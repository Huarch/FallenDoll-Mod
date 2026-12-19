-- Shared U_AC_Suit and actor inspection helpers (Playtest 0.9.1+ DisplayState + legacy).
local M={}
function M.open(arrays,log)
    local reported_components={}
    local worn_signature
    local function read(o,key)
        local ok,value=pcall(function() return o[key] end)
        if ok then return value end
    end
    local function valid(o)
        local ok,result=pcall(function() return o and o:IsValid() end)
        return ok and result==true
    end
    local function integer(n,lo,hi)
        return type(n)=='number' and n==math.floor(n) and n>=lo and n<=hi
    end
    local function text(v)
        if type(v)=='string' then return v end
        if v then
            local ok,out=pcall(function() return v:ToString() end)
            if ok and type(out)=='string' then return out end
        end
    end
    local function array(o,field,callback)
        local a=read(o,field)
        if a==nil then return end
        arrays.each(a,callback)
    end
    local function component(manager,character)
        character=character or (manager and read(manager,'Character'))
        if not valid(character) then return nil end
        local direct=read(character,'AC_Suit')
        if valid(direct) then return direct end
        local cached=read(character,'CachedSuitCom')
        if valid(cached) then return cached end
        local ok,value=pcall(function() return character:GetSuitCom() end)
        if ok and valid(value) then return value end
        local okay,result=pcall(function()
            local class=StaticFindObject('/Script/Angelscript.U_AC_Suit')
            if not valid(class) then return nil end
            local found=character:GetComponentByClass(class)
            if valid(found) then return found end
            local matches={}
            arrays.each(character:GetComponentsByClass(class),function(com)
                if valid(com) then
                    local owner=com:GetOwner()
                    if valid(owner) and owner:GetAddress()==character:GetAddress() then
                        matches[#matches+1]=com
                    end
                end
            end)
            if #matches==1 then return matches[1] end
        end)
        if okay then return result end
        local address=character:GetAddress()
        if address and not reported_components[address] then
            reported_components[address]=true
            if log then log('component reflection unavailable; preserving clothing/color capture: '..tostring(result)) end
        end
    end
    local function display_snapshot(com)
        if not valid(com) then return nil end
        local display=read(com,'DisplayState')
        if not display then return nil end
        return read(display,'State') or display
    end
    local function suit_id(com)
        if not valid(com) then return 0 end
        local snap=display_snapshot(com)
        local id=snap and read(snap,'CurrentSuitID')
        if integer(id,0,2147483647) then return id end
        id=read(com,'CurrentSuitID')
        if integer(id,0,2147483647) then return id end
        return 0
    end
    local function flag(com,field)
        if not valid(com) then return nil end
        local colors=read(com,'DisplayClothColors')
        local value=colors and read(colors,field)
        if type(value)=='boolean' then return value end
        local display=read(com,'DisplayState')
        local dcolors=display and read(display,'ClothColors')
        value=dcolors and read(dcolors,field)
        if type(value)=='boolean' then return value end
        value=read(com,field)
        if type(value)=='boolean' then return value end
    end
    local function character(com)
        if not valid(com) then return nil end
        local snap=display_snapshot(com)
        local value=snap and read(snap,'Character')
        if integer(value,0,255) then return value end
        value=read(com,'character')
        if integer(value,0,255) then return value end
        value=read(com,'Character')
        if integer(value,0,255) then return value end
    end
    local function actor_role_name(actor,overlay)
        if not valid(actor) then return nil end
        local com=component(nil,actor)
        local value=character(com)
        if not integer(value,0,255) then value=read(read(actor,'AvatarData'),'Character') end
        if not integer(value,0,255) then value=read(actor,'Character') end
        if not integer(value,0,255) then return nil end
        return overlay.name(value)
    end
    local function is_female(actor)
        local okay,result=pcall(function()
            local class=valid(actor) and actor:GetClass()
            for _=1,32 do
                if not valid(class) then return false end
                if class:GetFullName():find('A_CharacterFemale',1,true) then return true end
                class=class:GetSuperStruct()
            end
            return false
        end)
        return okay and result==true
    end
    local function performer_females(performer)
        local females={}
        if not valid(performer) then return females end
        array(performer,'AnimInstanceList',function(actor)
            if valid(actor) and is_female(actor) then females[#females+1]=actor end
        end)
        if #females==0 then
            local direct=read(performer,'FemaleAnimInstance')
            if valid(direct) and is_female(direct) then females[1]=direct end
        end
        return females
    end
    local function performer_female(manager,performer)
        local females=performer_females(performer)
        local index=read(manager,'FemaleSelectIndex')
        if not integer(index,0,#females-1) then index=0 end
        return females[index+1]
    end
    local function worn_states(com)
        local states={}
        local ok_fn,fn=pcall(StaticFindObject,'/Script/Angelscript.U_AC_Suit:GetWornClothes')
        if ok_fn and valid(fn) then
            if worn_signature~=fn:GetAddress() then
                local count,matched=0,false
                fn:ForEachProperty(function(p)
                    count=count+1
                    if p:GetFName():ToString()=='Out_WornClothes'
                        and p:GetClass():GetFName():ToString()=='ArrayProperty' then matched=true end
                end)
                assert(count==1 and matched,'experiment worn-clothing reader signature changed')
                worn_signature=fn:GetAddress()
            end
            local rows={};fn(com,rows)
            arrays.each(rows,function(row)
                local good,kind,stat=read(row,'ID'),read(row,'Type'),read(row,'Stat')
                assert(integer(good,0,2147483647) and integer(kind,0,18)
                    and integer(stat,0,2) and not states[kind],'invalid experiment clothing state')
                states[kind]={good=good,stat=stat}
            end)
            return states
        end
        -- Playtest 0.9.1+ AOT strips U_AC_Suit:GetWornClothes; read DisplayState.State directly.
        local snap=assert(display_snapshot(com),'experiment DisplayState unavailable')
        local diy=read(snap,'DIYState')
        local dress=read(snap,'DataDressState') or read(snap,'DIYDressState')
        local special=read(snap,'Special')
        local map={
            {3,'UpperID','UpperState'},{4,'UnderUpperID','UnderUpperState'},
            {5,'LowerID','LowerState'},{6,'UnderLowerID','UnderLowerState'},
            {7,'Socks','SocksState'},{8,'ShoeID','ShoeState'},
            {9,'Misc1ID','Misc1State'},{10,'Misc2ID','Misc2State'},
            {11,'Misc3ID','Misc3State'},{12,'Misc4ID','Misc4State'},
            {13,'Misc5ID','Misc5State'},{14,'Misc6ID','Misc6State'},
            {17,'Misc7ID','Misc7State'},{18,'Misc8ID','Misc8State'},
        }
        for _,entry in ipairs(map) do
            local good=diy and read(diy,entry[2])
            local stat=dress and read(dress,entry[3])
            if integer(good,1,2147483647) and integer(stat,0,2) then
                states[entry[1]]={good=good,stat=stat}
            end
        end
        if special then
            local plug,plug_s=read(special,'AnalPlug'),read(special,'AnalPlugState')
            if integer(plug,1,2147483647) and integer(plug_s,0,2) then states[15]={good=plug,stat=plug_s} end
            local gag,gag_s=read(special,'MouthBall'),read(special,'MouthBallState')
            if integer(gag,1,2147483647) and integer(gag_s,0,2) then states[16]={good=gag,stat=gag_s} end
        end
        local current_suit=read(snap,'CurrentSuitID')
        if integer(current_suit,1,2147483647) then
            local suit_stat=dress and read(dress,'UpperState')
            states[1]={good=current_suit,stat=integer(suit_stat,0,2) and suit_stat or 0}
        end
        return states
    end
    -- Compare live U_AC_Suit DisplayState (or GetWornClothes) against a saved profile.
    -- Returns true (exact match), false (mismatch), or nil (display state unreadable).
    local function matches_profile(com,profile)
        if not valid(com) or type(profile)~='table' or type(profile.parts)~='table' then return nil end
        local ok,states=pcall(worn_states,com)
        if not ok or type(states)~='table' then return nil end
        local expected={}
        for _,part in ipairs(profile.parts) do
            if type(part)=='table' and integer(part.type,0,18) and integer(part.good,1,2147483647) then
                expected[part.type]={good=part.good,stat=integer(part.stat,1,2) and part.stat or 0}
            end
        end
        if expected[1] then
            local actual=states[1]
            if not actual or actual.good~=expected[1].good then return false end
            for _,k in ipairs({15,16}) do
                local e,a=expected[k],states[k]
                if (e and e.good or 0)~=(a and a.good or 0) then return false end
                if e and a and (e.stat or 0)~=(a.stat or 0) then return false end
            end
        else
            if states[1] and states[1].good and states[1].good>0 then return false end
            for _,k in ipairs({3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18}) do
                local e,a=expected[k],states[k]
                if (e and e.good or 0)~=(a and a.good or 0) then return false end
                if e and a and (e.stat or 0)~=(a.stat or 0) then return false end
            end
        end
        if type(profile.flags)=='table' then
            for _,name in ipairs({'ApplyColorToAll','ApplyGlossinessToAll','CustomClothColor'}) do
                if type(profile.flags[name])=='boolean' then
                    local actual_flag=flag(com,name)
                    if type(actual_flag)=='boolean' and actual_flag~=profile.flags[name] then
                        return false
                    end
                end
            end
        end
        return true
    end
    return {
        read=read,valid=valid,integer=integer,text=text,array=array,
        component=component,suit_id=suit_id,flag=flag,character=character,
        actor_role_name=actor_role_name,is_female=is_female,
        performer_females=performer_females,performer_female=performer_female,
        worn_states=worn_states,matches_profile=matches_profile,
    }
end
return M
