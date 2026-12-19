local native=(function()
    local src=debug.getinfo(1,'S').source
    if src:sub(1,1)=='@' then
        local dir=src:sub(2):match('^(.*[/\\])')
        if dir then return dofile(dir..'native_vr.lua') end
    end
    return dofile('fd_firstperson_stabilizer/Scripts/native_vr.lua')
end)()
-- Native AS helpers are not Lua-callable. Use actual UFUNCTION entry points:
-- A_ClientHController.EventDragBody(double) and VR speed slider(float).
local M={}
local function finite(v)return type(v)=='number' and v==v and math.abs(v)<math.huge end
local function valid(o)local ok,v=pcall(function()return o~=nil and o:IsValid()end);return ok and v==true end
local function same(a,b)local ok,v=pcall(function()return valid(a) and valid(b) and a:GetAddress()==b:GetAddress()end);return ok and v==true end
local function selected_item(array,index)
    local n=array:GetArrayNum()
    if type(n)~='number' or n<1 or n>32 or index<0 or index>=n then return nil end
    local ordinal=0;local result
    array:ForEach(function(_,entry)
        if ordinal==index then result=entry:get();return true end
        ordinal=ordinal+1
    end)
    return result
end
local function clamp(v,a,b)return math.max(a,math.min(b,v))end
function M.open(config,log)
    log=log or function()end
    local keys,hand,last_reason,cached_widget,discovery_id,discovery_time
    local reflected={}
    local function find_cached(path)
        local v=reflected[path]
        if not valid(v)then v=StaticFindObject(path);reflected[path]=v end
        return v
    end
    local function exact(o,name)
        local class=find_cached('/Script/Angelscript.'..name)
        return valid(o) and valid(class) and o:IsA(class)
    end
    local function report(r)if r~=last_reason then last_reason=r;log('POSE ADAPTER: '..r)end end
    local function selected_mc(pawn,primary)
        if primary=='Right'then return pawn.R_MC_Hand else return pawn.L_MC_Hand end
    end
    local function pov_view_valid(ctx,manager)
        local view=ctx.pc:GetViewTarget()
        if same(view,ctx.pawn) then return true end
        if ctx.in_pov~=true then return false end
        if same(view,manager) then return true end
        local comp=manager.PovComp
        if not valid(comp) then return false end
        local idx=comp.POVCurrentIndex
        if type(idx)~='number' or idx~=math.floor(idx) then return false end
        local participant=selected_item(comp.PovAnimInstanceList,idx)
        return valid(participant) and same(view,participant)
    end
    local function owns(ctx,manager,performer,mc,primary)
        return exact(ctx.pc,'A_VR_RoomManager') and exact(ctx.pawn,'A_VR_MainPawn')
            and ctx.pc:IsLocalController()==true and same(ctx.pc.VRPawn,ctx.pawn) and same(ctx.pawn:GetOwner(),ctx.pc)
            and same(ctx.pc:GetWorld(),ctx.pawn:GetWorld()) and exact(manager,'A_VR_HManager')
            and same(manager:GetOwner(),ctx.pc) and same(manager:GetWorld(),ctx.pawn:GetWorld())
            and same(ctx.manager,manager) and same(manager.MyHPerformer,performer) and exact(performer,'A_HPerformer')
            and same(performer:GetWorld(),ctx.pawn:GetWorld()) and manager.IsDummy==false and manager.CurrAnimState==4
            and pov_view_valid(ctx,manager)
            and (ctx.in_pov~=true or manager.bInPOV==true)
            and valid(mc) and same(mc:GetOwner(),ctx.pawn) and same(mc:GetWorld(),ctx.pawn:GetWorld())
            and mc:IsTracked()==true and ctx.pawn.bVRReady==true and ctx.pawn.bHBlending==false
            and same(selected_mc(ctx.pawn,primary),mc)
            and native.grab_index(ctx.pawn)==0 and ctx.tracking==true and ctx.in_h_mode==true and ctx.in_dance~=true
            and ctx.menu_open==false and ctx.menu_visible==false
    end
    local function beneath(widget,root)
        local o=widget
        for _=1,32 do
            if same(o,root)then return true end
            if not valid(o)then return false end
            o=o:GetOuter()
        end
        return false
    end
    local function unique_performer(ctx,performer)
        local count=0
        for _,p in pairs(FindAllOf('A_HPerformer') or {})do
            if exact(p,'A_HPerformer') and same(p:GetWorld(),ctx.pawn:GetWorld())then
                if not same(p,performer)then return false end;count=count+1
            end
        end
        return count==1
    end
    local function widget_owned(ctx,widget)
        local main=ctx.pc.VR_MainWidget
        if not exact(main,'U_VR_UI_Main') or not same(main:GetWorld(),ctx.pawn:GetWorld())then return false end
        local root=main.VR_UI_MenuH
        if not exact(root,'U_VR_UI_MenuH') or not same(root,ctx.manager.HWidgetNew)then return false end
        local owning=find_cached('/Script/UMG.Widget:GetOwningPlayer')
        if not valid(owning) or not exact(widget,'U_VR_UI_InGame_Speed')
            or not same(widget:GetWorld(),ctx.pawn:GetWorld()) or not beneath(widget,root)then return false end
        local owner=owning(widget)
        return not valid(owner) or same(owner,ctx.pc)
    end
    local function speed_widget(ctx,performer)
        -- Change_HSpeed uses GetActorOfClass; refuse ambiguous performer selection.
        if not unique_performer(ctx,performer)then return nil end
        local found
        for _,w in pairs(FindAllOf('U_VR_UI_InGame_Speed') or {})do
            if widget_owned(ctx,w)then
                if found then return nil end;found=w
            end
        end
        return found
    end
    local function context(ctx)
        if not ctx then return nil end
        ctx.pose_allowed=false;ctx.pose_sample=nil;ctx.pose_apply=nil
        if config.pose_controls and config.pose_controls.enabled==false then ctx.pose_reason='disabled';return ctx end
        local okay,problem=pcall(function()
            local primary=config.singlehand and config.singlehand.hand or 'Right'
            if primary==nil then primary='Right'end
            assert(primary=='Right' or primary=='Left','invalid pose primary hand')
            local manager=ctx.manager;local performer=valid(manager) and manager.MyHPerformer or nil
            local mc
            if primary=='Right' then mc=ctx.pawn.R_MC_Hand else mc=ctx.pawn.L_MC_Hand end
            hand=primary
            assert(owns(ctx,manager,performer,mc,primary),'local H pose/menu/tracking scope unavailable')
            if not keys or keys.hand~=primary then
                local prefix='OculusTouch_'..primary..'_';local prepared={}
                for field,suffix in pairs({x='Thumbstick_X',y='Thumbstick_Y',grip='Grip_Axis',trigger='Trigger_Axis'})do
                    local name=prefix..suffix;local n=FName(name)
                    assert(n~=nil and n:ToString():lower()==name:lower(),'invalid pose FName')
                    prepared[field]={KeyName=n}
                end
                prepared.hand=primary;keys=prepared
            end
            local blend_fn=find_cached('/Script/Angelscript.A_ClientHController:EventDragBody')
            local speed_fn=find_cached('/Script/Angelscript.U_VR_UI_InGame_Speed:OnSliderValueChanged')
            local time=ctx.view_rotation_time
            if not finite(time)then
                local lib=find_cached('/Script/Engine.Default__GameplayStatics')
                local clock=find_cached('/Script/Engine.GameplayStatics:GetRealTimeSeconds')
                assert(valid(lib) and valid(clock),'native pose clock unavailable');time=clock(lib,ctx.pawn)
            end
            assert(finite(time) and time>=0,'invalid native pose clock')
            local id=tostring(ctx.pc:GetAddress())..':'..tostring(manager:GetAddress())..':'..tostring(performer:GetAddress())
            if discovery_id~=id or not discovery_time or time<discovery_time or time-discovery_time>=.5 then
                local discovered,w=pcall(speed_widget,ctx,performer)
                cached_widget=discovered and w or nil;discovery_id=id;discovery_time=time
            end
            local widget=cached_widget
            local owned,w=pcall(widget_owned,ctx,widget)
            if not owned or w~=true then widget=nil end
            local blend_ready=valid(blend_fn) and finite(performer.AnimBlend) and performer.AnimBlend>=0 and performer.AnimBlend<=1
            local speed_ready=valid(speed_fn) and valid(widget) and finite(performer.AnimSpeed)
                and performer.AnimSpeed>=.5 and performer.AnimSpeed<=2 and type(widget.IsAutoSpeedSelected)=='boolean'
                and type(performer.IsAutoSpeedChange)=='boolean'
            assert(blend_ready or speed_ready,'native pose callbacks unavailable')
            ctx.pose_time=time
            ctx.pose_identity=table.concat({tostring(ctx.pawn:GetWorld():GetAddress()),tostring(ctx.pc:GetAddress()),
                tostring(ctx.pawn:GetAddress()),tostring(manager:GetAddress()),tostring(performer:GetAddress()),primary,
                tostring(mc:GetAddress()),valid(widget) and tostring(widget:GetAddress()) or 'no-speed'},':')
            ctx.pose_mode=table.concat({tostring(ctx.in_pov),ctx.target_key or '-',tostring(ctx.menu_open),tostring(ctx.menu_visible)},':')
            ctx.pose_sample=function()
                assert(owns(ctx,manager,performer,mc,primary),'H pose ownership or scope changed')
                local s={blend=performer.AnimBlend,speed=(performer.AnimSpeed-.5)/1.5}
                for _,name in ipairs({'x','y','grip','trigger'})do s[name]=ctx.pc:GetInputAnalogKeyState(keys[name])end
                return s
            end
            ctx.pose_apply=function(db,ds)
                assert(finite(db) and finite(ds) and math.abs(db)<=.1 and math.abs(ds)<=.1,'invalid pose adjustment step')
                assert(owns(ctx,manager,performer,mc,primary),'H pose binding changed before native callback')
                local r={blend_changed=false,speed_changed=false}
                -- Read-only evidence: successful performer readback does not prove
                -- that the current montage has visibly distinct MIN/MAX poses.
                local function diagnostic()
                    local d={before=performer.AnimBlend,after=performer.AnimBlend,requested_delta=db}
                    pcall(function()
                        d.card_id=performer.CardID;d.anim_id=performer.AnimID;d.auto_blend=performer.IsAutoBlendChange
                        d.auto_blend_able=performer.IsAutoBlendAble;d.blend_to_normal=performer.BlendToNor
                        d.auto_target=performer.AutoBlendTraget
                        if performer.AnimInstanceList then d.participants=performer.AnimInstanceList:GetArrayNum()end
                    end)
                    return d
                end
                if db~=0 then r.blend_diagnostic=diagnostic()end
                if db~=0 and blend_ready then
                    local before=performer.AnimBlend;assert(finite(before) and before>=0 and before<=1,'invalid current pose blend')
                    local target=clamp(before+db,0,1)
                    r.blend_diagnostic.target=target;r.blend_diagnostic.clamped=target==before
                    if target~=before then blend_fn(manager,(target-before)*8)
                        assert(owns(ctx,manager,performer,mc,primary) and finite(performer.AnimBlend)
                            and math.abs(performer.AnimBlend-target)<.0001,
                            string.format('native blend callback readback failed: before=%.4f target=%.4f actual=%s',before,target,tostring(performer.AnimBlend)))
                        r.blend_changed=true
                    end
                    r.blend_diagnostic.after=performer.AnimBlend
                elseif db~=0 then r.reason='pose blend callback unavailable' end
                if ds~=0 and speed_ready then
                    assert(widget_owned(ctx,widget) and unique_performer(ctx,performer),'native speed widget selection changed')
                    if widget.IsAutoSpeedSelected~=false or performer.IsAutoSpeedChange~=false then
                        r.reason='speed adjustment skipped: native Auto speed selected'
                    else
                        local before=performer.AnimSpeed;assert(finite(before) and before>=.5 and before<=2,'invalid current animation speed')
                        local target=clamp((before-.5)/1.5+ds,0,1)
                        if math.abs(.5+target*1.5-before)>.000001 then speed_fn(widget,target)
                            assert(owns(ctx,manager,performer,mc,primary) and widget_owned(ctx,widget)
                                and finite(performer.AnimSpeed) and math.abs(performer.AnimSpeed-(.5+target*1.5))<.0001,
                                'native speed callback readback failed')
                            r.speed_changed=true
                        end
                    end
                elseif ds~=0 then r.reason='native speed widget/callback unavailable' end
                return r
            end
            ctx.pose_allowed=true;ctx.pose_reason=nil
        end)
        if not okay then ctx.pose_reason=tostring(problem);report(ctx.pose_reason)end
        return ctx
    end
    return {context=context,discard=function()keys=nil;hand=nil;last_reason=nil;cached_widget=nil;discovery_id=nil;discovery_time=nil;reflected={} end}
end
return M
