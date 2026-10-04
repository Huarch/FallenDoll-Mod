"""Execute current POV visibility modules with strict local native fixtures."""
import hashlib
import json
import traceback
from pathlib import Path
from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / 'fd_firstperson_stabilizer/Scripts'
SOURCES = {n: (SCRIPTS / n).read_bytes() for n in ('pov_visibility.lua', 'pov_visibility_adapter.lua')}
FIXTURE = r'''
local f={writes={},finds={},logs={},config={},generation=0}
local serial=0
local function object(class,world)
 serial=serial+1;local o={class=class,world=world,id=serial,valid=true}
 function o:IsValid()return self.valid end
 function o:GetAddress()return self.id end
 function o:GetWorld()return self.world end
 function o:GetOwner()return self.owner end
 function o:GetClass()error('GetClass/BeginPlay class query is forbidden')end
 function o:IsA(c)return c and c.path=='/Script/Angelscript.'..self.class end
 return o
end
local world=object('World');world.world=world
local pc,pawn,manager,performer,pov=object('A_VR_RoomManager',world),object('A_VR_MainPawn',world),
 object('A_VR_HManager',world),object('A_HPerformer',world),object('U_ClientHPovCom',world)
pc.VRPawn=pawn;pawn.owner=pc;manager.owner=pc;pov.owner=manager
pc.customManager=object('CustomManager',world);pc.customManager.InHMode=true
function pc:IsLocalController()return f.local_control~=false end
function pc:GetViewTarget()return f.other_view or pawn end
function pc:GetPawn()error('VR ViewTarget is not the possessed Pawn')end
function pawn:IsLocallyControlled()error('VR ViewTarget is not possessed')end
manager.MyHPerformer=performer;manager.PovComp=pov;manager.IsDummy=false;manager.CurrAnimState=4
manager.PovComp.POVCurrentIndex=0
performer.IsMyHPerformer=true;performer.IsxHideModeT=false
local male,female=object('A_BaseAnimCharacter',world),object('A_BaseAnimCharacter',world)
male.owner=performer;female.owner=performer;male.bHidden=true;female.bHidden=false
male.CharacterData={DisplayMode=0,Opacity=.35};male.mesh={visible=false,head_hidden=true,genital_only=true}
female.mesh={visible=true,head_hidden=false}
male.SetActorHiddenInGame={};female.SetActorHiddenInGame={} -- No convenient member alias.
local function array(items)
 local a={items=items}
 function a:GetArrayNum()return #self.items end
 function a:ForEach(fn)for i,v in ipairs(self.items)do fn(i-1,{get=function()return v end})end end
 return a
end
performer.AnimInstanceList=array({male,female});pov.PovAnimInstanceList=array({male,female})
local setter={valid=true,IsValid=function(self)return self.valid end}
setmetatable(setter,{__call=function(_,actor,hidden)
 assert((actor==male or actor==female) and type(hidden)=='boolean','wrong native Actor visibility contract')
 f.writes[#f.writes+1]={actor=actor,hidden=hidden}
 if not f.refuse then actor.bHidden=hidden end
 if f.throw then error('native setter failed after write')end
end})
function StaticFindObject(path)
 f.finds[path]=(f.finds[path] or 0)+1
 if path=='/Script/Engine.Actor:SetActorHiddenInGame'then if f.missing_setter then return nil end;return setter end
 for _,name in ipairs({'A_VR_RoomManager','A_VR_MainPawn','A_VR_HManager','A_HPerformer','U_ClientHPovCom','A_BaseAnimCharacter'})do
  if path=='/Script/Angelscript.'..name then
   return {path=path,IsValid=function()return true end}
  end
 end
 error('unapproved reflection query: '..path)
end
function FindAllOf()error('per-frame discovery is forbidden')end
f.ctx={pc=pc,pawn=pawn,manager=manager,in_h_mode=true,in_dance=false,in_pov=true}
f.pc=pc;f.pawn=pawn;f.manager=manager;f.performer=performer;f.pov=pov
f.male=male;f.female=female;f.world=world;f.array=array;f.object=object;f.setter=setter
return f
'''


def fixture(options=None):
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(FIXTURE)
    if options is not None:
        f.config.pov_visibility = lua.table_from(options)
    log = lambda s: f.logs.__setitem__(len(f.logs) + 1, s)
    adapter = lua.execute(SOURCES['pov_visibility_adapter.lua'].decode()).open(f.config, log)
    module = lua.execute(SOURCES['pov_visibility.lua'].decode()).open(f.config, log)
    return f, lua, adapter, module


def step(f, adapter, module):
    return module.tick(adapter.context(f.ctx))


def rejected(callback):
    try:
        callback()
    except Exception:
        return
    raise AssertionError('unsafe callback unexpectedly accepted')


def selected_visible_preserves_display_modes():
    for mode in range(4):
        f, _, a, m = fixture();f.male.CharacterData.DisplayMode = mode
        f.other_view = f.male  # Native POV replaces the local VRPawn ViewTarget.
        r = step(f, a, m)
        assert r.changed and r.applied == 1 and f.male.bHidden == False
        assert f.male.CharacterData.DisplayMode == mode and f.male.CharacterData.Opacity == .35
        assert f.male.mesh.visible == False and f.male.mesh.head_hidden == True and f.male.mesh.genital_only == True
        assert not step(f, a, m).changed and len(f.writes) == 1
    return {'native_selected_actor_hide_removed_for_all_four_male_display_modes': True,
            'mesh_head_opacity_genital_data_untouched_and_no_repeat_write_when_equal': True}


def native_settings_immediate_switch_and_exit():
    f, _, a, m = fixture();assert step(f, a, m).applied == 1
    f.performer.IsxHideModeT = True;f.male.bHidden = True;f.female.bHidden = True
    before=len(f.writes);assert not step(f, a, m).changed and len(f.writes)==before
    f.ctx.in_pov = False;f.male.bHidden = False;f.female.bHidden = False
    assert not step(f, a, m).changed and len(f.writes)==before
    return {'whole_person_hide_mode_is_never_overridden': True,
            'POV_exit_never_writes_historical_visibility': True,
            'nonselected_participant_is_never_written':True}


def strict_scope_and_dummy_no_authority():
    changes = ["f.ctx.in_h_mode=false", "f.ctx.in_dance=true", "f.manager.IsDummy=true",
               "f.manager.IsDummy=nil", "f.local_control=false",
               "f.pc.VRPawn=f.male", "f.pawn.owner=f.performer", "f.manager.owner=f.performer",
               "f.manager.MyHPerformer=f.male", "f.performer.IsxHideModeT=0",
               "f.performer.IsxHideModeT=nil", "f.pc.customManager.InHMode=false",
               "f.ctx.in_pov='true'", "f.pov.owner=f.pc", "f.manager.world=f.pc",
               "f.performer.world=f.pc", "f.pov.world=f.pc", "f.ctx.pc.class='OtherPC'",
               "f.ctx.pawn.class='OtherPawn'"]
    for change in changes:
        f, lua, a, m = fixture();lua.execute('local f=...;' + change, f)
        r = step(f, a, m)
        assert not r.changed and not f.ctx.visibility_ready and len(f.writes) == 0, change
        assert f.male.bHidden == True
    return {'local_VR_owner_world_active_H_nonDummy_and_authoritative_boolean_required': True,
            'idle_dance_foreign_or_unknown_settings_skip_without_native_writes': True}


def native_POV_viewtarget_boundary():
    for transient in ('viewtarget', 'anim_state', 'performer_flag'):
        f, _, a, m = fixture();f.other_view = f.male
        if transient == 'anim_state':f.manager.CurrAnimState = 0
        if transient == 'performer_flag':f.performer.IsMyHPerformer = False
        r = step(f, a, m)
        assert r.applied == 1 and f.male.bHidden == False, transient
    f, _, a, m = fixture();f.ctx.in_pov = False;f.other_view = f.male
    r = step(f, a, m)
    assert not r.changed and not f.ctx.visibility_ready and len(f.writes) == 0
    assert 'outside active local H-POV' in f.ctx.visibility_reason
    return {'native_POV_camera_ViewTarget_and_transient_animation_flags_keep_owned_visibility_correction_active': True,
            'foreign_nonPOV_ViewTarget_still_blocks_all_visibility_writes': True}


def repeated_POV_entry_reapplies_current_setting():
    f, _, a, m = fixture();f.other_view = f.male
    assert step(f, a, m).applied == 1 and f.male.bHidden == False
    assert step(f, a, m).applied == 0
    f.ctx.in_pov = False;f.other_view = None
    f.male.bHidden = False;f.female.bHidden = False  # Native Leave shows all.
    assert step(f, a, m).applied == 0
    f.ctx.in_pov = True;f.other_view = f.male
    f.male.bHidden = True  # Native second POV entry hides the selected Actor again.
    assert step(f, a, m).applied == 1 and f.male.bHidden == False
    writes = [f.logs[i] for i in range(1, len(f.logs) + 1) if 'POV VISIBILITY WRITE:' in f.logs[i]]
    assert len(writes) == 2 and all('hidden=false' in value and 'in_pov=true' in value for value in writes)
    syncs = [f.logs[i] for i in range(1, len(f.logs) + 1) if 'POV VISIBILITY SYNC:' in f.logs[i]]
    assert len(syncs) == 2 and all('in_pov=true' in value for value in syncs)
    return {'enter_leave_enter_second_native_hide_is_corrected_from_the_current_setting_again': True,
            'each_distinct_correction_emits_bounded_runtime_evidence': True,
            'each_POV_lifecycle_transition_emits_sync_evidence':True}


def participant_membership_preflight():
    changes = ["f.performer.AnimInstanceList=f.array({})", "f.pov.PovAnimInstanceList=f.array({})",
               "f.performer.AnimInstanceList=f.array({f.male,f.male})",
               "f.pov.PovAnimInstanceList=f.array({f.male,f.male})",
               "f.male.owner=f.pc", "f.male.world=f.pc", "f.male.class='OtherActor'",
               "f.male.valid=false", "f.male.bHidden=nil", "f.pov.POVCurrentIndex=2",
               "function f.performer.AnimInstanceList:GetArrayNum()return 33 end"]
    for change in changes:
        f, lua, a, m = fixture();lua.execute('local f=...;' + change, f)
        assert not step(f, a, m).changed and len(f.writes) == 0, change
    # A performer member outside the current authoritative POV list is untouched.
    f, lua, a, m = fixture();f.performer.IsxHideModeT = True
    lua.execute('local f=...;f.pov.PovAnimInstanceList=f.array({f.male})', f)
    assert not step(f, a, m).changed and f.female.bHidden == False
    return {'complete_participant_validation_precedes_any_visibility_write': True,
            'duplicates_foreign_members_malformed_counts_rejected_and_nonPOV_members_untouched': True}


def write_time_revalidation_and_CAS():
    changes = ["f.performer.IsxHideModeT=true", "f.manager.owner=f.performer",
               "f.pov.PovAnimInstanceList=f.array({f.female})", "f.male.owner=f.pc",
               "f.male.world=f.pc", "f.male.bHidden=false", "f.manager.IsDummy=true"]
    for change in changes:
        f, lua, a, _ = fixture();ctx = a.context(f.ctx);entry = ctx.visibility_sample()[1]
        lua.execute('local f=...;' + change, f)
        rejected(lambda: ctx.visibility_apply(entry, False))
        assert len(f.writes) == 0, change
    f, lua, a, _ = fixture();ctx = a.context(f.ctx);entry = ctx.visibility_sample()[1]
    entry.token = lua.table_from({})
    rejected(lambda: ctx.visibility_apply(entry, False));assert len(f.writes) == 0
    return {'ownership_membership_current_setting_actual_hidden_and_opaque_token_checked_at_write': True}


def reflection_cache_and_failure_isolation():
    f, _, a, m = fixture();step(f, a, m)
    for _ in range(8):step(f, a, m)
    assert all(count == 1 for _, count in f.finds.items())
    for fault in ('missing_setter', 'refuse', 'throw'):
        f, _, a, m = fixture();f[fault] = True
        r = step(f, a, m)
        if fault == 'missing_setter':assert not r.changed and len(f.writes) == 0
        else:assert r.changed and r.error and len(f.writes) == 1
        assert f.male.mesh.visible == False and f.male.CharacterData.DisplayMode == 0
    return {'only_cached_Engine_Actor_UFunction_no_unreflected_alias_GetClass_or_global_actor_scan': True,
            'missing_reflection_or_native_failure_only_affects_visibility_and_reports_possible_write': True}


def cleanup_never_restores_old_actor():
    for action in ('reset', 'discard', 'missing', 'inactive', 'replaced'):
        f, _, a, m = fixture();step(f, a, m);before = len(f.writes)
        f.male.bHidden = True
        if action in ('reset', 'discard'):
            getattr(m, action)();a.discard()
        elif action == 'missing':m.tick(None)
        elif action == 'inactive':f.ctx.in_h_mode = False;step(f, a, m)
        else:f.manager.MyHPerformer = f.male;step(f, a, m)
        assert len(f.writes) == before and f.male.bHidden == True
    return {'map_binding_loss_reset_discard_H_exit_never_write_saved_participants': True}


def disabled_and_malformed_state_samples():
    f, _, a, m = fixture({'enabled': False})
    assert not step(f, a, m).changed and len(f.finds) == 0 and len(f.writes) == 0
    for malformed in ('true', 1):
        f, lua, _, _ = fixture();f.config.pov_visibility = malformed
        a = lua.execute(SOURCES['pov_visibility_adapter.lua'].decode()).open(f.config, lambda _: None)
        m = lua.execute(SOURCES['pov_visibility.lua'].decode()).open(f.config, lambda _: None)
        assert not step(f, a, m).changed and len(f.finds) == 0
    f, _, a, m = fixture({'enabled': 'true'})
    assert not step(f, a, m).changed and len(f.finds) == 0
    for change in ('hole', 'duplicate', 'bool', 'missing', 'unknown'):
        f, lua, a, m = fixture();ctx = a.context(f.ctx)
        lua.execute(r'''
         local ctx,kind=...
         local native=ctx.visibility_sample
         ctx.visibility_sample=function()
          local values=native()
          if kind=='hole'then values[3]=values[1];values[1]=nil
          elseif kind=='duplicate'then values[2]=values[1]
          elseif kind=='bool'then values[1].hidden=0
          elseif kind=='missing'then return nil
          elseif kind=='unknown'then values[1].actual_hidden=nil end
          return values
         end
        ''', ctx, change)
        r = m.tick(ctx);assert not r.changed and r.error and len(f.writes) == 0
    return {'disabled_configuration_no_discovery_or_writes': True,
            'dense_unique_strict_boolean_complete_samples_required_before_any_write': True}


groups = [('selected_POV_actor_follows_native_display_settings', selected_visible_preserves_display_modes),
          ('settings_switch_and_exit_lifecycle', native_settings_immediate_switch_and_exit),
          ('owned_singleplayer_H_and_Dummy_boundary', strict_scope_and_dummy_no_authority),
          ('native_POV_ViewTarget_boundary', native_POV_viewtarget_boundary),
          ('repeated_POV_entry_setting_reapply', repeated_POV_entry_reapplies_current_setting),
          ('complete_participant_preflight', participant_membership_preflight),
          ('live_write_scope_and_CAS', write_time_revalidation_and_CAS),
          ('reflected_API_cache_and_failure_isolation', reflection_cache_and_failure_isolation),
          ('cleanup_no_old_actor_restore', cleanup_never_restores_old_actor),
          ('configuration_and_malformed_samples', disabled_and_malformed_state_samples)]
cases = []
for name, test in groups:
    try:cases.append({'name': name, 'passed': True, 'details': test()})
    except Exception as exc:cases.append({'name': name, 'passed': False, 'error': str(exc), 'traceback': traceback.format_exc()})
unchanged = all((SCRIPTS / name).read_bytes() == source for name, source in SOURCES.items())
report = {'scope': 'Actual visibility state and adapter modules with native H ownership, TArray and reflected Actor setter fixtures',
          'passed': all(c['passed'] for c in cases) and unchanged, 'cases': cases,
          'source_sha256': {name: hashlib.sha256(data).hexdigest() for name, data in SOURCES.items()},
          'source_unchanged_during_verification': unchanged,
          'limits': 'Offline contracts only; native scene setting changes and full-role rendering require game/headset verification. Dummy H has no supported visibility authority and is skipped.'}
(ROOT / 'pov-visibility-verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
raise SystemExit(0 if report['passed'] else 1)
