-- Native evidence: HPerformer.SetHideMode updates IsxHideModeT and Actor hidden.
-- VR_POV_Change independently hides its selected Actor. Correct only that layer;
-- MaleDisplay, mesh concealment, head, opacity and genital settings remain native.
local M={}
local function valid(o)local ok,v=pcall(function()return o~=nil and o:IsValid()end);return ok and v==true end
local function same(a,b)return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end
function M.open(config,log)
    config=config or {};log=log or function()end
    local classes,setter,last_reason={}
    local function find(path)
        local value=classes[path]
        if not valid(value)then value=StaticFindObject(path);classes[path]=value end
        assert(valid(value),'reflection unavailable: '..path);return value
    end
    local function exact(o,name)return valid(o) and o:IsA(find('/Script/Angelscript.'..name))end
    local function array(values)
        assert(values~=nil,'native participant array unavailable')
        local n=values:GetArrayNum()
        assert(type(n)=='number' and n%1==0 and n>=1 and n<=32,'native participant count unsupported')
        local out,seen={},{}
        values:ForEach(function(_,item)
            local actor=item:get()
            assert(valid(actor),'native participant is invalid')
            local address=actor:GetAddress()
            assert(not seen[address],'native participant identities overlap')
            seen[address]=true;out[#out+1]=actor
        end)
        assert(#out==n,'native participant array changed during observation')
        return out,seen
    end
    local function owns(ctx,manager,performer,pov)
        local pc,pawn=ctx.pc,ctx.pawn
        return ctx.in_h_mode==true and ctx.in_dance==false
            and exact(pc,'A_VR_RoomManager') and exact(pawn,'A_VR_MainPawn')
            and pc:IsLocalController()==true and same(pc.VRPawn,pawn) and same(pawn:GetOwner(),pc)
            and same(pc:GetViewTarget(),pawn) and same(pc:GetWorld(),pawn:GetWorld())
            and valid(pc.customManager) and pc.customManager.InHMode==true
            and exact(manager,'A_VR_HManager') and same(ctx.manager,manager)
            and same(manager:GetOwner(),pc) and same(manager:GetWorld(),pawn:GetWorld())
            and manager.IsDummy==false and manager.CurrAnimState==4
            and exact(performer,'A_HPerformer') and same(manager.MyHPerformer,performer)
            and same(performer:GetWorld(),pawn:GetWorld()) and performer.IsMyHPerformer==true
            and type(performer.IsxHideModeT)=='boolean'
            and exact(pov,'U_ClientHPovCom') and same(manager.PovComp,pov)
            and same(pov:GetOwner(),manager) and same(pov:GetWorld(),pawn:GetWorld())
    end
    local function participants(ctx,manager,performer,pov)
        assert(owns(ctx,manager,performer,pov),'native H visibility ownership or scope changed')
        local actors=array(performer.AnimInstanceList)
        local _,pov_members=array(pov.PovAnimInstanceList)
        local out={}
        for _,actor in ipairs(actors)do
            if pov_members[actor:GetAddress()]then
                assert(exact(actor,'A_BaseAnimCharacter') and same(actor:GetOwner(),performer)
                    and same(actor:GetWorld(),ctx.pawn:GetWorld()),'POV participant is foreign or not an owned character')
                assert(type(actor.bHidden)=='boolean','native Actor hidden flag unavailable')
                out[#out+1]=actor
            end
        end
        assert(#out>0,'no authoritative owned H POV participants')
        return out
    end
    local function context(ctx)
        if not ctx then return nil end
        ctx.visibility_ready=false;ctx.visibility_sample=nil;ctx.visibility_apply=nil;ctx.visibility_key=nil
        local options=config.pov_visibility
        if options~=nil and (type(options)~='table' or (options.enabled~=nil and type(options.enabled)~='boolean')) then
            ctx.visibility_reason='invalid configuration';return ctx
        end
        if options and options.enabled==false then ctx.visibility_reason='disabled';return ctx end
        local okay,problem=pcall(function()
            local manager=ctx.manager
            local performer=valid(manager) and manager.MyHPerformer or nil
            local pov=valid(manager) and manager.PovComp or nil
            participants(ctx,manager,performer,pov) -- Complete read-only preflight before any write.
            if not valid(setter)then setter=StaticFindObject('/Script/Engine.Actor:SetActorHiddenInGame')end
            assert(valid(setter),'native Actor visibility UFunction unavailable')
            local key=table.concat({tostring(ctx.pawn:GetWorld():GetAddress()),tostring(ctx.pc:GetAddress()),
                tostring(ctx.pawn:GetAddress()),tostring(manager:GetAddress()),tostring(performer:GetAddress()),
                tostring(pov:GetAddress())},':')
            local token={}
            ctx.visibility_key=key
            ctx.visibility_sample=function()
                local out={}
                for _,actor in ipairs(participants(ctx,manager,performer,pov))do
                    out[#out+1]={key=tostring(actor:GetAddress()),hidden=performer.IsxHideModeT,
                        actual_hidden=actor.bHidden,actor=actor,token=token}
                end
                return out
            end
            ctx.visibility_apply=function(entry,hidden)
                assert(type(entry)=='table' and entry.token==token and type(hidden)=='boolean'
                    and entry.hidden==hidden,'invalid native visibility request')
                local found=false
                for _,actor in ipairs(participants(ctx,manager,performer,pov))do
                    if same(actor,entry.actor)then found=true end
                end
                assert(found and entry.key==tostring(entry.actor:GetAddress())
                    and performer.IsxHideModeT==hidden and entry.actor.bHidden==entry.actual_hidden,
                    'native visibility setting, participant or actual state changed before write')
                assert(valid(setter),'native visibility UFunction invalidated')
                setter(entry.actor,hidden)
                assert(owns(ctx,manager,performer,pov) and valid(entry.actor)
                    and same(entry.actor:GetOwner(),performer) and entry.actor.bHidden==hidden,
                    'native visibility readback failed')
                return true
            end
            ctx.visibility_ready=true;ctx.visibility_reason=nil
        end)
        if not okay then
            ctx.visibility_reason=tostring(problem)
            if last_reason~=ctx.visibility_reason then last_reason=ctx.visibility_reason;log('POV VISIBILITY ADAPTER: '..last_reason)end
        else last_reason=nil end
        return ctx
    end
    return {context=context,discard=function()classes={};setter=nil;last_reason=nil end}
end
return M
