-- Candidate: put the original tracked hands/aims in the calibrated eye origin.
-- KeepRelative preserves current XR tracking-local pose. No pose samples or writes.
local M={}
local dual_names={'L_MC_Hand','R_MC_Hand','L_MC_Aim','R_MC_Aim'}
local selected_names={Left={'L_MC_Hand','L_MC_Aim'},Right={'R_MC_Hand','R_MC_Aim'}}
local function valid(o)
    local ok,value=pcall(function() return o~=nil and o:IsValid() end)
    return ok and value==true
end
local function same(a,b)
    if not valid(a) or not valid(b) then return false end
    local ok,value=pcall(function() return a:GetAddress()==b:GetAddress() end)
    return ok and value
end
local function relative_flags(component)
    return component.bAbsoluteLocation==false and component.bAbsoluteRotation==false and component.bAbsoluteScale==false
end
local function no_socket(component)
    return component:GetAttachSocketName():ToString()=='None'
end
local function none_name()
    -- UE4SS exposes FName as a callable usertype table on this runtime.
    -- Validate the actual constructed name; never pass a fallback string.
    local okay,name=pcall(function()
        local value=FName('None')
        assert(value~=nil and value:ToString()=='None','FName constructor did not return None')
        return value
    end)
    assert(okay,'FName None constructor unavailable: '..tostring(name))
    return name
end
function M.open(config,log)
    log=log or function() end
    local state,last_message
    local options=config.controls or {}
    local function selection()
        local single=config.singlehand
        if single==nil then return dual_names,'dual' end
        assert(type(single)=='table','invalid single-hand tracking configuration')
        if single.enabled~=true then return dual_names,'dual' end
        local hand=single.hand
        if hand==nil then hand='Right' end
        assert(hand=='Right' or hand=='Left','invalid selected tracking hand')
        return selected_names[hand],hand
    end
    local function report(message)
        if message~=last_message then last_message=message;log('TRACKING: '..message) end
    end
    local function compatible(s,entry)
        return valid(s.pawn) and valid(s.scene) and valid(s.world) and valid(entry.component) and valid(entry.parent)
            and same(s.pawn:GetWorld(),s.world) and same(s.scene:GetOwner(),s.pawn)
            and same(entry.component:GetOwner(),s.pawn) and same(entry.parent:GetOwner(),s.pawn)
            and relative_flags(entry.component) and no_socket(entry.component)
    end
    local function attach(component,parent)
        local result=component:K2_AttachToComponent(parent,none_name(),0,0,0,false)
        assert(result==true and same(component:GetAttachParent(),parent) and no_socket(component),'attachment did not retain the requested parent/socket')
    end
    local function restore(s,reason,next_ctx)
        if not s then return end
        if next_ctx then
            local readable,current_world=pcall(function()
                if not valid(next_ctx.pawn) then return nil end
                return next_ctx.pawn:GetWorld()
            end)
            if not readable or not same(current_world,s.world) then
                report(reason..': unavailable or different-world tracking references discarded');return
            end
        end
        local restored,skipped=0,0
        for i=#s.entries,1,-1 do
            local entry=s.entries[i]
            local okay,problem=pcall(function()
                if not compatible(s,entry) or not same(entry.component:GetAttachParent(),s.scene) then return false end
                attach(entry.component,entry.parent);return true
            end)
            if okay and problem==true then restored=restored+1 else skipped=skipped+1 end
        end
        report(string.format('%s: restored=%d skipped=%d; latest tracking-local pose retained',reason,restored,skipped))
    end
    local function start(ctx,names,selected)
        assert(type(StaticFindObject)=='function','reflection API unavailable')
        none_name() -- Preflight before any attachment; attach constructs afresh.
        local function_object=StaticFindObject('/Script/Engine.SceneComponent:K2_AttachToComponent')
        assert(valid(function_object),'K2_AttachToComponent reflection contract unavailable')
        assert(valid(StaticFindObject('/Script/Engine.SceneComponent:GetAttachSocketName')),'GetAttachSocketName reflection contract unavailable')
        assert(valid(ctx.pawn) and valid(ctx.scene),'original VR pawn/Scene unavailable')
        local world=ctx.pawn:GetWorld()
        local parent=ctx.scene:GetAttachParent()
        assert(valid(world) and valid(parent) and same(ctx.scene:GetOwner(),ctx.pawn) and same(parent:GetOwner(),ctx.pawn),'Scene owner/parent contract mismatch')
        assert(relative_flags(ctx.scene) and no_socket(ctx.scene),'Scene absolute transform flags/socket are unsupported')
        local entries,addresses={},{}
        -- Check only the required originals before mutation. Single-hand mode
        -- never reads the other controller, even when it is absent or stale.
        for _,name in ipairs(names) do
            local component=ctx.pawn[name]
            assert(valid(component) and same(component:GetOwner(),ctx.pawn),'original '..name..' unavailable or owned by another pawn')
            assert(relative_flags(component) and no_socket(component) and same(component:GetAttachParent(),parent),'original '..name..' tracking parent/socket/flags mismatch')
            local address=component:GetAddress()
            assert(not addresses[address],'original tracking component identities overlap')
            addresses[address]=true
            entries[#entries+1]={name=name,component=component,parent=parent}
        end
        state={key=ctx.key,pawn=ctx.pawn,scene=ctx.scene,world=world,entries=entries,
            selection=selected,blocked=false}
        local okay,problem=pcall(function()
            for _,entry in ipairs(entries) do
                assert(compatible(state,entry) and same(entry.component:GetAttachParent(),entry.parent),'tracking binding changed before attachment')
                attach(entry.component,ctx.scene)
            end
            for _,entry in ipairs(entries) do assert(same(entry.component:GetAttachParent(),ctx.scene),'tracking attachment transaction is incomplete') end
        end)
        if not okay then
            state.blocked=true
            restore(state,'ROLLBACK')
            report('attachment failed; this POV binding waits until exit: '..tostring(problem));return
        end
        report(string.format('original %d tracked hand/aim components (%s) share calibrated Scene; headset result unverified',#entries,selected))
    end
    return {
        ready=function(ctx)
            -- Read-only gate for menu/movement: all original tracked components
            -- must still share the calibrated eye origin in this exact binding.
            local okay,result=pcall(function()
                local names,selected=selection()
                if not state or state.blocked or not ctx or options.tracking_reparent~=true
                    or not ctx.in_pov or ctx.calibrated~=true or ctx.key~=state.key
                    or not same(ctx.pawn,state.pawn) or not same(ctx.scene,state.scene)
                    or state.selection~=selected or not relative_flags(state.scene) or not no_socket(state.scene)
                    or #state.entries~=#names then return false end
                for i,entry in ipairs(state.entries) do
                    if entry.name~=names[i] or not compatible(state,entry) or not same(state.pawn[entry.name],entry.component)
                        or not same(entry.component:GetAttachParent(),state.scene) then return false end
                end
                return true
            end)
            return okay and result==true
        end,
        reset=function(ctx)
            -- Cleanup requires fresh proof of the active world. Without it,
            -- old still-valid UObject references must not be mutated after travel.
            if ctx then restore(state,'RESET',ctx)
            elseif state then report('RESET: no current-world observation; tracking references discarded') end
            state=nil
        end,
        discard=function()
            -- Map-travel hooks use this path; intentionally no old-world calls.
            state=nil
        end,
        tick=function(ctx)
            local readable,names,selected=pcall(selection)
            if not readable then report('WAIT: '..tostring(names));return end
            if state and ctx and (ctx.key~=state.key or not same(ctx.pawn,state.pawn)
                or not same(ctx.scene,state.scene) or state.selection~=selected) then
                restore(state,'REPLACEMENT',ctx);state=nil
            end
            if not ctx then return end -- Missing observation is not proof of POV exit.
            if not ctx.in_pov or options.tracking_reparent~=true then
                restore(state,'EXIT',ctx);state=nil;return
            end
            if state then return end -- No repeated pose writes or stealing external reparenting.
            if ctx.calibrated~=true then return end
            local okay,problem=pcall(start,ctx,names,selected)
            if not okay then report('WAIT: '..tostring(problem)) end
        end,
    }
end
return M
