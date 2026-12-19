-- Local mesh-contact feedback. Never changes collision, inventory or camera state.
local M={}
local classes={}
local function valid(o)
    local ok,v=pcall(function()return o~=nil and o:IsValid()end)
    return ok and v==true
end
local function same(a,b)return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end
local function exact(o,path)
    if not valid(classes[path])then classes[path]=StaticFindObject(path)end
    return valid(o) and o:IsA(classes[path])
end
local function finite(n)return type(n)=='number' and n==n and math.abs(n)<math.huge end
local function vec(v)
    assert(v and finite(v.X) and finite(v.Y) and finite(v.Z),'non-finite contact position')
    return {X=v.X,Y=v.Y,Z=v.Z}
end
local function name(v)
    if type(v)=='string'then return v end
    local ok,s=pcall(function()return v:ToString()end)
    return ok and type(s)=='string' and s or nil
end
local function values(a,limit)
    local out={}
    if type(a)=='table' and type(a.ForEach)~='function'then
        for _,v in ipairs(a)do out[#out+1]=v;assert(#out<=limit,'oversized array')end
    else
        assert(a~=nil and type(a.ForEach)=='function','unavailable reflected array')
        a:ForEach(function(_,v)out[#out+1]=v:get();assert(#out<=limit,'oversized reflected array')end)
    end
    return out
end
function M.open(config,log)
    local options=config.touch_feedback or {}
    local state,last_error
    local diagnostics={}
    local reflected={}
    local bone_parts={}
    for bone,part in pairs(options.bone_parts or {})do
        assert(type(bone)=='string' and (part==0 or part==1 or part==2),'invalid native touch bone mapping')
        local key=bone:lower()
        assert(bone_parts[key]==nil or bone_parts[key]==part,'ambiguous native touch bone mapping')
        bone_parts[key]=part
    end
    local paths={pawn='/Script/Angelscript.A_VR_MainPawn',pc='/Script/Angelscript.A_VR_RoomManager',
        female='/Script/Angelscript.A_CharacterFemale',actor='/Script/Engine.Actor',
        idle='/Script/Angelscript.U_AC_CharacterIdleManager',suit='/Script/Angelscript.U_AC_Suit',
        mesh='/Script/Engine.SkeletalMeshComponent'}
    local function report(s)if s~=last_error then last_error=s;log('TOUCH '..s)end end
    local function diagnose(kind,message,limited)
        local previous=diagnostics[kind] or {seen={}};diagnostics[kind]=previous
        if previous.message==message then return end
        if limited then
            -- CPU clock is only for log throttling; all touch timing remains
            -- the independently validated native real-time clock.
            local okay,now=pcall(function()return os.clock()end)
            if okay and finite(now) then
                if previous.at and now-previous.at<1 then return end
                previous.at=now
            elseif previous.seen[message] then return end
        end
        previous.message=message;previous.seen[message]=true
        log('TOUCH '..message)
    end
    local function find(path)
        if not valid(reflected[path])then reflected[path]=StaticFindObject(path)end
        assert(valid(reflected[path]),'reflection unavailable: '..path);return reflected[path]
    end
    local function main_body(actor)
        -- GetMainBodyPart/GetSuitCom are AngelScript helpers, not reflected
        -- UFunctions. Follow their native first two routes using exposed data.
        local world=actor:GetWorld()
        local suit=actor:GetComponentByClass(find(paths.suit))
        local function owned_mesh(mesh)
            return exact(mesh,paths.mesh) and same(mesh:GetOwner(),actor) and same(mesh:GetWorld(),world)
        end
        if valid(suit) then
            if not exact(suit,paths.suit) or not same(suit:GetOwner(),actor) or not same(suit:GetWorld(),world)then return nil end
            local mesh=suit.MainMesh
            if valid(mesh)then return owned_mesh(mesh) and mesh or nil end
        end
        local ok,parts=pcall(function()return values(actor.BodyParts,64)end)
        if ok and owned_mesh(parts[1])then return parts[1]end
        -- Never choose an arbitrary outfit mesh or infer the unpublished tag.
        return nil
    end
    local function pov_view_valid(ctx,pawn,pc)
        local view=pc:GetViewTarget()
        if same(view,pawn) then return true end
        if ctx.in_pov~=true then return false end
        local manager=ctx.manager
        if not valid(manager) or not exact(manager,'/Script/Angelscript.A_VR_HManager')
            or not same(manager:GetOwner(),pc) or not same(manager:GetWorld(),pawn:GetWorld())
            or manager.bInPOV~=true then return false end
        if same(view,manager) then return true end
        local comp=manager.PovComp
        if not valid(comp) then return false end
        local idx=comp.POVCurrentIndex
        if type(idx)~='number' or idx~=math.floor(idx) then return false end
        local ok,list=pcall(function()return values(comp.PovAnimInstanceList,32)end)
        if not ok or idx<0 or idx>=#list then return false end
        return valid(list[idx+1]) and same(view,list[idx+1])
    end
    local function authorize(ctx,hand,mc,sphere)
        local pawn,pc=ctx.pawn,ctx.pc
        -- Native VRRoom owns/views VRPawn; it does not Possess that helper.
        assert(exact(pawn,paths.pawn) and exact(pc,paths.pc) and pc:IsLocalController()==true
            and same(pc.VRPawn,pawn) and same(pawn:GetOwner(),pc)
            and same(pc:GetWorld(),pawn:GetWorld()) and pov_view_valid(ctx,pawn,pc),'local VR owner/view changed')
        assert(pawn.bVRReady==true,'native VR pawn not ready')
        assert(ctx.tracking==true,'HMD tracking unavailable')
        assert(ctx.menu_open==false,'menu open or state unknown')
        assert(ctx.ui_trigger_hover==false,'selected hand UI hover active or unknown')
        assert(ctx.menu_click_route_ready==false,'UI click route active or unknown')
        assert(ctx.grip_active~=true,'view Grip adjustment active')
        assert(ctx.singlehand_suppress_grip~=true,'selected Trigger gesture active')
        assert(pawn.bHBlending==false,'native H blend active or unknown')
        assert(valid(mc) and valid(sphere) and same(mc:GetOwner(),pawn) and same(sphere:GetOwner(),pawn)
            and same(sphere:GetAttachParent(),mc),'selected hand collision hierarchy changed')
        assert(mc:IsTracked()==true,'selected hand tracking unavailable')
        if hand=='Right'then assert(same(pawn.R_MC_Hand,mc) and same(pawn.R_CollisionSphere,sphere),'right hand replaced')
        else assert(same(pawn.L_MC_Hand,mc) and same(pawn.L_CollisionSphere,sphere),'left hand replaced')end
        assert(sphere:GetCollisionEnabled()~=0,'hand collision disabled')
    end
    local function idle_owner(idle,actor,world)
        if not exact(idle,paths.idle) or not same(idle:GetWorld(),world) or not same(idle.Character,actor)then return nil end
        local owner=idle:GetOwner()
        if not exact(owner,paths.actor) or not same(owner:GetWorld(),world)then return nil end
        return owner
    end
    local function discover_idles(world)
        if options.reactions==false then return end
        -- Both routes only inspect components that already exist. The global
        -- list also detects a second matching manager-owned component.
        local ok,problem=pcall(function()
            local idle_class=find(paths.idle)
            find('/Script/Engine.Actor:GetComponentByClass')
            local candidates={};local count=0
            for _,idle in pairs(FindAllOf('U_AC_CharacterIdleManager') or {})do
                count=count+1;assert(count<=128,'too many existing idle components')
                candidates[#candidates+1]=idle
            end
            for _,target in ipairs(state.targets)do
                local direct=target.actor:GetComponentByClass(idle_class)
                local seen,selected,owner={},nil,nil
                local function consider(idle)
                    local actual_owner=idle_owner(idle,target.actor,world)
                    if not actual_owner then return end
                    local address=idle:GetAddress();if seen[address]then return end
                    seen[address]=true
                    if selected~=nil then selected=false;owner=nil
                    else selected=idle;owner=actual_owner end
                end
                consider(direct)
                for _,idle in ipairs(candidates)do consider(idle)end
                target.idle=selected or nil;target.idle_owner=owner
            end
        end)
        if not ok then
            for _,target in ipairs(state.targets)do target.idle=nil;target.idle_owner=nil end
            report('reaction discovery unavailable: '..tostring(problem))
        end
    end
    local function prepare(ctx,hand,mc,sphere,key,now)
        if not state or state.key~=key then
            state={key=key,targets={},last_scan=-math.huge,effect=nil}
            find('/Script/Engine.PrimitiveComponent:K2_SphereOverlapComponent')
            find('/Script/Engine.SphereComponent:GetScaledSphereRadius')
            find('/Script/Engine.Actor:GetComponentByClass')
            find(paths.suit);find(paths.mesh)
        end
        if now<state.last_scan then state.targets={};state.last_scan=-math.huge end
        if now-state.last_scan<1 then return end
        state.last_scan=now;state.targets={}
        local world=ctx.pawn:GetWorld();local seen={};local count=0
        for _,actor in pairs(FindAllOf('A_CharacterFemale') or {})do
            if exact(actor,paths.female) and same(actor:GetWorld(),world) then
                count=count+1;assert(count<=16,'too many local touch targets')
                local body=main_body(actor)
                if valid(body) and same(body:GetOwner(),actor) and same(body:GetWorld(),world) then
                    local id=tostring(actor:GetAddress())
                    if not seen[id] then seen[id]=true;state.targets[#state.targets+1]={actor=actor,body=body,id=id}end
                end
            end
        end
        diagnose('targets','target scan: local female actors='..tostring(count)
            ..'; eligible body meshes='..tostring(#state.targets))
        if ctx.in_h_mode==false and ctx.in_pov~=true and ctx.in_dance~=true then
            discover_idles(world)
        end
    end
    local function part(bone)
        -- Exact native touch categories only. No substring or nearest-bone guesses.
        if type(bone)~='string' then return nil end
        local value=bone_parts[bone:lower()]
        if value==nil then return nil end
        assert(value==0 or value==1 or value==2,'invalid native touch part mapping')
        return value
    end
    local function sample(ctx,hand,mc,sphere,key,now)
        authorize(ctx,hand,mc,sphere)
        prepare(ctx,hand,mc,sphere,key,now)
        local center=vec(sphere:K2_GetComponentLocation())
        local hand_position=vec(mc:K2_GetComponentLocation())
        local radius=sphere:GetScaledSphereRadius()
        assert(finite(radius) and radius>0 and radius<=25,'unsupported hand sphere radius')
        local found
        local queried,positive,hidden,unknown,disabled,stale=0,0,0,0,0,0
        local function query_diagnostic(ambiguous)
            diagnose('query',string.format('query candidates: cached=%d queried=%d positive=%d hidden=%d hidden_unknown=%d collision_disabled=%d stale=%d ambiguous=%s',
                #state.targets,queried,positive,hidden,unknown,disabled,stale,tostring(ambiguous==true)),true)
        end
        for _,target in ipairs(state.targets)do
            local actor,body=target.actor,target.body
            local candidate=exact(actor,paths.female) and same(actor:GetWorld(),ctx.pawn:GetWorld())
                and same(main_body(actor),body) and same(body:GetOwner(),actor)
            local allowed=false
            if not candidate then stale=stale+1
            elseif actor.bHidden==true then hidden=hidden+1
            elseif actor.bHidden~=false then unknown=unknown+1
            elseif body:GetCollisionEnabled()==0 then disabled=disabled+1
            else allowed=true end
            if allowed then
                queried=queried+1
                -- UE4SS requires a Lua table for every mutable Out parameter,
                -- including FName&. BoneName comes from the returned HitResult.
                local point,normal,bone,hit={},{},{},{}
                local yes=body:K2_SphereOverlapComponent(center,radius,false,false,false,point,normal,bone,hit)
                assert(type(yes)=='boolean','mesh overlap did not return a boolean')
                if yes then
                    positive=positive+1
                    local resolved,hit_component=pcall(function()return hit.Component:Get()end)
                    assert(resolved and same(hit_component,body) and same(body:GetOwner(),actor)
                        and same(body:GetWorld(),ctx.pawn:GetWorld())
                        and same(actor:GetWorld(),ctx.pawn:GetWorld()) and same(main_body(actor),body),
                        'mesh overlap component identity unavailable or changed')
                    -- Current native overlap fills OutHit but never writes the
                    -- separate point/normal/bone outputs. A successful overlap
                    -- is contact even when its overlap response is nonblocking.
                    local bone_name=name(hit.BoneName)
                    if bone_name=='' or (bone_name and bone_name:lower()=='none')then bone_name=nil end
                    if found then query_diagnostic(true);return {contact=false,position=center,hand_position=hand_position}end
                    found={contact=true,target_key=key..':'..target.id,part=part(bone_name),
                        -- This is the query sphere center, not a skin-surface
                        -- point. Never infer a reaction bone from its proximity.
                        position=center,hand_position=hand_position,bone=bone_name,
                        actor=actor,body=body,token=state}
                end
            end
        end
        query_diagnostic(false)
        return found or {contact=false,position=center,hand_position=hand_position}
    end
    local function pulse(ctx,hand,mc,sphere,key,amplitude,duration)
        authorize(ctx,hand,mc,sphere)
        assert(state and state.key==key,'touch lifecycle changed')
        assert(finite(amplitude) and amplitude>0 and amplitude<=0.35
            and finite(duration) and duration>=0.015 and duration<=0.06,'invalid bounded haptic pulse')
        find('/Script/Engine.PlayerController:PlayHapticEffect')
        local class=find('/Script/Engine.HapticFeedbackEffect_Buffer')
        local count=math.floor(duration*320)
        assert(count>=4 and count<=19,'invalid haptic sample count')
        if not valid(state.effect) or state.effect_count~=count then
            assert(type(StaticConstructObject)=='function','transient haptic construction unavailable')
            local effect=StaticConstructObject(class,ctx.pc,0,0,0)
            assert(valid(effect),'haptic buffer construction failed')
            local samples={}
            for i=1,count do samples[i]=math.floor(255*math.sin(math.pi*(i-1)/(count-1)))end
            samples[1]=0;samples[count]=0
            effect.SampleRate=320;effect.Amplitudes=samples
            assert(effect.SampleRate==320,'haptic sampling rate readback failed')
            local actual=values(effect.Amplitudes,19)
            assert(#actual==count,'haptic buffer length readback failed')
            for i,v in ipairs(samples)do assert(actual[i]==v,'haptic amplitude readback failed')end
            state.effect=effect;state.effect_count=count;state.effect_samples=samples
        end
        assert(state.effect.SampleRate==320,'cached haptic rate changed')
        local retained=values(state.effect.Amplitudes,19)
        assert(#retained==count and retained[1]==0 and retained[count]==0,'cached haptic buffer changed')
        for i,v in ipairs(retained)do
            assert(v==state.effect_samples[i],'cached haptic amplitude changed')
        end
        -- Duration is carried by the finite native buffer. No stop callback,
        -- indefinite SetHapticsByValue, or old-world write is needed on reset.
        ctx.pc:PlayHapticEffect(state.effect,hand=='Right' and 1 or 0,amplitude,false)
        if not state.haptic_dispatched then
            state.haptic_dispatched=true
            diagnose('haptic','finite haptic dispatched: '..hand..'; headset response unverified')
        end
        return true
    end
    local function react(ctx,hand,mc,sphere,key,contact)
        authorize(ctx,hand,mc,sphere)
        if not state or state.key~=key or contact.token~=state or contact.part==nil or type(contact.bone)~='string' or ctx.in_pov==true
            or ctx.in_h_mode~=false or ctx.in_dance==true or ctx.pawn.bOperateDisabled~=false then return false end
        local actor,body=contact.actor,contact.body
        if not exact(actor,paths.female) or not same(main_body(actor),body)then return false end
        if not same(actor:GetWorld(),ctx.pawn:GetWorld()) or not same(body:GetWorld(),ctx.pawn:GetWorld())
            or actor.bHidden~=false or part(contact.bone)~=contact.part then return false end
        local current=sample(ctx,hand,mc,sphere,key,ctx.touch_time)
        if current.contact~=true or current.target_key~=contact.target_key
            or not same(current.actor,actor) or not same(current.body,body)
            or type(current.bone)~='string' or current.bone:lower()~=contact.bone:lower()
            or current.part~=contact.part then return false end
        local idle,owner
        for _,target in ipairs(state.targets)do
            if same(target.actor,actor) and same(target.body,body)then idle=target.idle;owner=target.idle_owner;break end
        end
        local world=ctx.pawn:GetWorld()
        if not same(idle_owner(idle,actor,world),owner) or idle.currentState~=1 then return false end
        -- A newly attached/replaced direct component invalidates the cached
        -- selection. Do not discover or create a replacement during reaction.
        local direct=actor:GetComponentByClass(find(paths.idle))
        if valid(direct) and same(direct.Character,actor) and not same(direct,idle)then return false end
        if same(owner,actor) and not same(direct,idle)then return false end
        -- State 1 is the conservative subset of native IsNormalIdlePlaying.
        -- It avoids the primitive bool-out marshaling ambiguity and the special
        -- Avatar state-2 exclusion. Never force a state or enable native touch.
        -- The configured exact native bone-to-part whitelist replaces the
        -- Desktop preview TouchParts gate; it never guesses a nearest bone.
        local kinds={[0]='Head',[1]='Breast',[2]='Hip'}
        local kind=kinds[contact.part];if not kind then return false end
        local fields={[0]='TouchHeadMontages',[1]='TouchBreastMontages',[2]='TouchuHipMontages'}
        local data=idle.data
        if not data or #values(data[fields[contact.part]],64)==0 then return false end
        local play_path='/Script/Angelscript.U_AC_CharacterIdleManager:PlayTouch'
        local play=reflected[play_path]
        if play==nil then
            play=StaticFindObject(play_path)
            reflected[play_path]=valid(play) and play or false
        end
        if not valid(play)then
            report('reaction entry is not reflected; contact haptics remain available')
            return false
        end
        local previous=idle.AnimType;idle.AnimType=kind
        assert(idle.AnimType==kind,'touch animation type readback failed')
        local ok,problem=pcall(function()play(idle,false)end)
        if not ok then
            if idle.currentState==1 and idle.AnimType==kind then idle.AnimType=previous end
            report('reaction call unavailable: '..tostring(problem)..'; contact haptics remain available')
            return false
        end
        if idle.currentState~=3 or not valid(idle.CurrMontage) then
            if idle.currentState==1 and idle.AnimType==kind then idle.AnimType=previous end
            return false
        end
        -- Native idle completion owns montage/prop cleanup. Do not restore
        -- its animation state, call account-affinity APIs or move its camera.
        return true
    end
    local function context(ctx)
        if not ctx then return nil end
        ctx.touch_ready=false
        if options.enabled~=true then diagnose('context','disabled by configuration',true);return ctx end
        local ok,problem=pcall(function()
            assert(config.singlehand and config.singlehand.enabled==true,'touch feedback requires selected-hand controls')
            local hand=config.singlehand.hand or 'Right';assert(hand=='Right' or hand=='Left','invalid selected hand')
            local mc,sphere
            if hand=='Right'then mc=ctx.pawn.R_MC_Hand;sphere=ctx.pawn.R_CollisionSphere
            else mc=ctx.pawn.L_MC_Hand;sphere=ctx.pawn.L_CollisionSphere end
            authorize(ctx,hand,mc,sphere)
            local library=find('/Script/Engine.Default__GameplayStatics')
            find('/Script/Engine.GameplayStatics:GetRealTimeSeconds')
            local now=library:GetRealTimeSeconds(ctx.pawn)
            assert(finite(now) and now>=0,'native touch clock unavailable')
            local key=table.concat({tostring(ctx.pawn:GetWorld():GetAddress()),tostring(ctx.pc:GetAddress()),
                tostring(ctx.pawn:GetAddress()),hand,tostring(mc:GetAddress()),tostring(sphere:GetAddress()),
                tostring(ctx.in_pov),tostring(ctx.target_key or ''),tostring(ctx.in_dance)},':')
            ctx.touch_key=key;ctx.touch_time=now;ctx.touch_ready=true
            ctx.touch_sample=function()return sample(ctx,hand,mc,sphere,key,now)end
            ctx.touch_haptic=function(a,d)return pulse(ctx,hand,mc,sphere,key,a,d)end
            ctx.touch_react=function(c)return react(ctx,hand,mc,sphere,key,c)end
        end)
        if not ok then diagnose('context','WAIT: '..tostring(problem),true)
        else diagnose('context','context ready; selected '..tostring(config.singlehand.hand or 'Right'),true)end
        return ctx
    end
    return {context=context,reset=function()state=nil;last_error=nil;diagnostics={} end,
        discard=function()state=nil;last_error=nil;diagnostics={} end}
end
return M
