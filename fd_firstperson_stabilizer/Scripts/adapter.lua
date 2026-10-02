-- Only the local native Playtest VR pawn and its owning controller are eligible.
local M={}
local function valid(o)
    local ok,result=pcall(function() return o~=nil and o:IsValid() end)
    return ok and result==true
end
local function same(a,b) return valid(a) and valid(b) and a:GetAddress()==b:GetAddress() end
local function exact(o,path) return valid(o) and o:IsA(StaticFindObject(path)) end
local function zero_absolute(component)
    return component.bAbsoluteLocation==false and component.bAbsoluteRotation==false and component.bAbsoluteScale==false
end
local function relative(math3d,component)
    return math3d.transform({Translation=component.RelativeLocation,Rotation=math3d.from_rotator(component.RelativeRotation),Scale3D=component.RelativeScale3D})
end
local function selected(array,index)
    local n=array:GetArrayNum()
    if type(n)~='number' or n<1 or n>32 or index<0 or index>=n then return nil end
    local ordinal=0;local result
    -- Do not depend on an undocumented zero/one-based Lua TArray index.
    array:ForEach(function(_,entry)
        if ordinal==index then result=entry:get();return true end
        ordinal=ordinal+1
    end)
    return result
end
function M.open(math3d,config,log)
    local binding,room,menu,xr,last_error,menu_binding,client_instance
    local subsystem_binding
    local id_scan_allowed=false
    local paths={pawn='/Script/Angelscript.A_VR_MainPawn',manager='/Script/Angelscript.A_VR_HManager',room='/Script/Angelscript.A_VR_RoomManager',menu='/Script/Angelscript.A_VR_Actor_MainMenu'}
    local function report(message)
        if message~=last_error then last_error=message;log(message) end
    end
    local function clear() binding=nil;room=nil;menu=nil;subsystem_binding=nil;menu_binding=nil;client_instance=nil end
    local function needs_menu()
        return (config.gesture and config.gesture.enabled==true)
            or (config.pov_controls and config.pov_controls.enabled==true)
            or (config.dance_menu and config.dance_menu.enabled==true)
            or (config.grip_controls and config.grip_controls.enabled==true)
            or (config.singlehand and config.singlehand.enabled==true)
    end
    local function refresh_menu(pawn)
        if not needs_menu() then return end
        if valid(menu) and same(menu:GetWorld(),pawn:GetWorld()) then return end
        menu=nil
        for _,candidate in pairs(FindAllOf('A_VR_Actor_MainMenu') or {}) do
            if exact(candidate,paths.menu) and same(candidate:GetWorld(),pawn:GetWorld()) then
                if menu then menu=nil;return end
                menu=candidate
            end
        end
    end
    local function refresh_room(pawn)
        room=nil
        local pc=pawn:GetController()
        if exact(pc,paths.room) and same(pc:GetPawn(),pawn) then room=pc;return end
        for _,candidate in pairs(FindAllOf('A_VR_RoomManager') or {}) do
            if exact(candidate,paths.room) and same(candidate:GetWorld(),pawn:GetWorld()) then
                if room then room=nil;return end
                room=candidate
            end
        end
    end
    local function refresh_menu_binding(free_known)
        local count,candidate=0,nil
        for _,pawn in pairs(FindAllOf('A_VR_MainPawn') or {}) do
            if exact(pawn,paths.pawn) and pawn:IsLocallyControlled() then
                local pc=pawn:GetController()
                if exact(pc,paths.room) and same(pc:GetPawn(),pawn) and same(pc.VRPawn,pawn)
                    and same(pc:GetWorld(),pawn:GetWorld()) then
                    count=count+1;candidate={pawn=pawn,pc=pc,free_known=free_known==true}
                end
            end
        end
        if count==1 then menu_binding=candidate;room=candidate.pc;refresh_menu(candidate.pawn) end
    end
    local function refresh()
        id_scan_allowed=true
        if binding and valid(binding.pawn) and valid(binding.manager) and valid(binding.pc) and same(binding.pc:GetPawn(),binding.pawn) then
            menu_binding={pawn=binding.pawn,pc=binding.pc}
            if not valid(room) or not same(room:GetWorld(),binding.pawn:GetWorld()) then refresh_room(binding.pawn) end
            refresh_menu(binding.pawn)
            return
        end
        clear()
        local managers=FindAllOf('A_VR_HManager') or {}
        local count=0;local candidate
        for _,manager in pairs(managers) do
            if exact(manager,paths.manager) then
                local pc=manager:GetOwner()
                if valid(pc) then
                    local ok,pawn=pcall(function() return pc:GetPawn() end)
                    if ok and exact(pawn,paths.pawn) and pawn:IsLocallyControlled() and same(pawn:GetController(),pc) and same(manager:GetWorld(),pawn:GetWorld()) then
                        count=count+1;candidate={manager=manager,pc=pc,pawn=pawn}
                    end
                end
            end
        end
        if count==1 then binding=candidate;menu_binding={pawn=candidate.pawn,pc=candidate.pc};refresh_room(candidate.pawn);refresh_menu(candidate.pawn);report('BOUND: one local native VR manager/pawn; no Desktop cameras selected')
        else
            if needs_menu() then refresh_menu_binding(#managers==0) end
            report('WAIT: local native VR camera context count='..tostring(count))
        end
    end
    local function tracking()
        if not config.require_valid_tracking then return true end
        if not valid(xr) then
            xr=StaticFindObject('/Script/XRBase.Default__HeadMountedDisplayFunctionLibrary')
            if not valid(xr) then xr=StaticFindObject('/Script/HeadMountedDisplay.Default__HeadMountedDisplayFunctionLibrary') end
        end
        if not valid(xr) then return false end
        return xr:IsHeadMountedDisplayEnabled()==true and xr:HasValidTrackingPosition()==true
    end
    local function room_state(pawn)
        if not valid(room) or not same(room:GetWorld(),pawn:GetWorld()) then return false end
        return valid(room.customManager) and room.customManager.InHMode==true
    end
    local function observe()
        if not binding then return nil end
        local pawn,manager,pc=binding.pawn,binding.manager,binding.pc
        if not valid(pawn) or not valid(manager) or not valid(pc) or not same(pc:GetPawn(),pawn) or not same(manager:GetOwner(),pc) or not pawn:IsLocallyControlled() or not same(manager:GetWorld(),pawn:GetWorld()) then clear();return nil end
        local camera,scene=pawn.Camera,pawn.Scene
        if pawn.bVRReady~=true or not valid(camera) or not valid(scene) then return nil end
        local parent=scene:GetAttachParent()
        if not valid(parent) or not same(camera:GetAttachParent(),scene) or not same(camera:GetOwner(),pawn) or not same(scene:GetOwner(),pawn) or not same(parent:GetOwner(),pawn) then
            report('WAIT: VR Camera/Scene parent contract does not match');return nil
        end
        if not zero_absolute(scene) or not zero_absolute(camera) or camera.bLockToHmd~=true or camera.bUsePawnControlRotation~=false then
            report('WAIT: VR tracking transform flags are unsupported');return nil
        end
        local pov=manager.bInPOV
        assert(type(pov)=='boolean','bInPOV is not reflected as bool')
        local key=table.concat({tostring(pawn:GetWorld():GetAddress()),tostring(pc:GetAddress()),tostring(pawn:GetAddress()),tostring(manager:GetAddress()),tostring(scene:GetAddress()),tostring(camera:GetAddress()),tostring(parent:GetAddress())},':')
        local ctx={key=key,pawn=pawn,manager=manager,pc=pc,camera=camera,scene=scene,in_pov=pov,tracking=tracking(),grip_mode_known=true}
        if valid(room) and same(room:GetWorld(),pawn:GetWorld()) then
            local dance_manager=room.DanceManager
            ctx.in_dance=valid(dance_manager) and valid(dance_manager.MyDanceSystem)
        end
        ctx.read_scene=function() return relative(math3d,scene) end
        ctx.write_scene=function(pose)
            assert(same(pc:GetPawn(),pawn) and same(camera:GetAttachParent(),scene) and same(scene:GetAttachParent(),parent),'VR binding changed before write')
            scene:K2_SetRelativeTransform(pose,false,{},true)
        end
        if pov then
            local component=manager.PovComp
            assert(valid(component),'POV component unavailable')
            local index=component.POVCurrentIndex
            assert(type(index)=='number' and index==math.floor(index),'invalid POV participant index')
            local participant=selected(component.PovAnimInstanceList,index)
            if valid(participant) and valid(participant.Camera) then
                ctx.target_key=tostring(index)..':'..tostring(participant:GetAddress())..':'..tostring(participant.Camera:GetAddress())
                ctx.target_anchor=function()
                    assert(valid(participant) and valid(participant.Camera),'original POV participant became invalid')
                    local target=math3d.transform(participant.Camera:K2_GetComponentToWorld())
                    local forward=math3d.rotate(target.Rotation,{X=1,Y=0,Z=0})
                    return {X=target.Translation.X+10*forward.X,Y=target.Translation.Y+10*forward.Y,Z=target.Translation.Z+10*forward.Z},math3d.yaw_degrees(target.Rotation)
                end
                if config.follow_target_position then ctx.target_position=ctx.target_anchor() end
            end
            ctx.parent_pose=math3d.transform(parent:K2_GetComponentToWorld())
            ctx.head_pose=relative(math3d,camera)
            ctx.pawn_location=math3d.vec(pawn:K2_GetActorLocation())
            local rotation=pawn:K2_GetActorRotation();assert(math3d.finite(rotation.Yaw),'invalid Pawn yaw');ctx.pawn_yaw=rotation.Yaw
        end
        return ctx
    end
    local function command(ctx,action)
        local current=observe()
        if not ctx or not binding or not current or ctx.key~=current.key then report('SHORTCUT ignored: VR context unavailable');return false end
        if current.in_dance==true then report('POV shortcut ignored: dance uses a separate camera/menu route');return false end
        if action=='leave' or (action=='toggle' and ctx.in_pov) then
            ctx.manager:VR_POV_Leave();return true
        end
        if not room_state(ctx.pawn) then report('SHORTCUT ignored: current VR room is outside H mode');return false end
        if action=='menu' then
            if not ctx.in_pov then return false end
            ctx.pawn:ToggleMenu(true);return true
        end
        local component=ctx.manager.PovComp
        if not valid(component) or component.PovAnimInstanceList:GetArrayNum()<1 then report('SHORTCUT ignored: no original POV participants');return false end
        if action=='cycle' and ctx.in_pov then ctx.manager:VR_POV_Change();return true end
        if action=='toggle' or action=='enter' then
            -- A mode transition ends the currently active native grab before
            -- its input context disappears; it must not resume on POV exit.
            local index=ctx.pawn.GrabIndex
            if index==1 or index==2 then
                ctx.pawn:GrabEnd();assert(ctx.pawn.GrabIndex==0,'native GrabEnd did not complete')
            end
            ctx.manager:VR_POV_Enter();return true
        end
        return false
    end
    local function default_active(ctx)
        if not config.pov_controls or config.pov_controls.enabled~=true then return nil end
        local okay,result=pcall(function()
            if not subsystem_binding or subsystem_binding.key~=ctx.key or not valid(subsystem_binding.subsystem) then
                local library=StaticFindObject('/Script/Engine.Default__SubsystemBlueprintLibrary')
                local getter=StaticFindObject('/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController')
                local class=StaticFindObject('/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem')
                assert(valid(library) and valid(getter) and valid(class),'Enhanced Input reflection unavailable')
                local subsystem=getter(library,ctx.pc,class)
                assert(valid(subsystem),'local Enhanced Input subsystem unavailable')
                subsystem_binding={key=ctx.key,subsystem=subsystem}
            end
            if not valid(ctx.manager) then return nil end
            local default=ctx.manager.IMC_Default
            assert(valid(default),'original IMC_Default unavailable')
            local active=subsystem_binding.subsystem:HasMappingContext(default,{})
            assert(type(active)=='boolean','mapping state is not boolean')
            return active
        end)
        if okay then return result end
        return nil -- Unknown means no raw Grip replay, preventing duplicate movement.
    end
    local function local_player_id(pawn)
        local okay,result=pcall(function()
            local library=StaticFindObject('/Script/Engine.Default__GameplayStatics')
            assert(valid(library),'GameplayStatics unavailable')
            local instance=library:GetGameInstance(pawn)
            assert(valid(instance),'local GameInstance unavailable')
            if not valid(client_instance) or not same(client_instance:GetOuter(),instance) then
                client_instance=nil
                assert(id_scan_allowed,'identity discovery waits for next refresh')
                id_scan_allowed=false
                local count,candidate=0,nil
                for _,subsystem in pairs(FindAllOf('PlayerClientInstance') or {}) do
                    if valid(subsystem) and same(subsystem:GetOuter(),instance) then
                        count=count+1;candidate=subsystem
                    end
                end
                assert(count==1,'unique local player subsystem unavailable')
                client_instance=candidate
            end
            assert(valid(client_instance),'local player subsystem unavailable')
            local class=client_instance:GetClass()
            local path=class:GetFullName():match(' (/Script/[^ ]+)$')
            assert(path and path:match('%.PlayerClientInstance$') and valid(StaticFindObject(path..':GetPlayerId')),
                'local player identity getter is not reflected')
            local id=client_instance:GetPlayerId()
            assert(math3d.finite(id) and id>0 and id==math.floor(id),'local player identity is not ready')
            return id
        end)
        if okay then return result end
        return nil
    end
    local function observe_menu(ctx)
        if ctx then return ctx end
        if not menu_binding then return nil end
        local pawn,pc=menu_binding.pawn,menu_binding.pc
        if not exact(pawn,paths.pawn) or not exact(pc,paths.room) or not same(pc:GetPawn(),pawn)
            or not same(pc.VRPawn,pawn) or not pawn:IsLocallyControlled() or not same(pc:GetWorld(),pawn:GetWorld()) then return nil end
        return {key=table.concat({'menu',tostring(pawn:GetWorld():GetAddress()),tostring(pc:GetAddress()),tostring(pawn:GetAddress())},':'),
            pawn=pawn,pc=pc,in_pov=false,menu_only=true,tracking=tracking(),grip_mode_known=menu_binding.free_known==true}
    end
    local function grip_context(ctx)
        ctx.grip_allowed=false
        if not config.grip_controls or config.grip_controls.enabled~=true then return end
        local pawn,pc=ctx.pawn,ctx.pc
        ctx.grip_identity=table.concat({tostring(pawn:GetWorld():GetAddress()),tostring(pc:GetAddress()),tostring(pawn:GetAddress())},':')
        -- Menu-only fallback can bind input but cannot authorize camera movement
        -- until the complete native Camera/Scene/hand hierarchy is checked here.
        local okay,problem=pcall(function()
            assert(exact(pawn,paths.pawn) and exact(pc,paths.room) and pawn:IsLocallyControlled()
                and same(pc:GetPawn(),pawn) and same(pc.VRPawn,pawn) and same(pc:GetWorld(),pawn:GetWorld()),'local VR owner changed')
            local camera,scene=pawn.Camera,pawn.Scene
            assert(pawn.bVRReady==true and valid(camera) and valid(scene),'native VR is not ready')
            local parent=scene:GetAttachParent()
            assert(valid(parent) and same(camera:GetAttachParent(),scene) and same(camera:GetOwner(),pawn)
                and same(scene:GetOwner(),pawn) and same(parent:GetOwner(),pawn),'camera hierarchy unsupported')
            assert(zero_absolute(scene) and zero_absolute(camera) and camera.bLockToHmd==true
                and camera.bUsePawnControlRotation==false,'tracking flags unsupported')
            local single=config.singlehand and config.singlehand.enabled==true
            local primary
            if single then primary=config.singlehand.hand;if primary==nil then primary='Right' end end
            assert(not single or primary=='Left' or primary=='Right','invalid primary hand')
            local hands={}
            if not single or primary=='Left' then hands.Left=pawn.L_MC_Hand end
            if not single or primary=='Right' then hands.Right=pawn.R_MC_Hand end
            local hand_parents={}
            for name,hand in pairs(hands) do
                assert(valid(hand) and same(hand:GetOwner(),pawn) and zero_absolute(hand),'hand hierarchy unsupported')
                hand_parents[name]=hand:GetAttachParent()
                assert(valid(hand_parents[name]) and same(hand_parents[name]:GetOwner(),pawn),'hand tracking parent unsupported')
                -- Known native controller parents only; an unrelated component is
                -- not evidence that RelativeLocation is tracking-space input.
                assert(same(hand_parents[name],scene) or same(hand_parents[name],parent),'unknown hand tracking frame')
            end
            local identities={ctx.in_pov and 'pov' or 'free',ctx.target_key or '-',tostring(scene:GetAddress()),primary or 'Both'}
            for _,name in ipairs({'Left','Right'}) do
                if hands[name] then
                    identities[#identities+1]=tostring(hands[name]:GetAddress())
                    identities[#identities+1]=tostring(hand_parents[name]:GetAddress())
                end
            end
            ctx.grip_mode=table.concat(identities,':')
            local function current()
                assert(valid(pawn) and valid(pc) and same(pc:GetPawn(),pawn) and same(pc.VRPawn,pawn)
                    and same(camera:GetAttachParent(),scene) and same(scene:GetAttachParent(),parent),'VR binding changed before movement')
                assert(ctx.tracking==true and tracking() and pawn.bVRReady==true
                    and pawn.bOperateDisabled==false and pawn.bHBlending==false and pawn.GrabIndex==0,'VR movement is busy')
                assert(same(pc:GetViewTarget(),pawn),'current view is not the VR Pawn')
            end
            ctx.grip_sample=function(name)
                current()
                local hand=assert(hands[name],'invalid hand')
                assert(valid(hand) and same(hand:GetAttachParent(),hand_parents[name]),'hand parent changed')
                return {position=math3d.vec(hand.RelativeLocation),parent=math3d.transform(hand_parents[name]:K2_GetComponentToWorld()),
                    pawn=math3d.transform(pawn:K2_GetActorTransform()),eye=math3d.vec(camera:K2_GetComponentLocation()),tracked=hand:IsTracked()==true}
            end
            ctx.grip_move=function(old,proposed)
                current();old=math3d.vec(old);proposed=math3d.vec(proposed)
                local actual=math3d.vec(pawn:K2_GetActorLocation())
                for _,axis in ipairs({'X','Y','Z'}) do assert(math.abs(actual[axis]-old[axis])<0.01,'Pawn moved before drag write') end
                -- Keep the original 8 cm sphere collision route, including its
                -- +100 cm query offset. FVector out parameters populate X/Y/Z.
                local out={}
                pawn:IsValidMoveLocation({X=old.X,Y=old.Y,Z=old.Z+100},
                    {X=proposed.X,Y=proposed.Y,Z=proposed.Z+100},out)
                local safe=math3d.vec(out);safe.Z=safe.Z-100
                local distance=math.sqrt((safe.X-old.X)^2+(safe.Y-old.Y)^2+(safe.Z-old.Z)^2)
                assert(distance<=(config.grip_controls.max_step_cm or 25)+0.01,'collision result exceeds drag step bound')
                current()
                assert(pawn:K2_SetActorLocation(safe,false,{},true)==true,'Pawn translation was refused')
                return math3d.vec(pawn:K2_GetActorLocation())
            end
            ctx.grip_clench=function(left,right)
                assert(valid(pawn) and same(pc:GetPawn(),pawn),'hand display owner changed')
                for _,entry in ipairs({{value=left,field='L_LowerClench'},{value=right,field='R_LowerClench'}}) do
                    if entry.value~=nil then
                        assert(math3d.finite(entry.value) and entry.value>=0 and entry.value<=1,'invalid Grip hand display')
                        assert(type(pawn[entry.field])=='number','Grip hand display field unavailable')
                    end
                end
                if left~=nil then pawn.L_LowerClench=left end
                if right~=nil then pawn.R_LowerClench=right end
            end
            local speed=pawn.MoveSpeed
            assert(math3d.finite(speed) and speed>=0 and speed<=1,'native move speed unavailable')
            ctx.grip_gain=4*(0.5+speed) -- magnitude; module applies opposite-hand translation
            ctx.grip_allowed=ctx.grip_mode_known==true and ctx.menu_open==false and ctx.tracking==true and not ctx.in_dance
                and pawn.bOperateDisabled==false and pawn.bHBlending==false and pawn.GrabIndex==0
                and same(pc:GetViewTarget(),pawn)
                and (ctx.in_pov~=true or (ctx.in_h_mode==true and ctx.calibrated==true and ctx.tracking_ready==true))
            ctx.pov_turn=function(degrees)
                current()
                assert(ctx.in_pov==true and ctx.menu_open==false and ctx.calibrated==true and ctx.tracking_ready==true,'POV turn is not ready')
                assert(math3d.finite(degrees) and math.abs(degrees)<=90,'invalid snap turn')
                local old=math3d.transform(pawn:K2_GetActorTransform())
                local eye=math3d.vec(camera:K2_GetComponentLocation())
                local yaw=math3d.yaw(degrees)
                local offset=math3d.rotate(yaw,{X=old.Translation.X-eye.X,Y=old.Translation.Y-eye.Y,Z=old.Translation.Z-eye.Z})
                local pose={Translation={X=eye.X+offset.X,Y=eye.Y+offset.Y,Z=eye.Z+offset.Z},
                    Rotation=math3d.mul(yaw,old.Rotation),Scale3D=old.Scale3D}
                assert(pawn:K2_SetActorTransform(pose,false,{},true)==true,'Pawn snap turn was refused')
                return true
            end
        end)
        if not okay then ctx.grip_allowed=false;ctx.grip_error=tostring(problem) end
    end
    local function singlehand_context(ctx)
        ctx.singlehand_allowed=false;ctx.singlehand_tracked=false;ctx.singlehand_menu_allowed=false
        if not config.singlehand or config.singlehand.enabled~=true then return end
        local pawn,pc=ctx.pawn,ctx.pc
        ctx.singlehand_identity=ctx.grip_identity
        ctx.singlehand_mode=table.concat({ctx.grip_mode or 'unknown',ctx.in_dance and 'dance' or 'room',
            tostring(ctx.menu_open),tostring(ctx.menu_visible)},':')
        local okay,problem=pcall(function()
            local hand=config.singlehand.hand
            if hand==nil then hand='Right' end
            assert(hand=='Left' or hand=='Right','invalid single-hand preset')
            local component
            if hand=='Right' then component=pawn.R_MC_Hand else component=pawn.L_MC_Hand end
            assert(valid(component) and same(component:GetOwner(),pawn),'selected hand component unavailable')
            ctx.singlehand_tracked=component:IsTracked()==true
            ctx.singlehand_allowed=ctx.grip_mode_known==true and ctx.grip_mode~=nil and ctx.tracking==true
                and pawn.bVRReady==true and pawn.bHBlending==false and ctx.singlehand_tracked
            ctx.singlehand_menu_allowed=ctx.singlehand_allowed
                and (not ctx.in_dance or ctx.menu_allowed==true)
            ctx.menu_ready=ctx.singlehand_menu_allowed
                and (ctx.menu_visible==true or (ctx.menu_visible==false and ctx.menu_open==false))
        end)
        if not okay then ctx.singlehand_allowed=false;ctx.menu_ready=false;ctx.singlehand_error=tostring(problem) end
    end
    local function dance_command(ctx)
        local d=ctx and ctx.dance
        if not ctx or ctx.in_dance~=true or not d or d.owned~=true or ctx.menu_open~=false
            or not valid(d.manager) or not valid(d.system) or not same(d.manager.MyDanceSystem,d.system)
            or d.system.PlayerID~=d.player_id or not same(d.system:GetWorld(),ctx.pawn:GetWorld())
            or not same(ctx.pc:GetPawn(),ctx.pawn) then return false end
        local path='/Script/Angelscript.A_DanceManager:VR_StepViewIndex'
        assert(valid(StaticFindObject(path)),'original dance view step unavailable')
        d.manager:VR_StepViewIndex()
        return true
    end
    return {refresh=refresh,observe=observe,observe_menu=observe_menu,command=command,dance_command=dance_command,reset=clear,
        input_context=function(ctx)
            if not ctx then return nil end
            ctx.in_h_mode=room_state(ctx.pawn)
            ctx.menu_open=nil
            ctx.menu_visible=nil
            ctx.in_dance=ctx.in_dance==true;ctx.dance=nil
            ctx.menu_allowed=ctx.in_pov==true and ctx.in_h_mode==true and not ctx.in_dance
            ctx.default_input_active=default_active(ctx)
            if needs_menu() and valid(menu) and same(menu:GetWorld(),ctx.pawn:GetWorld()) then
                ctx.menu_visible=menu.bVisible
                local left,right=ctx.pawn.VRWidgetInteractionLeft,ctx.pawn.VRWidgetInteractionRight
                local no_hover=false
                if config.singlehand and config.singlehand.enabled==true then
                    local active
                    if config.singlehand.hand=='Left' then active=left else active=right end
                    no_hover=valid(active) and active:IsOverHitTestVisibleWidget()==false
                else no_hover=valid(left) and valid(right) and left:IsOverHitTestVisibleWidget()==false and right:IsOverHitTestVisibleWidget()==false end
                if menu.bVisible==false and menu.bLeftDrag==false and menu.bRightDrag==false and valid(menu.Widget)
                    and menu.Widget:GetCollisionEnabled()==0 and no_hover then
                    ctx.menu_open=false
                else ctx.menu_open=true end
            end
            if config.dance_menu and config.dance_menu.enabled==true and exact(ctx.pc,paths.room)
                and same(ctx.pc.VRPawn,ctx.pawn) and same(ctx.pc,room) then
                local manager=room.DanceManager
                local system=valid(manager) and manager.MyDanceSystem or nil
                if exact(manager,'/Script/Angelscript.A_VR_DanceManager')
                    and exact(system,'/Script/Angelscript.A_DanceSystem')
                    and same(manager:GetWorld(),ctx.pawn:GetWorld()) and same(system:GetWorld(),ctx.pawn:GetWorld()) then
                    ctx.in_dance=true;ctx.menu_allowed=false
                    local id=local_player_id(ctx.pawn)
                    local owned=id~=nil and system.PlayerID==id
                    ctx.dance={manager=manager,system=system,menu=menu,main=room.VR_MainWidget,
                        custom=room.customManager,player_id=id,owned=owned}
                    ctx.menu_allowed=owned and ctx.in_h_mode==false and ctx.in_pov~=true and ctx.pawn.bOperateDisabled==true
                        and ctx.pawn.bHBlending==false and type(ctx.menu_open)=='boolean'
                end
            end
            -- The menu close animation initially clears bVisible while collision
            -- is still active. Missing drag/collision/hover data keeps gestures off.
            grip_context(ctx)
            singlehand_context(ctx)
            return ctx
        end}
end
return M
