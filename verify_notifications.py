"""Actual Lua notification controller; UMG reflection simulated, game untouched."""
from pathlib import Path
import json
from lupa import LuaRuntime

ROOT=Path(__file__).resolve().parent
lua=LuaRuntime(unpack_returned_tuples=True)
lua.globals().fd_module=str(ROOT/'fd_clothing_guard/Scripts/notifications.lua')
lua.execute(r'''
now=100;os.time=function() return now end
logs={};widgets={};creates=0
function object(address)
 return {IsValid=function(self) return not self.invalid end,GetAddress=function() return address end}
end
world=object(10);manager=object(20);manager.GetWorld=function() return world end
class=object(30);library=object(40)
FText=function(message) return {value=message} end
LoadAsset=function(path)
 assert(path=='/Game/Core/GUI/SelectMode/SelectMoodNew/UI_TopTips.UI_TopTips_C')
 if asset_missing then return nil end
 return class
end
function tip()
 local o=object(50+#widgets)
 o.CommonRichTextBlock_Text=object(60+#widgets)
 o.CommonRichTextBlock_Text.SetText=function(_,text) o.text=text.value end
 o.Intro=object(70)
 o.StopAllAnimations=function(self) self.stopped=true end
 o.SetVisibility=function(self,value) self.visibility=value end
 o.RemoveFromParent=function(self) self.removed=true end
 o.SetRenderOpacity=function(self,value) self.opacity=value end
 o.AddToViewport=function(self,z) assert(z==0);self.added=true end
 o.PlayAnimation=function(self,animation,start,loops,mode,speed,restore)
  assert(animation==self.Intro and start==0 and loops==1 and mode==0 and speed==1 and restore==false)
  self.animated=true
 end
 return o
end
create=setmetatable(object(80),{__call=function(_,lib,context,type,owner)
 assert(lib==library and context==manager and type==class and owner==nil)
 creates=creates+1;local t=tip();widgets[#widgets+1]=t;return t
end})
StaticFindObject=function(path)
 if path=='/Script/UMG.Default__WidgetBlueprintLibrary' then return library end
 assert(path=='/Script/UMG.WidgetBlueprintLibrary:Create');return create
end
function open() return dofile(fd_module).open(function(message) logs[#logs+1]=message end) end
controller=open()
''')
checks=[]
lua.execute('controller.tick(true);assert(creates==0);controller.context(manager);now=104;controller.tick(false);assert(creates==0)')
checks.append('no notification before valid UI context and all helpers ready')
lua.execute("controller.tick(true);assert(creates==1 and widgets[1].added and widgets[1].animated and widgets[1].text=='本地内容已解锁：服装、角色、姿势与人物设置');for i=1,30 do controller.tick(true) end;assert(creates==1)")
checks.append('one startup toast via exact mapped Blueprint and native UMG/FText calls')
lua.execute('now=111;controller.tick(true);assert(widgets[1].removed and widgets[1].stopped and widgets[1].visibility==1);world=object(11);controller.context(manager);controller.tick(true);assert(creates==1)')
checks.append('startup expires and never repeats after role/world changes')
lua.execute('''
 foreign=tip();other={LoadSuccTip=foreign};operations=0
 local old=tip();manager.LoadSuccTip=old
 controller.quiet(manager,function(m,name)
  operations=operations+1;assert(m==manager and name=='role-1');fresh=tip();m.LoadSuccTip=fresh;return 123,nil,456
 end,'role-1')
 assert(operations==1 and old.removed and fresh.removed and manager.LoadSuccTip==nil)
 assert(not foreign.removed and other.LoadSuccTip==foreign and creates==1)
 controller.quiet(manager,function(m) operations=operations+1;m.LoadSuccTip=tip() end)
 assert(operations==2 and manager.LoadSuccTip==nil and creates==1)
''')
checks.append('automatic restore still executes; only invoked manager preset success tips removed')
lua.execute('''
 local okay,problem=pcall(controller.quiet,manager,function(m) failed=tip();m.LoadSuccTip=failed;error('restore failed') end)
 assert(not okay and tostring(problem):find('restore failed',1,true) and failed.removed and manager.LoadSuccTip==nil)
 local a,b,c=controller.quiet(manager,function() return 1,nil,3 end)
 assert(a==1 and b==nil and c==3)
''')
checks.append('failed original restore cleans success tip and preserves original error/return values')
lua.execute('''
 controller.preset_loaded('role-1|1');controller.preset_saved('role-1|1')
 assert(creates==1,'preset notifications must remain silent under startup-only policy')
 controller.quiet(manager,function(m) m.LoadSuccTip=tip() end)
 controller.tick(true);assert(creates==1)
''')
checks.append('preset load/save notifications are silent; only startup notification is shown')
lua.execute('''
 _G.__fd_local_unlock_startup_notified=nil
 controller=open();controller.context(manager);asset_missing=true;controller.tick(true);assert(creates==1)
 asset_missing=false;now=122;controller.tick(false);assert(creates==1);controller.tick(true);assert(creates==2)
 world=object(12);controller.context(manager);controller.tick(true);assert(widgets[2].removed and creates==2)
 -- A second controller instance in the same process must NOT re-show the startup toast.
 local second=open();second.context(manager);now=130;second.tick(true);assert(creates==2)
 second.preset_saved('role-1|0');second.preset_loaded('role-1|0');assert(creates==2)
''')
checks.append('failed widget load retries only when ready; process-wide once-per-session startup toast; travel cleans own widget')
lua.execute('''
 -- Playtest 0.9.1+ U_TopTipQueue / U_TopTipRequest / UI_TopTips_C silencing in rooms!
 local pre_tip=tip();pre_tip.GetFullName=function() return 'UI_TopTips_C /Engine/Transient.Pre' end
 local pre_req=object(500);pre_req.Tip=pre_tip;pre_req.Expire=function(self) self.expired=true end;pre_req.OnOutroFinished=function(self) self.finished=true end
 local room_tip,room_req,pending_req
 local queue=object(510);queue.Visible={pre_req};queue.Pending={};queue.SerialTip=nil
 local ui_tips={pre_tip};local all_reqs={pre_req}
 FindAllOf=function(cls)
  if cls=='UI_TopTips_C' then return ui_tips end
  if cls=='U_TopTipRequest' then return all_reqs end
  if cls=='U_TopTipQueue' then return {queue} end
  return {}
 end
 controller.quiet(manager,function()
  room_tip=tip();room_tip.GetFullName=function() return 'UI_TopTips_C /Engine/Transient.RoomLoad' end
  room_req=object(501);room_req.Tip=room_tip;room_req.Expire=function(self) self.expired=true end;room_req.OnOutroFinished=function(self) self.finished=true end
  pending_req=object(502);pending_req.Tip=nil;pending_req.Expire=function(self) self.expired=true end;pending_req.OnOutroFinished=function(self) self.finished=true end
  ui_tips[#ui_tips+1]=room_tip
  all_reqs[#all_reqs+1]=room_req
  queue.Visible[#queue.Visible+1]=room_req
  queue.Pending[#queue.Pending+1]=pending_req
 end)
 assert(not pre_tip.removed and not pre_req.expired,'unrelated pre-existing tip must remain untouched')
 assert(room_tip.removed and room_req.expired and room_req.finished,'room UI_TopTips_C and U_TopTipRequest must be silenced')
 assert(pending_req.expired and pending_req.finished,'queued Pending U_TopTipRequest must be expired before display')
 FindAllOf=nil
''')
checks.append('Playtest 0.9.1+ U_TopTipQueue / U_TopTipRequest / UI_TopTips_C room toasts silenced without touching pre-existing tips')
# Actual script syntax, including readiness integration.
for path in (ROOT/'fd_clothing_guard/Scripts').glob('*.lua'):
    lua.execute('assert(load(...))',path.read_text(encoding='utf-8'))
checks.append('all runtime Lua modules parse')
result={'passed':True,'checks':checks,'actual_lua':True,'umg_simulated':True,'game_controlled':False,'actual_game_notifications_verified':False}
(ROOT/'notification-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print('Passed',len(checks),'actual Lua notification checks; real game UI unverified')
