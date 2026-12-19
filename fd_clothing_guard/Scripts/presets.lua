-- Three wardrobe UI slots only. Never edit account preset/slot records.
local M={}
function M.open(log,arrays)
    local warned={}
    local labels={}
    local function read(o,key)
        local okay,value=pcall(function() return o[key] end)
        if okay then return value end
    end
    local function valid(o) return o and o:IsValid() end
    local function text(value)
        if type(value)=='string' then return value end
        if value then
            local okay,result=pcall(function() return value:ToString() end)
            if okay and type(result)=='string' then return result end
        end
    end
    local function refresh_label(plan,title,index)
        local middle=read(plan,'HorizonScrolling_MiddleText')
        if not valid(middle) then return end
        local rich,plain=read(middle,'RichTextBlock_Text'),read(middle,'TextBlock_106')
        local address=middle:GetAddress()
        local rich_address=valid(rich) and rich:GetAddress() or 0
        local plain_address=valid(plain) and plain:GetAddress() or 0
        local old=labels[address]
        if text(read(middle,'Text'))==title and old and old.title==title
            and old.rich==rich_address and old.plain==plain_address then return end
        local okay,why=pcall(function()
            -- Original SetText stores this FString then updates BOTH native
            -- text controls. The active normal-text mode uses TextBlock_106.
            if text(read(middle,'Text'))~=title then middle.Text=title end
            for _,label in ipairs({rich or false,plain or false}) do
                if valid(label) then
                    local worked,current=pcall(function() return text(label:GetText()) end)
                    if not worked or current~=title then label:SetText(FText(title)) end
                end
            end
        end)
        if okay then labels[address]={title=title,rich=rich_address,plain=plain_address}
        elseif not warned['label'..index] then
            warned['label'..index]=true;log('LOCAL PRESET label unavailable index='..index..': '..tostring(why))
        end
    end
    local function enabled(button,value)
        if not valid(button) then return end
        local okay,current=pcall(function() return button:GetIsEnabled() end)
        if not okay or type(current)~='boolean' then current=read(button,'bIsEnabled') end
        if current~=value then button:SetIsEnabled(value) end
    end
    return {apply=function(ui,slot,has_local,allow_original_slot)
        if not valid(ui) then return end
        if allow_original_slot==nil then allow_original_slot=true end
        local selected,selected_has_data
        local plans=read(ui,'Plans')
        if plans then
            local prefix,suffix
            arrays.each(plans,function(plan)
                if not valid(plan) or read(plan,'ClientIndex')~=0 then return end
                local middle=read(plan,'HorizonScrolling_MiddleText')
                local base=valid(middle) and text(read(middle,'Text')) or ''
                local before,after=base:match('^(.-)1([^%d]*)$')
                if before and not before:find('%d') then prefix,suffix=before,after
                elseif base:find('锁',1,true) then prefix,suffix='预设 ','' end
            end)
            prefix,suffix=prefix or 'Preset ',suffix or ''
            arrays.each(plans,function(plan)
                if not valid(plan) then return end
                local index=read(plan,'ClientIndex')
                if type(index)~='number' or index~=math.floor(index) or index<0 or index>2 then return end
                if read(plan,'IsLocked')==true then
                    -- Setup is not a reflected UFunction in this build. Adjust
                    -- this exact page's widget flag and native text only.
                    -- The widget's original slot DTO remains untouched.
                    local okay,why=pcall(function()
                        plan.IsLocked=false
                        assert(read(plan,'IsLocked')==false,'slot remains locked')
                    end)
                    if not okay then
                        if not warned[index] then warned[index]=true;log('LOCAL PRESET slot unlock unavailable index='..index..': '..tostring(why)) end
                        return
                    end
                    log('LOCAL PRESET slot available index='..index..'; account slot record unchanged')
                end
                -- Rebuilds can replace text even after the local lock flag was
                -- cleared; keep this independent of the flag's transition.
                refresh_label(plan,prefix..(index+1)..suffix,index)
                if index==slot and read(plan,'IsLocked')==false then
                    selected=true
                    selected_has_data=false
                    local data=read(plan,'Data')
                    local suits=data and read(data,'SuitList')
                    if suits then arrays.each(suits,function() selected_has_data=true end) end
                end
            end)
            -- With the real slot list present, a missing/locked selection must
            -- not write into an unrelated slot. Legacy mock/adapters lack Plans.
            if not selected then return end
        end
        if read(ui,'bCannotSave')==true then
            -- BanSaveBtn is also unreflected. Its UI flag and native button
            -- states are local; do not attempt an AS callback or account write.
            ui.bCannotSave=false
        end
        local blocker=read(ui,'Button_CannotPreview')
        if valid(blocker) and blocker:GetVisibility()~=1 then blocker:SetVisibility(1) end
        -- The signed UI handler disables BOTH buttons after broadcasting. Its
        -- server-success reset cannot happen with isolated writes, and
        -- bCannotSave may already be false. Inspect native enabled state too.
        local load_btn=read(ui,'Btn_Reset') or read(ui,'Btn_Load')
        enabled(read(ui,'Btn_Save'),true)
        if plans then enabled(load_btn,has_local or (allow_original_slot and selected_has_data==true))
        elseif has_local then enabled(load_btn,true) end
    end}
end
return M
