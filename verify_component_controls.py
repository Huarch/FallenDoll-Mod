"""Exercise actual event/notification Lua with the current observed UI shapes."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '_build/python-deps'))
from lupa import LuaRuntime

lua = LuaRuntime(unpack_returned_tuples=True)
lua.globals().directory = str(ROOT / 'fd_clothing_guard/Scripts') + '/'
lua.execute('''
local serial=10
function obj(fields)
    local o=fields or {};serial=serial+1;local address=serial
    o.IsValid=function()return true end;o.GetAddress=function()return address end
    o.HasAnyInternalFlags=function()return true end
    return o
end
logs={};local function log(s)logs[#logs+1]=s end
local outer=obj();local class=obj({GetOuter=function()return outer end})
StaticFindObject=function(path)
    if path:find('K2_TimerExists',1,true)then return setmetatable(obj(),{__call=function()return false end})end
    return class
end
StaticConstructObject=function()return obj()end
EInternalObjectFlags={RootSet=1}
FindAllOf=function()return {}end
RegisterHook=function(path,pre,post)
    if path=='/Script/UMG.Widget:ForceLayoutPrepass'then bridge_hook=post end
    return 1,2
end
RegisterLoadMapPostHook=function()end;RegisterBeginPlayPostHook=function()end
function delegate(owner,fn,callback)
    local sources={{Object=owner,FunctionName={ToString=function()return fn end},original=callback}}
    return {GetBindings=setmetatable({},{__call=function()return sources end}),Add=function(_,receiver,name)
        sources[#sources+1]={Object=receiver,FunctionName={ToString=function()return name end}}
    end,fire=function()
        for _,entry in ipairs(sources)do
            if entry.original then entry.original()
            else bridge_hook({get=function()return entry.Object end})end
        end
    end}
end
ui=obj();order={}
ui.Btn_Save=obj({OnClicked={GetBindings={}},EventClicked=delegate(ui,'EventBind_Btn_Save_OnClicked',function()order[#order+1]='game-save'end)})
ui.Btn_Reset=obj({OnClicked={GetBindings={}},EventClicked=delegate(ui,'EventBind_Btn_Reset_OnClicked',function()order[#order+1]='game-load'end)})
local module=dofile(directory..'events.lua');module.prepare(log)
local events=module.open(log,function(action,page,button)
    assert(page==ui)
    assert(button==(action=='save' and ui.Btn_Save or ui.Btn_Reset))
    order[#order+1]='local-'..action
end,function()end,nil,nil,nil,function(owner)assert(owner==preview);ready_calls=(ready_calls or 0)+1 end)
preview=obj();preview.EventChangeCharacterApplied=delegate(preview,'original_ready',function()end)
assert(events.bind_preview(preview));assert(events.bind_preview(preview))
preview.EventChangeCharacterApplied.fire();assert(ready_calls==1)
assert(events.bind_component(ui))
assert(events.bind_component(ui))
assert(#ui.Btn_Save.EventClicked:GetBindings()==2 and #ui.Btn_Reset.EventClicked:GetBindings()==2)
ui.Btn_Save.EventClicked.fire();ui.Btn_Reset.EventClicked.fire()
assert(table.concat(order,',')=='game-save,local-save,game-load,local-load')
''')

lua = LuaRuntime(unpack_returned_tuples=True)
lua.globals().directory = str(ROOT / 'fd_clothing_guard/Scripts') + '/'
lua.execute('''
local serial=100
function obj(fields)
    local o=fields or {};serial=serial+1;local address=serial
    o.IsValid=function()return true end;o.GetAddress=function()return address end
    return o
end
now=100;os.time=function()return now end
FText=function(s)return s end
local classes={}
StaticFindObject=function(path)
    classes[path]=classes[path] or obj({path=path});return classes[path]
end
world=obj();canvas=obj()
canvas.IsA=function(_,class)return class.path=='/Script/UMG.CanvasPanel'end
canvas.AddChildToCanvas=function(_,widget)
    local slot=obj({LayoutData={Anchors={Minimum={},Maximum={}},Alignment={}}})
    slot.SetAnchors=function()end;slot.SetAlignment=function()end
    slot.GetPosition=function()return {X=0,Y=0}end;slot.SetPosition=function()end
    slot.SetAutoSize=function()end;slot.SetZOrder=function()end
    widget.attached=true;return slot
end
manager=obj({CostumeCom=obj(),WidgetCharacter=obj({WidgetTree=obj({RootWidget=canvas})}),GetWorld=function()return world end})
widgets={};scheduled={};logs={}
StaticConstructObject=function(class,outer)
    if class.path=='/Script/UMG.Border'then
        local border=obj({BrushColor={},Padding={}})
        border.SetContent=function(self,text)self.content=text end
        border.SetBrushColor=function()end;border.SetPadding=function()end
        border.SetVisibility=function(self,n)self.visibility=n end
        border.RemoveFromParent=function(self)self.removed=true end
        widgets[#widgets+1]=border;return border
    end
    assert(class.path=='/Script/UMG.TextBlock')
    return obj({Font={},ColorAndOpacity={SpecifiedColor={}},SetText=function(self,s)self.text=s end,
        SetFont=function()end,SetColorAndOpacity=function()end})
end
LoadAsset=function()error('modern notification attempted old asset')end
ExecuteWithDelay=function(ms,fn)scheduled[#scheduled+1]={delay=ms,fn=fn}end
ExecuteInGameThread=function(fn)fn()end
local notices=dofile(directory..'notifications.lua').open(function(s)logs[#logs+1]=s end)
notices.context(manager);notices.tick(true);notices.tick(true)
assert(#widgets==1 and widgets[1].attached and widgets[1].visibility==3)
notices.preset_saved('role-0|0');notices.preset_loaded('role-0|0')
assert(#widgets==1,'preset save/load must remain silent under startup-only notification policy')
assert(scheduled[1].delay==6000);scheduled[1].fn();assert(widgets[1].removed)
for _,message in ipairs(logs)do assert(not message:find('notification waiting',1,true))end
''')
print('PASS: live-shaped CommonButton EventClicked dispatches after original UI handlers; bindings deduplicate; native wardrobe canvas shows single startup notice without old assets and keeps preset actions silent')
