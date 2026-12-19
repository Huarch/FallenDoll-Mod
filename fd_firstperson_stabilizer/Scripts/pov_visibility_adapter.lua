local native=(function()
    local src=debug.getinfo(1,'S').source
    if src:sub(1,1)=='@' then
        local dir=src:sub(2):match('^(.*[/\\])')
        if dir then return dofile(dir..'native_vr.lua') end
    end
    return dofile('fd_firstperson_stabilizer/Scripts/native_vr.lua')
end)()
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
    local function ownership_problem(ctx,manager,performer,pov)
        local pc,pawn=ctx.pc,ctx.pawn
        if ctx.in_h_mode~=true or ctx.in_dance~=false or ctx.in_pov~=true then return 'outside active local H-POV state' end
        if not exact(pc,'A_VR_RoomManager') or not exact(pawn,'A_VR_MainPawn')
            or pc:IsLocalController()~=true or not same(pc.VRPawn,pawn) or not same(pawn:GetOwner(),pc)
            or not same(pc:GetWorld(),pawn:GetWorld()) then return 'local VR owner changed' end
        -- Native POV may replace the controller ViewTarget with its selected
        -- camera actor. Require the VRPawn ViewTarget only outside POV.
        if ctx.in_pov~=true and not same(pc:GetViewTarget(),pawn) then return 'non-POV ViewTarget is not the local VRPawn' end
        if not valid(pc.customManager) or pc.customManager.InHMode~=true then return 'native room is outside H mode' end
        if not exact(manager,'A_VR_HManager') or not same(ctx.manager,manager)
            or not same(manager:GetOwner(),pc) or not same(manager:GetWorld(),pawn:GetWorld())
            or manager.IsDummy~=false then return 'native H manager ownership or Dummy state changed' end
        if not exact(performer,'A_HPerformer') or not same(manager.MyHPerformer,performer)
            or not same(performer:GetWorld(),pawn:GetWorld())
            or type(native.hide_mode(performer))~='boolean' then return 'native performer or hide setting changed' end
        if not exact(pov,'U_ClientHPovCom') or not same(manager.PovComp,pov)
            or not same(pov:GetOwner(),manager) or not same(pov:GetWorld(),pawn:GetWorld()) then return 'native POV component changed' end
        return nil
    end
    local function owns(ctx,manager,performer,pov)
        return ownership_problem(ctx,manager,performer,pov)==nil
    end
    local function participants(ctx,manager,performer,pov)
        local problem=ownership_problem(ctx,manager,performer,pov)
        assert(problem==nil,problem or 'native H visibility ownership or scope changed')
        local _,performer_members=array(performer.AnimInstanceList)
        local pov_actors=array(pov.PovAnimInstanceList)
        local index=pov.POVCurrentIndex
        assert(type(index)=='number' and index%1==0 and index>=0 and index<#pov_actors,
            'native POV participant index unsupported')
        local actor=pov_actors[index+1]
        assert(performer_members[actor:GetAddress()] and exact(actor,'A_BaseAnimCharacter')
            and same(actor:GetOwner(),performer) and same(actor:GetWorld(),ctx.pawn:GetWorld()),
            'selected POV participant is foreign or not an owned character')
        assert(type(actor.bHidden)=='boolean','native Actor hidden flag unavailable')
        return {actor}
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
            if native.hide_mode(performer)==true then
                ctx.visibility_reason='native whole-person hide mode owns visibility'
                return
            end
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
                    out[#out+1]={key=tostring(actor:GetAddress()),hidden=false,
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
                    and native.hide_mode(performer)==false and hidden==false and entry.actor.bHidden==entry.actual_hidden,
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
