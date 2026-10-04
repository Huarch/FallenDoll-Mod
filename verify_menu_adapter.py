"""Run actual adapter menu binding with local native UI mocks; no game access."""
import ast
import hashlib
import json
from pathlib import Path
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
SCRIPTS=ROOT/'fd_firstperson_stabilizer/Scripts'
SOURCES={name:(SCRIPTS/name).read_bytes() for name in ('adapter.lua','math3d.lua')}
# Reuse only the existing fixture literal; do not execute its test/report runner.
tree=ast.parse((ROOT/'verify_dance_adapter.py').read_text(encoding='utf-8'))
FIXTURE=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
             and any(isinstance(t,ast.Name) and t.id=='FIXTURE' for t in n.targets))
SETUP=r'''
f.config.singlehand={enabled=true,hand=HAND}
f.dance.MyDanceSystem=nil;f.pc.customManager.InHMode=true
local other=HAND=='Right' and 'Left' or 'Right'
local wic=f.pawn['VRWidgetInteraction'..HAND]
wic.class='/Script/UMG.WidgetInteractionComponent';wic.owner=f.pawn
function wic:GetOwner()return self.owner end
wic.PointerIndex=HAND=='Right' and 2 or 1
wic.presses=0;wic.releases=0
function wic:PressPointerKey(key)assert(key=='LeftMouseButton');self.presses=self.presses+1 end
function wic:ReleasePointerKey(key)assert(key=='LeftMouseButton');self.releases=self.releases+1 end
local aim=f.obj('MotionController',f.world);aim.owner=f.pawn
function aim:GetOwner()return self.owner end
f.pawn[HAND=='Right' and 'R_MC_Aim' or 'L_MC_Aim']=aim
f.pawn['VRWidgetInteraction'..other]=nil
f.pawn[HAND=='Right' and 'L_MC_Aim' or 'R_MC_Aim']=nil
setmetatable(f.pawn,{__index=function(_,key)
 if key=='VRWidgetInteraction'..other or key==(HAND=='Right' and 'L_MC_Aim' or 'R_MC_Aim') then
  error('secondary controller must never be read')
 end
end})
f.wic=wic;f.aim=aim;f.hand=HAND
local native_find=StaticFindObject
local menu_event=HAND=='Right' and 'InpActEvt_IA_Menu_Open_Right_K2Node_EnhancedInputActionEvent_42'
 or 'InpActEvt_IA_Menu_Open_Left_K2Node_EnhancedInputActionEvent_43'
local menu_fn=f.obj('UFunction',f.world)
setmetatable(menu_fn,{__call=function(_,receiver,value,e,t,source)
 assert(receiver==f.pawn and type(value)=='table' and next(value)==nil and e==0 and t==0 and source==nil)
 f.native_menu=(f.native_menu or 0)+1
 f.menu.bVisible=not f.menu.bVisible
 f.menu.bActiveMenuHandRight=HAND=='Right'
 -- Model native ShowUI's GetViewTarget-derived Aim selecting a stale target.
 if f.menu.bVisible then f.menu.MotionControllerAimRef=f.stale_aim end
end})
function StaticFindObject(path)
 if path=='/Script/Angelscript.A_VR_MainPawn:'..menu_event then return menu_fn end
 return native_find(path)
end
f.adapter=assert(load(ADAPTER_SOURCE))().open(f.math,f.config,function(s)f.logs[#f.logs+1]=s end)
f.adapter.refresh()
f.ctx={pc=f.pc,pawn=f.pawn,tracking=true,in_dance=false,in_pov=true}
function f.open()return f.adapter.menu_command(f.ctx,HAND=='Right')end
function f.click(pressed)
 -- Original menu MousePress/MouseRelease use the selected Ref and these native
 -- UWidgetInteractionComponent methods. The Mod must not poll or mirror Trigger.
 local ref=f.menu['WidgetInteractionRef'..HAND]
 if ref then if pressed then ref:PressPointerKey('LeftMouseButton') else ref:ReleasePointerKey('LeftMouseButton')end end
end
'''

CASES=[
('Right first menu binds local WIC and Aim with no left controller reads',r'''
assert(f.open() and f.native_menu==1 and f.menu.WidgetInteractionRefRight==f.wic)
assert(f.menu.MotionControllerAimRef==f.aim and f.menu.bActiveMenuHandRight)
f.click(true);f.click(false);assert(f.wic.presses==1 and f.wic.releases==1)
assert(f.open() and not f.menu.bVisible and f.native_menu==2)
''','Right'),
('Left selected preset mirrors local Ref only, without right controller reads',r'''
assert(f.open() and f.menu.WidgetInteractionRefLeft==f.wic)
assert(f.menu.MotionControllerAimRef==f.aim and not f.menu.bActiveMenuHandRight)
f.click(true);f.click(false);assert(f.wic.presses==1 and f.wic.releases==1)
''','Left'),
('Visible menu refresh repairs selected references after native initialization',r'''
assert(f.open());f.menu.WidgetInteractionRefRight=nil;f.menu.MotionControllerAimRef=nil
assert(f.adapter.input_context(f.ctx))
assert(f.menu.WidgetInteractionRefRight==f.wic and f.menu.MotionControllerAimRef==f.aim)
''','Right'),
('Native secondary-hand menu open keeps its own Aim and Ref authoritative',r'''
assert(f.open());local secondary=f.obj('SecondaryAim',f.world);local secondary_wic=f.obj('SecondaryWIC',f.world)
f.menu.bActiveMenuHandRight=false;f.menu.MotionControllerAimRef=secondary
f.menu.WidgetInteractionRefLeft=secondary_wic;f.menu.WidgetInteractionRefRight=nil
assert(f.adapter.input_context(f.ctx))
assert(f.menu.MotionControllerAimRef==secondary and f.menu.WidgetInteractionRefLeft==secondary_wic)
assert(f.menu.WidgetInteractionRefRight==f.wic)
''','Right'),
('Foreign WIC owner/world or wrong PointerIndex rejects open before any write',r'''
local before=f.menu.MotionControllerAimRef
f.wic.owner=f.obj('ForeignPawn',f.world);assert(not f.open() and not f.native_menu)
assert(f.menu.WidgetInteractionRefRight==nil and f.menu.MotionControllerAimRef==before)
f.wic.owner=f.pawn;f.wic.world=f.obj('ForeignWorld');assert(not f.open() and not f.native_menu)
f.wic.world=f.world;f.wic.PointerIndex=1;assert(not f.open() and not f.native_menu)
''','Right'),
('Missing/foreign selected Aim never falls back to secondary controller',r'''
f.pawn.R_MC_Aim=nil;assert(not f.open() and not f.native_menu and f.menu.WidgetInteractionRefRight==nil)
f.pawn.R_MC_Aim=f.aim;f.aim.owner=f.obj('ForeignPawn',f.world)
assert(not f.open() and not f.native_menu and f.menu.WidgetInteractionRefRight==nil)
''','Right'),
('Visible menu still closes when selected interaction is lost',r'''
assert(f.open());f.wic.valid=false;assert(f.open() and f.menu.bVisible==false)
assert(f.native_menu==2)
''','Right'),
('Target replacement and untracked context reject opening without scanning',r'''
local scans=f.scans.A_VR_MainPawn
f.ctx.tracking=false;assert(not f.open() and not f.native_menu)
f.ctx.tracking=true;f.pc.VRPawn=f.obj('/Script/Angelscript.A_VR_MainPawn',f.world)
assert(not f.open() and not f.native_menu and f.scans.A_VR_MainPawn==scans)
''','Right'),
]
cases=[]
for name,body,hand in CASES:
    lua=LuaRuntime(unpack_returned_tuples=True)
    lua.globals().ADAPTER_SOURCE=SOURCES['adapter.lua'].decode()
    lua.globals().MATH_SOURCE=SOURCES['math3d.lua'].decode()
    lua.globals().HAND=hand
    f=lua.execute(FIXTURE);lua.globals().f=f
    try:
        lua.execute(SETUP);lua.execute(body)
        cases.append({'name':name,'passed':True})
    except Exception as error:
        cases.append({'name':name,'passed':False,'error':str(error)})
unchanged=all((SCRIPTS/name).read_bytes()==data for name,data in SOURCES.items())
result={'passed':all(c['passed'] for c in cases) and unchanged,'offline_only':True,'count':len(cases),'cases':cases,
        'source_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in SOURCES.items()},
        'source_unchanged_during_verification':unchanged,
        'limits':'Actual adapter Lua and native callback contracts are mocked. No claim of Quest ray tracing, native Enhanced Input Trigger dispatch or physical menu click success.'}
(ROOT/'menu-adapter-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,indent=2))
raise SystemExit(0 if result['passed'] else 1)
