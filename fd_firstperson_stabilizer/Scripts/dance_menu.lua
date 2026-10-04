-- A separate menu transaction for a verified local dancer, never H-scene POV.
-- Suspend only its two native dance input components; preserve the animation.
local M={}
local function valid(o)
    local okay,value=pcall(function() return o~=nil and o:IsValid() end)
    return okay and value==true
end
local function same(a,b)
    if not valid(a) or not valid(b) then return false end
    local okay,value=pcall(function() return a:GetAddress()==b:GetAddress() end)
    return okay and value
end
local function local_binding(pc,pawn,world)
    -- Native VRRoom owns a separate VRPawn and sets the view target without
    -- possessing it. GetPawn may therefore be another avatar or nil.
    local okay,value=pcall(function()
        if not valid(pc) or not valid(pawn) then return false end
        world=world or pawn:GetWorld()
        return valid(world) and pc:IsLocalController()==true
            and same(pc.VRPawn,pawn) and same(pawn:GetOwner(),pc)
            and same(pc:GetWorld(),world) and same(pawn:GetWorld(),world)
    end)
    return okay and value==true
end
function M.open(config,log)
    local options=config.dance_menu or {}
    local state,last
    local function report(message)
        if last~=message then last=message;log('DANCE MENU: '..message) end
    end
    local function matching(ctx,s)
        local d=ctx and ctx.dance
        return d and d.owned==true and ctx.key==s.key
            and same(ctx.pc,s.pc) and same(ctx.pawn,s.pawn) and same(d.manager,s.manager)
            and same(d.system,s.system) and same(d.menu,s.menu) and same(d.main,s.main)
            and local_binding(ctx.pc,ctx.pawn,s.world)
            and same(d.manager.MyDanceSystem,s.system) and d.system.PlayerID==s.player_id
            and same(d.manager.DanceKeyInputComp,s.key_input)
            and same(d.manager.DanceEnhancedInputComp,s.enhanced_input)
    end
    local release_keys
    local function released(ctx)
        if config.singlehand and config.singlehand.enabled==true then
            local hand=config.singlehand.hand
            if hand==nil then hand='Right' end
            assert(hand=='Left' or hand=='Right','invalid selected dance hand')
            local prefix='OculusTouch_'..hand..'_'
            for _,suffix in ipairs({hand=='Right' and 'A_Click' or 'X_Click',
                hand=='Right' and 'B_Click' or 'Y_Click','Thumbstick_Click'}) do
                local down=ctx.pc:IsInputKeyDown({KeyName=FName(prefix..suffix)})
                if type(down)~='boolean' or down then return false end
            end
            local trigger=ctx.pc:GetInputAnalogKeyState({KeyName=FName(prefix..'Trigger_Axis')})
            return type(trigger)=='number' and trigger==trigger and trigger>=0 and trigger<=0.25
        end
        if not release_keys then
            release_keys={}
            for _,name in ipairs({'OculusTouch_Left_X_Click','OculusTouch_Right_A_Click',
                'OculusTouch_Left_Y_Click','OculusTouch_Right_B_Click','Gamepad_FaceButton_Right',
                'A','E','Escape','One','Two','Three','Four','SpaceBar','P'}) do
                release_keys[#release_keys+1]={KeyName=FName(name)}
            end
        end
        for _,key in ipairs(release_keys) do
            local down=ctx.pc:IsInputKeyDown(key)
            if type(down)~='boolean' or down then return false end
        end
        return true
    end
    local function restore(ctx)
        local s=state
        if not s then return end
        if not matching(ctx,s) then
            state=nil;report('old/replaced dance references discarded; no old camera or inputs restored');return
        end
        if ctx.menu_open~=false or not released(ctx) then
            report('waiting for menu collision/hover to close and dance keys to release');return
        end
        -- Camera ownership and input ownership are separate. A legitimate camera
        -- change must not strand the original dance inputs after our suspension.
        if s.view_written and s.manager.VR_ViewIndex==s.view_index
            and same(s.pc:GetViewTarget(),s.pawn) and valid(s.view_target)
            and same(s.view_target:GetWorld(),s.world) then
            s.pc:SetViewTargetWithBlend(s.view_target,0,0,0,false)
        end
        if s.inputs_suspended then
            s.manager:PushDanceInput(s.pc);s.inputs_suspended=false
        end
        state=nil
        if options.refresh_dancer_on_close~=false and same(s.manager.MyDanceSystem,s.system)
            and s.system.PlayerID==s.player_id and same(s.system.Character,s.character)
            and same(s.system.Character:GetWorld(),s.world) then
            s.system:RefreshCharacter() -- existing dancer only; no spawn/restart
        end
        report('menu closed; owned dance inputs returned; original view restored when still owned')
    end
    local function preflight(ctx)
        local d=ctx.dance
        assert(options.enabled==true and ctx.in_dance==true and ctx.menu_allowed==true
            and ctx.tracking==true and d and d.owned==true,'local dancer menu context is unavailable')
        assert(local_binding(ctx.pc,ctx.pawn),'local VR Pawn ownership is unavailable')
        assert(ctx.in_h_mode==false and ctx.pawn.bOperateDisabled==true and ctx.pawn.bHBlending==false,
            'dance interaction guards are not ready; no input flags changed')
        assert(valid(d.menu) and valid(d.main) and valid(d.custom) and valid(d.system.Character),
            'original dance/menu/wardrobe references are unavailable')
        assert(valid(d.manager.DanceKeyInputComp) and valid(d.manager.DanceEnhancedInputComp),
            'native dance input components unavailable')
        assert(same(d.manager.DanceKeyInputComp:GetOwner(),d.manager)
            and same(d.manager.DanceEnhancedInputComp:GetOwner(),d.manager)
            and not same(d.manager.DanceKeyInputComp,d.manager.DanceEnhancedInputComp),
            'native dance input ownership mismatch')
        for _,path in ipairs({'/Script/Engine.PlayerController:GetViewTarget',
            '/Script/Engine.PlayerController:SetViewTargetWithBlend',
            '/Script/Angelscript.A_DanceManager:PopDanceInput',
            '/Script/Angelscript.A_DanceManager:PushDanceInput',
            '/Script/Angelscript.A_DanceSystem:RefreshCharacter',
            '/Script/Angelscript.A_VR_Actor_MainMenu:ShowUI',
            '/Script/Angelscript.A_VR_Actor_MainMenu:HiddenUI',
            '/Script/Angelscript.U_VR_UI_Main:SetOnSelected_Event',
            '/Script/Angelscript.U_VR_UI_Main:ReassertCurrentPage'}) do
            assert(valid(StaticFindObject(path)),'native interface unavailable: '..path)
        end
        local index=d.manager.VR_ViewIndex
        assert(type(index)=='number' and index==math.floor(index) and index>=-1 and index<=4,
            'unsupported native dance view index')
        local target=ctx.pc:GetViewTarget()
        assert(valid(target) and same(target:GetWorld(),ctx.pawn:GetWorld()),'current view target unavailable')
        return d,index,target
    end
    local function toggle(ctx,right)
        if state then
            if not matching(ctx,state) then report('toggle refused: dance binding changed');return false end
            if ctx.menu_visible==true then state.menu:HiddenUI();state.closing=true;return true end
            report('toggle ignored while the owned menu is closing');return false
        end
        if not ctx or ctx.menu_open~=false then report('wait for the existing menu to finish closing');return false end
        local d,index,target=preflight(ctx)
        state={key=ctx.key,pc=ctx.pc,pawn=ctx.pawn,world=ctx.pawn:GetWorld(),manager=d.manager,
            system=d.system,character=d.system.Character,menu=d.menu,main=d.main,custom=d.custom,player_id=d.player_id,
            view_index=index,view_target=target,key_input=d.manager.DanceKeyInputComp,
            enhanced_input=d.manager.DanceEnhancedInputComp,inputs_suspended=false,
            view_written=false,page_ready=false,closing=false}
        d.manager:PopDanceInput(ctx.pc);state.inputs_suspended=true
        if not same(target,ctx.pawn) then
            state.view_written=true
            ctx.pc:SetViewTargetWithBlend(ctx.pawn,0,0,0,false)
            assert(same(ctx.pc:GetViewTarget(),ctx.pawn),'temporary VR menu view did not take effect')
        end
        d.menu:ShowUI(right)
        assert(d.menu.bVisible==true,'native menu did not become visible')
        report('wardrobe opened in native VR view; dance state and operation guards preserved')
        return true
    end
    local function tick(ctx)
        if not state then return end
        if not matching(ctx,state) then state=nil;report('dance ended/replaced; old references discarded');return end
        if ctx.menu_visible==false then state.closing=true end
        if ctx.tracking~=true and not state.closing then state.menu:HiddenUI();state.closing=true end
        if state.closing then restore(ctx);return end
        if not same(state.pc:GetViewTarget(),state.pawn) then
            -- An external camera change takes ownership; close our UI, preserve it.
            state.menu:HiddenUI();state.closing=true;return
        end
        if not state.page_ready and state.main.bShowingUI==false and state.main.bHidingUI==false then
            if state.main.MenuIndex~=2 then state.main:SetOnSelected_Event(2) end
            if state.main.MenuIndex==2 and state.main.bShowingUI==false and state.main.bHidingUI==false then
                state.main:ReassertCurrentPage();state.custom:RefreshTable(0);state.page_ready=true
                report('native wardrobe page ready; dancer appearance synchronizes once on close')
            end
        end
    end
    return {
        toggle=function(ctx,right)
            local okay,result=pcall(toggle,ctx,right)
            if okay then return result end
            if state then
                state.closing=true
                if matching(ctx,state) then pcall(function() state.menu:HiddenUI() end) end
            end
            report('native menu unavailable: '..tostring(result));return false
        end,
        tick=function(ctx)
            local okay,problem=pcall(tick,ctx)
            if not okay then report('waiting after a native interface failure: '..tostring(problem)) end
        end,
        discard=function()state=nil end, -- map travel: never touch old pointers
        active=function()return state~=nil end,
    }
end
return M
