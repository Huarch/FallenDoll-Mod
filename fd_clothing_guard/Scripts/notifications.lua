-- Startup-only local notification controller + narrow original preset-tip silencer.
-- Policy: ONE startup notification per game process confirming the Mod is active,
-- persisted across Lua restarts via startup-notified.txt (pid:process_created).
-- Zero preset, lobby, room, experiment, or dance toasts.
local M={}
function M.open(log,directory)
    local context,world_address
    local proc_token
    local startup_shown=_G.__fd_local_unlock_startup_notified==true
    local tips={}
    local retry_after=0
    local last_problem
    local function read(o,key)
        local okay,value=pcall(function() return o[key] end)
        if okay then return value end
    end
    local function valid(o)
        local okay,value=pcall(function() return o and o:IsValid() end)
        return okay and value==true
    end
    local function read_latch()
        if not directory or not proc_token then return false end
        local f=io.open(directory..'startup-notified.txt','rb')
        if not f then return false end
        local raw=f:read(128);f:close()
        return raw==proc_token
    end
    local function write_latch()
        if not directory or not proc_token then return end
        local f=io.open(directory..'startup-notified.txt','wb')
        if not f then return end
        f:write(proc_token);f:flush();f:close()
    end
    local function remove(tip)
        if not valid(tip) then return end
        pcall(function() tip:StopAllAnimations() end)
        pcall(function() tip:SetVisibility(1) end)
        pcall(function() tip:RemoveFromParent() end)
    end
    local function silence(manager)
        if not valid(manager) then return end
        local tip=read(manager,'LoadSuccTip')
        if valid(tip) then
            remove(tip)
            local okay,problem=pcall(function() manager.LoadSuccTip=nil end)
            if not okay then log('preset tip field cleanup unavailable: '..tostring(problem)) end
        end
    end
    local function each_ref(list,fn)
        if not list then return end
        local foreach=read(list,'ForEach')
        if type(foreach)=='function' then
            pcall(function()
                foreach(list,function(_,entry)
                    local getter=read(entry,'get')
                    local ok,val=pcall(function() return type(getter)=='function' and getter(entry) or entry end)
                    if ok and val~=nil then fn(val) end
                end)
            end)
        elseif type(list)=='table' then
            for _,entry in pairs(list) do fn(entry) end
        end
    end
    local function own_tip_addresses()
        local own={}
        for _,item in ipairs(tips) do
            if valid(item.widget) then own[item.widget:GetAddress()]=true end
        end
        return own
    end
    local function collect_game_tips()
        local set={}
        if type(FindAllOf)~='function' then return set end
        -- UE4SS FindAllOf is exact-class: include UI_TopTips_C (Blueprint created by U_TopTipQueue)
        -- as well as base/legacy tip classes.
        for _,cls in ipairs({'UI_TopTips_C','U_UI_TopTips','U_UI_GlobalTipUI','WBP_Character_CostumeTip_C'}) do
            local ok,list=pcall(FindAllOf,cls)
            if ok and type(list)=='table' then
                for _,w in pairs(list) do
                    if valid(w) then
                        local full=read(w,'GetFullName') and (pcall(function() return w:GetFullName() end) and w:GetFullName() or '') or ''
                        if not full:find('Default__',1,true) then
                            set[w:GetAddress()]=w
                        end
                    end
                end
            end
        end
        return set
    end
    local function collect_tip_requests()
        local set={}
        if type(FindAllOf)~='function' then return set end
        local function add_req(req)
            if not valid(req) then return end
            local ok_n,full=pcall(function() return req:GetFullName() end)
            if ok_n and type(full)=='string' and full:find('Default__',1,true) then return end
            set[req:GetAddress()]=req
        end
        local ok,reqs=pcall(FindAllOf,'U_TopTipRequest')
        if ok and type(reqs)=='table' then
            for _,req in pairs(reqs) do add_req(req) end
        end
        local ok_q,queues=pcall(FindAllOf,'U_TopTipQueue')
        if ok_q and type(queues)=='table' then
            for _,queue in pairs(queues) do
                if valid(queue) then
                    each_ref(read(queue,'Visible'),add_req)
                    each_ref(read(queue,'Pending'),add_req)
                    add_req(read(queue,'SerialTip'))
                end
            end
        end
        return set
    end
    local function silence_new_tip_requests(before)
        local own=own_tip_addresses()
        local after=collect_tip_requests()
        for addr,req in pairs(after) do
            if not before[addr] and valid(req) then
                local tip=read(req,'Tip')
                if valid(tip) and not own[tip:GetAddress()] then
                    remove(tip)
                end
                pcall(function() req:Expire() end)
                pcall(function() req:OnOutroFinished() end)
                local after_tip=read(req,'Tip')
                if valid(after_tip) and not own[after_tip:GetAddress()] then
                    remove(after_tip)
                end
            end
        end
    end
    local function silence_new_game_tips(before)
        local own=own_tip_addresses()
        local after=collect_game_tips()
        for addr,w in pairs(after) do
            if not before[addr] and not own[addr] then
                remove(w)
            end
        end
    end
    local function report(problem)
        problem=tostring(problem)
        if problem~=last_problem then last_problem=problem;log('notification waiting: '..problem) end
    end
    local function native_tip(message)
        local host=read(context,'WidgetCharacter')
        if not valid(host) then host=read(context,'NewWidget') end
        local tree=valid(host) and read(host,'WidgetTree')
        local canvas=valid(tree) and read(tree,'RootWidget')
        local canvas_class=StaticFindObject('/Script/UMG.CanvasPanel')
        assert(valid(canvas) and valid(canvas_class) and canvas:IsA(canvas_class),
            'wardrobe notification canvas unavailable')
        local border_class=StaticFindObject('/Script/UMG.Border')
        local text_class=StaticFindObject('/Script/UMG.TextBlock')
        assert(valid(border_class) and valid(text_class),'native notification classes unavailable')
        local border=StaticConstructObject(border_class,tree)
        assert(valid(border),'native notification border unavailable')
        local okay,problem=pcall(function()
            local slot=canvas:AddChildToCanvas(border)
            assert(valid(slot),'native notification slot unavailable')
            local text=StaticConstructObject(text_class,tree)
            assert(valid(text),'native notification text unavailable')
            border:SetContent(text)
            text:SetText(FText(message))
            local font=text.Font;font.Size=20;text:SetFont(font)
            local color=text.ColorAndOpacity
            color.SpecifiedColor.R=1;color.SpecifiedColor.G=1;color.SpecifiedColor.B=1;color.SpecifiedColor.A=1
            text:SetColorAndOpacity(color)
            local brush=border.BrushColor;brush.R=0.025;brush.G=0.025;brush.B=0.025;brush.A=0.94
            border:SetBrushColor(brush)
            local padding=border.Padding
            padding.Left=20;padding.Right=20;padding.Top=10;padding.Bottom=10
            border:SetPadding(padding)
            local layout=slot.LayoutData
            layout.Anchors.Minimum.X=0.5;layout.Anchors.Minimum.Y=0
            layout.Anchors.Maximum.X=0.5;layout.Anchors.Maximum.Y=0
            slot:SetAnchors(layout.Anchors)
            layout.Alignment.X=0.5;layout.Alignment.Y=0;slot:SetAlignment(layout.Alignment)
            local position=slot:GetPosition();position.X=0;position.Y=45;slot:SetPosition(position)
            slot:SetAutoSize(true);slot:SetZOrder(10000)
            border:SetVisibility(3)
            for i=#tips,1,-1 do
                if tips[i].native then remove(tips[i].widget);table.remove(tips,i) end
            end
        end)
        if not okay then remove(border);error(problem) end
        return border
    end
    local function show(message,seconds)
        if not valid(context) then return false end
        local tip
        local okay,problem=pcall(function()
            local world=context:GetWorld()
            assert(valid(world) and world:GetAddress()==world_address,'UI world changed')
            local modern=valid(read(context,'CostumeCom'))
            local class=not modern and LoadAsset('/Game/Core/GUI/SelectMode/SelectMoodNew/UI_TopTips.UI_TopTips_C') or nil
            if not valid(class) then
                tip=native_tip(message)
                tips[#tips+1]={widget=tip,world=world_address,expires=os.time()+seconds,native=true}
                if type(ExecuteWithDelay)=='function' and type(ExecuteInGameThread)=='function' then
                    pcall(ExecuteWithDelay,seconds*1000,function()
                        pcall(ExecuteInGameThread,function() remove(tip) end)
                    end)
                end
                return
            end
            local library=StaticFindObject('/Script/UMG.Default__WidgetBlueprintLibrary')
            local create=StaticFindObject('/Script/UMG.WidgetBlueprintLibrary:Create')
            assert(valid(library) and valid(create),'native UMG widget factory unavailable')
            tip=create(library,context,class,nil)
            assert(valid(tip),'TopTips widget creation failed')
            local text=read(tip,'CommonRichTextBlock_Text')
            assert(valid(text),'TopTips text binding unavailable')
            text:SetText(FText(message))
            tip:SetRenderOpacity(1)
            tip:SetVisibility(4)
            tip:AddToViewport(0)
            local intro=read(tip,'Intro')
            if valid(intro) then tip:PlayAnimation(intro,0,1,0,1,false) end
            tips[#tips+1]={widget=tip,world=world_address,expires=os.time()+seconds}
        end)
        if not okay then remove(tip);report(problem);return false end
        last_problem=nil
        log('local notification shown: '..message)
        return true
    end
    return {
        set_process=function(pid,process_created)
            if type(pid)=='number' and type(process_created)=='string' then
                proc_token=tostring(pid)..':'..process_created
                if read_latch() then
                    startup_shown=true
                    _G.__fd_local_unlock_startup_notified=true
                end
            end
        end,
        context=function(manager)
            if not valid(manager) then return end
            local okay,world=pcall(function() return manager:GetWorld() end)
            if not okay or not valid(world) then return end
            context=manager;world_address=world:GetAddress()
        end,
        quiet=function(manager,operation,...)
            silence(manager)
            local before_tips=collect_game_tips()
            local before_reqs=collect_tip_requests()
            local result=table.pack(pcall(operation,manager,...))
            silence(manager)
            silence_new_tip_requests(before_reqs)
            silence_new_game_tips(before_tips)
            if type(ExecuteWithDelay)=='function' and type(ExecuteInGameThread)=='function' then
                for _,delay in ipairs({50,180,400}) do
                    pcall(ExecuteWithDelay,delay,function()
                        pcall(ExecuteInGameThread,function()
                            silence(manager)
                            silence_new_tip_requests(before_reqs)
                            silence_new_game_tips(before_tips)
                        end)
                    end)
                end
            end
            if not result[1] then error(result[2],0) end
            return table.unpack(result,2,result.n)
        end,
        preset_loaded=function() end,
        preset_saved=function() end,
        is_idle=function()
            return (startup_shown or _G.__fd_local_unlock_startup_notified==true) and #tips==0
        end,
        tick=function(ready)
            local now=os.time()
            for i=#tips,1,-1 do
                local item=tips[i]
                if now>=item.expires or not valid(item.widget) or item.world~=world_address then
                    remove(item.widget);table.remove(tips,i)
                end
            end
            if ready~=true or startup_shown or _G.__fd_local_unlock_startup_notified==true or read_latch() or now<retry_after then return end
            retry_after=now+3
            if show('本地内容已解锁：服装、角色、姿势与人物设置',6) then
                startup_shown=true
                _G.__fd_local_unlock_startup_notified=true
                write_latch()
                log('startup local unlock notification shown once for this game session')
            end
        end,
    }
end
return M
