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
    local function refresh_menu_binding()
        local count,candidate=0,nil
        for _,pawn in pairs(FindAllOf('A_VR_MainPawn') or {}) do
            if exact(pawn,paths.pawn) and pawn:IsLocallyControlled() then
                local pc=pawn:GetController()
                if exact(pc,paths.room) and same(pc:GetPawn(),pawn) and same(pc.VRPawn,pawn)
                    and same(pc:GetWorld(),pawn:GetWorld()) then
                    count=count+1;candidate={pawn=pawn,pc=pc}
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
            if config.dance_menu and config.dance_menu.enabled==true then refresh_menu_binding() end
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
        local ctx={key=key,pawn=pawn,manager=manager,pc=pc,camera=camera,scene=scene,in_pov=pov,tracking=tracking()}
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
            pawn=pawn,pc=pc,in_pov=false,menu_only=true,tracking=tracking()}
    end
    return {refresh=refresh,observe=observe,observe_menu=observe_menu,command=command,reset=clear,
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
                if menu.bVisible==false and menu.bLeftDrag==false and menu.bRightDrag==false and valid(menu.Widget)
                    and menu.Widget:GetCollisionEnabled()==0 and valid(left) and valid(right)
                    and left:IsOverHitTestVisibleWidget()==false and right:IsOverHitTestVisibleWidget()==false then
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
            return ctx
        end}
end
return M
