"""Startup isolation/lifecycle fixtures. These do not prove real-game playback."""
from pathlib import Path
import json
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / 'package/fd_skip_startup/Scripts/main.lua').read_text(encoding='utf-8')
SETUP = r'''
notifications, logs, writes, timers, queued = {}, {}, {}, {}, {}
scans=0; loop=nil; objects={}; bad_signature=false; missing_callback=false; command_line="Playtest"
function print(message) logs[#logs+1]=message end
function ExecuteInGameThread(callback) queued[#queued+1]=callback end
function flush() while #queued>0 do local f=table.remove(queued,1); f() end end
function NotifyOnNewObject(class,callback) notifications[class]=callback end
function LoopAsync(interval,callback) assert(interval==100); loop=callback end
function FindAllOf(class) scans=scans+1; return objects[class] or {} end
function fname(name) return {ToString=function() return name end} end
function obj(name,address)
 local o={alive=true,name=name,address=address}
 function o:IsValid() return self.alive end
 function o:GetAddress() return self.address end
 function o:GetFName() return fname(self.name) end
 function o:GetFullName() return 'UserWidget /Game/Startup.'..self.name end
 function o:GetClass() return {GetFName=function() return fname(self.name) end} end
 function o:IsA(class) return self.base==class.name end
 return o
end
functions={}
function fn(path, fields, callback)
 local o=obj('Function',900)
 function o:ForEachProperty(visitor)
  for _,f in ipairs(fields) do
   visitor({GetFName=function() return fname(f[1]) end,
     GetClass=function() return {GetFName=function() return fname(f[2]) end} end})
  end
 end
 setmetatable(o,{__call=function(_,...) return callback(...) end})
 functions[path]=o;return o
end
local prefix='/Script/UMG.'
fn(prefix..'UserWidget:IsAnimationPlaying',{{'InAnimation','ObjectProperty'},{'ReturnValue','BoolProperty'}},function(w,a) return w.playing end)
fn(prefix..'WidgetAnimation:GetEndTime',{{'ReturnValue','FloatProperty'}},function(a) return a.duration end)
fn(prefix..'UserWidget:SetAnimationCurrentTime',{{'InAnimation','ObjectProperty'},{'InTime','FloatProperty'}},function(w,a,t) writes[#writes+1]={kind='seek',widget=w,animation=a,value=t} end)
fn(prefix..'UserWidget:SetPlaybackSpeed',{{'InAnimation','ObjectProperty'},{'PlaybackSpeed','FloatProperty'}},function(w,a,t) writes[#writes+1]={kind='speed',widget=w,animation=a,value=t} end)
function timer_schema(with_max)
 local fields={{'Object','ObjectProperty'},{'FunctionName','NameProperty'},{'Time','FloatProperty'},{'bLooping','BoolProperty'}}
 if with_max then fields[#fields+1]={'bMaxOncePerFrame','BoolProperty'} end
 fields[#fields+1]={'InitialStartDelay','FloatProperty'};fields[#fields+1]={'InitialStartDelayVariance','FloatProperty'};fields[#fields+1]={'ReturnValue','StructProperty'}
 fn('/Script/Engine.KismetSystemLibrary:K2_SetTimer',fields,function(library,...) timers[#timers+1]={...} end)
end
timer_schema(true)
functions['/Script/Engine.Default__KismetSystemLibrary']=obj('KismetSystemLibrary',901)
functions['/Script/Angelscript.U_CW']=obj('U_CW',904)
functions['/Script/Angelscript.U_VR_UI_Logo']=obj('U_VR_UI_Logo',905)
fn('/Script/Engine.KismetSystemLibrary:GetCommandLine',{{'ReturnValue','StrProperty'}},function() return command_line end)
local finish=fn('/Script/Angelscript.U_VR_UI_Logo:OnLogoAnimFinished',{},function()error('AS completion called directly')end)
function finish:GetFName()return fname('OnLogoAnimFinished')end
function StaticFindObject(path) return functions[path] end
function widget(class,address,playing)
 local w=obj(class,address); w.playing=playing
 w.base=(class=='CW_C' or class=='U_CW') and 'U_CW' or ((class=='VR_UI_Logo_C' or class=='U_VR_UI_Logo') and 'U_VR_UI_Logo' or 'Other')
 local a=obj('WidgetAnimation',address+10000);a.duration=w.base=='U_CW' and 37.5 or 13.5
 if w.base=='U_CW' then w.BlackOut=a else w.Anim_Logo=a end
  return w
end
function notify(w)
 local key=w.base=='U_CW' and '/Script/Angelscript.U_CW' or '/Script/Angelscript.U_VR_UI_Logo'
 notifications[key](w)
end
function tick() local stopped=loop();flush();return stopped end
'''

def fixture(before='', after=''):
    lua=LuaRuntime(unpack_returned_tuples=True)
    lua.execute(SETUP)
    lua.execute(before)
    lua.execute(SOURCE)
    lua.execute('flush()')
    lua.execute(after)

cases={
 'current_native_desktop_class':('', "w=widget('U_CW',101,true);notify(w);tick();assert(#writes==2 and #timers==0 and tick()==true)"),
 'current_native_vr_class':('command_line="Playtest -vr"', "w=widget('U_VR_UI_Logo',102,true);notify(w);tick();assert(#writes==2 and #timers==1 and timers[1][2]:ToString()=='OnLogoAnimFinished' and tick()==true)"),
 'renamed_subclass_native_identity':('', "w=widget('OtherNewLogoName',103,true);w.base='U_CW';w.BlackOut=obj('WidgetAnimation',104);w.BlackOut.duration=4;notify(w);tick();assert(#writes==2 and tick()==true)"),
 'vr_continues_after_desktop_prelude':('command_line="Playtest -vr"', "notify(widget('U_CW',105,true));tick();assert(#writes==2 and tick()==false);notify(widget('U_VR_UI_Logo',106,true));tick();assert(#writes==4 and #timers==1 and tick()==true and scans==2)"),
 'desktop_native_finish':('', "w=widget('CW_C',1,true);notify(w);tick();assert(#writes==2 and #timers==0 and writes[1].value>37);assert(tick()==true)"),
 'vr_timer_uses_existing_fname':('', "w=widget('VR_UI_Logo_C',2,true);notify(w);tick();assert(#writes==2 and #timers==1);assert(timers[1][1]==w and type(timers[1][2])=='table' and timers[1][2]:ToString()=='OnLogoAnimFinished' and timers[1][3]==0.03 and timers[1][4]==false);assert(tick()==true)"),
 'older_timer_schema':('timer_schema(false)', "w=widget('VR_UI_Logo_C',2,true);notify(w);tick();assert(#timers==1 and #timers[1]==6 and timers[1][5]==0)"),
 'wait_until_constructed':('', "w=widget('CW_C',3,false);notify(w);tick();assert(#writes==0);w.playing=true;tick();assert(#writes==2)"),
 'duplicate_notification':('', "w=widget('CW_C',4,true);notify(w);notify(w);tick();assert(#writes==2)"),
 'default_object_excluded':('', "w=widget('CW_C',5,true);function w:GetFullName() return 'CW_C Default__CW_C' end;notify(w);tick();assert(#writes==0)"),
 'other_widget_excluded':('', "w=widget('Other_C',6,true);notifications['/Script/Angelscript.U_CW'](w);tick();assert(#writes==0)"),
 'destroyed_widget_excluded':('', "w=widget('CW_C',7,true);notify(w);w.alive=false;tick();assert(#writes==0)"),
 'no_later_gameplay_changes':('', "w=widget('CW_C',8,true);notify(w);tick();notify(widget('VR_UI_Logo_C',9,true));for i=1,20 do tick() end;assert(#writes==2 and #timers==0 and scans==2)"),
 'bounded_startup_no_scans':('', "for i=1,900 do tick() end;notify(widget('CW_C',10,true));tick();assert(scans==2 and #writes==0 and #queued==0)"),
 'recovery_once':("objects.U_CW={widget('CW_C',11,true)}", "tick();assert(#writes==2 and scans==2)"),
 'signature_mismatch_no_writes':("local f=functions['/Script/UMG.UserWidget:SetPlaybackSpeed'];function f:ForEachProperty(v) end", "notify(widget('CW_C',14,true));tick();assert(#writes==0 and tick()==true)"),
 'missing_timer_no_partial_skip':("functions['/Script/Engine.KismetSystemLibrary:K2_SetTimer']=nil", "notify(widget('VR_UI_Logo_C',12,true));tick();assert(#writes==0 and #timers==0 and tick()==true)"),
 'string_timer_signature_rejected':("local f=functions['/Script/Engine.KismetSystemLibrary:K2_SetTimer'];local original=f.ForEachProperty;function f:ForEachProperty(v) original(self,function(p) if p:GetFName():ToString()=='FunctionName' then p.GetClass=function() return {GetFName=function() return fname('StrProperty') end} end end;v(p) end) end", "notify(widget('VR_UI_Logo_C',15,true));tick();assert(#writes==0 and #timers==0 and tick()==true)"),
 'wrong_callback_name_no_partial_skip':('', "w=widget('VR_UI_Logo_C',16,true);local f=functions['/Script/Angelscript.U_VR_UI_Logo:OnLogoAnimFinished'];function f:GetFName()return fname('OtherFunction')end;notify(w);tick();assert(#writes==0 and #timers==0 and tick()==true)"),
 'missing_callback_no_partial_skip':('', "w=widget('VR_UI_Logo_C',17,true);functions['/Script/Angelscript.U_VR_UI_Logo:OnLogoAnimFinished']=nil;notify(w);tick();assert(#writes==0 and #timers==0 and tick()==true)"),
 'invalid_duration_no_writes':('', "w=widget('CW_C',13,true);w.BlackOut.duration=0;notify(w);tick();assert(#writes==0 and tick()==true)"),
}
passed=[]
for name,(before,after) in cases.items():
    fixture(before,after)
    passed.append(name)
report={'passed':passed,'count':len(passed),'runtime_verified':False}
(ROOT/'lua-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
