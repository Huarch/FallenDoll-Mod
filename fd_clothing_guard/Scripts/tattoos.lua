-- Expand only the local tattoo selector. Account ownership/favor stay untouched.
local M={}
function M.open(log,verify,resolve_role,visible)
    visible=visible or function(ui) return ui:IsVisible() end
    local states,bridges,pool,reported,signatures={},{},{},{},{}
    local catalogue,indices
    local translator,translation_method,translation_language,translation_labels
    local hook_ready=false
    local allocated=0
    local native_path='/Script/UMG.Widget:ForceLayoutPrepass'
    local canonical={alet='Alet',erika='Erika',anya='Anya',celia='Celia',elizabeth='Elizabeth',
        juzi='Juzi',talon='Talon',galatea='Galatea',yanshi='YanShi',ada='ADA'}
    local specs={{'Button_Left','OnButtonLeftClicked',-1},{'Button_Right','OnButtonRightClicked',1},
        {'VR_Button_Left','OnVRButtonLeftClicked',-1},{'VR_Button_Right','OnVRButtonRightClicked',1}}
    local function read(o,key) local ok,v=pcall(function() return o[key] end);if ok then return v end end
    local function valid(o) local ok,v=pcall(function() return o and o:IsValid() end);return ok and v==true end
    local function address(o) return valid(o) and o:GetAddress() or nil end
    local function same(a,b) return address(a) and address(a)==address(b) end
    local function text(value)
        if type(value)=='string' then return value end
        if value~=nil then local ok,v=pcall(function() return value:ToString() end);if ok and type(v)=='string' then return v end end
    end
    local function report(key,why)
        if reported[key]~=why then reported[key]=why;log('TATTOO '..key..': '..tostring(why)) end
    end
    local function class_name(o)
        if not valid(o) then return end
        local c=o:GetClass()
        for _=1,32 do
            if not valid(c) then return end
            local n=text(c:GetFName())
            if n=='A_PreviewCharacterManager' or n=='A_CustomManager' then return n end
            c=c:GetSuperStruct()
        end
    end
    local function role(value)
        local s=text(value)
        if (not s or #s==0) and resolve_role then s=resolve_role(value) end
        if s then s=s:lower();if canonical[s] then return s end end
    end
    local function style(value)
        if type(value)=='number' and value==math.floor(value) and indices and indices[value] then return value end
    end
    local function load_catalogue()
        if catalogue then return true end
        local enum
        for _,path in ipairs({'/Script/Paralogue.E_EnumAvatarCharacter','/Script/Angelscript.E_EnumAvatarCharacter'}) do
            local ok,object=pcall(StaticFindObject,path)
            if ok and valid(object) then enum=object;break end
        end
        if not enum then
            local ok,found=pcall(FindAllOf,'Enum')
            if ok and type(found)=='table' then
                for _,object in pairs(found) do
                    if valid(object) and object:GetFullName():match('%.E_EnumAvatarCharacter$') then
                        assert(not enum,'avatar enum lookup is ambiguous');enum=object
                    end
                end
            end
        end
        assert(valid(enum),'runtime avatar enum unavailable in native or AngelScript package')
        local found,list,map={},{},{}
        for id=0,63 do
            local ok_n,raw=pcall(function() return enum:GetNameByValue(id) end)
            local n=ok_n and text(raw)
            n=n and n:match('([^:]+)$')
            if not n or n=='None' or n:match('_MAX$') then
                if id<10 then error('avatar enum must contain ten distinct supported female roles') end
                break
            end
            local lower=n:lower()
            if id<10 then
                assert(canonical[lower] and not found[lower],'avatar enum must contain ten distinct supported female roles')
            elseif found[lower] then
                break
            else
                canonical[lower]=n
            end
            found[lower]=true;list[#list+1]={id=id,role=lower,key=lower=='celia' and 'CELIA' or canonical[lower]};map[id]=#list-1
        end
        local count=0;for n in pairs(canonical) do assert(found[n],'avatar enum is missing '..n);count=count+1 end
        assert(count>=10 and #list==count,'incomplete local tattoo catalogue')
        catalogue,indices=list,map
        log('LOCAL tattoo catalogue ready: '..tostring(#list)..' real avatar IDs; source='..enum:GetFullName()..'; account affinity unchanged')
        return true
    end
    local function active_data(ui)
        local hall=read(ui,'InHall')
        if type(hall)~='boolean' then return end
        return read(ui,hall and 'CustomData' or 'FemaleData'),hall
    end
    local function signature(object,kind)
        local fn=read(object,'OnCustomChange')
        if not valid(fn) then return false end
        local key=fn:GetAddress()
        if signatures[key] then return true end
        local rows={}
        fn:ForEachProperty(function(p)
            rows[#rows+1]={name=text(p:GetFName()),kind=text(p:GetClass():GetFName())}
        end)
        if #rows~=2 then return false end
        local expected=kind=='A_PreviewCharacterManager' and {'In_Type','In_Value'} or {'Type','Value'}
        local first,second
        for _,p in ipairs(rows) do
            if p.name==expected[1] then first=p.kind end
            if p.name==expected[2] then second=p.kind end
        end
        if (first~='ByteProperty' and first~='EnumProperty') or second~='DoubleProperty' then return false end
        signatures[key]=true;return true
    end
    local function dispatchers(ui,hall)
        local source=read(ui,'OnSliderChange')
        assert(source and type(read(source,'Broadcast'))=='function','typed tattoo change delegate unavailable')
        local bindings=source:GetBindings()
        assert(type(bindings)=='table' and #bindings>0,'tattoo change delegate has no active manager')
        local managers={}
        for _,binding in ipairs(bindings) do
            local object=binding.Object
            assert(valid(object) and text(binding.FunctionName)=='OnCustomChange','unknown tattoo change subscriber')
            local kind=class_name(object)
            assert(kind==(hall and 'A_PreviewCharacterManager' or 'A_CustomManager'),'tattoo manager does not match the active UI mode')
            local ui_world,manager_world=ui:GetWorld(),object:GetWorld()
            assert(valid(ui_world) and valid(manager_world) and same(ui_world,manager_world),'tattoo manager belongs to another world')
            local owner=read(object,hall and 'WidgetCharacter' or 'NewWidget')
            local exact_owner=valid(owner) and same(read(owner,'UI_InGame_ColorSetting'),ui)
            local modern_hall=hall and not valid(owner) and valid(read(object,'CostumeCom'))
                and ui:GetFullName():find('WBP_Character_',1,true)~=nil
            assert(exact_owner or modern_hall,'tattoo manager belongs to another UI/world')
            assert(signature(object,kind),'tattoo manager change signature is not byte,double')
            managers[#managers+1]=object
        end
        return source,managers
    end
    local function current_style(data,name,managers,hall)
        -- The UI data may lag behind a just-completed change. Prefer the same
        -- manager data that the original OnCustomChange updated synchronously.
        for _,manager in ipairs(managers) do
            local current
            if hall then
                local character=read(manager,'Character')
                local com=valid(character) and read(character,'CachedSuitCom')
                if valid(com) then current=read(com,'Data') end
            else current=read(manager,'CurrentSelectFemaleData') end
            if current and role(read(current,'Name'))==name then
                local id=style(read(current,'TatooStyle'));if id~=nil then return id end
            end
        end
        if data and role(read(data,'Name'))==name then return style(read(data,'TatooStyle')) end
    end
    local function bindings(source) local result=source:GetBindings();assert(type(result)=='table','button bindings unavailable');return result end
    local function contains(source,object,name)
        for _,b in ipairs(bindings(source)) do if same(b.Object,object) and text(b.FunctionName)==name then return true end end
        return false
    end
    local function originals(source,selector,name)
        local result={}
        for _,b in ipairs(bindings(source)) do
            if same(b.Object,selector) and text(b.FunctionName)==name then result[#result+1]=b end
        end
        return result
    end
    local function set(o,key,value) if read(o,key)~=value then o[key]=value end end
    local function enabled(button,on) if button:GetIsEnabled()~=on then button:SetIsEnabled(on) end end
    local function owns_translation(ui,system)
        if not valid(ui) or not valid(system) then return false end
        local owner=system:GetOuter()
        local outer=ui
        for _=1,16 do
            if not valid(outer) then break end
            if same(outer,owner) then return true end
            outer=outer:GetOuter()
        end
        local ui_world,system_world=ui:GetWorld(),system:GetWorld()
        return valid(ui_world) and valid(system_world) and same(ui_world,system_world) or false
    end
    local function translated(ui,entry)
        if not valid(translator) or not owns_translation(ui,translator) then
            translator,translation_method,translation_language,translation_labels=nil,nil,nil,nil
            local candidates=FindAllOf('U_BP_TranslationSystem')
            if type(candidates)=='table' then
                for _,object in pairs(candidates) do
                    if valid(object) and not object:GetFullName():find('Default__',1,true) and owns_translation(ui,object) then
                        assert(not translator,'multiple translation systems own this UI');translator=object
                    end
                end
            end
            assert(valid(translator),'current UI translation system unavailable')
        end
        local language=read(translator,'Language')
        assert(type(language)=='number' and language==math.floor(language),'current translation language unavailable')
        if not valid(translation_method) then
            local fn=read(translator,'FindTheMatchSubStr')
            assert(valid(fn),'original translation lookup unavailable')
            local fields,count={},0
            fn:ForEachProperty(function(p)
                fields[text(p:GetFName())]=text(p:GetClass():GetFName());count=count+1
            end)
            assert(count==3 and fields.Key=='NameProperty' and fields.MatchStr=='StrProperty'
                and fields.ReturnValue=='BoolProperty','original translation lookup signature differs')
            translation_method=fn
        end
        if translation_language~=language or not translation_labels then
            translation_language=language;translation_labels={}
        end
        local value=translation_labels[entry.id]
        if not value then
            local out={}
            -- The original GetLanguage ignores this bool; the AS implementation
            -- also returns false when MatchStr contains a valid translation.
            local result=translation_method(translator,FName(entry.key),out)
            assert(type(result)=='boolean','translation lookup did not return its verified bool')
            value=text(out.MatchStr)
            assert(value and #value>0,'original translation is empty for '..entry.key)
            translation_labels[entry.id]=value
        end
        report('localization','original game translations active; language='..language)
        return value
    end
    local function label(state,id)
        local entry=catalogue[indices[id]+1]
        local control=read(state.selector,'TextBlock_Value')
        assert(valid(control),'tattoo value text control unavailable')
        local ok,value=pcall(translated,state.ui,entry)
        if not ok then report('localization unavailable',value);return end
        local old=text(control:GetText())
        if old~=value then control:SetText(FText(value)) end
    end
    local function restore_state(state)
        state.active=false;state.pending=nil
        for _,entry in ipairs(state.buttons) do
            local detached=not valid(entry.button)
            if valid(entry.button) then
                local ok,why=pcall(function()
                    local source=entry.button.OnClicked
                    local ours=contains(source,entry.bridge,'ForceLayoutPrepass')
                    -- Restore only bindings that this module replaced and whose
                    -- original has not already been restored by the game.
                    if ours then
                        source:Remove(entry.bridge,'ForceLayoutPrepass')
                        assert(not contains(source,entry.bridge,'ForceLayoutPrepass'),'tattoo bridge detach failed; rooted object will not be reused')
                        detached=true
                        if valid(state.selector) and entry.removed and not contains(source,state.selector,entry.handler) then
                            source:Add(state.selector,entry.handler)
                            assert(contains(source,state.selector,entry.handler),'original tattoo handler restore failed')
                        end
                    else
                        detached=true -- GetBindings proved the bridge absent.
                    end
                    enabled(entry.button,entry.enabled)
                end)
                if not ok then report('restore button '..entry.field,why) end
            end
            bridges[address(entry.bridge) or false]=nil
            if detached and valid(entry.bridge) then pool[#pool+1]=entry.bridge end
        end
        if valid(state.selector) then
            local ok,why=pcall(function()
            for key,value in pairs(state.original) do set(state.selector,key,value) end
            local control=read(state.selector,'TextBlock_Value')
            if valid(control) and state.original_label and text(control:GetText())~=state.original_label then
                control:SetText(FText(state.original_label))
            end
            end)
            if not ok then report('restore selector',why) end
        end
    end
    local function restore()
        for _,state in pairs(states) do restore_state(state) end
        states={}
    end
    local function live(state)
        assert(state.active and valid(state.ui) and valid(state.selector),'inactive tattoo bridge')
        assert(state.ui:GetFullName()==state.ui_path and state.selector:GetFullName()==state.selector_path,'tattoo UI identity changed')
        assert(state.ui:IsVisible() and same(read(state.ui,'WG_Selecter_TattooStyle'),state.selector),'tattoo UI is hidden or replaced')
        local data,hall=active_data(state.ui)
        local ui_role=data and role(read(data,'Name'))
        assert(hall==state.hall and (ui_role==state.role or ui_role==nil),'tattoo role changed before click')
        for _,entry in ipairs(state.buttons) do
            assert(valid(entry.button) and same(read(state.selector,entry.field),entry.button),'tattoo button was replaced')
            local source=entry.button.OnClicked
            assert(contains(source,entry.bridge,'ForceLayoutPrepass') and #originals(source,state.selector,entry.handler)==0,'original filtered tattoo handler was rebound')
        end
        local source,managers=dispatchers(state.ui,hall)
        return source,managers,data
    end
    local function click(entry)
        local state=entry.state
        local ok,ready=pcall(verify)
        if not ok or ready~=true then restore();report('guard unavailable','tattoo click ignored; native appearance isolation required');return end
        local source,managers,data=live(state)
        local observed=current_style(data,state.role,managers,state.hall)
        assert(observed~=nil,'active real tattoo style unavailable')
        local id=observed
        if state.pending and observed==state.pending.old then id=state.pending.target end
        local index=(indices[id]+entry.direction)%#catalogue
        local target=catalogue[index+1].id
        -- Store only the pending local UI choice. The original managers apply
        -- the material and existing native guard captures the real saved ID.
        state.pending={old=observed,target=target}
        source:Broadcast(18,target)
        set(state.selector,'CurrentIndex',index);label(state,target)
    end
    local function callback(remote)
        local entry
        local ok,why=xpcall(function()
            local object=remote:get()
            entry=bridges[address(object)]
            if entry and entry.state.active then click(entry) end
        end,debug.traceback)
        if not ok then
            if entry then
                local key=address(entry.state.selector)
                restore_state(entry.state);if key then states[key]=nil end
            end
            report('click failed',why)
        end
    end
    local function initialize()
        if hook_ready then return true end
        local f=StaticFindObject(native_path)
        if not valid(f) then return false end
        local ok,pre,post=pcall(RegisterHook,native_path,function() end,callback)
        assert(ok and pre and post,'native tattoo bridge hook unavailable')
        hook_ready=true;return true
    end
    local function bridge()
        while #pool>0 do local object=table.remove(pool);if valid(object) then return object end end
        assert(allocated<128,'tattoo bridge instance limit reached')
        local class=StaticFindObject('/Script/UMG.Button')
        local outer=valid(class) and class:GetOuter()
        local root=(EInternalObjectFlags or {}).RootSet
        assert(valid(class) and valid(outer) and type(root)=='number' and root>0,'native tattoo bridge class/root unavailable')
        local object=StaticConstructObject(class,outer,0,0,root)
        allocated=allocated+1
        assert(valid(object) and object:HasAnyInternalFlags(root),'tattoo bridge was not rooted')
        local library=StaticFindObject('/Script/Engine.Default__KismetSystemLibrary')
        local prime=StaticFindObject('/Script/Engine.KismetSystemLibrary:K2_TimerExists')
        assert(valid(library) and valid(prime),'weak reference preparation unavailable')
        assert(type(prime(library,object,'ForceLayoutPrepass'))=='boolean','weak reference preparation failed')
        return object
    end
    local function prepare(state)
        local buttons={}
        -- Validate the whole route before removing any original binding.
        for i,spec in ipairs(specs) do
            local button=read(state.selector,spec[1])
            if valid(button) then
                assert(#originals(button.OnClicked,state.selector,spec[2])>0,'original tattoo button handler is not ready: '..spec[1])
                buttons[#buttons+1]={state=state,button=button,field=spec[1],handler=spec[2],direction=spec[3],enabled=button:GetIsEnabled()}
            else assert(i>2,'native tattoo left/right button unavailable') end
        end
        for _,entry in ipairs(buttons) do
            entry.bridge=bridge();state.buttons[#state.buttons+1]=entry
            bridges[entry.bridge:GetAddress()]=entry
        end
    end
    local function attach(state)
        for _,entry in ipairs(state.buttons) do
            assert(valid(entry.button) and same(read(state.selector,entry.field),entry.button),'tattoo button instance changed')
            local source=entry.button.OnClicked
            if not contains(source,entry.bridge,'ForceLayoutPrepass') then source:Add(entry.bridge,'ForceLayoutPrepass') end
            assert(contains(source,entry.bridge,'ForceLayoutPrepass'),'native tattoo bridge binding failed')
            local old=originals(source,state.selector,entry.handler)
            for _,b in ipairs(old) do
                entry.removed=true;source:Remove(b.Object,entry.handler)
            end
            assert(#originals(source,state.selector,entry.handler)==0,'filtered tattoo handler removal failed')
        end
    end
    local function apply(ui,data,name)
        assert(valid(ui) and visible(ui),'tattoo UI unavailable or hidden')
        name=role(name);assert(name,'unsupported active tattoo role')
        local data_role=data and role(read(data,'Name'))
        assert(data_role==nil or data_role==name,'unsupported active tattoo role')
        local active,hall=active_data(ui)
        local active_role=active and role(read(active,'Name'))
        assert(type(hall)=='boolean' and (active_role==nil or active_role==name),'active tattoo UI data is for another role')
        local selector=read(ui,'WG_Selecter_TattooStyle')
        assert(valid(selector),'tattoo style selector unavailable')
        local control=read(selector,'TextBlock_Value')
        assert(valid(control),'tattoo selector text control unavailable')
        local original={}
        for _,field in ipairs({'IsNone','IsEnabledChange','MaxIndex','CurrentIndex'}) do
            local value=read(selector,field)
            assert(type(value)==((field=='MaxIndex' or field=='CurrentIndex') and 'number' or 'boolean'),'tattoo selector field unavailable: '..field)
            original[field]=value
        end
        -- Recreated menus must release confirmed-detached bridges before a new
        -- menu allocates them. Hidden/expired UI states never own active clicks.
        local expired={}
        for key,state in pairs(states) do
            if not valid(state.ui) or not valid(state.selector) or not visible(state.ui)
                or not same(read(state.ui,'WG_Selecter_TattooStyle'),state.selector) then
                expired[#expired+1]=key
            end
        end
        for _,key in ipairs(expired) do restore_state(states[key]);states[key]=nil end
        if not load_catalogue() or not initialize() then return false end
        local source,managers=dispatchers(ui,hall)
        local id=current_style(active,name,managers,hall) or current_style(data,name,managers,hall)
        assert(id~=nil,'current tattoo style is outside the validated catalogue')
        local key=selector:GetAddress()
        local state=states[key]
        if state and (not same(state.ui,ui) or state.ui_path~=ui:GetFullName() or state.selector_path~=selector:GetFullName()) then
            restore_state(state);states[key]=nil;state=nil
        end
        if not state then
            state={ui=ui,selector=selector,ui_path=ui:GetFullName(),selector_path=selector:GetFullName(),
                original=original,original_label=text(control:GetText()),buttons={},active=false}
            states[key]=state
            prepare(state)
        end
        if state.role~=name or state.hall~=hall then state.pending=nil end
        state.role,state.hall=name,hall
        if state.pending then
            if id==state.pending.old then id=state.pending.target else state.pending=nil end
        end
        attach(state)
        set(selector,'IsNone',false);set(selector,'IsEnabledChange',true)
        set(selector,'MaxIndex',#catalogue-1);set(selector,'CurrentIndex',indices[id])
        for _,entry in ipairs(state.buttons) do enabled(entry.button,true) end
        label(state,id);state.active=true
        report('local selector '..tostring(key),'complete ten-style selection enabled; local appearance saves retained')
        return true
    end
    return {apply=function(ui,data,name)
        local ok,result=pcall(apply,ui,data,name)
        if not ok then
            local selector=read(ui,'WG_Selecter_TattooStyle');local key=address(selector)
            if key and states[key] then restore_state(states[key]);states[key]=nil end
            report('selector unavailable',result);return false
        end
        return result
    end,restore=restore}
end
return M
