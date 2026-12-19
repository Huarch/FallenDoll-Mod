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
    local direction='OpenMenuAnimationTimeline__Direction_F4D0C4BE48003D10F4D5A5A12891BED6'
    local function find(path)
        local value=StaticFindObject(path)
        assert(valid(value),'native interface unavailable: '..path)
        return value
    end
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
            and same(d.menu.Widget,s.widget) and same(d.menu.OpenMenuAnimationTimeline,s.timeline)
            and same(s.widget:GetOwner(),s.menu) and same(s.timeline:GetOwner(),s.menu)
            and same(s.widget:GetWorld(),s.world) and same(s.timeline:GetWorld(),s.world)
            and same(s.menu:GetWorld(),s.world) and same(s.main:GetWorld(),s.world)
            and same(s.manager:GetWorld(),s.world) and same(s.system:GetWorld(),s.world)
            and same(s.key_input:GetOwner(),s.manager) and same(s.enhanced_input:GetOwner(),s.manager)
            and same(s.key_input:GetWorld(),s.world) and same(s.enhanced_input:GetWorld(),s.world)
    end
    local function menu_transition(s,opening,right)
        assert(local_binding(s.pc,s.pawn,s.world) and same(s.menu:GetWorld(),s.world)
            and same(s.menu.Widget,s.widget) and same(s.menu.OpenMenuAnimationTimeline,s.timeline),
            'native dance menu components changed')
        if opening then
            assert(type(right)=='boolean' and s.menu.bVisible==false,'native menu opening state changed')
            local aim
            if right then aim=s.pawn.R_MC_Aim else aim=s.pawn.L_MC_Aim end
            assert(same(aim,s.aim) and same(aim:GetOwner(),s.pawn) and same(aim:GetWorld(),s.world),
                'selected menu Aim component changed')
            -- Exact ShowUI state route; preserve the original timeline delegates
            -- and current progress. Never call its unreflected AS helper.
            s.menu.bVisible=true;s.menu.bActiveMenuHandRight=right
            s.api.hidden(s.menu,false)
            s.api.collision(s.widget,1) -- QueryOnly, as the native ShowUI helper.
            s.menu.MotionControllerAimRef=aim
            s.menu[direction]=0
            assert(s.menu.bVisible==true and s.menu.bActiveMenuHandRight==right
                and same(s.menu.MotionControllerAimRef,aim) and s.menu[direction]==0
                and s.widget:GetCollisionEnabled()==1,'native menu opening state did not retain values')
            s.api.play(s.timeline)
            assert(s.menu.bVisible==true,'native menu did not become visible')
        else
            -- Native HiddenUI leaves collision and actor visibility to the
            -- existing timeline Finished callback, after the reverse animation.
            s.menu.bVisible=false;s.menu[direction]=1
            assert(s.menu.bVisible==false and s.menu[direction]==1,'native menu closing state did not retain values')
            s.api.reverse(s.timeline)
        end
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
            return type(trigger)=='number' and trigger==trigger and trigger>=-0.01 and trigger<=0.25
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
        if s.key_suspended then s.api.push(s.api.input_library,s.pc,s.key_input);s.key_suspended=false end
        if s.enhanced_suspended then s.api.push(s.api.input_library,s.pc,s.enhanced_input);s.enhanced_suspended=false end
        state=nil
        report('menu closed; owned dance inputs returned; view restored when still owned; automatic dancer outfit refresh unavailable (unreflected helper)')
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
        assert(same(d.menu:GetWorld(),ctx.pawn:GetWorld()) and same(d.main:GetWorld(),ctx.pawn:GetWorld()),
            'original menu/widget world mismatch')
        assert(valid(d.manager.DanceKeyInputComp) and valid(d.manager.DanceEnhancedInputComp),
            'native dance input components unavailable')
        assert(same(d.manager.DanceKeyInputComp:GetOwner(),d.manager)
            and same(d.manager.DanceEnhancedInputComp:GetOwner(),d.manager)
            and same(d.manager.DanceKeyInputComp:GetWorld(),ctx.pawn:GetWorld())
            and same(d.manager.DanceEnhancedInputComp:GetWorld(),ctx.pawn:GetWorld())
            and same(d.manager:GetWorld(),ctx.pawn:GetWorld()) and same(d.system:GetWorld(),ctx.pawn:GetWorld())
            and not same(d.manager.DanceKeyInputComp,d.manager.DanceEnhancedInputComp),
            'native dance input ownership mismatch')
        find('/Script/Engine.PlayerController:GetViewTarget')
        find('/Script/Engine.PlayerController:SetViewTargetWithBlend')
        local api={input_library=find('/Script/AngelscriptCode.Default__PlayerControllerInputScriptMixinLibrary'),
            pop=find('/Script/AngelscriptCode.PlayerControllerInputScriptMixinLibrary:PopInputComponent'),
            push=find('/Script/AngelscriptCode.PlayerControllerInputScriptMixinLibrary:PushInputComponent'),
            hidden=find('/Script/Engine.Actor:SetActorHiddenInGame'),
            collision=find('/Script/Engine.PrimitiveComponent:SetCollisionEnabled'),
            play=find('/Script/Engine.TimelineComponent:Play'),reverse=find('/Script/Engine.TimelineComponent:Reverse'),
            select=find('/Script/Angelscript.U_VR_UI_Main:SetOnSelected_Event')}
        local widget,timeline=d.menu.Widget,d.menu.OpenMenuAnimationTimeline
        assert(valid(widget) and valid(timeline) and same(widget:GetOwner(),d.menu)
            and same(timeline:GetOwner(),d.menu) and same(widget:GetWorld(),ctx.pawn:GetWorld())
            and same(timeline:GetWorld(),ctx.pawn:GetWorld()),'native menu widget/timeline ownership unavailable')
        assert(type(d.menu.bVisible)=='boolean' and d.menu.bVisible==false
            and widget:GetCollisionEnabled()==0 and (d.menu[direction]==0 or d.menu[direction]==1),
            'native menu/timeline is not ready')
        local index=d.manager.VR_ViewIndex
        assert(type(index)=='number' and index==math.floor(index) and index>=-1 and index<=4,
            'unsupported native dance view index')
        local target=ctx.pc:GetViewTarget()
        assert(valid(target) and same(target:GetWorld(),ctx.pawn:GetWorld()),'current view target unavailable')
        return d,index,target,api,widget,timeline
    end
    local function toggle(ctx,right)
        if state then
            if not matching(ctx,state) then report('toggle refused: dance binding changed');return false end
            if ctx.menu_visible==true and state.menu.bVisible==true then menu_transition(state,false);state.closing=true;return true end
            report('toggle ignored while the owned menu is closing');return false
        end
        if not ctx or ctx.menu_open~=false then report('wait for the existing menu to finish closing');return false end
        local d,index,target,api,widget,timeline=preflight(ctx)
        assert(type(right)=='boolean','invalid menu hand')
        local aim
        if right then aim=ctx.pawn.R_MC_Aim else aim=ctx.pawn.L_MC_Aim end
        assert(valid(aim) and same(aim:GetOwner(),ctx.pawn) and same(aim:GetWorld(),ctx.pawn:GetWorld()),
            'selected native menu Aim component unavailable')
        state={key=ctx.key,pc=ctx.pc,pawn=ctx.pawn,world=ctx.pawn:GetWorld(),manager=d.manager,
            system=d.system,character=d.system.Character,menu=d.menu,main=d.main,custom=d.custom,player_id=d.player_id,
            view_index=index,view_target=target,key_input=d.manager.DanceKeyInputComp,
            enhanced_input=d.manager.DanceEnhancedInputComp,key_suspended=false,enhanced_suspended=false,
            api=api,widget=widget,timeline=timeline,aim=aim,
            view_written=false,page_ready=false,closing=false}
        -- Exact PopDanceInput order; track partial engine-side failures too.
        state.enhanced_suspended=true;api.pop(api.input_library,ctx.pc,state.enhanced_input)
        state.key_suspended=true;api.pop(api.input_library,ctx.pc,state.key_input)
        if not same(target,ctx.pawn) then
            state.view_written=true
            ctx.pc:SetViewTargetWithBlend(ctx.pawn,0,0,0,false)
            assert(same(ctx.pc:GetViewTarget(),ctx.pawn),'temporary VR menu view did not take effect')
        end
        menu_transition(state,true,right)
        report('wardrobe opened in native VR view; dance state and operation guards preserved')
        return true
    end
    local function tick(ctx)
        if not state then return end
        if not matching(ctx,state) then state=nil;report('dance ended/replaced; old references discarded');return end
        if ctx.menu_visible==false then state.closing=true end
        if ctx.tracking~=true and not state.closing then menu_transition(state,false);state.closing=true end
        if state.closing then restore(ctx);return end
        if not same(state.pc:GetViewTarget(),state.pawn) then
            -- An external camera change takes ownership; close our UI, preserve it.
            menu_transition(state,false);state.closing=true;return
        end
        if not state.page_ready and state.main.bShowingUI==false and state.main.bHidingUI==false then
            if state.main.MenuIndex~=2 then state.api.select(state.main,2) end
            if state.main.MenuIndex==2 and state.main.bShowingUI==false and state.main.bHidingUI==false then
                state.page_ready=true
                report('native wardrobe page ready; existing UI events own outfit application; automatic dancer refresh unavailable')
            end
        end
    end
    return {
        toggle=function(ctx,right)
            local okay,result=pcall(toggle,ctx,right)
            if okay then return result end
            if state then
                state.closing=true
                if matching(ctx,state) then pcall(function()menu_transition(state,false)end) end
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
