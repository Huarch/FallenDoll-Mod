"""Execute actual pose controls Lua; no engine/device or installed Mod writes."""
import json
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SOURCE_PATH = ROOT / 'fd_firstperson_stabilizer/Scripts/pose_controls.lua'
SOURCE_BYTES = SOURCE_PATH.read_bytes()
SOURCE = SOURCE_BYTES.decode('utf-8')
SETUP = r'''
local f={calls={},logs={},s={x=0,y=0,grip=0,trigger=0},config={pose_controls={blend_rate=.3,speed_rate=.3}}}
function f.log(message)f.logs[#f.logs+1]=message end
f.ctx={pose_allowed=true,pose_identity='world:pc:pawn:manager:performer:right',pose_mode='H',pose_time=0}
f.ctx.pose_sample=function()return f.s end
f.ctx.pose_apply=function(x,y) f.calls[#f.calls+1]={x=x,y=y};return {blend_changed=x~=0,speed_changed=y~=0} end
function f.step(t,x,y) f.ctx.pose_time=t;if x~=nil then f.s.x=x end;if y~=nil then f.s.y=y end;return f.mod.tick(f.ctx)end
return f
'''
CASES = {
    'default faster full stick and linear fine pressure without wait': r'''
        f.mod=f.module.open({},f.log);f.step(0,0,0)
        assert(f.step(.01,.75,-.75).changed)
        assert(math.abs(f.calls[1].x-.005)<1e-9 and math.abs(f.calls[1].y-.005)<1e-9)
        f.step(.02,1,-1);assert(math.abs(f.calls[2].x-.01)<1e-9 and f.calls[2].y==0)
        f.step(.045,1,-1);assert(math.abs(f.calls[3].y-.035)<1e-9)
        f.step(.05,0,0);f.step(.06,.5,-.5);assert(#f.calls==3)
        f.step(.07,.51,0);assert(math.abs(f.calls[4].x-.0002)<1e-9)
        for _,fps in ipairs({60,90,120})do
            f.mod=f.module.open({},f.log);f.calls={};f.step(0,0,0)
            for i=1,fps do f.step(i/fps,1,0)end
            local total=0;for _,c in ipairs(f.calls)do total=total+c.x end
            assert(math.abs(total-1)<1e-8 and #f.calls==fps)
        end
    ''',
    'legacy default only migration and explicit axis choices preserved': r'''
        for _,r in ipairs({.3,.6,1})do
            local saved={pose_controls={rate=r}};f.mod=f.module.open(saved,f.log);f.calls={}
            f.step(0,0,0);f.step(.01,1,-1)
            local expected=r==.3 and 1 or r
            assert(saved.pose_controls.rate==r and math.abs(f.calls[1].x-expected*.01)<1e-9
                and math.abs(f.calls[1].y-expected*.01)<1e-9)
        end
        f.mod=f.module.open({pose_controls={rate=.3,blend_rate=.2,speed_rate=.3}},f.log);f.calls={}
        f.step(0,0,0);f.step(.01,1,-1)
        assert(math.abs(f.calls[1].x-.002)<1e-9 and math.abs(f.calls[1].y-.003)<1e-9)
    ''',
    'axis rates stay bounded without replaying surplus on slow frames': r'''
        f.mod=f.module.open({pose_controls={blend_rate=3,speed_rate=2}},f.log)
        f.step(0,0,0);f.step(.1,1,-1);f.step(.2,1,-1)
        assert(#f.calls==2)
        for _,c in ipairs(f.calls)do assert(math.abs(c.x-.1)<1e-9 and math.abs(c.y-.1)<1e-9)end
        f.step(.21,0,0);f.step(.22,.6,-.6)
        assert(math.abs(f.calls[3].x-.006)<1e-9 and f.calls[3].y==0)
        f.step(.24,.6,-.6);assert(math.abs(f.calls[4].y-.012)<1e-9)
        for _,options in ipairs({{rate=0},{blend_rate=0/0},{speed_rate=4}})do
            assert(not pcall(f.module.open,{pose_controls=options},f.log))
        end
    ''',
    'neutral entry and Demo signed axes': r'''
        assert(not f.step(0,1,0).changed and #f.calls==0)
        f.step(.01,0,0);local r=f.step(.01+1/30,1,-1)
        assert(r.changed and r.active and math.abs(f.calls[1].x-.01)<1e-9 and math.abs(f.calls[1].y-.01)<1e-9)
        f.step(.01+2/30,-1,1);assert(f.calls[2].x<0 and f.calls[2].y<0)
    ''',
    'time bounded adjustment and identical clock': r'''
        f.step(0,0,0);f.step(.2,1,0);assert(math.abs(f.calls[1].x-.03)<1e-9)
        f.step(.2,1,0);assert(#f.calls==1)
        f.step(.5,1,0);assert(#f.calls==1 and not f.mod.readiness().armed)
        f.step(.51,1,0);assert(#f.calls==1);f.step(.52,0,0);f.step(.56,1,0);assert(#f.calls==2)
    ''',
    'clock reversal requires neutral': r'''
        f.step(1,0,0);f.step(.9,1,0);assert(#f.calls==0 and not f.mod.readiness().armed)
        f.step(1.1,1,0);assert(#f.calls==0);f.step(1.2,0,0);f.step(1.24,1,0);assert(#f.calls==1)
    ''',
    'scope mode identity tracking/menu transitions': r'''
        f.step(0,0,0);f.ctx.pose_allowed=false;f.step(.03,1,0);f.ctx.pose_allowed=true
        f.step(.06,1,0);assert(#f.calls==0);f.step(.07,0,0);f.step(.11,1,0);assert(#f.calls==1)
        f.ctx.pose_mode='newPOV';f.step(.13,1,0);assert(#f.calls==1)
        f.step(.14,0,0);f.ctx.pose_identity='newworld';f.step(.17,1,0);assert(#f.calls==1)
    ''',
    'Grip and Trigger suspend both axes': r'''
        f.step(0,0,0);f.s.trigger=.3;f.step(.03,1,-1);f.s.trigger=0;f.step(.06,1,-1);assert(#f.calls==0)
        f.step(.07,0,0);f.s.grip=.3;f.step(.1,1,-1);f.s.grip=0;f.step(.13,1,-1);assert(#f.calls==0)
        f.step(.14,0,0);f.step(.18,1,-1);assert(#f.calls==1)
    ''',
    'deadzone invalid input and callback rejection': r'''
        f.step(0,0,0);f.step(.03,.49,-.49);assert(#f.calls==0)
        f.s.x=0/0;assert(f.step(.06).error and #f.calls==0)
        f.step(.07,0,0);f.ctx.pose_apply=function()return nil end
        assert(f.step(.11,1,0).error and not f.mod.readiness().armed)
    ''',
    'reset discard and independent Auto skip': r'''
        f.step(0,0,0);f.mod.reset();f.step(.03,1,0);assert(#f.calls==0)
        f.step(.04,0,0);f.ctx.pose_apply=function(x,y)return {blend_changed=x~=0,speed_changed=false,reason='speed adjustment skipped: native Auto speed selected'}end
        assert(f.step(.08,1,-1).changed and f.mod.readiness().reason:find('Auto speed'))
        f.mod.discard();f.step(.1,1,0);assert(not f.mod.readiness().armed)
    ''',
    'explicit disable never samples': r'''
        f.ctx.pose_sample=function()error('must not sample')end;assert(not f.step(0).error and #f.calls==0)
    ''',
    'blend every fresh frame with equal 60 90 120Hz rate': r'''
        for _,fps in ipairs({60,90,120})do
            f.mod.discard();f.calls={};f.step(0,0,0)
            for i=1,fps do assert(f.step(i/fps,1,0).changed)end
            assert(#f.calls==fps)
            local sum=0;for _,c in ipairs(f.calls)do sum=sum+c.x end;assert(math.abs(sum-.3)<1e-8)
        end
    ''',
    'speed starts on first frame and repeated native writes stay at 30Hz': r'''
        f.step(0,0,0);for i=1,120 do f.step(i/120,1,0)end
        f.mod.discard();f.calls={};f.step(0,0,0)
        assert(f.step(1/120,0,-1).changed and math.abs(f.calls[1].y-.3/120)<1e-9)
        for i=2,120 do f.step(i/120,0,-1)end
        assert(#f.calls==30)
        local sum=0;for _,c in ipairs(f.calls)do sum=sum+c.y end
        assert(sum<=.3+1e-9 and sum>=.3-.01-1e-9)
    ''',
    'deadzone jitter and complete rapid flicks cannot bypass speed callback budget': r'''
        for _,held_x in ipairs({0,.6})do
            f.mod=f.module.open({},f.log);f.calls={};f.step(0,0,0)
            for i=1,120 do f.step(i/120,held_x,i%2==1 and -.6 or -.49)end
            local speeds=0
            for _,c in ipairs(f.calls)do if c.y~=0 then
                speeds=speeds+1;assert(math.abs(c.y-.2/120)<1e-9,'never replay discarded flick time')
            end end
            assert(speeds==30,'deadzone and complete neutral must retain the common save budget')
        end
        f.mod.reset();f.calls={};f.step(2,0,0)
        assert(f.step(2+1/120,0,-1).changed,'scope reset permits an initial response without old debt')
    ''',
    'latest frame response reversal neutral and pauses never replay pending speed': r'''
        f.step(0,0,0);f.step(.01,1,-1)
        assert(#f.calls==1 and f.calls[1].x>0 and f.calls[1].y>0)
        f.step(.02,-1,-1);assert(#f.calls==2 and f.calls[2].x<0 and f.calls[2].y==0)
        f.step(.03,0,1);assert(#f.calls==2)
        f.step(.045,0,1);assert(#f.calls==3 and f.calls[3].y<0
            and math.abs(f.calls[3].y+.3*.025)<1e-9)
        f.step(.05,0,-1);f.step(.055,0,0);local n=#f.calls
        f.step(.06,0,-1);assert(#f.calls==n,'quick re-entry must retain the callback budget')
        f.step(.065,0,-1);f.s.trigger=.5;f.step(.07,0,-1);f.s.trigger=0
        f.step(.09,0,-1);assert(#f.calls==n)
        f.step(.1,0,0);f.step(.11,0,-1);assert(#f.calls==n+1 and math.abs(f.calls[n+1].y-.003)<1e-9)
    ''',
    'speed callback budget independent of per-frame blend writes': r'''
        f.step(0,0,0);for i=1,120 do f.step(i/120,1,-1)end
        local speeds=0;local sx,sy=0,0
        assert(#f.calls==120)
        for _,c in ipairs(f.calls)do sx=sx+c.x;sy=sy+c.y;if c.y~=0 then speeds=speeds+1 end end
        assert(speeds==30 and math.abs(sx-.3)<1e-9 and sy>=.29 and sy<=.3)
        f.step(1.01,0,0);local n=#f.calls;f.step(1.02,0,0);assert(#f.calls==n)
    ''',
    'bounded gesture diagnostics separate scalar proof from visible montage': r'''
        local blend=.5
        f.ctx.pose_apply=function(x,y)
            local before=blend;blend=math.max(0,math.min(1,blend+x))
            return {blend_changed=before~=blend,speed_changed=false,blend_diagnostic={
                before=before,after=blend,target=blend,clamped=before==blend,card_id=9001,anim_id=120,
                auto_blend=true,auto_blend_able=true,blend_to_normal=false,auto_target=.5,participants=2}}
        end
        f.step(0,0,0);for i=1,120 do f.step(i/120,1,0)end;f.step(1.01,0,0)
        local n=0;local final
        for _,l in ipairs(f.logs)do if l:find('POSE GESTURE:')then n=n+1;final=l end end
        assert(n==2 and final:find('blend=0.5000%->0.8000') and final:find('CardID=9001') and final:find('AnimID=120')
            and final:find('autoBlend=true') and final:find('not visual montage'))
    ''',
    'analog jitter tolerance cross-axis deadzone and speed Y inversion': r'''
        f.mod=f.module.open({pose_controls={deadzone=.35,cross_axis_deadzone=.55,invert_speed_y=true,rate=1}},f.log)
        f.s.grip=-0.005;f.s.trigger=-0.005
        f.step(0,0,0)
        -- Dominant X with minor Y slant (< cross_axis_deadzone) suppresses accidental speed bleed.
        local r=f.step(.01,.8,.45)
        assert(not r.error and r.changed and f.calls[1].x>0 and f.calls[1].y==0)
        -- Deliberate diagonal past cross_axis_deadzone engages both; invert_speed_y makes +Y speed up.
        r=f.step(.05,.8,.8)
        assert(not r.error and r.changed and f.calls[2].x>0 and f.calls[2].y>0)
    ''',
}

def main():
    results=[]
    for name,body in CASES.items():
        try:
            lua=LuaRuntime(unpack_returned_tuples=True)
            f=lua.execute(SETUP)
            if name.startswith('explicit disable'):
                f.config=lua.table_from({'pose_controls': lua.table_from({'enabled':False})})
            f.module=lua.execute(SOURCE)
            f.mod=f.module.open(f.config,f.log)
            lua.execute('local f=...;'+body,f)
            results.append({'name':name,'passed':True})
        except Exception:
            results.append({'name':name,'passed':False,'error':traceback.format_exc()})
    unchanged=SOURCE_PATH.read_bytes()==SOURCE_BYTES
    report={'passed':unchanged and all(x['passed'] for x in results),'groups':len(results),'tests':results,
            'source_unchanged_during_verification':unchanged,
            'limitations':'Actual Lua executed with mocks; no headset, native engine or installed game validation.'}
    (ROOT/'pose-controls-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2));return 0 if report['passed'] else 1

if __name__=='__main__':raise SystemExit(main())
