-- FDSkipStartup 1.0.1: the two native Playtest startup-widget interfaces.
-- Native UMG APIs preserve the original completion handlers. No AS hooks.
local tag = '[FD-SkipStartup] '
local function log(message) print(tag .. message .. '\n') end
local function valid(object)
    local okay, result = pcall(function() return object and object:IsValid() end)
    return okay and result == true
end
local function read(object, key)
    local okay, value = pcall(function() return object[key] end)
    if okay then return value end
end
local function text(name) return name:ToString() end
local routes = {
    {class='/Script/Angelscript.U_CW', animation='BlackOut', label='Desktop'},
    {class='/Script/Angelscript.U_VR_UI_Logo', animation='Anim_Logo', label='VR',
        finish='OnLogoAnimFinished'},
}
local pending, seen, native = {}, {}, {}
local closed, ticks, queued, done = false, 0, false, 0
local vr_startup

-- Fail closed if a native function's reflected parameter types differ.
local function function_with_fields(path, expected)
    local fn = StaticFindObject(path)
    assert(valid(fn), 'native function unavailable: ' .. path)
    local fields, count = {}, 0
    fn:ForEachProperty(function(property)
        fields[text(property:GetFName())] = text(property:GetClass():GetFName())
        count = count + 1
    end)
    local wanted = 0
    for name, kind in pairs(expected) do
        wanted = wanted + 1
        assert(fields[name] == kind, 'native signature differs: ' .. path .. '.' .. name)
    end
    assert(count == wanted, 'native parameter count differs: ' .. path)
    return fn
end
local function prepare()
    if native.ready then return end
    native.playing = function_with_fields('/Script/UMG.UserWidget:IsAnimationPlaying',
        {InAnimation='ObjectProperty', ReturnValue='BoolProperty'})
    native.finish_time = function_with_fields('/Script/UMG.WidgetAnimation:GetEndTime',
        {ReturnValue='FloatProperty'})
    native.seek = function_with_fields('/Script/UMG.UserWidget:SetAnimationCurrentTime',
        {InAnimation='ObjectProperty', InTime='FloatProperty'})
    native.speed = function_with_fields('/Script/UMG.UserWidget:SetPlaybackSpeed',
        {InAnimation='ObjectProperty', PlaybackSpeed='FloatProperty'})
    native.ready = true
end
local function prepare_timer()
    if native.timer then return end
    local path = '/Script/Engine.KismetSystemLibrary:K2_SetTimer'
    local fn = StaticFindObject(path)
    assert(valid(fn), 'native timer unavailable')
    local fields, order = {}, {}
    fn:ForEachProperty(function(property)
        local name = text(property:GetFName())
        fields[name] = text(property:GetClass():GetFName())
        if name ~= 'ReturnValue' then order[#order+1] = name end
    end)
    assert(fields.Object == 'ObjectProperty' and fields.FunctionName == 'NameProperty'
        and fields.Time == 'FloatProperty' and fields.bLooping == 'BoolProperty'
        and fields.InitialStartDelay == 'FloatProperty'
        and fields.InitialStartDelayVariance == 'FloatProperty'
        and fields.ReturnValue == 'StructProperty', 'native timer signature differs')
    if fields.bMaxOncePerFrame then
        assert(fields.bMaxOncePerFrame == 'BoolProperty', 'native timer option differs')
    end
    local accepted = {Object=true, FunctionName=true, Time=true, bLooping=true,
        InitialStartDelay=true, InitialStartDelayVariance=true, bMaxOncePerFrame=true}
    for _, name in ipairs(order) do assert(accepted[name], 'unknown native timer parameter') end
    assert(#order == (fields.bMaxOncePerFrame and 7 or 6), 'native timer parameter count differs')
    local library = StaticFindObject('/Script/Engine.Default__KismetSystemLibrary')
    assert(valid(library), 'native timer library unavailable')
    native.timer, native.timer_order, native.timer_library = fn, order, library
end
local function retime_finish(widget, name)
    -- SetTimer by object/function replaces the game's matching one-shot timer.
    -- Only the exact VR logo completion delegate is targeted.
    local values = {Object=widget, FunctionName=name, Time=0.03, bLooping=false,
        bMaxOncePerFrame=true, InitialStartDelay=0, InitialStartDelayVariance=0}
    local arguments = {}
    for _, key in ipairs(native.timer_order) do arguments[#arguments+1] = values[key] end
    native.timer(native.timer_library, table.unpack(arguments))
end
local function observe(widget)
    if closed or not valid(widget) then return end
    local okay, route, full, address = pcall(function()
        local matched
        for _,candidate in ipairs(routes) do
            if not valid(candidate.type) then candidate.type=StaticFindObject(candidate.class) end
            if valid(candidate.type) and widget:IsA(candidate.type) then matched=candidate;break end
        end
        return matched, widget:GetFullName(), widget:GetAddress()
    end)
    if not okay or not route or full:find('Default__', 1, true)
        or full:find('Archetype', 1, true) or seen[address] then return end
    seen[address] = true
    pending[#pending+1] = {widget=widget, route=route, attempts=0}
    log('Observed ' .. route.label .. ' startup widget')
end
local function process()
    for index = #pending, 1, -1 do
        local entry = pending[index]
        local widget, route = entry.widget, entry.route
        entry.attempts = entry.attempts + 1
        if not valid(widget) or entry.attempts > 200 then
            table.remove(pending, index)
        else
            local animation = read(widget, route.animation)
            if valid(animation) then
                prepare()
                if native.playing(widget, animation) then
                    local finish = native.finish_time(animation)
                    assert(type(finish)=='number' and finish==finish and finish>0.05 and finish<120,
                        'unexpected startup animation duration')
                    local finish_name
                    if route.finish then
                        -- Verify callback presence without invoking an AS UFunction.
                        local callback = function_with_fields(route.class..':'..route.finish,{})
                        assert(valid(callback), 'VR completion delegate unavailable')
                        -- This build takes FName, not FString. Reuse the function's
                        -- existing name without inserting a name or calling AS code.
                        finish_name = callback:GetFName()
                        assert(text(finish_name) == route.finish, 'VR completion name differs')
                        prepare_timer()
                    end
                    native.seek(widget, animation, math.max(0, finish - 0.01))
                    native.speed(widget, animation, 1000)
                    if finish_name then retime_finish(widget, finish_name) end
                    done = done + 1
                    log('Skipped ' .. route.label .. ' logo; original duration=' .. tostring(finish))
                    table.remove(pending, index)
                    if route.label=='VR' or vr_startup==false then
                        closed = true
                        pending = {}
                        return
                    end
                end
            end
        end
    end
end
if type(NotifyOnNewObject)~='function' or type(LoopAsync)~='function'
    or type(ExecuteInGameThread)~='function' or type(StaticFindObject)~='function' then
    log('DISABLED: required UE4SS APIs unavailable'); return
end
for _, route in pairs(routes) do
    local okay, problem = pcall(NotifyOnNewObject, route.class, observe)
    if not okay then
        closed = true
        log('DISABLED: startup object notification unavailable: ' .. tostring(problem))
        return
    end
end
log('v1.0.1 enabled; native startup widget classes; startup-only, no save or cloud changes')
-- One recovery pass for widgets created before Lua startup. No repeated scan.
ExecuteInGameThread(function()
    if closed then return end
    local okay, problem = pcall(function()
        -- Native VR starts with a CW prelude in some builds. Finish that
        -- segment without disabling the later VR-specific logo observer.
        local mode_ok,mode=pcall(function()
            local fn=function_with_fields('/Script/Engine.KismetSystemLibrary:GetCommandLine',
                {ReturnValue='StrProperty'})
            local library=StaticFindObject('/Script/Engine.Default__KismetSystemLibrary')
            assert(valid(library),'native command-line library unavailable')
            local command=fn(library)
            assert(type(command)=='string','native command line unavailable')
            return (' '..command:lower()..' '):match('%s%-vr%s')~=nil
        end)
        if mode_ok then vr_startup=mode
        else log('Startup mode unknown; waiting for both known logo routes: '..tostring(mode)) end
        for _, class in ipairs({'U_CW', 'U_VR_UI_Logo'}) do
            for _, object in ipairs(FindAllOf(class) or {}) do observe(object) end
        end
    end)
    if not okay then log('Recovery lookup unavailable: ' .. tostring(problem)) end
end)
LoopAsync(100, function()
    if closed then return true end
    ticks = ticks + 1
    if ticks >= 900 then
        closed = true; pending = {}
        log('Startup window closed; skipped=' .. tostring(done))
        return true
    end
    if #pending == 0 or queued then return false end
    queued = true
    ExecuteInGameThread(function()
        queued = false
        if closed then return end
        local okay, problem = pcall(process)
        if not okay then
            closed = true; pending = {}
            log('DISABLED: ' .. tostring(problem))
        end
    end)
    return false
end)
