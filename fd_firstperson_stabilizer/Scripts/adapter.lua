-- Only the local native Playtest VR pawn and its owning controller are eligible.
local M={}
local native=(function()
    local src=debug.getinfo(1,'S').source
    if src:sub(1,1)=='@' then
        local dir=src:sub(2):match('^(.*[/\\])')
        if dir then return dofile(dir..'native_vr.lua') end
    end
    return dofile('fd_firstperson_stabilizer/Scripts/native_vr.lua')
end)()
local function valid(o)
    local ok,result=pcall(function() return o~=nil and o:IsValid() end)
    return ok and result==true
end
local function same(a,b) return valid(a) and valid(b) and a:GetAddress()==b:GetAddress() end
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
    local classes={}
    local reflected={}
    local function find_cached(path)
        local value=reflected[path]
        if not valid(value) then value=StaticFindObject(path);reflected[path]=value end
        return value
    end
    local function exact(o,path)
        if not valid(o) then return false end
        local class=classes[path]
        if not valid(class) then class=StaticFindObject(path);classes[path]=class end
        return valid(class) and o:IsA(class)
    end
    local binding,room,menu,xr,last_error,menu_binding,client_instance
    local subsystem_binding
    local menu_click_state
    local menu_hidden_initialization
    local id_scan_allowed=false
    local paths={pawn='/Script/Angelscript.A_VR_MainPawn',manager='/Script/Angelscript.A_VR_HManager',room='/Script/Angelscript.A_VR_RoomManager',menu='/Script/Angelscript.A_VR_Actor_MainMenu'}
    local function local_vr_owner(pc,pawn)
        -- Native VR uses an owned ViewTarget. The controller possesses its
        -- PlayerAvatar; VRPawn is deliberately not its possessed Pawn.
        local okay,result=pcall(function()
            return exact(pc,paths.room) and exact(pawn,paths.pawn) and pc:IsLocalController()==true
                and same(pc.VRPawn,pawn) and same(pawn:GetOwner(),pc)
                and same(pc:GetWorld(),pawn:GetWorld())
        end)
        return okay and result==true
    end
    local function report(message)
        if message~=last_error then last_error=message;log(message) end
    end
    local function native_trigger_priority(ctx)
        local okay,result=pcall(function()
            assert(ctx and local_vr_owner(ctx.pc,ctx.pawn),'native preview local owner changed')
            local manager=ctx.pc.hPreviewManager
            if not valid(manager) then return false end
            assert(exact(manager,'/Script/Angelscript.A_VR_HPreviewManager')
                and same(manager:GetWorld(),ctx.pawn:GetWorld()),'native preview manager is foreign')
            local group=manager.preview
            if not valid(group) then return false end
            assert(exact(group,'/Script/Angelscript.A_VR_PreviewGroup')
                and same(group:GetWorld(),ctx.pawn:GetWorld()),'native preview group is foreign')
            return true
        end)
        if okay then return result end
        report('Native preview Trigger priority unavailable: '..tostring(result));return nil
    end
    local function input_event(ctx,modern,legacy)
        assert(ctx and local_vr_owner(ctx.pc,ctx.pawn),'local VR input owner changed')
        native.callback(paths.pawn,modern,legacy)(ctx.pawn)
    end
    local function menu_hand_binding(ctx,right)
        if not config.singlehand or config.singlehand.enabled~=true then return true end
        if not ctx or type(right)~='boolean' or not local_vr_owner(ctx.pc,ctx.pawn)
            or not exact(menu,paths.menu) or not same(menu:GetWorld(),ctx.pawn:GetWorld()) then return false end
        local selected=config.singlehand.hand or 'Right'
        if (selected~='Right' and selected~='Left') or right~=(selected=='Right') then return false end
        local okay,problem=pcall(function()
            -- Native BeginPlay_Delayed scans GetViewTarget once after 0.5 s.
            -- Bind the selected local Pawn fields, independently of that timing
            -- and of the other controller's availability. Native clicks retain
            -- their original Started/Triggered/Completed callbacks.
            local interaction=ctx.pawn['VRWidgetInteraction'..selected]
            local aim
            if selected=='Right' then aim=ctx.pawn.R_MC_Aim else aim=ctx.pawn.L_MC_Aim end
            assert(exact(interaction,'/Script/UMG.WidgetInteractionComponent')
                and same(interaction:GetOwner(),ctx.pawn) and same(interaction:GetWorld(),ctx.pawn:GetWorld()),
                'selected menu WidgetInteraction is unavailable or foreign')
            assert(interaction.PointerIndex==(right and 2 or 1),'selected menu PointerIndex does not match native click routing')
            assert(valid(aim) and same(aim:GetOwner(),ctx.pawn) and same(aim:GetWorld(),ctx.pawn:GetWorld()),
                'selected menu Aim is unavailable or foreign')
            local field='WidgetInteractionRef'..selected
            local changed=not same(menu[field],interaction)
            if changed then menu[field]=interaction end
            -- A native secondary-hand menu open remains authoritative for Aim.
            local own_aim=menu.bVisible~=true or menu.bActiveMenuHandRight==right
            if own_aim and not same(menu.MotionControllerAimRef,aim) then menu.MotionControllerAimRef=aim;changed=true end
            assert(same(menu[field],interaction) and (not own_aim or same(menu.MotionControllerAimRef,aim)),
                'selected menu references did not retain local components')
            if changed then report('MENU INPUT: '..selected..' native click references ready; PointerIndex='..tostring(interaction.PointerIndex)) end
        end)
        if not okay then report('MENU binding unavailable: '..tostring(problem)) end
        return okay
    end
    local function visible_ui_hover(ctx,hand)
        -- A background/hidden WidgetComponent can still remain in the WIC hit
        -- result. Only a live, visible, hit-test UI gets Trigger priority.
        local okay,hover=pcall(function()
            local wic=ctx.pawn['VRWidgetInteraction'..hand]
            assert(exact(wic,'/Script/UMG.WidgetInteractionComponent')
                and same(wic:GetOwner(),ctx.pawn) and same(wic:GetWorld(),ctx.pawn:GetWorld()),'selected UI pointer is unavailable or foreign')
            local over=wic:IsOverHitTestVisibleWidget()
            assert(type(over)=='boolean','selected UI hit-test state is unknown')
            if not over then return false end
            local widget=wic:GetHoveredWidgetComponent()
            if not valid(widget) then return false end
            assert(exact(widget,'/Script/UMG.WidgetComponent') and same(widget:GetWorld(),ctx.pawn:GetWorld()),'hovered UI component is foreign')
            local owner=widget:GetOwner()
            -- Native hidden MainMenu can remain in the WIC result. Its own
            -- closed state and cleared collision establish an inactive hit
            -- without relying on UE4SS's cooked Actor bitfield conversion.
            if same(owner,menu) and menu.bVisible==false and menu.bLeftDrag==false and menu.bRightDrag==false
                and same(widget,menu.Widget) and widget:GetCollisionEnabled()==0 then return false end
            assert(valid(owner) and same(owner:GetWorld(),ctx.pawn:GetWorld()) and type(owner.bHidden)=='boolean','hovered UI owner is unknown')
            if owner.bHidden then return false end
            local visible=widget:IsVisible()
            assert(type(visible)=='boolean','hovered UI component visibility is unknown')
            if not visible then return false end
            -- WIC's positive hit-test result supplies the Slate widget test.
            -- Do not introduce an unverified Angelscript/widget getter here.
            return true
        end)
        if okay then return hover end
        report('UI Trigger hover unavailable: '..tostring(hover));return nil
    end
    local function menu_initial_hidden_collision(ctx)
        if not ctx or not local_vr_owner(ctx.pc,ctx.pawn) or not exact(menu,paths.menu)
            or not same(menu:GetWorld(),ctx.pawn:GetWorld()) then return end
        local state=menu_hidden_initialization
        if not state or not same(state.menu,menu) then state={menu=menu};menu_hidden_initialization=state end
        if state.done or state.blocked then return end
        if state.wait and state.wait>0 then state.wait=state.wait-1;return end
        if menu.bVisible~=false or menu.bLeftDrag~=false or menu.bRightDrag~=false then return end
        state.wait=30 -- Retry delayed construction/active animation on a bounded observation budget.
        local okay,problem=pcall(function()
            local widget,timeline=menu.Widget,menu.OpenMenuAnimationTimeline
            if not valid(widget) then return end
            assert(exact(widget,'/Script/UMG.WidgetComponent') and same(widget:GetOwner(),menu)
                and same(widget:GetWorld(),ctx.pawn:GetWorld()),'initial hidden native menu Widget is foreign')
            if widget:GetCollisionEnabled()==0 then state.done=true;return end
            if not valid(timeline) then return end
            assert(exact(timeline,'/Script/Engine.TimelineComponent') and same(timeline:GetOwner(),menu)
                and same(timeline:GetWorld(),ctx.pawn:GetWorld()),'initial hidden menu timeline is unavailable or foreign')
            local playing=StaticFindObject('/Script/Engine.TimelineComponent:IsPlaying')
            local position=StaticFindObject('/Script/Engine.TimelineComponent:GetPlaybackPosition')
            local collision=StaticFindObject('/Script/Engine.PrimitiveComponent:SetCollisionEnabled')
            if not valid(playing) or not valid(position) or not valid(collision) then
                state.blocked=true;error('initial hidden menu native timeline/collision reflection unavailable')
            end
            if playing(timeline)~=false then return end
            local at=position(timeline)
            if not math3d.finite(at) or math.abs(at)>1e-6 then return end
            -- BeginPlay initializes the timeline but never clears Widget
            -- collision. Match only the native close result at an idle zero
            -- position; do not fake a finish callback or alter any animation.
            collision(widget,0)
            assert(widget:GetCollisionEnabled()==0,'initial hidden menu collision did not retain NoCollision')
            state.done=true;report('MENU INPUT: initialized hidden idle menu collision; native animations retained')
        end)
        if not okay then state.blocked=true;report('MENU INPUT: initial hidden collision remains protected: '..tostring(problem)) end
    end
    local menu_click_release
    local function menu_command(ctx,right)
        if not ctx or not local_vr_owner(ctx.pc,ctx.pawn) or ctx.tracking~=true
            or ctx.in_dance==true or type(right)~='boolean' then return false end
        if not exact(menu,paths.menu) or not same(menu:GetWorld(),ctx.pawn:GetWorld())
            or type(menu.bVisible)~='boolean' then return false end
        local before=menu.bVisible
        local released,problem=pcall(menu_click_release,ctx)
        if not released then report('MENU CLICK release before menu toggle failed: '..tostring(problem)) end
        if not before and not menu_hand_binding(ctx,right) then return false end
        local name=right and 'InpActEvt_IA_Menu_Open_Right_K2Node_EnhancedInputActionEvent_42'
            or 'InpActEvt_IA_Menu_Open_Left_K2Node_EnhancedInputActionEvent_43'
        input_event(ctx,right and 'OnMenuOpen_R' or 'OnMenuOpen_L',name)
        if menu.bVisible==before then report('MENU ignored: native wrapper did not change visibility');return false end
        if menu.bVisible then menu_hand_binding(ctx,right) end
        return menu.bVisible==not before
    end
    local function menu_click_owner(ctx,state)
        return ctx and state and local_vr_owner(ctx.pc,ctx.pawn)
            and same(ctx.pc,state.pc) and same(ctx.pawn,state.pawn) and same(menu,state.menu)
            and exact(menu,paths.menu) and same(menu:GetWorld(),ctx.pawn:GetWorld())
            and same(menu['WidgetInteractionRef'..state.hand],state.wic)
            and exact(state.wic,'/Script/UMG.WidgetInteractionComponent')
            and same(state.wic:GetOwner(),ctx.pawn) and same(state.wic:GetWorld(),ctx.pawn:GetWorld())
    end
    local function menu_capture_owner(ctx,state)
        if not state or state.pressed~=true or not menu_click_owner(ctx,state)
            or not config.singlehand or config.singlehand.enabled~=true
            or state.hand~=(config.singlehand.hand or 'Right') then return false end
        -- Keep only our dispatched pointer press across hover loss. Never carry
        -- it across the native MainMenu's open/close or active-hand lifecycle.
        if state.capture_kind=='menu' then
            return menu.bVisible==true and menu.bActiveMenuHandRight==(state.hand=='Right')
        end
        return state.capture_kind=='floating' and menu.bVisible==false
    end
    menu_click_release=function(ctx,result)
        local state=menu_click_state
        if not state or not state.pressed then return false end
        state.pressed=false;state.armed=false;state.capture_kind=nil
        -- Never send a pointer release through a replacement/foreign widget.
        if menu_click_owner(ctx,state) then
            if result then result.changed=true end -- A callback may mutate UI before throwing.
            state.release(state.menu);return true
        end
        return false
    end
    local function menu_trigger_tick(ctx)
        local result={active=false,pressed=false,changed=false}
        local okay,problem=pcall(function()
            local state=menu_click_state
            local hand=config.singlehand and config.singlehand.enabled==true and (config.singlehand.hand or 'Right') or nil
            local right=hand=='Right'
            if state and state.pressed and not menu_capture_owner(ctx,state) then
                menu_click_release(ctx,result);menu_click_state=nil;state=nil
            end
            local active=(hand=='Right' or hand=='Left') and ctx and local_vr_owner(ctx.pc,ctx.pawn)
                and ctx.tracking==true and ctx.singlehand_tracked==true and ctx.menu_click_consumer_ready==true
                and exact(menu,paths.menu) and same(menu:GetWorld(),ctx.pawn:GetWorld())
                and (menu_capture_owner(ctx,state) or (menu.bVisible==true and menu.bActiveMenuHandRight==right)
                    or (menu.bVisible==false and native_trigger_priority(ctx)==false and visible_ui_hover(ctx,hand)==true))
            if not active then
                menu_click_release(ctx,result);menu_click_state=nil;return
            end
            assert(menu_hand_binding(ctx,right),'selected native menu binding is not ready')
            local wic=menu['WidgetInteractionRef'..hand]
            if state and (state.hand~=hand or not menu_click_owner(ctx,state) or not same(state.wic,wic)) then
                menu_click_release(ctx,result);menu_click_state=nil;state=nil
            end
            if state and state.failed then result.error=state.failed;return end
            if not state then
                state={pc=ctx.pc,pawn=ctx.pawn,menu=menu,wic=wic,hand=hand,armed=false,pressed=false,
                    failed='native menu click callback preparation failed; close/reopen to retry'}
                menu_click_state=state
                local events=right and {1,0,2} or {4,3,5}
                local modern={ 'OnMenuPress_', 'OnMenuMove_', 'OnMenuRelease_' }
                local suffix=right and 'R' or 'L'
                local functions={}
                for i,index in ipairs(events) do
                    local name='InpActEvt_IA_Menu_Click_'..hand..'_K2Node_EnhancedInputActionEvent_'..tostring(index)
                    local owner=i==2 and paths.menu or '/Script/Angelscript.A_VR_MenuActorBase'
                    functions[i]=native.callback(owner,modern[i]..suffix,name,paths.menu)
                end
                local key_name='OculusTouch_'..hand..'_Trigger_Axis'
                local key=FName(key_name)
                assert(key and key:ToString()==key_name,'native menu Trigger FKey construction failed')
                state.key={KeyName=key};state.start=functions[1];state.move=functions[2];state.release=functions[3]
                state.failed=nil
            end
            assert(menu_click_owner(ctx,state),'selected menu click ownership changed')
            local value=ctx.pc:GetInputAnalogKeyState(state.key)
            assert(math3d.finite(value) and value>=-0.01 and value<=1.01,'invalid selected menu Trigger sample')
            result.active=true
            if value<=0.05 then
                if state.pressed then menu_click_release(ctx,result) end
                state.armed=true
            elseif state.armed and not state.pressed and value>=0.2 then
                state.pressed=true -- A callback can throw after PressPointerKey.
                state.capture_kind=menu.bVisible==true and 'menu' or 'floating'
                result.changed=true
                state.start(state.menu)
                report('MENU CLICK: '..hand..' native Started callback dispatched')
            elseif state.pressed then result.changed=true;state.move(state.menu) end
            result.pressed=state.pressed
        end)
        if not okay then
            pcall(menu_click_release,ctx,result)
            if menu_click_state then menu_click_state.armed=false end
            result.error=tostring(problem);report('MENU CLICK paused: '..result.error)
        end
        return result
    end
    local function stop_grab(ctx)
        if not ctx or not local_vr_owner(ctx.pc,ctx.pawn) then return false end
        local index=native.grab_index(ctx.pawn)
        if index==0 then return true end
        if index~=1 and index~=2 then return false end
        local hand=config.singlehand and config.singlehand.enabled==true and config.singlehand.hand or 'Right'
        if hand==nil then hand='Right' end
        assert(hand=='Right' or hand=='Left','invalid selected stop-grab hand')
        if index~=(hand=='Right' and 2 or 1) then return false end -- Never release the other hand's native drag.
        input_event(ctx,'OnGripEnd',hand=='Right' and 'InpActEvt_IA_Move_Grab_Right_K2Node_EnhancedInputActionEvent_2'
            or 'InpActEvt_IA_Move_Grab_Left_K2Node_EnhancedInputActionEvent_5')
        assert(native.grab_index(ctx.pawn)==0,'native grab completion wrapper did not release drag')
        return true
    end
    local function clear() binding=nil;room=nil;menu=nil;subsystem_binding=nil;menu_binding=nil;client_instance=nil;menu_click_state=nil;menu_hidden_initialization=nil;reflected={} end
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
        local pc=pawn:GetOwner()
        if local_vr_owner(pc,pawn)then room=pc end
    end
    local function refresh_menu_binding(managers)
        local count,candidate=0,nil
        for _,pawn in pairs(FindAllOf('A_VR_MainPawn') or {}) do
            if exact(pawn,paths.pawn) then
                local pc=pawn:GetOwner()
                if local_vr_owner(pc,pawn) then
                    -- A staged/unowned HManager can exist in idle VR. Its
                    -- presence alone does not prove that POV owns this camera.
                    local observed,free_known={},true
                    for _,manager in pairs(managers or {}) do
                        if exact(manager,paths.manager) and same(manager:GetWorld(),pawn:GetWorld()) then
                            observed[#observed+1]=manager
                            if manager.bInPOV~=false then free_known=false end
                        end
                    end
                    count=count+1;candidate={pawn=pawn,pc=pc,free_known=free_known,mode_observers=observed}
                end
            end
        end
        if count==1 then menu_binding=candidate;room=candidate.pc;refresh_menu(candidate.pawn) end
    end
    local function refresh()
        id_scan_allowed=true
        if binding and local_vr_owner(binding.pc,binding.pawn) and exact(binding.manager,paths.manager)
            and same(binding.manager:GetOwner(),binding.pc) and same(binding.manager:GetWorld(),binding.pawn:GetWorld()) then
            menu_binding={pawn=binding.pawn,pc=binding.pc}
            if not valid(room) or not same(room:GetWorld(),binding.pawn:GetWorld()) then refresh_room(binding.pawn) end
            refresh_menu(binding.pawn)
            return
        end
        local prev_menu_binding,prev_menu,prev_hidden,prev_client=menu_binding,menu,menu_hidden_initialization,client_instance
        binding=nil;room=nil;subsystem_binding=nil
        local managers=FindAllOf('A_VR_HManager') or {}
        local count=0;local candidate
        for _,manager in pairs(managers) do
            if exact(manager,paths.manager) then
                local pc=manager:GetOwner()
                if exact(pc,paths.room) then
                    local pawn=pc.VRPawn
                    if local_vr_owner(pc,pawn) and same(manager:GetWorld(),pawn:GetWorld()) then
                        count=count+1;candidate={manager=manager,pc=pc,pawn=pawn}
                    end
                end
            end
        end
        if count==1 then
            binding=candidate;menu_binding={pawn=candidate.pawn,pc=candidate.pc}
            if valid(prev_menu) and same(prev_menu:GetWorld(),candidate.pawn:GetWorld()) then
                menu=prev_menu;menu_hidden_initialization=prev_hidden
            else menu=nil;menu_click_state=nil;menu_hidden_initialization=nil end
            client_instance=prev_client
            refresh_room(candidate.pawn);refresh_menu(candidate.pawn)
            report('BOUND: one local native VR manager/pawn; no Desktop cameras selected')
        else
            if needs_menu() and prev_menu_binding and local_vr_owner(prev_menu_binding.pc,prev_menu_binding.pawn) then
                local observed,free_known={},true
                for _,manager in pairs(managers) do
                    if exact(manager,paths.manager) and same(manager:GetWorld(),prev_menu_binding.pawn:GetWorld()) then
                        observed[#observed+1]=manager
                        if manager.bInPOV~=false then free_known=false end
                    end
                end
                prev_menu_binding.free_known=free_known;prev_menu_binding.mode_observers=observed
                menu_binding=prev_menu_binding;room=prev_menu_binding.pc
                menu=prev_menu;menu_hidden_initialization=prev_hidden;client_instance=prev_client
                refresh_menu(prev_menu_binding.pawn)
            else
                clear()
                if needs_menu() then refresh_menu_binding(managers) end
            end
            report('WAIT: local native VR camera context count='..tostring(count)
                ..'; managers='..tostring(#managers)..'; menu_binding='..tostring(menu_binding~=nil))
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
        if not local_vr_owner(room,pawn) then return false end
        return valid(room.customManager) and room.customManager.InHMode==true
    end
    local function observe()
        if not binding then
            -- An already scanned, staged manager can acquire its local owner
            -- between periodic scans. Resolve only that cached set, preserving
            -- uniqueness and the same native VR ownership/world contract.
            local cached=menu_binding
            if cached and local_vr_owner(cached.pc,cached.pawn) then
                local count,candidate=0,nil
                for _,manager in ipairs(cached.mode_observers or {}) do
                    if exact(manager,paths.manager) and same(manager:GetWorld(),cached.pawn:GetWorld()) then
                        local pc=manager:GetOwner()
                        if exact(pc,paths.room) and local_vr_owner(pc,pc.VRPawn)
                            and same(manager:GetWorld(),pc.VRPawn:GetWorld()) then
                            count=count+1
                            if same(pc,cached.pc) and same(pc.VRPawn,cached.pawn) then
                                candidate={manager=manager,pc=pc,pawn=cached.pawn}
                            end
                        end
                    end
                end
                if count==1 and candidate then binding=candidate;room=cached.pc end
            end
            if not binding then return nil end
        end
        local pawn,manager,pc=binding.pawn,binding.manager,binding.pc
        if not local_vr_owner(pc,pawn) or not exact(manager,paths.manager) or not same(manager:GetOwner(),pc)
            or not same(manager:GetWorld(),pawn:GetWorld()) then clear();return nil end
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
        if same(camera:GetWorld(),pawn:GetWorld()) and same(scene:GetWorld(),pawn:GetWorld())
            and same(parent:GetWorld(),pawn:GetWorld()) then
            ctx.origin_identity=table.concat({tostring(pawn:GetWorld():GetAddress()),tostring(pc:GetAddress()),
                tostring(pawn:GetAddress()),tostring(scene:GetAddress()),tostring(camera:GetAddress()),tostring(parent:GetAddress())},':')
        end
        if valid(room) and same(room:GetWorld(),pawn:GetWorld()) then
            local dance_manager=room.DanceManager
            ctx.in_dance=valid(dance_manager) and valid(dance_manager.MyDanceSystem)
        end
        ctx.read_scene=function() return relative(math3d,scene) end
        ctx.write_scene=function(pose)
            assert(local_vr_owner(pc,pawn) and same(manager:GetOwner(),pc) and same(manager:GetWorld(),pawn:GetWorld())
                and same(camera:GetAttachParent(),scene) and same(scene:GetAttachParent(),parent),'VR binding changed before write')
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
    local function primary_hand()
        local hand=config.singlehand and config.singlehand.enabled==true and config.singlehand.hand or 'Right'
        if hand==nil then hand='Right' end
        assert(hand=='Right' or hand=='Left','invalid selected POV hand')
        return hand
    end
    local function pov_event(ctx,close)
        local hand=primary_hand()
        local suffix=close and (hand=='Right' and '1' or '0') or (hand=='Right' and '3' or '2')
        local name='InpActEvt_IA_POV_'..(close and 'Close_' or 'Change_')..hand..'_K2Node_EnhancedInputActionEvent_'..suffix
        native.callback(paths.manager,close and 'OnPOVClose' or 'OnPOVChange',name)(ctx.manager)
        return ctx.manager.bInPOV==(not close)
    end
    local function enter_pov(ctx)
        local world=ctx.pawn:GetWorld()
        -- The original UI handler uses GetActorOfClass. Require a unique
        -- same-world room and manager so it resolves our validated binding.
        for _,entry in ipairs({{name='A_VR_RoomManager',path=paths.room,object=ctx.pc},
            {name='A_VR_HManager',path=paths.manager,object=ctx.manager}}) do
            local count,chosen=0,nil
            for _,object in pairs(FindAllOf(entry.name) or {}) do
                if exact(object,entry.path) and same(object:GetWorld(),world) then count=count+1;chosen=object end
            end
            if count~=1 or not same(chosen,entry.object) then
                report('SHORTCUT ignored: native POV lookup is ambiguous: '..entry.name);return false
            end
        end
        local main=ctx.pc.VR_MainWidget
        local camera=valid(main) and main.VR_UI_Camera or nil
        if not exact(main,'/Script/Angelscript.U_VR_UI_Main')
            or not exact(camera,'/Script/Angelscript.U_VR_UI_Camera')
            or not same(main:GetWorld(),world) or not same(camera:GetWorld(),world) then
            report('SHORTCUT ignored: local native POV camera widget unavailable');return false
        end
        local main_owner,camera_owner=main:GetOwningPlayer(),camera:GetOwningPlayer()
        if (valid(main_owner) and not same(main_owner,ctx.pc))
            or (valid(camera_owner) and not same(camera_owner,ctx.pc)) then
            report('SHORTCUT ignored: native POV camera widget belongs to another controller');return false
        end
        local fn=StaticFindObject('/Script/Angelscript.U_VR_UI_Camera:OnSwitchViewSelected')
        assert(valid(fn),'native POV enter UI wrapper unavailable')
        assert(same(ctx.pc.VR_MainWidget,main) and same(main.VR_UI_Camera,camera),'native POV camera widget changed')
        fn(camera,0) -- Original reflected handler keeps the native H-mode guard.
        if ctx.manager.bInPOV~=true then report('SHORTCUT ignored: native POV enter did not activate');return false end
        return true
    end
    local function command(ctx,action)
        local current=observe()
        if not ctx or not binding or not current or ctx.key~=current.key or not local_vr_owner(ctx.pc,ctx.pawn)
            or not same(ctx.manager,binding.manager) then report('SHORTCUT ignored: VR context unavailable');return false end
        if current.in_dance==true then report('POV shortcut ignored: dance uses a separate camera/menu route');return false end
        if action=='leave' or (action=='toggle' and ctx.in_pov) then
            return pov_event(ctx,true)
        end
        if not room_state(ctx.pawn) then report('SHORTCUT ignored: current VR room is outside H mode');return false end
        if action=='menu' then
            if not ctx.in_pov then return false end
            return menu_command(ctx,true)
        end
        local component=ctx.manager.PovComp
        if not valid(component) or component.PovAnimInstanceList:GetArrayNum()<1 then report('SHORTCUT ignored: no original POV participants');return false end
        if action=='cycle' and ctx.in_pov then return pov_event(ctx,false) end
        if action=='toggle' or action=='enter' then
            -- A mode transition ends the currently active native grab before
            -- its input context disappears; it must not resume on POV exit.
            local index=native.grab_index(ctx.pawn)
            if index==1 or index==2 then
                assert(stop_grab(ctx),'native grab completion unavailable')
            end
            return enter_pov(ctx)
        end
        return false
    end
    local function default_active(ctx)
        if not config.pov_controls or config.pov_controls.enabled~=true then return nil end
        local okay,result=pcall(function()
            if not subsystem_binding or subsystem_binding.key~=ctx.key or not valid(subsystem_binding.subsystem) then
                local library=find_cached('/Script/Engine.Default__SubsystemBlueprintLibrary')
                local getter=find_cached('/Script/Engine.SubsystemBlueprintLibrary:GetLocalPlayerSubSystemFromPlayerController')
                local class=find_cached('/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem')
                assert(valid(library) and valid(getter) and valid(class),'Enhanced Input reflection unavailable')
                local subsystem=getter(library,ctx.pc,class)
                assert(valid(subsystem),'local Enhanced Input subsystem unavailable')
                subsystem_binding={key=ctx.key,subsystem=subsystem}
            end
            if not valid(ctx.manager) then return nil end
            local default=ctx.manager.IMC_Default
            assert(valid(default),'original IMC_Default unavailable')
            -- Interface members can be TrivialObject wrappers on UE4SS; call
            -- the reflected UFunction with its actual subsystem receiver.
            local query=StaticFindObject('/Script/EnhancedInput.EnhancedInputSubsystemInterface:HasMappingContext')
            assert(valid(query),'Enhanced Input mapping query unavailable')
            local active=query(subsystem_binding.subsystem,default,{})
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
        if not local_vr_owner(pc,pawn)then return nil end
        local free_known=menu_binding.free_known==true
        -- Recheck the cached candidates each frame, without broad discovery.
        -- Never reinterpret active, unknown or stale POV evidence as free VR.
        for _,manager in ipairs(menu_binding.mode_observers or {}) do
            if not exact(manager,paths.manager) or not same(manager:GetWorld(),pawn:GetWorld())
                or manager.bInPOV~=false then free_known=false;break end
        end
        local result={key=table.concat({'menu',tostring(pawn:GetWorld():GetAddress()),tostring(pc:GetAddress()),tostring(pawn:GetAddress())},':'),
            pawn=pawn,pc=pc,in_pov=false,menu_only=true,tracking=tracking(),grip_mode_known=free_known}
        local okay=pcall(function()
            local camera,scene=pawn.Camera,pawn.Scene
            local parent=valid(scene) and scene:GetAttachParent() or nil
            local observed_binding=menu_binding
            local function baseline_scope()
                if menu_binding~=observed_binding or free_known~=true or pawn.bVRReady~=true or not local_vr_owner(pc,pawn)
                    or not same(pawn.Camera,camera) or not same(pawn.Scene,scene)
                    or not valid(camera) or not valid(scene) or not valid(parent)
                    or not same(camera:GetAttachParent(),scene) or not same(scene:GetAttachParent(),parent)
                    or not same(camera:GetOwner(),pawn) or not same(scene:GetOwner(),pawn) or not same(parent:GetOwner(),pawn)
                    or not same(camera:GetWorld(),pawn:GetWorld()) or not same(scene:GetWorld(),pawn:GetWorld())
                    or not same(parent:GetWorld(),pawn:GetWorld()) or not zero_absolute(scene) or not zero_absolute(camera)
                    or camera.bLockToHmd~=true or camera.bUsePawnControlRotation~=false then return false end
                local dance=pc.DanceManager
                if valid(dance) and valid(dance.MyDanceSystem)then return false end
                for _,manager in ipairs(observed_binding.mode_observers or {})do
                    if not exact(manager,paths.manager) or not same(manager:GetWorld(),pawn:GetWorld())
                        or manager.bInPOV~=false then return false end
                end
                return true
            end
            if not baseline_scope()then return end
            local world=pawn:GetWorld()
            local identity=table.concat({tostring(world:GetAddress()),tostring(pc:GetAddress()),tostring(pawn:GetAddress()),
                tostring(scene:GetAddress()),tostring(camera:GetAddress()),tostring(parent:GetAddress())},':')
            result.origin_identity=identity;result.scene=scene;result.camera=camera
            result.read_scene=function()
                assert(same(pawn:GetWorld(),world) and baseline_scope(),'free origin scope changed before snapshot')
                return relative(math3d,scene)
            end
            result.restore_scene=function(expected,pose)
                assert(same(pawn:GetWorld(),world) and baseline_scope(),'free origin scope changed before restore')
                expected=math3d.transform(expected);pose=math3d.transform(pose)
                assert(math3d.close(relative(math3d,scene),expected),'free origin was superseded before restore')
                scene:K2_SetRelativeTransform(pose,false,{},true)
                assert(same(pawn:GetWorld(),world) and baseline_scope()
                    and math3d.close(relative(math3d,scene),pose),'free origin restore readback failed')
                return true
            end
            result.baseline_ready=true
        end)
        if not okay then result.baseline_ready=false;result.read_scene=nil;result.origin_identity=nil end
        return result
    end
    local function grip_context(ctx)
        ctx.grip_allowed=false
        ctx.view_movement_allowed=false;ctx.view_movement_reason='dedicated view movement disabled'
        if not config.grip_controls or config.grip_controls.enabled~=true then return end
        local pawn,pc=ctx.pawn,ctx.pc
        ctx.grip_identity=table.concat({tostring(pawn:GetWorld():GetAddress()),tostring(pc:GetAddress()),tostring(pawn:GetAddress())},':')
        -- Menu-only fallback can bind input but cannot authorize camera movement
        -- until the complete native Camera/Scene/hand hierarchy is checked here.
        local okay,problem=pcall(function()
            assert(local_vr_owner(pc,pawn),'local VR owner changed')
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
            local movement_menu=menu
            local function movement_reason()
                if not local_vr_owner(pc,pawn) then return 'local VR owner changed' end
                if not same(camera:GetAttachParent(),scene) or not same(scene:GetAttachParent(),parent)
                    or not same(camera:GetOwner(),pawn) or not same(scene:GetOwner(),pawn)
                    or not same(parent:GetOwner(),pawn) then return 'VR camera hierarchy changed' end
                if ctx.grip_mode_known~=true then return 'native camera mode is unknown' end
                if not same(menu,movement_menu) or not valid(movement_menu)
                    or not same(movement_menu:GetWorld(),pawn:GetWorld()) then return 'menu binding changed' end
                if movement_menu.bVisible~=false or movement_menu.bLeftDrag~=false or movement_menu.bRightDrag~=false
                    or not valid(movement_menu.Widget) or movement_menu.Widget:GetCollisionEnabled()~=0 then
                    return 'native menu visibility, drag or collision is active'
                end
                for _,name in ipairs(primary and {primary} or {'Left','Right'}) do
                    local hand=hands[name]
                    if not valid(hand) or not same(hand:GetOwner(),pawn) or not same(hand:GetAttachParent(),hand_parents[name])
                        or hand:IsTracked()~=true then return 'selected controller tracking or hierarchy changed' end
                end
                if ctx.menu_open~=false then return 'menu state is open or unknown' end
                if ctx.tracking~=true or not tracking() then return 'HMD tracking is unavailable' end
                if pawn.bVRReady~=true then return 'native VR is not ready' end
                if ctx.in_dance==true or (valid(pc.DanceManager) and valid(pc.DanceManager.MyDanceSystem)) then return 'dance owns the camera' end
                if pawn.bHBlending~=false then return 'bHBlending='..tostring(pawn.bHBlending) end
                if native.grab_index(pawn)~=0 then return 'native GrabIndex='..tostring(native.grab_index(pawn)) end
                -- Native POV replaces ViewTarget with its selected camera actor.
                -- The manager/participant checks below remain authoritative.
                if ctx.in_pov~=true and not same(pc:GetViewTarget(),pawn) then return 'non-POV ViewTarget is not the local VRPawn' end
                -- Whole-Pawn translation and turn use the controller's current
                -- tracking parent directly. Automatic eye calibration may be
                -- unavailable without making those native camera moves unsafe.
                if ctx.in_pov==true and ctx.in_h_mode~=true then return 'native H mode is not active' end
                if ctx.in_pov==true then
                    local manager=ctx.manager
                    if not exact(manager,paths.manager) or not same(manager:GetOwner(),pc)
                        or not same(manager:GetWorld(),pawn:GetWorld()) or manager.bInPOV~=true or not room_state(pawn) then
                        return 'native local H-POV binding changed'
                    end
                    local component=manager.PovComp
                    if not valid(component) then return 'native POV participant component unavailable' end
                    local index=component.POVCurrentIndex
                    if not math3d.finite(index) or index~=math.floor(index) then return 'native POV participant index unavailable' end
                    local participant=selected(component.PovAnimInstanceList,index)
                    if not valid(participant) or not valid(participant.Camera)
                        or ctx.target_key~=tostring(index)..':'..tostring(participant:GetAddress())..':'..tostring(participant.Camera:GetAddress()) then
                        return 'native POV participant changed'
                    end
                    local view=pc:GetViewTarget()
                    if not same(view,pawn) and not same(view,manager) and not same(view,participant) then
                        return 'POV ViewTarget is outside the verified local participant path'
                    end
                end
                -- Native GrabStart/Grabing do not test bOperateDisabled. This
                -- permission changes only the camera Pawn, never AvatarMove,
                -- role/card interaction, the H action or the native flag.
                return nil
            end
            local function current()
                local reason=movement_reason()
                assert(reason==nil,'VR view movement blocked: '..tostring(reason))
            end
            local function actor_pose()
                -- GetActorTransform is the C++/AS script alias. The actual
                -- reflected Actor UFunction is GetTransform; no K2 getter exists.
                local getter=StaticFindObject('/Script/Engine.Actor:GetTransform')
                assert(valid(getter),'native Actor GetTransform reflection unavailable')
                return math3d.transform(getter(pawn))
            end
            ctx.grip_sample=function(name)
                current()
                local hand=assert(hands[name],'invalid hand')
                assert(valid(hand) and same(hand:GetAttachParent(),hand_parents[name]),'hand parent changed')
                return {position=math3d.vec(hand.RelativeLocation),parent=math3d.transform(hand_parents[name]:K2_GetComponentToWorld()),
                    pawn=actor_pose(),eye=math3d.vec(camera:K2_GetComponentLocation()),tracked=hand:IsTracked()==true}
            end
            ctx.grip_move=function(old,proposed)
                current();old=math3d.vec(old);proposed=math3d.vec(proposed)
                local actual=math3d.vec(pawn:K2_GetActorLocation())
                for _,axis in ipairs({'X','Y','Z'}) do assert(math.abs(actual[axis]-old[axis])<0.01,'Pawn moved before drag write') end
                -- IsValidMoveLocation is an internal AS helper. Reproduce its
                -- engine trace contract through the actual reflected function.
                local library=StaticFindObject('/Script/Engine.Default__KismetSystemLibrary')
                local trace=StaticFindObject('/Script/Engine.KismetSystemLibrary:SphereTraceSingleForObjects')
                assert(valid(library) and valid(trace),'native Grip collision reflection unavailable')
                local out={}
                local hit=trace(library,pawn,{X=old.X,Y=old.Y,Z=old.Z+100},
                    {X=proposed.X,Y=proposed.Y,Z=proposed.Z+100},8,{10},false,{},0,out,true,
                    {R=1,G=0,B=0,A=1},{R=0,G=1,B=0,A=1},5)
                assert(type(hit)=='boolean','native Grip collision hit result is not boolean')
                local safe
                if hit then
                    local location,normal=math3d.vec(out.Location),math3d.vec(out.Normal)
                    safe={X=location.X+normal.X,Y=location.Y+normal.Y,Z=location.Z+normal.Z-100}
                else safe={X=proposed.X,Y=proposed.Y,Z=proposed.Z} end
                local distance=math.sqrt((safe.X-old.X)^2+(safe.Y-old.Y)^2+(safe.Z-old.Z)^2)
                assert(distance<=(config.grip_controls.max_step_cm or 25)+0.01,'collision result exceeds drag step bound')
                current()
                assert(pawn:K2_SetActorLocation(safe,false,{},true)==true,'Pawn translation was refused')
                return math3d.vec(pawn:K2_GetActorLocation())
            end
            ctx.grip_clench=function(left,right)
                assert(local_vr_owner(pc,pawn),'hand display owner changed')
                native.clench(pawn,left,right)
            end
            local speed=native.move_speed(pawn)
            assert(math3d.finite(speed) and speed>=0 and speed<=1,'native move speed unavailable')
            ctx.grip_gain=4*(0.5+speed) -- magnitude; module applies opposite-hand translation
            ctx.view_movement_reason=movement_reason()
            ctx.view_movement_allowed=ctx.view_movement_reason==nil
            ctx.grip_allowed=ctx.view_movement_allowed
            ctx.view_rotate=function(yaw_degrees,pitch_degrees,pitch_limit)
                current()
                assert(native_trigger_priority(ctx)==false and not menu_capture_owner(ctx,menu_click_state),
                    'native preview or owned UI press blocks stick rotation')
                assert(math3d.finite(yaw_degrees) and math.abs(yaw_degrees)<=30,'invalid continuous yaw step')
                assert(math3d.finite(pitch_degrees) and math.abs(pitch_degrees)<=30,'invalid continuous pitch step')
                assert(math3d.finite(pitch_limit) and pitch_limit>0 and pitch_limit<=90,'invalid pitch limit')
                local setter=StaticFindObject('/Script/Engine.Actor:K2_SetActorTransform')
                assert(valid(setter),'native Actor transform setter reflection unavailable')
                local old=actor_pose()
                local eye=math3d.vec(camera:K2_GetComponentLocation())
                local yaw=math3d.yaw(yaw_degrees)
                local hmd_pitch=config.view_rotation and config.view_rotation.hmd_aligned_pitch==true
                local rotation,target_pitch,applied_pitch
                if hmd_pitch and math.abs(pitch_degrees)>0.000001 then
                    local cam_ok,cam_pose=pcall(function()return math3d.transform(camera:K2_GetComponentToWorld())end)
                    if cam_ok and cam_pose then
                        local fwd=math3d.rotate(cam_pose.Rotation,{X=1,Y=0,Z=0})
                        local hlen=math.sqrt(fwd.X*fwd.X+fwd.Y*fwd.Y)
                        if hlen>0.01 then
                            local fx,fy=fwd.X/hlen,fwd.Y/hlen
                            local up=math3d.rotate(old.Rotation,{X=0,Y=0,Z=1})
                            local current_pitch=math.atan(-(up.X*fx+up.Y*fy),up.Z)*180/math.pi
                            target_pitch=math.max(-pitch_limit,math.min(pitch_limit,current_pitch+pitch_degrees))
                            applied_pitch=target_pitch-current_pitch
                            local half=applied_pitch*math.pi/360
                            local s,c=math.sin(half),math.cos(half)
                            local q_pitch=math3d.quat({X=fy*s,Y=-fx*s,Z=0,W=c})
                            rotation=math3d.mul(yaw,math3d.mul(q_pitch,old.Rotation))
                            local new_up=math3d.rotate(rotation,{X=0,Y=0,Z=1})
                            local total_tilt=math.acos(math.max(-1,math.min(1,new_up.Z)))*180/math.pi
                            if total_tilt>pitch_limit+0.01 then
                                applied_pitch=0;target_pitch=current_pitch
                                rotation=math3d.mul(yaw,old.Rotation)
                            end
                        end
                    end
                end
                if not rotation then
                    local current_pitch=math3d.pitch_degrees(old.Rotation)
                    target_pitch=math.max(-pitch_limit,math.min(pitch_limit,current_pitch+pitch_degrees))
                    applied_pitch=target_pitch-current_pitch
                    local pitch=math3d.from_rotator({Pitch=applied_pitch,Yaw=0,Roll=0})
                    rotation=math3d.mul(math3d.mul(yaw,old.Rotation),pitch)
                end
                local delta=math3d.mul(rotation,math3d.inverse(old.Rotation))
                local changed=math.abs(yaw_degrees)>0.000001 or math.abs(applied_pitch)>0.000001
                if not changed then return {changed=false,pitch=target_pitch} end
                local offset=math3d.rotate(delta,{X=old.Translation.X-eye.X,Y=old.Translation.Y-eye.Y,Z=old.Translation.Z-eye.Z})
                local pose={Translation={X=eye.X+offset.X,Y=eye.Y+offset.Y,Z=eye.Z+offset.Z},
                    Rotation=rotation,Scale3D=old.Scale3D}
                assert(setter(pawn,pose,false,{},true)==true,'Pawn continuous rotation was refused')
                return {changed=true,pitch=target_pitch,yaw_delta=yaw_degrees,pitch_delta=applied_pitch}
            end
            ctx.view_level=function()
                current()
                local setter=StaticFindObject('/Script/Engine.Actor:K2_SetActorTransform')
                assert(valid(setter),'native Actor transform setter reflection unavailable')
                local old=actor_pose()
                if math.abs(old.Rotation.X)<0.0001 and math.abs(old.Rotation.Y)<0.0001 then
                    return {changed=false,pitch=0}
                end
                local eye=math3d.vec(camera:K2_GetComponentLocation())
                local leveled=math3d.yaw(math3d.yaw_degrees(old.Rotation))
                local delta=math3d.mul(leveled,math3d.inverse(old.Rotation))
                local offset=math3d.rotate(delta,{X=old.Translation.X-eye.X,Y=old.Translation.Y-eye.Y,Z=old.Translation.Z-eye.Z})
                local pose={Translation={X=eye.X+offset.X,Y=eye.Y+offset.Y,Z=eye.Z+offset.Z},
                    Rotation=leveled,Scale3D=old.Scale3D}
                assert(setter(pawn,pose,false,{},true)==true,'Pawn horizon level was refused')
                return {changed=true,pitch=0}
            end
            ctx.view_turn=function(degrees)
                local result=ctx.view_rotate(degrees,0,90)
                return type(result)=='table' and result.changed==true
            end
            ctx.pov_turn=function(degrees)
                assert(ctx.in_pov==true,'POV turn is not ready')
                return ctx.view_turn(degrees)
            end
        end)
        if not okay then
            ctx.grip_allowed=false;ctx.view_movement_allowed=false
            ctx.grip_error=tostring(problem);ctx.view_movement_reason=ctx.grip_error
        end
    end
    local function view_rotation_context(ctx)
        ctx.view_rotation_allowed=false
        local options=config.view_rotation or {}
        if options.enabled==false then ctx.view_rotation_reason='disabled';return end
        ctx.view_rotation_identity=ctx.grip_identity
        ctx.view_rotation_mode=(ctx.in_h_mode==true and 'H:' or 'idle:')..tostring(ctx.grip_mode or 'unknown')
        local okay,problem=pcall(function()
            assert(local_vr_owner(ctx.pc,ctx.pawn),'local VR view owner changed')
            local hand=primary_hand()
            local mc
            if hand=='Right' then mc=ctx.pawn.R_MC_Hand else mc=ctx.pawn.L_MC_Hand end
            assert(valid(mc) and same(mc:GetOwner(),ctx.pawn),'selected rotation controller unavailable')
            assert(mc:IsTracked()==true,'selected stick controller tracking unavailable')
            local clock_library=find_cached('/Script/Engine.Default__GameplayStatics')
            local clock=find_cached('/Script/Engine.GameplayStatics:GetRealTimeSeconds')
            assert(valid(clock_library) and valid(clock),'native view clock unavailable')
            local now=clock(clock_library,ctx.pawn)
            assert(math3d.finite(now) and now>=0,'invalid native view clock')
            ctx.view_rotation_time=now
            ctx.view_rotation_allowed=ctx.in_h_mode==true and ctx.view_movement_allowed==true and ctx.in_dance~=true
                and ctx.native_trigger_priority==false and ctx.menu_pointer_pressed~=true
            ctx.view_rotation_reason=ctx.view_movement_reason
                or ((ctx.native_trigger_priority~=false or ctx.menu_pointer_pressed==true) and 'native preview or owned UI press blocks stick rotation' or nil)
        end)
        if not okay then ctx.view_rotation_allowed=false;ctx.view_rotation_reason=tostring(problem) end
    end
    local function singlehand_context(ctx)
        ctx.singlehand_allowed=false;ctx.singlehand_camera_allowed=false
        ctx.singlehand_tracked=false;ctx.singlehand_menu_allowed=false
        if not config.singlehand or config.singlehand.enabled~=true then return end
        local pawn,pc=ctx.pawn,ctx.pc
        ctx.singlehand_identity=ctx.grip_identity
        ctx.singlehand_mode=table.concat({ctx.grip_mode or 'unknown',ctx.in_dance and 'dance' or 'room',
            tostring(ctx.menu_open),tostring(ctx.menu_visible)},':')
        local okay,problem=pcall(function()
            assert(local_vr_owner(pc,pawn),'local VR owner changed')
            local hand=config.singlehand.hand
            if hand==nil then hand='Right' end
            assert(hand=='Left' or hand=='Right','invalid single-hand preset')
            local component
            if hand=='Right' then component=pawn.R_MC_Hand else component=pawn.L_MC_Hand end
            assert(valid(component) and same(component:GetOwner(),pawn),'selected hand component unavailable')
            ctx.singlehand_tracked=component:IsTracked()==true
            ctx.singlehand_allowed=ctx.grip_mode_known==true and ctx.grip_mode~=nil and ctx.tracking==true
                and pawn.bVRReady==true and pawn.bHBlending==false and ctx.singlehand_tracked
            ctx.singlehand_camera_allowed=ctx.singlehand_allowed and native.grab_index(pawn)==0 and ctx.native_trigger_priority==false
            -- Menu access does not require permission to move the camera.
            -- The native menu wrapper retains its own mode/blend guards.
            ctx.singlehand_menu_allowed=ctx.tracking==true and pawn.bVRReady==true and ctx.singlehand_tracked
                and (not ctx.in_dance or ctx.menu_allowed==true)
            ctx.menu_ready=ctx.singlehand_menu_allowed
                and ctx.menu_toggle_ready==true
        end)
        if not okay then ctx.singlehand_allowed=false;ctx.singlehand_camera_allowed=false
            ctx.menu_ready=false;ctx.singlehand_error=tostring(problem) end
    end
    local function dance_command(ctx)
        local d=ctx and ctx.dance
        if not ctx or ctx.in_dance~=true or not d or d.owned~=true or ctx.menu_open~=false
            or not valid(d.manager) or not valid(d.system) or not same(d.manager.MyDanceSystem,d.system)
            or d.system.PlayerID~=d.player_id or not same(d.system:GetWorld(),ctx.pawn:GetWorld())
            or not same(d.manager:GetWorld(),ctx.pawn:GetWorld())
            or not local_vr_owner(ctx.pc,ctx.pawn) then return false end
        local path='/Script/Angelscript.A_DanceManager:InputEvent__IA_Menu_Open_'..primary_hand()
        local fn=StaticFindObject(path)
        assert(valid(fn),'original dance view input wrapper unavailable')
        fn(d.manager,{},0,0,nil)
        return true
    end
    local function visibility_context(ctx)
        if not ctx or not local_vr_owner(ctx.pc,ctx.pawn) then return nil end
        ctx.in_h_mode=room_state(ctx.pawn)
        local dance=ctx.pc.DanceManager
        ctx.in_dance=valid(dance) and valid(dance.MyDanceSystem)
        return ctx
    end
    return {refresh=refresh,observe=observe,observe_menu=observe_menu,command=command,dance_command=dance_command,
        visibility_context=visibility_context,
        menu_command=menu_command,menu_trigger_tick=menu_trigger_tick,stop_grab=stop_grab,reset=clear,
        input_context=function(ctx)
            if not ctx or not local_vr_owner(ctx.pc,ctx.pawn) then return nil end
            ctx.menu_command=function(right)return menu_command(ctx,right)end
            ctx.stop_grab=function()return stop_grab(ctx)end
            ctx.in_h_mode=room_state(ctx.pawn)
            ctx.native_trigger_priority=native_trigger_priority(ctx)
            ctx.menu_open=nil
            ctx.menu_visible=nil
            ctx.menu_toggle_ready=false;ctx.menu_primary_active=false;ctx.menu_click_route_ready=false;ctx.ui_trigger_hover=nil
            local state=menu_click_state
            ctx.menu_pointer_pressed=menu_capture_owner(ctx,state)==true
            local invalid_press=state~=nil and state.pressed==true and not ctx.menu_pointer_pressed
            ctx.in_dance=ctx.in_dance==true;ctx.dance=nil
            ctx.menu_allowed=ctx.in_pov==true and ctx.in_h_mode==true and not ctx.in_dance
            ctx.default_input_active=default_active(ctx)
            if needs_menu() and valid(menu) and same(menu:GetWorld(),ctx.pawn:GetWorld()) then
                menu_initial_hidden_collision(ctx)
                ctx.menu_visible=menu.bVisible
                -- Pointer hover/collision controls locomotion safety, not the
                -- ability to open a startup-hidden native menu for the first time.
                ctx.menu_toggle_ready=type(menu.bVisible)=='boolean'
                if config.singlehand and config.singlehand.enabled==true then
                    local hand=config.singlehand.hand or 'Right'
                    ctx.menu_primary_active=menu.bVisible==true and menu.bActiveMenuHandRight==(hand=='Right')
                    if hand=='Right' or hand=='Left' then ctx.ui_trigger_hover=visible_ui_hover(ctx,hand) end
                    if not invalid_press and (menu.bVisible==true or ctx.ui_trigger_hover==true or ctx.menu_pointer_pressed) then
                        local bound=menu_hand_binding(ctx,hand=='Right')
                        ctx.menu_click_route_ready=(ctx.menu_primary_active or ctx.menu_pointer_pressed
                            or (menu.bVisible==false and ctx.native_trigger_priority==false and ctx.ui_trigger_hover==true)) and bound
                    end
                else
                    local left,right=visible_ui_hover(ctx,'Left'),visible_ui_hover(ctx,'Right')
                    if left==true or right==true then ctx.ui_trigger_hover=true
                    elseif left==false and right==false then ctx.ui_trigger_hover=false end
                end
                if menu.bVisible==false and menu.bLeftDrag==false and menu.bRightDrag==false and valid(menu.Widget)
                    and menu.Widget:GetCollisionEnabled()==0 then
                    ctx.menu_open=false
                else ctx.menu_open=true end
            end
            if config.dance_menu and config.dance_menu.enabled==true and local_vr_owner(ctx.pc,ctx.pawn)
                and same(ctx.pc,room) then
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
            -- is still active. Missing drag/collision data keeps movement off;
            -- hover independently gives visible UI priority for Trigger only.
            grip_context(ctx)
            view_rotation_context(ctx)
            singlehand_context(ctx)
            return ctx
        end}
end
return M
