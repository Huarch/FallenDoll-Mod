"""Execute candidate Lua against independent NumPy transforms and lifecycle fixtures.

Offline only: no Unreal process calls, installation, or headset claims.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / 'fd_firstperson_stabilizer/Scripts'
OUT = ROOT / 'offline-verification.json'
lua = LuaRuntime(unpack_returned_tuples=True)
tested_sources = {f.name:f.read_bytes() for f in SCRIPTS.glob('*.lua')}

def load_module(name):
    return lua.execute(tested_sources[name].decode('utf-8'))

def to_lua(value):
    if isinstance(value, dict):
        return lua.table_from({k: to_lua(v) for k, v in value.items()})
    if isinstance(value, list):
        return lua.table_from([to_lua(v) for v in value])
    return value

def to_python(value):
    if hasattr(value, 'items'):
        return {k: to_python(v) for k, v in value.items()}
    return value

def vector(values):
    return dict(zip(('X', 'Y', 'Z'), map(float, values)))

def quaternion(axis=(0, 0, 1), degrees=0):
    axis = np.asarray(axis, dtype=float)
    axis /= np.linalg.norm(axis)
    s = math.sin(math.radians(degrees) / 2)
    return dict(zip(('X', 'Y', 'Z', 'W'), [*(axis*s), math.cos(math.radians(degrees)/2)]))

def transform(position=(0, 0, 0), rotation=None, scale=(1, 1, 1)):
    return {'Translation': vector(position), 'Rotation': rotation or quaternion(), 'Scale3D': vector(scale)}

def xyz(v):
    return np.array([v[k] for k in ('X', 'Y', 'Z')], dtype=float)

def matrix(q):
    # Independent basis: Rodrigues axis/angle matrix, not candidate rotate/mul.
    axis = np.array([q[k] for k in ('X', 'Y', 'Z')], dtype=float)
    sn = np.linalg.norm(axis)
    if sn < 1e-14:
        return np.eye(3)
    axis /= sn
    angle = 2 * math.atan2(sn, float(q['W']))
    x, y, z = axis
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3)*math.cos(angle) + np.outer(axis, axis)*(1-math.cos(angle)) + skew*math.sin(angle)

def affine(t):
    a = np.eye(4)
    a[:3, :3] = matrix(t['Rotation']) @ np.diag(xyz(t['Scale3D']))
    a[:3, 3] = xyz(t['Translation'])
    return a

def yaw_matrix(degrees):
    a = math.radians(degrees)
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])

def world_eye(parent, scene, head):
    return (affine(parent) @ affine(scene) @ np.r_[xyz(head['Translation']), 1])[:3]

def near(a, b, epsilon=1e-8):
    assert np.max(np.abs(np.asarray(a)-np.asarray(b))) < epsilon, (a, b)

math3d = load_module('math3d.lua')
controller_module = load_module('controller.lua')
cases = []

def case(name, run):
    try:
        details = run()
        cases.append({'name': name, 'passed': True, 'details': details})
    except Exception as exc:
        cases.append({'name': name, 'passed': False, 'error': str(exc)})

def center(parent, eye, heading, head, scale=(1,1,1)):
    return to_python(math3d.center(to_lua(parent), to_lua(vector(eye)), heading, to_lua(head), to_lua(vector(scale)), 1000))

def native_drift():
    p = transform((0,0,-88))
    h = transform((32,-17,164))
    native = transform((32,-17,-164))
    got = world_eye(p,native,h)
    near(got, (64,-34,-88))
    fixed = center(p,(0,0,0),0,h)
    near(world_eye(p,fixed,h),(0,0,0))
    return {'native_eye_cm': got.tolist(), 'fixed_eye_cm': world_eye(p,fixed,h).tolist()}

def parent_chain():
    maximum = 0.
    for n in range(40):
        p = transform((200+n,-80, -88),quaternion((1,2,3),n*7-85),(1+n/50,)*3)
        h = transform((31-n,-16+n/3,154),quaternion((0,0,1),n*9-150))
        eye = (150,-45,80+n)
        s = (1.1,0.8,1.3)
        fixed = center(p,eye,n*3-50,h,s)
        actual = world_eye(p,fixed,h)
        error=float(np.linalg.norm(actual-np.asarray(eye)))
        maximum=max(maximum,error)
        near(actual,eye)
        # Verify world heading independently from quaternion products.
        combined=matrix(p['Rotation']) @ matrix(fixed['Rotation']) @ matrix(h['Rotation'])
        near(combined,yaw_matrix(n*3-50))
        near(xyz(fixed['Scale3D']),s)
    return {'scenarios':40,'max_world_eye_error_cm':maximum,'nonuniform_scene_scale_preserved':True}

def physical_delta():
    p=transform((8,12,-88),quaternion(degrees=48),(1.5,)*3)
    h=transform((25,-12,163),quaternion((1,2,1),36))
    s=(0.7,1.1,1.4)
    fixed=center(p,(400,30,90),62,h,s)
    moved=copy.deepcopy(h)
    delta=np.array((5,-9,3))
    moved['Translation']=vector(xyz(h['Translation'])+delta)
    actual=world_eye(p,fixed,moved)-world_eye(p,fixed,h)
    expected=matrix(p['Rotation']) @ np.diag(xyz(p['Scale3D'])) @ matrix(fixed['Rotation']) @ np.diag(s) @ delta
    near(actual,expected)
    assert np.linalg.norm(actual)>1
    head_yaw=math.degrees(math.atan2(matrix(h['Rotation'])[1,0],matrix(h['Rotation'])[0,0]))
    expected_orientation=yaw_matrix(62) @ yaw_matrix(-head_yaw) @ matrix(h['Rotation'])
    near(matrix(p['Rotation']) @ matrix(fixed['Rotation']) @ matrix(h['Rotation']),expected_orientation)
    return {'preserved_move_cm':actual.tolist(),'pitch_roll_preserved':True}

class Fixture:
    def __init__(self,follow=False):
        self.scene=transform((2,3,4),quaternion(degrees=12),(1.1,0.8,1.3))
        self.baseline=copy.deepcopy(self.scene)
        self.writes=[]
        self.logs=[]
        self.controller=controller_module.open(math3d,to_lua({'max_tracking_cm':1000,'follow_target_position':follow,'max_follow_step_cm':25}),self.logs.append)
        self.ctx={'key':'worldA:pc:pawn:manager:scene:camera:origin','in_pov':False,'tracking':True,
                  'target_key':'participantA','parent_pose':transform((0,0,-88),quaternion(degrees=45)),
                  'head_pose':transform((20,-15,160),quaternion(degrees=35)),
                  'pawn_location':vector((100,120,70)),'pawn_yaw':80,'target_position':vector((100,120,70))}
    def read(self):return to_lua(copy.deepcopy(self.scene))
    def write(self,t):
        self.scene=to_python(t)
        self.writes.append(copy.deepcopy(self.scene))
    def context(self):
        c=to_lua(self.ctx);c.read_scene=self.read;c.write_scene=self.write;return c
    def step(self):self.controller.step(self.context())
    def enter(self):
        self.ctx['in_pov']=True
        self.scene=transform((20,-15,-160)) # Original native correction.
        self.step()
    def leave(self,scene=None):
        self.ctx['in_pov']=False
        self.scene=scene or transform() # Original native exit reset.
        self.step()

def reentry_restore():
    f=Fixture();f.step();f.enter();near(world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose']),xyz(f.ctx['pawn_location']))
    f.leave();assert f.scene==f.baseline
    f.ctx['head_pose']=transform((-18,46,166),quaternion(degrees=-67));f.ctx['pawn_yaw']=-110
    f.enter();near(world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose']),xyz(f.ctx['pawn_location']))
    f.leave();assert f.scene==f.baseline
    assert len(f.writes)==4
    return {'entries':2,'restores':2,'new_head_translation_and_yaw_recalibrated':True}

def active_movement():
    f=Fixture();f.step();f.enter();snapshot=copy.deepcopy(f.scene)
    for _ in range(20):
        f.ctx['head_pose']['Translation']['X']+=1;f.ctx['head_pose']['Rotation']=quaternion(degrees=97)
        f.step()
    assert f.scene==snapshot and len(f.writes)==1
    f.ctx['target_key']='participantB';f.ctx['pawn_location']=vector((600,900,250));f.step()
    assert len(f.writes)==2
    near(world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose']),xyz(f.ctx['pawn_location']))
    return {'physical_tracking_frames':20,'continuous_recenter_writes':0,'participant_change_writes':1}

def tracking_and_coldattach():
    f=Fixture();f.ctx['in_pov']=True;f.step();assert not f.writes
    f.leave();f.ctx['tracking']=False;f.enter();assert not f.writes
    f.ctx['tracking']=True;f.step();assert len(f.writes)==1
    return {'coldattach_waited':True,'untracked_entry_waited':True,'tracked_retry_succeeded':True}

def replacement():
    f=Fixture();f.step();f.enter()
    f.ctx['key']='worldB:pc:pawn:manager:scene2:camera:origin';f.ctx['in_pov']=False
    new=transform((777,888,999),quaternion(degrees=-33));f.scene=copy.deepcopy(new);f.step()
    assert f.scene==new and len(f.writes)==1
    f.enter();f.leave();assert f.scene==new
    f.controller.reset();f.ctx['in_pov']=True;f.step();assert len(f.writes)==3
    return {'new_identity_never_received_old_baseline':True,'map_reset_coldattach_waited':True}

def compare_swap():
    f=Fixture();f.step();f.enter()
    external=transform((91,92,93),quaternion(degrees=20))
    f.leave(external);assert f.scene==external and len(f.writes)==1
    assert any('RESTORE skipped' in x for x in f.logs)
    return {'superseded_origin_preserved':True}

def repeated_native_enter():
    f=Fixture();f.step();f.enter()
    f.ctx['head_pose']=transform((-12,37,167),quaternion(degrees=-61))
    f.ctx['pawn_yaw']=-40
    head=xyz(f.ctx['head_pose']['Translation'])
    # Native VR_POV_Enter overwrites only Scene location, retaining its rotation/scale.
    f.scene['Translation']=vector((head[0],head[1],-head[2]))
    f.step()
    assert len(f.writes)==2,'same bInPOV / participant native reentry was not repaired'
    near(world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose']),xyz(f.ctx['pawn_location']))
    for _ in range(5):
        f.ctx['head_pose']['Translation']['X']+=1;f.step()
    assert len(f.writes)==2,'normal head movement caused repeated recenter'
    external=transform((901,902,903),quaternion(degrees=24))
    f.scene=copy.deepcopy(external);f.step()
    assert f.scene==external and len(f.writes)==2,'unrelated external Scene edit was overwritten'
    return {'same_state_native_entry_repaired_once':True,'ordinary_motion_and_external_origin_not_overwritten':True}

def follow_translation_and_head_motion():
    f=Fixture(follow=True)
    f.ctx['parent_pose']=transform((20,-17,-88),quaternion((1,2,3),68),(1.4,)*3)
    f.step();f.enter()
    scene_at_entry=copy.deepcopy(f.scene)
    head_at_entry=copy.deepcopy(f.ctx['head_pose'])
    target_entry=xyz(f.ctx['target_position'])
    eye_entry=world_eye(f.ctx['parent_pose'],f.scene,head_at_entry)
    for n in range(1,8):
        f.ctx['target_position']=vector(target_entry+np.array((2*n,-n,0.5*n)))
        f.ctx['head_pose']['Translation']=vector(xyz(head_at_entry['Translation'])+np.array((n,-2*n,0)))
        f.ctx['head_pose']['Rotation']=quaternion(degrees=35+3*n)
        f.step()
        physical=matrix(f.ctx['parent_pose']['Rotation']) @ np.diag(xyz(f.ctx['parent_pose']['Scale3D'])) @ matrix(scene_at_entry['Rotation']) @ np.diag(xyz(scene_at_entry['Scale3D'])) @ np.array((n,-2*n,0))
        expected=eye_entry+np.array((2*n,-n,0.5*n))+physical
        near(world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose']),expected)
        near(matrix(f.scene['Rotation']),matrix(scene_at_entry['Rotation']))
    assert len(f.writes)==8
    previous=len(f.writes)
    f.ctx['head_pose']['Translation']['Z']+=5;f.step()
    assert len(f.writes)==previous
    return {'target_animation_frames':7,'target_world_delta_exact':True,'tracking_translation_and_yaw_retained':True,'head_only_frame_no_write':True}

def follow_external_and_parent_movement():
    f=Fixture(follow=True);f.step();f.enter()
    external=transform((80,81,82),quaternion(degrees=29));f.scene=copy.deepcopy(external)
    f.ctx['target_position']['X']+=2;f.step()
    assert f.scene==external and len(f.writes)==1
    assert any('another origin' in x for x in f.logs)
    f=Fixture(follow=True);f.step();f.enter();before=copy.deepcopy(f.scene)
    entry_eye=world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose'])
    f.ctx['parent_pose']['Translation']['X']+=5;f.ctx['target_position']['X']+=5;f.step()
    assert f.scene==before and len(f.writes)==1
    near(world_eye(f.ctx['parent_pose'],f.scene,f.ctx['head_pose']),entry_eye+np.array((5,0,0)))
    assert any('parent moved' in x for x in f.logs)
    return {'external_origin_retained_and_follow_paused':True,'native_parent_follow_not_doubled':True}

def follow_teleport_cutoff():
    f=Fixture(follow=True);f.step();f.enter();before=copy.deepcopy(f.scene)
    f.ctx['target_position']['X']+=26;f.step()
    assert f.scene==before and len(f.writes)==1
    f.ctx['target_position']['X']+=1;f.step();assert len(f.writes)==1
    assert any('target jumped' in x for x in f.logs)
    assert f.controller.recenter(f.context()) is True
    f.ctx['target_position']['X']+=1;f.step();assert len(f.writes)==3
    return {'greater_than_25_cm_jump_pauses_until_manual_recenter':True,'explicit_recenter_rearms_follow':True}

def unsupported_parent():
    try:center(transform(scale=(1,2,1)),(0,0,0),0,transform((1,2,150)))
    except Exception as exc:
        assert 'nonuniform VR parent' in str(exc)
        return {'nonuniform_parent_rejected':True}
    raise AssertionError('nonuniform parent was accepted')

def controller_nonuniform_parent_fallback():
    f=Fixture();f.step()
    f.ctx['in_pov']=True;f.scene=transform((20,-15,-160))
    f.ctx['parent_pose']=transform((0,0,-88),quaternion(degrees=45),(1,2,1))
    f.step()
    assert not f.controller.is_calibrated(f.context()),'unsupported parent reported calibrated'
    assert not f.writes,'unsupported parent wrote Scene'
    waits=[x for x in f.logs if 'CALIBRATION WAIT' in x]
    assert len(waits)==1,repr(f.logs)
    assert 'parent_scale=' in waits[0] and 'nonuniform VR parent scale' in waits[0],waits[0]
    for n in range(5):
        f.ctx['parent_pose']['Translation']['X']+=1
        f.ctx['parent_pose']['Rotation']=transform(rotation=quaternion(degrees=46+n))['Rotation']
        f.step()
    assert len([x for x in f.logs if 'CALIBRATION WAIT' in x])==1,'same parent retried'
    assert not f.writes,'same unsupported parent wrote Scene'
    f.ctx['parent_pose']['Scale3D']=vector((1,1,1));f.step()
    assert f.controller.is_calibrated(f.context()),'supported parent did not retry'
    assert len(f.writes)==1,'supported retry write count mismatch'
    return {'nonuniform_parent_keeps_native_POV_without_throw_or_write':True,
            'same_failed_scale_is_not_retried_when_parent_moves_or_rotates':True,
            'changed_supported_parent_retries_and_calibrates':True}

def bounds():
    for head in [transform((1001,0,0)),transform((0,float('nan'),0))]:
        try:center(transform(),(0,0,0),0,head)
        except Exception:continue
        raise AssertionError('invalid or out-of-bounds pose accepted')
    return {'invalid_and_out_of_bounds_pose_rejected':True}

def ue_rotator_matrix(pitch, yaw, roll):
    p,r=map(math.radians,(-pitch,-roll))
    ry=np.array([[math.cos(p),0,math.sin(p)],[0,1,0],[-math.sin(p),0,math.cos(p)]])
    rx=np.array([[1,0,0],[0,math.cos(r),-math.sin(r)],[0,math.sin(r),math.cos(r)]])
    return yaw_matrix(yaw) @ ry @ rx

def from_matrix_to_rotator(m):
    return {'Pitch':math.degrees(math.asin(float(np.clip(m[2,0],-1,1)))),
            'Yaw':math.degrees(math.atan2(m[1,0],m[0,0])),
            'Roll':-math.degrees(math.atan2(m[2,1],m[2,2]))}

def rotator_signs_roundtrip():
    count=0
    for p,y,r in [(90,0,0),(-90,0,0),(0,90,0),(0,0,90),(0,0,-90)]+[(p,y,r) for p in (-80,-22,0,49,80) for y in (-179,-45,0,108) for r in (-87,0,41)]:
        q=to_python(math3d.from_rotator(to_lua({'Pitch':p,'Yaw':y,'Roll':r})))
        expected=ue_rotator_matrix(p,y,r)
        near(matrix(q),expected)
        if abs(p)<89:
            roundtrip=to_python(math3d.from_rotator(to_lua(from_matrix_to_rotator(matrix(q)))))
            near(matrix(roundtrip),expected)
        count+=1
    pitch=to_python(math3d.from_rotator(to_lua({'Pitch':90,'Yaw':0,'Roll':0})))
    roll=to_python(math3d.from_rotator(to_lua({'Pitch':0,'Yaw':0,'Roll':90})))
    near(matrix(pitch) @ np.array((1,0,0)),(0,0,1))
    near(matrix(roll) @ np.array((0,1,0)),(0,0,-1))
    return {'rotations':count,'positive_pitch_looks_up':True,'positive_roll_rotates_y_towards_minus_z':True}

ADAPTER_FIXTURE=r'''
local id=10
local function obj(class)
 id=id+1
 local o={address=id,class=class,valid=true}
 function o:IsValid() return self.valid end
 function o:GetAddress() return self.address end
 function o:IsA(c) return c and self.class==c.path end
 function o:GetWorld() return self.world end
 return o
end
local world=obj('World')
local other_world=obj('World')
local pc=obj('/Script/Angelscript.A_VR_RoomManager')
local pawn=obj('/Script/Angelscript.A_VR_MainPawn')
local manager=obj('/Script/Angelscript.A_VR_HManager')
local room=pc
local custom=obj('Custom');custom.InHMode=true
for _,o in ipairs({pc,pawn,manager,room}) do o.world=world end
room.customManager=custom
pc.pawn=obj('PlayerAvatar');pc.VRPawn=pawn;pawn.owner=pc
function pc:GetPawn() error('VR ownership must not depend on possessed PlayerAvatar') end
function pc:IsLocalController()return self.local_controlled end
function pawn:GetOwner()return self.owner end
function pawn:IsLocallyControlled() error('owned VR ViewTarget is not possessed') end
function pawn:GetController() error('owned VR ViewTarget has no possession controller') end
manager.owner=pc
function manager:GetOwner() return self.owner end
function pawn:K2_GetActorLocation() return {X=100,Y=120,Z=70} end
function pawn:K2_GetActorRotation() return {Pitch=0,Yaw=80,Roll=0} end
pc.local_controlled=true;pawn.bVRReady=true
local parent=obj('SceneComponent')
local scene=obj('SceneComponent')
local camera=obj('CameraComponent')
for _,o in ipairs({parent,scene,camera}) do
 o.world=world
 o.bAbsoluteLocation=false;o.bAbsoluteRotation=false;o.bAbsoluteScale=false
 function o:GetOwner() return pawn end
 function o:GetAttachParent() return self.parent end
 o.RelativeLocation={X=0,Y=0,Z=0};o.RelativeRotation={Pitch=0,Yaw=0,Roll=0};o.RelativeScale3D={X=1,Y=1,Z=1}
end
function parent:K2_GetComponentToWorld() return parent_transform end
scene.parent=parent;camera.parent=scene
camera.RelativeLocation={X=20,Y=-15,Z=160};camera.RelativeRotation={Pitch=10,Yaw=35,Roll=5}
camera.bLockToHmd=true;camera.bUsePawnControlRotation=false
scene.RelativeLocation={X=2,Y=3,Z=4};scene.RelativeRotation={Pitch=0,Yaw=12,Roll=0};scene.RelativeScale3D={X=1.1,Y=0.8,Z=1.3}
pawn.Camera=camera;pawn.Scene=scene
local written={}
function scene:K2_SetRelativeTransform(pose,sweep,hit,teleport)
 assert(sweep==false and type(hit)=='table' and teleport==true,'wrong K2_SetRelativeTransform signature')
 written[#written+1]={pose=pose,sweep=sweep,hit=hit,teleport=teleport}
 self.RelativeLocation=pose.Translation;self.RelativeRotation=decode_quaternion(pose.Rotation);self.RelativeScale3D=pose.Scale3D
end
local participant=obj('Participant');participant.Camera=obj('AnimationCamera')
function participant.Camera:K2_GetComponentToWorld() return animation_transform end
local component=obj('POV');component.POVCurrentIndex=0
component.PovAnimInstanceList={}
function component.PovAnimInstanceList:GetArrayNum() return 1 end
function component.PovAnimInstanceList:ForEach(fn) fn(97,{get=function() return participant end}) end
manager.PovComp=component;manager.bInPOV=false
local native_calls={enter=0,leave=0,cycle=0,dance=0,events={}}
function manager:VR_POV_Enter() error('non-reflected AS helper must not be called') end
function manager:VR_POV_Leave() error('non-reflected AS helper must not be called') end
function manager:VR_POV_Change() error('non-reflected AS helper must not be called') end
local main=obj('/Script/Angelscript.U_VR_UI_Main')
local camera_ui=obj('/Script/Angelscript.U_VR_UI_Camera')
for _,o in ipairs({main,camera_ui})do
 o.world=world;o.owning=pc
 function o:GetOwningPlayer()return self.owning end
end
pc.VR_MainWidget=main;main.VR_UI_Camera=camera_ui
local dance=obj('/Script/Angelscript.A_DanceManager');dance.world=world
local system=obj('DanceSystem');system.world=world;system.PlayerID=72;dance.MyDanceSystem=system
function dance:VR_StepViewIndex()error('non-reflected dance helper must not be called')end
local functions={}
local function reflected(path,callback)
 local fn=obj('Function');setmetatable(fn,{__call=function(_,...)return callback(...)end})
 functions[path]=fn;return fn
end
reflected('/Script/Angelscript.U_VR_UI_Camera:OnSwitchViewSelected',function(owner,index)
 assert(owner==camera_ui and index==0,'wrong local native enter UI receiver/argument')
 native_calls.enter=native_calls.enter+1
 if native_calls.enter_accept~=false then manager.bInPOV=true end
end)
for _,hand in ipairs({'Left','Right'})do
 local h=hand
 for _,action in ipairs({'Change','Close'})do
  local a=action
  local suffix=a=='Close' and (h=='Right' and '1' or '0') or (h=='Right' and '3' or '2')
  local event='InpActEvt_IA_POV_'..a..'_'..h..'_K2Node_EnhancedInputActionEvent_'..suffix
  reflected('/Script/Angelscript.A_VR_HManager:'..event,function(owner,value,elapsed,triggered,source)
   assert(owner==manager and type(value)=='table' and next(value)==nil and elapsed==0 and triggered==0 and source==nil,
    'wrong real POV UFunction receiver or parameter shape')
   native_calls.events[#native_calls.events+1]=event
   if a=='Close'then native_calls.leave=native_calls.leave+1;manager.bInPOV=false
   else native_calls.cycle=native_calls.cycle+1 end
  end)
 end
 local event='InputEvent__IA_Menu_Open_'..h
 reflected('/Script/Angelscript.A_DanceManager:'..event,function(owner,value,elapsed,triggered,source)
  assert(owner==dance and type(value)=='table' and next(value)==nil and elapsed==0 and triggered==0 and source==nil,
   'wrong real Dance UFunction receiver or parameter shape')
  native_calls.events[#native_calls.events+1]=event;native_calls.dance=native_calls.dance+1
 end)
end
local xr=obj('XR');xr.tracked=true
function xr:IsHeadMountedDisplayEnabled() return true end
function xr:HasValidTrackingPosition() return self.tracked end
local managers={manager};local rooms={room};local scans=0
function FindAllOf(name)
 scans=scans+1
 if name=='A_VR_HManager' then return managers end
 if name=='A_VR_RoomManager' then return rooms end
 if name=='A_VR_Actor_MainMenu'then return {} end
 if name=='A_VR_MainPawn'then return {pawn} end
 error('unexpected class scan '..tostring(name))
end
local reflection_calls=0
function StaticFindObject(path)
 reflection_calls=reflection_calls+1
 if path:find('Default__HeadMountedDisplayFunctionLibrary',1,true) then return xr end
 if path:find(':',1,true)then return functions[path] end
 return {path=path,IsValid=function()return true end}
end
return {world=world,other_world=other_world,pc=pc,pawn=pawn,manager=manager,room=room,custom=custom,
 parent=parent,scene=scene,camera=camera,xr=xr,written=written,native_calls=native_calls,
 scans=function() return scans end,reflection_calls=function()return reflection_calls end, managers=managers,rooms=rooms,main=main,camera_ui=camera_ui,
 dance=dance,system=system,functions=functions,obj=obj}
'''

def adapter_integration():
    lua.globals().parent_transform=to_lua(transform((0,0,-88),quaternion(degrees=45)))
    lua.globals().decode_quaternion=lambda q:to_lua(from_matrix_to_rotator(matrix(to_python(q))))
    lua.globals().animation_transform=to_lua(transform((100,120,70),quaternion(degrees=90)))
    f=lua.execute(ADAPTER_FIXTURE)
    logs=[]
    module=load_module('adapter.lua')
    adapter=module.open(math3d,to_lua({'require_valid_tracking':True}),logs.append)
    adapter.refresh()
    ctx=adapter.observe()
    assert ctx is not None and ctx.in_pov is False
    assert str(f.world.GetAddress(f.world)) in ctx.key
    original_pose=ctx.read_scene()
    f.pawn.owner=f.other_world
    try:ctx.write_scene(original_pose)
    except Exception:pass
    else:raise AssertionError('changed owned VRPawn allowed a Scene write')
    assert len(f.written)==0 and adapter.observe() is None
    f.pawn.owner=f.pc;adapter.refresh();ctx=adapter.observe();assert ctx is not None
    f.manager.owner=f.other_world;adapter.refresh();assert adapter.observe() is None
    f.manager.owner=f.pc;adapter.refresh();ctx=adapter.observe();assert ctx is not None
    assert adapter.input_context(None) is None
    assert adapter.input_context(ctx).in_h_mode is True
    assert adapter.input_context(ctx).menu_open is None # Fail closed in gesture layer.
    before=f.scans()
    before_reflection=f.reflection_calls()
    for _ in range(5):assert adapter.observe() is not None
    assert f.scans()==before # No per-frame enumeration.
    assert f.reflection_calls()==before_reflection # Stable classes stay cached.
    assert adapter.command(ctx,'enter') is True and f.native_calls.enter==1
    f.custom.InHMode=False
    assert adapter.command(ctx,'enter') is False and f.native_calls.enter==1
    f.manager.bInPOV=True
    ctx=adapter.observe()
    assert ctx.target_key is not None
    assert adapter.command(ctx,'leave') is True and f.native_calls.leave==1
    f.custom.InHMode=True
    f.manager.bInPOV=True
    ctx=adapter.observe()
    assert adapter.command(ctx,'cycle') is True and f.native_calls.cycle==1
    # Execute adapter-produced callbacks through actual controller too.
    f.manager.bInPOV=False
    con=controller_module.open(math3d,to_lua({'max_tracking_cm':1000}),logs.append)
    con.step(adapter.observe())
    f.manager.bInPOV=True
    con.step(adapter.observe())
    assert len(f.written)==1
    after=adapter.observe()
    near(world_eye(to_python(after.parent_pose),to_python(after.read_scene()),to_python(after.head_pose)),xyz(to_python(after.pawn_location)))
    f.xr.tracked=False;assert adapter.observe().tracking is False
    f.camera.bAbsoluteLocation=True;assert adapter.observe() is None
    assert adapter.command(ctx,'enter') is False # observe nil must not dereference.
    f.camera.bAbsoluteLocation=False
    f.pc.local_controlled=False;assert adapter.observe() is None
    f.pc.local_controlled=True;f.manager.world=f.other_world
    adapter.reset();adapter.refresh();assert adapter.observe() is None
    f=lua.execute(ADAPTER_FIXTURE)
    follow_adapter=module.open(math3d,to_lua({'require_valid_tracking':True,'follow_target_position':True}),logs.append)
    follow_adapter.refresh();f.manager.bInPOV=True
    follow_ctx=follow_adapter.observe()
    near(xyz(to_python(follow_ctx.target_position)),(100,130,70))
    return {'actual_adapter_and_controller_executed':True,'local_owner_and_world_scope':True,
            'outside_h_mode_entry_rejected_leave_allowed':True,'unknown_menu_state_retained_for_fail_closed_input':True,
            'no_per_frame_global_scan':True,'relative_properties_roundtrip':True,'K2_SetRelativeTransform_arguments_verified':True,
            'invalid_flags_or_nonlocal_controller_or_cross_world_rejected':True,'nil_observation_shortcut_handled':True,
            'owned_VRPawn_does_not_call_possessed_GetPawn_GetController_or_IsLocallyControlled':True,
            'owned_VRPawn_and_HManager_owner_changes_revalidated_before_scene_write_and_refresh':True,
            'animation_camera_world_position_plus_native_forward_10_cm':True}

def command_fixture(hand='Right'):
    f=lua.execute(ADAPTER_FIXTURE)
    adapter=load_module('adapter.lua').open(math3d,to_lua({
        'require_valid_tracking':True,'singlehand':{'enabled':True,'hand':hand}}),lambda _:None)
    adapter.refresh()
    ctx=adapter.observe()
    assert ctx is not None
    return f,adapter,ctx


def free_origin_fixture():
    lua.globals().parent_transform=to_lua(transform((0,0,-88),quaternion(degrees=45)))
    lua.globals().decode_quaternion=lambda q:to_lua(from_matrix_to_rotator(matrix(to_python(q))))
    lua.globals().animation_transform=to_lua(transform((100,120,70),quaternion(degrees=90)))
    f,adapter,_=command_fixture()
    f.manager.owner=f.other_world
    adapter.reset();adapter.refresh()
    assert adapter.observe() is None
    ctx=adapter.observe_menu(None)
    assert ctx.menu_only and ctx.baseline_ready and ctx.origin_identity and ctx.write_scene is None
    logs=[];con=controller_module.open(math3d,to_lua({'max_tracking_cm':1000}),logs.append)
    return f,adapter,con,ctx,logs


def first_POV_from_verified_free_origin():
    f,adapter,con,free,_=free_origin_fixture()
    baseline=to_python(free.read_scene())
    for _ in range(3):con.step(adapter.observe_menu(adapter.observe()))
    assert len(f.written)==0
    # Ownership arrives only after the original first POV entry has modified Scene.
    f.manager.owner=f.pc;f.manager.bInPOV=True
    f.scene.RelativeLocation=to_lua(vector((20,-15,-160)))
    scans=f.scans()
    ctx=adapter.observe_menu(adapter.observe())
    assert f.scans()==scans
    assert ctx.origin_identity==free.origin_identity
    con.step(ctx);after=adapter.observe()
    assert con.is_calibrated(after) and len(f.written)==1
    near(world_eye(to_python(after.parent_pose),to_python(after.read_scene()),to_python(after.head_pose)),
         xyz(to_python(after.pawn_location)))
    for _ in range(3):con.step(adapter.observe())
    assert len(f.written)==1
    f.manager.bInPOV=False
    f.scene.RelativeLocation=to_lua(vector((0,0,0)));f.scene.RelativeRotation=to_lua({'Pitch':0,'Yaw':0,'Roll':0})
    f.scene.RelativeScale3D=to_lua(vector((1,1,1)))
    con.step(adapter.observe())
    near(affine(to_python(adapter.observe().read_scene())),affine(baseline))
    return {'unowned_staged_manager_idle_readonly_baseline_then_first_owned_POV_calibrates_without_extra_exit':True,
            'complete_parent_frame_center_and_original_nonidentity_pose_restore':True,
            'fallback_has_no_write_callback_or_continuous_centering':True,
            'cached_staged_owner_promoted_next_frame_without_refresh_or_global_scan':True}


def free_origin_identity_and_unknown_boundary():
    for field in ('world','pc','pawn','scene','camera','parent'):
        f,adapter,con,free,_=free_origin_fixture();con.step(free)
        f[field].address+=1000
        f.manager.owner=f.pc;f.manager.bInPOV=True;adapter.refresh()
        ctx=adapter.observe();assert ctx.origin_identity!=free.origin_identity
        con.step(ctx);assert not con.is_calibrated(ctx) and len(f.written)==0,field
    for kind in ('unknown','dance','bad_hierarchy','bad_flags','read_fail','stale_context','missing_context'):
        f,adapter,con,free,_=free_origin_fixture();con.step(free)
        if kind=='unknown':f.manager.bInPOV=None
        elif kind=='dance':f.pc.DanceManager=f.dance
        elif kind=='bad_hierarchy':f.camera.parent=f.parent
        elif kind=='bad_flags':f.camera.bAbsoluteLocation=True
        elif kind=='read_fail':f.scene.RelativeLocation.X=float('nan')
        elif kind=='stale_context':adapter.reset();adapter.refresh()
        if kind=='missing_context':con.step(None)
        elif kind in ('read_fail','stale_context'):con.step(free)
        else:
            unsafe=adapter.observe_menu(None);assert unsafe.baseline_ready is not True
            con.step(unsafe)
        f.manager.bInPOV=True;f.manager.owner=f.pc;f.pc.DanceManager=None
        f.camera.parent=f.scene;f.camera.bAbsoluteLocation=False;f.scene.RelativeLocation=to_lua(vector((20,-15,-160)))
        adapter.refresh();ctx=adapter.observe();con.step(ctx)
        assert not con.is_calibrated(ctx) and len(f.written)==0,kind
    return {'all_six_origin_identities_must_match_before_free_snapshot_transfer':True,
            'unknown_dance_hierarchy_flags_invalid_read_old_refresh_or_missing_context_clears_only_free_candidate':True}


def active_POV_never_migrates_baseline_to_new_manager():
    f,adapter,con,free,_=free_origin_fixture();con.step(free)
    f.manager.owner=f.pc;f.manager.bInPOV=True;adapter.refresh();ctx=adapter.observe();con.step(ctx)
    assert con.is_calibrated(adapter.observe()) and len(f.written)==1
    con.step(None)
    assert con.is_calibrated(adapter.observe()) and len(f.written)==1
    # Same origin identity is insufficient after the candidate became active POV.
    f.manager.address+=1000;ctx=adapter.observe();assert ctx.origin_identity==free.origin_identity
    con.step(ctx);assert not con.is_calibrated(ctx) and len(f.written)==1
    return {'already_active_POV_baseline_not_transferred_when_manager_identity_changes':True}


def cached_origin_promotion_local_unique_boundary():
    for kind in ('ambiguous','foreign_world','nonlocal','foreign_pawn_owner'):
        f,adapter,con,free,_=free_origin_fixture()
        duplicate=None
        if kind=='ambiguous':
            duplicate=lua.eval('''function(f)
                local o=f.obj('/Script/Angelscript.A_VR_HManager')
                o.world=f.world;o.owner=f.other_world;o.bInPOV=false
                function o:GetOwner()return self.owner end
                f.managers[#f.managers+1]=o;return o
            end''')(f)
            adapter.refresh();free=adapter.observe_menu(adapter.observe())
            assert free.baseline_ready is True
        con.step(free)
        f.manager.owner=f.pc;f.manager.bInPOV=True
        if duplicate is not None:duplicate.owner=f.pc;duplicate.bInPOV=True
        elif kind=='foreign_world':f.manager.world=f.other_world
        elif kind=='nonlocal':f.pc.local_controlled=False
        else:f.pawn.owner=f.other_world
        scans=f.scans();ctx=adapter.observe()
        assert ctx is None and f.scans()==scans,kind
        con.step(adapter.observe_menu(ctx))
        if duplicate is not None:f.managers[2]=None
        f.manager.world=f.world;f.pc.local_controlled=True;f.pawn.owner=f.pc
        adapter.refresh();ctx=adapter.observe();con.step(ctx)
        assert not con.is_calibrated(ctx) and len(f.written)==0,kind
    # A complete manager-owned dance context is not a pre-H Scene baseline.
    f,adapter,_=command_fixture();f.pc.DanceManager=f.dance
    ctx=adapter.observe();assert ctx.in_dance is True and ctx.in_pov is False
    con=controller_module.open(math3d,to_lua({'max_tracking_cm':1000}),lambda _:None)
    con.step(ctx)
    f.pc.DanceManager=None;f.manager.bInPOV=True
    ctx=adapter.observe();con.step(ctx)
    assert not con.is_calibrated(ctx) and len(f.written)==0
    return {'cached_promotion_rejects_ambiguity_foreign_world_nonlocal_and_foreign_pawn_owner':True,
            'owned_nonPOV_dance_does_not_capture_scene_for_H_POV':True,
            'failed_candidates_not_reused_after_valid_ownership_returns':True}


def fallback_exit_fixture():
    f,a,c,free,logs=free_origin_fixture();baseline=to_python(free.read_scene());c.step(free)
    f.manager.owner=f.pc;f.manager.bInPOV=True;c.step(a.observe())
    assert c.is_calibrated(a.observe()) and len(f.written)==1
    f.manager.owner=f.other_world;f.manager.bInPOV=False
    f.scene.RelativeLocation=to_lua(vector((0,0,0)))
    f.scene.RelativeRotation=to_lua({'Pitch':0,'Yaw':0,'Roll':0})
    f.scene.RelativeScale3D=to_lua(vector((1,1,1)))
    a.refresh();free=a.observe_menu(a.observe())
    assert free.baseline_ready is True and free.write_scene is None and free.restore_scene is not None
    return f,a,c,free,baseline,logs


def verified_free_exit_restore_and_reentry():
    f,a,c,free,baseline,_=fallback_exit_fixture()
    c.step(free);assert len(f.written)==2
    near(affine(to_python(free.read_scene())),affine(baseline))
    for _ in range(5):c.step(a.observe_menu(a.observe()))
    assert len(f.written)==2
    f.manager.owner=f.pc;f.manager.bInPOV=True;c.step(a.observe())
    assert c.is_calibrated(a.observe()) and len(f.written)==3
    # The recovered same free origin is the next entry's baseline.
    f.manager.bInPOV=False;f.scene.RelativeLocation=to_lua(vector((0,0,0)))
    f.scene.RelativeRotation=to_lua({'Pitch':0,'Yaw':0,'Roll':0});f.scene.RelativeScale3D=to_lua(vector((1,1,1)))
    c.step(a.observe());near(affine(to_python(a.observe().read_scene())),affine(baseline))
    return {'native_Leave_with_unowned_manager_restores_nonidentity_origin_once':True,
            'restored_known_free_snapshot_supports_owned_reentry_and_second_exit':True,
            'fallback_never_exposes_general_scene_write':True}


def free_exit_restore_failures_and_external_CAS():
    for kind in ('missing','write_throw','readback_failure','unknown','dance','scene_replacement','racing_edit'):
        f,a,c,free,baseline,logs=fallback_exit_fixture()
        if kind=='missing':free.restore_scene=None
        elif kind in ('write_throw','readback_failure'):
            original=f.scene.K2_SetRelativeTransform
            f.scene.K2_SetRelativeTransform=lua.eval('''function(original,mode)
                return function(self,pose,...)
                    if mode=='write_throw' then error('mock engine write failed') end
                    original(self,pose,...);self.RelativeLocation.X=self.RelativeLocation.X+99
                end
            end''')(original,kind)
        elif kind=='unknown':f.manager.bInPOV=None;free=a.observe_menu(None)
        elif kind=='dance':f.pc.DanceManager=f.dance;free=a.observe_menu(None)
        elif kind=='scene_replacement':
            # A different same-world Scene cannot receive this active origin's baseline.
            f.scene.address+=1000;free=a.observe_menu(None)
        else:
            original=free.restore_scene
            free.restore_scene=lua.eval('''function(f,original)
                return function(expected,pose)
                    f.scene.RelativeLocation.X=777;return original(expected,pose)
                end
            end''')(f,original)
        c.step(free)
        assert len(f.written)==(2 if kind=='readback_failure' else 1),kind
        if kind in ('write_throw','readback_failure','racing_edit'):
            assert any('RESTORE unavailable' in value for value in logs),kind
            # Uncertain native writes are not retried on this same stale sample.
            c.step(free);assert len(f.written)==(2 if kind=='readback_failure' else 1),kind
        if kind=='missing':
            f.manager.owner=f.pc;a.refresh();c.step(a.observe())
            assert len(f.written)==2
            near(affine(to_python(a.observe().read_scene())),affine(baseline))
    f,a,c,free,_,_=fallback_exit_fixture()
    external=transform((80,-12,9),quaternion(degrees=23),(1.2,1.2,1.2))
    f.scene.RelativeLocation=to_lua(external['Translation'])
    f.scene.RelativeRotation=to_lua({'Pitch':0,'Yaw':23,'Roll':0});f.scene.RelativeScale3D=to_lua(external['Scale3D'])
    c.step(free);assert len(f.written)==1
    near(affine(to_python(free.read_scene())),affine(external))
    f.manager.owner=f.pc;f.manager.bInPOV=True;c.step(a.observe())
    assert c.is_calibrated(a.observe())
    f.manager.bInPOV=False
    f.scene.RelativeLocation=to_lua(vector((0,0,0)));f.scene.RelativeRotation=to_lua({'Pitch':0,'Yaw':0,'Roll':0})
    f.scene.RelativeScale3D=to_lua(vector((1,1,1)));c.step(a.observe())
    near(affine(to_python(a.observe().read_scene())),affine(external))
    return {'missing_restore_waits_for_complete_owned_context':True,
            'failed_write_or_readback_drops_uncertain_active_snapshot_without_retry':True,
            'unknown_dance_new_scene_and_racing_edit_never_receive_old_origin':True,
            'external_free_origin_edit_is_preserved_and_becomes_new_entry_baseline':True}


def reflected_pov_commands():
    events={}
    for hand in ('Right','Left'):
        f,adapter,ctx=command_fixture(hand)
        assert adapter.command(ctx,'enter') is True and f.manager.bInPOV is True
        ctx=adapter.observe()
        assert adapter.command(ctx,'cycle') is True
        assert adapter.command(ctx,'leave') is True and f.manager.bInPOV is False
        events[hand]=list(f.native_calls.events.values())
        assert ('Change_'+hand) in events[hand][0]
        assert ('Close_'+hand) in events[hand][1]
        assert f.native_calls.enter==1 and f.native_calls.cycle==1 and f.native_calls.leave==1
    f,adapter,ctx=command_fixture()
    f.native_calls.enter_accept=False
    assert adapter.command(ctx,'enter') is False and f.native_calls.enter==1 and f.manager.bInPOV is False
    return {'selected_hand_real_UFunction_events':events,
            'enter_uses_local_camera_widget_int_index':True,'native_entry_boolean_readback_required':True,
            'non_reflected_AS_helpers_throw_if_called':True,
            'unused_FInputActionValue_table_float_float_nullable_SourceAction_shape_checked':True}


def pov_enter_scope():
    checks=[]
    for field,value in [('main_class','ClassDefaultObject'),('camera_class','ClassDefaultObject'),
                        ('main_world','foreign'),('camera_world','foreign'),('main_cdo',None),('camera_cdo',None),
                        ('main_owner','foreign'),('camera_owner','foreign'),
                        ('main_missing',None),('camera_missing',None),
                        ('duplicate_room',None),('duplicate_manager',None)]:
        f,adapter,ctx=command_fixture()
        if field=='main_class':f.main['class']=value
        elif field=='camera_class':f.camera_ui['class']=value
        elif field=='main_world':f.main.world=f.other_world
        elif field=='camera_world':f.camera_ui.world=f.other_world
        elif field=='main_cdo':f.main.world=None
        elif field=='camera_cdo':f.camera_ui.world=None
        elif field=='main_owner':f.main.owning=f.pawn
        elif field=='camera_owner':f.camera_ui.owning=f.pawn
        elif field=='main_missing':f.pc.VR_MainWidget=None
        elif field=='camera_missing':f.main.VR_UI_Camera=None
        else:
            is_room=field=='duplicate_room'
            other=f.obj('/Script/Angelscript.A_VR_RoomManager' if is_room else '/Script/Angelscript.A_VR_HManager')
            other.world=f.world
            collection=f.rooms if is_room else f.managers
            collection[2]=other
        assert adapter.command(ctx,'enter') is False,(field,'unsafe UI/native lookup accepted')
        assert f.native_calls.enter==0 and f.manager.bInPOV is False
        checks.append(field)
    f,adapter,ctx=command_fixture()
    f.main.owning=None;f.camera_ui.owning=None
    assert adapter.command(ctx,'enter') is True
    f,adapter,ctx=command_fixture()
    for collection,path in [(f.rooms,'/Script/Angelscript.A_VR_RoomManager'),
                            (f.managers,'/Script/Angelscript.A_VR_HManager')]:
        other=f.obj(path);other.world=f.other_world;collection[2]=other
    assert adapter.command(ctx,'enter') is True
    return {'rejected_before_native_call':checks,'other_world_objects_do_not_make_lookup_ambiguous':True,
            'null_widget_owning_player_accepted_only_through_exact_local_room_field_chain':True}


def missing_pov_reflection():
    for action,path in [('enter','/Script/Angelscript.U_VR_UI_Camera:OnSwitchViewSelected'),
                        ('cycle','/Script/Angelscript.A_VR_HManager:InpActEvt_IA_POV_Change_Right_K2Node_EnhancedInputActionEvent_3'),
                        ('leave','/Script/Angelscript.A_VR_HManager:InpActEvt_IA_POV_Close_Right_K2Node_EnhancedInputActionEvent_1')]:
        f,adapter,ctx=command_fixture()
        if action!='enter':f.manager.bInPOV=True;ctx=adapter.observe()
        f.functions[path]=None
        try:adapter.command(ctx,action)
        except Exception as exc:assert 'wrapper unavailable' in str(exc)
        else:raise AssertionError('missing original UFunction did not fail closed: '+action)
        assert f.native_calls.enter==0 and f.native_calls.cycle==0 and f.native_calls.leave==0
    return {'all_three_required_native_entrypoints_missing_fail_without_fallback_to_AS_helper':True}


def reflected_dance_commands():
    events={}
    for hand in ('Right','Left'):
        f,adapter,ctx=command_fixture(hand)
        ctx.in_dance=True;ctx.menu_open=False
        ctx.dance=to_lua({'manager':f.dance,'system':f.system,'player_id':72,'owned':True})
        assert adapter.dance_command(ctx) is True and f.native_calls.dance==1
        events[hand]=f.native_calls.events[1]
        assert events[hand]=='InputEvent__IA_Menu_Open_'+hand
    rejected=[]
    for gate in ('watcher','menu','system_identity','player_id','system_world','manager_world','pc_owner'):
        f,adapter,ctx=command_fixture()
        ctx.in_dance=True;ctx.menu_open=False
        ctx.dance=to_lua({'manager':f.dance,'system':f.system,'player_id':72,'owned':True})
        if gate=='watcher':ctx.dance.owned=False
        elif gate=='menu':ctx.menu_open=True
        elif gate=='system_identity':f.dance.MyDanceSystem=f.pawn
        elif gate=='player_id':f.system.PlayerID=73
        elif gate=='system_world':f.system.world=f.other_world
        elif gate=='manager_world':f.dance.world=f.other_world
        elif gate=='pc_owner':f.pawn.owner=f.other_world
        assert adapter.dance_command(ctx) is False and f.native_calls.dance==0,gate
        rejected.append(gate)
    return {'selected_hand_native_menu_open_events_cycle_original_dance_camera':events,
            'existing_local_dancer_identity_and_menu_gates_retained':rejected,
            'direct_non_reflected_VR_StepViewIndex_never_used':True}


case('native_positive_xy_and_origin_minus_88_drift',native_drift)
case('full_parent_frame_uniform_scale_nonuniform_scene_scale',parent_chain)
case('preserve_post_entry_6dof_and_head_pitch_roll',physical_delta)
case('leave_restore_reentry_translation_and_heading',reentry_restore)
case('head_movement_does_not_recalibrate_participant_change_does',active_movement)
case('coldattach_and_invalid_tracking_wait',tracking_and_coldattach)
case('replacement_identity_and_world_reset_no_cross_restore',replacement)
case('exit_origin_compare_and_swap_respects_external_edit',compare_swap)
case('same_pov_same_participant_native_reentry_signature',repeated_native_enter)
case('optional_target_follow_preserves_head_6dof',follow_translation_and_head_motion)
case('optional_follow_respects_external_origin_and_moving_parent',follow_external_and_parent_movement)
case('optional_follow_large_target_jump_cutoff_and_recenter',follow_teleport_cutoff)
case('unsupported_nonuniform_parent_rejected',unsupported_parent)
case('controller_nonuniform_parent_native_fallback',controller_nonuniform_parent_fallback)
case('unreasonable_or_invalid_tracking_pose_rejected',bounds)
case('unreal_rotator_pitch_roll_signs_and_roundtrip',rotator_signs_roundtrip)
case('adapter_local_world_scope_flags_and_real_write_callbacks',adapter_integration)
case('real_reflected_pov_wrappers_selected_hand_and_enter_readback',reflected_pov_commands)
case('native_pov_enter_ui_ownership_world_class_and_unique_lookup',pov_enter_scope)
case('missing_pov_reflection_does_not_call_non_reflected_helpers',missing_pov_reflection)
case('real_dance_camera_input_wrappers_and_local_dancer_gates',reflected_dance_commands)
case('first_POV_verified_free_origin_snapshot',first_POV_from_verified_free_origin)
case('free_origin_complete_identity_unknown_and_stale_boundary',free_origin_identity_and_unknown_boundary)
case('active_POV_manager_replacement_no_snapshot_transfer',active_POV_never_migrates_baseline_to_new_manager)
case('cached_origin_promotion_local_unique_boundary',cached_origin_promotion_local_unique_boundary)
case('verified_free_exit_restore_and_reentry',verified_free_exit_restore_and_reentry)
case('free_exit_restore_failures_external_CAS_and_scope',free_exit_restore_failures_and_external_CAS)

unchanged=all((SCRIPTS/name).read_bytes()==data for name,data in tested_sources.items())
result={'scope':'pure Lua executed via Lupa; independent NumPy affine transform oracle; no game/headset execution',
        'passed':all(c['passed'] for c in cases) and unchanged,'cases':cases,
        'source_sha256':{name:hashlib.sha256(data).hexdigest() for name,data in tested_sources.items()},
        'source_unchanged_during_verification':unchanged,
        'runtime_api_validation':'Not established by these pure module tests. Adapter reflection and game-thread calls require explicit UFunction contracts or a later runtime test.'}
OUT.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps(result,indent=2,ensure_ascii=False))
raise SystemExit(0 if result['passed'] else 1)
