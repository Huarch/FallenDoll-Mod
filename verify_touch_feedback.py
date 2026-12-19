"""Run actual touch_feedback.lua with strict contact/native-callback fixtures.

This checks bounded requests and state transitions, not engine collision,
headset haptics, character reactions, or hardware/runtime compatibility.
"""
import hashlib
import json
import traceback
from pathlib import Path

from lupa import LuaRuntime

ROOT = Path(__file__).resolve().parent
SOURCE_PATH = ROOT / 'fd_firstperson_stabilizer/Scripts/touch_feedback.lua'
SOURCE = SOURCE_PATH.read_bytes()
FIXTURE = r'''
local f={samples=0,haptics={},reactions={},logs={},sample_return=nil,
 haptic_result=true,react_result=true,throw_haptic=false,throw_react=false}
f.config={touch_feedback={}}
f.ctx={touch_key='world:pc:pawn:Right:target',touch_ready=true,touch_time=0}
function f.ctx.touch_sample()
 f.samples=f.samples+1
 if f.throw_sample then error('query failed')end
 return f.sample_return
end
function f.ctx.touch_haptic(amplitude,duration)
 f.haptics[#f.haptics+1]={amplitude=amplitude,duration=duration,time=f.ctx.touch_time}
 if f.throw_haptic then error('engine threw after finite pulse')end
 return f.haptic_result
end
function f.ctx.touch_react(sample)
 assert(sample==f.sample_return and sample.opaque_token==f.token,'opaque adapter sample was not preserved')
 f.reactions[#f.reactions+1]={sample=sample,time=f.ctx.touch_time}
 if f.throw_react then error('engine threw after reaction')end
 return f.react_result
end
function f.log(message)f.logs[#f.logs+1]=message end
f.token={owned=true}
function f.sample(contact,target,part,x)
 f.sample_return={contact=contact,target_key=target,part=part,
  position={X=x or 0,Y=2,Z=3},hand_position={X=x or 0,Y=0,Z=0},opaque_token=f.token}
end
return f
'''


def fixture(options=None):
    lua = LuaRuntime(unpack_returned_tuples=True)
    f = lua.execute(FIXTURE)
    if options:
        for key, value in options.items():
            f.config.touch_feedback[key] = value
    module = lua.execute(SOURCE.decode('utf-8')).open(f.config, f.log)
    return f, module, lua


def tick(f, module, now):
    f.ctx.touch_time = now
    return module.tick(f.ctx)


def sample(f, contact=False, target=None, part=None, x=0):
    f.sample(contact, target, part, x)


def arm(f, module, now=0, x=0):
    sample(f, x=x)
    tick(f, module, now)
    assert module.readiness().armed is True


def bounded(f):
    for i in range(1, len(f.haptics) + 1):
        pulse = f.haptics[i]
        assert 0 <= pulse.amplitude <= 0.35
        assert 0 < pulse.duration <= 0.06
        if i > 1:
            assert pulse.time - f.haptics[i-1].time >= 0.25 - 1e-8


def contact_entry_hold_stroke_and_release():
    f, module, _ = fixture()
    # Initial overlap after binding cannot be interpreted as a new touch.
    sample(f, True, 'femaleA', 1)
    tick(f, module, 0)
    assert len(f.haptics) == 0 and module.readiness().armed is False
    arm(f, module, 0.04)
    sample(f, True, 'femaleA', 1)
    assert tick(f, module, 0.08).haptic is True
    for t in (0.12, 0.16, 0.20, 0.24, 0.28, 0.32):
        tick(f, module, t)
    assert len(f.haptics) == 1 and len(f.reactions) == 0
    assert tick(f, module, 0.36).reaction is True
    for index in range(1, 16):
        sample(f, True, 'femaleA', 1, index * 0.4)
        tick(f, module, 0.36 + index * 0.04)
    assert len(f.haptics) >= 3 and len(f.reactions) == 1
    sample(f)
    tick(f, module, 1.00)
    assert module.readiness().contact is False
    bounded(f)
    return {'initial_overlap_requires_no_contact_baseline': True,
            'entry_pulse_stationary_hold_no_repeated_haptics_and_one_dwell_reaction': True,
            'moving_contact_has_globally_bounded_four_hz_stroke_pulses': True,
            'opaque_token_preserved_and_release_clears_contact': True}


def rapid_reentry_target_change_and_cooldowns():
    f, module, _ = fixture()
    arm(f, module)
    sample(f, True, 'A', 0)
    tick(f, module, 0.04)
    for t in (0.12, 0.20, 0.28, 0.36):
        tick(f, module, t)
    assert len(f.reactions) == 1
    sample(f);tick(f, module, 0.40)
    sample(f, True, 'A', 0);tick(f, module, 0.44)
    assert len(f.haptics) == 1
    for t in (0.52, 0.60, 0.68, 0.76):
        tick(f, module, t)
    assert len(f.reactions) == 1
    # Switching target is a new contact but cannot exceed global pulse rate.
    sample(f, True, 'B', 2);tick(f, module, 0.80)
    assert len(f.haptics) == 2
    sample(f, True, 'C', 2);tick(f, module, 0.84)
    assert len(f.haptics) == 2
    sample(f);tick(f, module, 0.88)
    sample(f, True, 'A', 0);tick(f, module, 0.92)
    for i in range(1, 47):
        tick(f, module, 0.92 + i * 0.08)
    assert len(f.reactions) == 2
    assert f.reactions[2].time - f.reactions[1].time >= 4 - 1e-8
    bounded(f)
    return {'same_target_reentry_haptic_cooldown_at_least_half_second': True,
            'target_changes_cannot_flood_global_haptic_budget': True,
            'per_target_reactions_spaced_at_least_four_seconds': True}


def discontinuity_nil_and_part_identity():
    f, module, _ = fixture()
    arm(f, module)
    sample(f, True, 'A', 1);tick(f, module, 0.04)
    sample(f, True, 'A', 1, 31);tick(f, module, 0.08)
    assert module.readiness().armed is False and module.readiness().contact is False
    sample(f, True, 'A', 1, 32)
    tick(f, module, 0.12)
    assert len(f.haptics) == 1
    # nil is unavailable, never the successful no-contact release observation.
    f.sample_return = None;tick(f, module, 0.16)
    assert module.readiness().armed is False
    sample(f, True, 'B', 2, 32);tick(f, module, 0.20)
    assert len(f.haptics) == 1
    arm(f, module, 0.24, x=32)
    sample(f, True, 'B', None, 32);tick(f, module, 0.28)
    for t in (0.36, 0.44, 0.52, 0.60):
        tick(f, module, t)
    assert len(f.reactions) == 0
    sample(f, True, 'B', 2, 32);tick(f, module, 0.64)
    tick(f, module, 0.72)
    sample(f, True, 'B', 0, 32);tick(f, module, 0.80)
    for t in (0.88, 0.96, 1.04):
        tick(f, module, t)
    assert len(f.reactions) == 0
    assert tick(f, module, 1.12).reaction is True
    tick(f, module, 2.00)  # A long pause is also a discontinuity.
    assert module.readiness().armed is False
    bounded(f)
    return {'hand_jump_over_thirty_cm_never_emits_false_contact_feedback': True,
            'nil_query_requires_explicit_clear_contact_before_rearming': True,
            'unknown_or_changing_body_part_requires_stable_known_part_dwell': True,
            'sampling_pause_disarms_instead_of_finishing_stale_dwell': True}


def binding_menu_tracking_clock_reset_and_no_context():
    f, module, _ = fixture()
    arm(f, module)
    sample(f, True, 'A', 1);tick(f, module, 0.04)
    initial_pulses = len(f.haptics)
    f.ctx.touch_ready = False
    tick(f, module, 0.05)  # Safety gate runs even inside the sample interval.
    assert module.readiness().contact is False
    f.ctx.touch_ready = True
    tick(f, module, 0.06)
    assert len(f.haptics) == initial_pulses and module.readiness().armed is False
    arm(f, module, 0.10)
    sample(f, True, 'B', 2)
    f.ctx.touch_key = 'other-world:pc:pawn:Left:povTarget'
    tick(f, module, 0.14)
    assert module.readiness().armed is False and len(f.haptics) == initial_pulses
    arm(f, module, 0.18)
    sample(f, True, 'B', 2);tick(f, module, 0.22)
    module.reset()
    assert module.readiness().armed is False
    tick(f, module, 0.23)
    assert module.readiness().contact is False
    module.discard()
    assert module.readiness().key is None
    assert len(f.haptics) == initial_pulses
    arm(f, module, 10)
    sample(f, True, 'C', 0);tick(f, module, 10.04)
    before = len(f.haptics)
    module.tick(None)
    sample(f, True, 'C', 0);tick(f, module, 0.01)
    assert len(f.haptics) == before and module.readiness().armed is False
    arm(f, module, 0.05)
    sample(f, True, 'C', 0);tick(f, module, 0.09)
    assert len(f.haptics) == before + 1  # Reversed clock cannot poison budgets.
    return {'menu_untracked_or_not_ready_disarms_before_sampling_throttle': True,
            'binding_changes_reset_without_using_old_native_references': True,
            'reset_discard_and_no_context_never_write_native_cleanup': True,
            'clock_reversal_after_missing_context_requires_release_then_recovers': True}


def throttle_and_native_callback_failure():
    f, module, _ = fixture()
    arm(f, module)
    baseline_samples = f.samples
    for i in range(1, 100):
        tick(f, module, i / 1000)
    assert f.samples - baseline_samples <= 3
    before_logs = len(f.logs)
    for i in range(100, 200):
        tick(f, module, i / 1000)
    assert len(f.logs) == before_logs
    for kind in ('false', 'throw', 'non_boolean'):
        f, module, _ = fixture()
        arm(f, module)
        sample(f, True, 'A', 1)
        if kind == 'throw':
            f.throw_haptic = True
        elif kind == 'false':
            f.haptic_result = False
        else:
            f.haptic_result = 1
        result = tick(f, module, 0.04)
        assert result.error and result.haptic_attempted is True
        assert module.readiness().active is False
        for t in (0.08, 0.12, 0.16, 0.20, 0.28, 0.36, 0.44):
            tick(f, module, t)
        module.reset();module.discard();tick(f, module, 0.60)
        assert len(f.haptics) == 1
    return {'actual_sampling_at_most_thirty_hz_and_logs_only_state_changes': True,
            'finite_haptic_false_throw_or_non_boolean_disables_only_touch_module': True,
            'after_write_native_failure_never_retries_even_after_reset': True}


def readonly_query_recovery_requires_clear_contact_and_preserves_budgets():
    f,module,lua=fixture();arm(f,module)
    sample(f,True,'A',1);tick(f,module,.04)
    assert len(f.haptics)==1
    f.throw_sample=True;result=tick(f,module,.08)
    assert result.query_error and not result.error and module.readiness().active
    before=f.samples;tick(f,module,.081)
    assert f.samples==before and not module.readiness().armed
    f.throw_sample=False
    for t in (.12,.16,.2,.4,.6):
        tick(f,module,t)
    assert len(f.haptics)==1 and len(f.reactions)==0 and not module.readiness().armed
    arm(f,module,.64);sample(f,True,'A',1);assert tick(f,module,.68).haptic
    # A failed query on another identity cannot reuse old contact/dwell.
    f.ctx.touch_key='newworld:pc:pawn';f.throw_sample=True;tick(f,module,.72)
    f.throw_sample=False;sample(f,True,'B',0);tick(f,module,.76)
    assert not module.readiness().armed and len(f.haptics)==2
    arm(f,module,.8);sample(f,True,'B',0);tick(f,module,1.04)
    assert len(f.haptics)==3 and len(f.reactions)==0
    # A binding change during a successful read discards its returned contact.
    lua.execute('''local f=...;f.original_sample=f.ctx.touch_sample
        f.ctx.touch_sample=function()f.ctx.touch_key='replacement-after-query';return f.original_sample()end''',f)
    tick(f,module,1.08)
    assert not module.readiness().armed and len(f.haptics)==3 and len(f.reactions)==0
    f.ctx.touch_sample=f.original_sample;tick(f,module,1.12)
    assert not module.readiness().armed and len(f.haptics)==3
    arm(f,module,1.16);sample(f,True,'C',2);assert tick(f,module,1.36).haptic
    # Repeated throw/valid-overlap alternation cannot re-arm or replay a pulse.
    for i in range(1,9):
        f.throw_sample=i%2==1;tick(f,module,1.36+i*.04)
    assert len(f.haptics)==4 and len(f.reactions)==0 and not module.readiness().armed
    bounded(f)
    return {'query_exception_is_recoverable_and_rate_limited_without_native_retry':True,
            'valid_contact_after_query_error_or_new_world_requires_no_contact':True,
            'query_recovery_keeps_global_pulse_budget_and_discards_stale_dwell':True}


def reaction_rejection_and_independent_features():
    for kind in ('false', 'throw', 'non_boolean'):
        f, module, _ = fixture({'haptics': False})
        f.ctx.touch_haptic = None
        arm(f, module)
        sample(f, True, 'A', 0);tick(f, module, 0.04)
        if kind == 'throw':
            f.throw_react = True
        elif kind == 'false':
            f.react_result = False
        else:
            f.react_result = 1
        for i in range(1, 70):
            tick(f, module, 0.04 + i * 0.08)
        assert len(f.reactions) == 1 and len(f.haptics) == 0
        assert module.readiness().active is (kind == 'false')
    f, module, _ = fixture({'reactions': False})
    f.ctx.touch_react = None
    arm(f, module)
    sample(f, True, 'A', 2);tick(f, module, 0.04)
    for i in range(1, 10):
        tick(f, module, 0.04 + i * 0.04)
    assert len(f.haptics) == 1 and len(f.reactions) == 0
    f, module, _ = fixture({'haptics': False})
    f.ctx.touch_react = None
    arm(f, module)
    sample(f, True, 'A', None);tick(f, module, 0.04)
    assert module.readiness().active is True
    sample(f, True, 'A', 1)
    assert tick(f, module, 0.08).error
    return {'native_reaction_refusal_never_retries_within_same_contact': True,
            'reaction_after_write_throw_or_non_boolean_self_disables': True,
            'reaction_only_and_haptic_only_do_not_require_disabled_feature_callback': True,
            'unknown_part_does_not_require_reaction_api_or_guess_body_region': True}


def strict_config_samples_and_missing_interfaces():
    bad_options = [('enabled', 1), ('haptics', 'true'), ('sample_hz', 31),
                   ('sample_hz', float('nan')), ('max_amplitude', 0.36),
                   ('enter_amplitude', 0.36), ('stroke_amplitude', -1),
                   ('pulse_duration', 0.061), ('stroke_hz', 5),
                   ('reentry_cooldown', 0.49), ('reaction_dwell', 0.24),
                   ('reaction_cooldown', 3.9), ('max_hand_jump_cm', 31)]
    for key, value in bad_options:
        f, module, _ = fixture({key: value})
        sample(f, True, 'A', 1)
        assert tick(f, module, 0).error, (key, value)
        assert f.samples == 0 and len(f.haptics) == 0 and len(f.reactions) == 0
    bad_samples = [lambda f: setattr(f.sample_return, 'contact', 1),
                   lambda f: setattr(f.sample_return, 'target_key', ''),
                   lambda f: setattr(f.sample_return, 'part', 3),
                   lambda f: setattr(f.sample_return, 'part', 0.5),
                   lambda f: setattr(f.sample_return.hand_position, 'X', float('nan')),
                   lambda f: setattr(f.sample_return.position, 'Y', float('inf')),
                   lambda f: setattr(f.sample_return, 'hand_position', None)]
    for mutate in bad_samples:
        f, module, _ = fixture()
        arm(f, module)
        sample(f, True, 'A', 1);mutate(f)
        assert tick(f, module, 0.04).error
        assert len(f.haptics) == 0 and len(f.reactions) == 0
    for missing in ('touch_sample', 'touch_haptic', 'touch_react'):
        f, module, _ = fixture()
        arm(f, module)
        f.ctx[missing] = None
        sample(f, True, 'A', 1)
        assert tick(f, module, 0.04).error, missing
        assert len(f.haptics) == 0 and len(f.reactions) == 0
    for field, value in [('touch_ready', 1), ('touch_time', float('nan')),
                         ('touch_time', float('inf')), ('touch_key', '')]:
        f, module, _ = fixture()
        f.ctx[field] = value
        result = module.tick(f.ctx)
        assert result.error and len(f.haptics) == 0 and len(f.reactions) == 0
    f, module, _ = fixture({'enabled': False})
    f.ctx.touch_sample = None
    assert module.tick(f.ctx).error is None and module.readiness().active is False
    f, module, _ = fixture({'haptics': False, 'reactions': False})
    assert module.tick(f.ctx).error is None and f.samples == 0
    # Lowering max_amplitude below default enter_amplitude (0.16) clamps instead of disabling touch.
    f, module, _ = fixture({'max_amplitude': 0.1, 'enter_amplitude': 0.16, 'stroke_amplitude': 0.08})
    arm(f, module, 0);sample(f, True, 'A', 1)
    assert tick(f, module, 0.04).haptic is True and abs(f.haptics[1].amplitude - 0.1) < 1e-9
    return {'strict_boolean_finite_config_caps_and_cooldowns_enforced': True,
            'lowering_max_amplitude_clamps_enter_and_stroke_safely': True,
            'malformed_ambiguous_nan_samples_rejected_before_native_outputs': True,
            'missing_apis_invalid_identity_or_time_fail_closed_without_throwing': True,
            'disabled_configuration_performs_no_sampling_or_native_writes': True}


def run():
    cases = []
    for name, check in [
            ('contact_entry_hold_stroke_release', contact_entry_hold_stroke_and_release),
            ('rapid_reentry_target_change_cooldowns', rapid_reentry_target_change_and_cooldowns),
            ('discontinuity_nil_stable_body_part', discontinuity_nil_and_part_identity),
            ('binding_menu_tracking_clock_cleanup', binding_menu_tracking_clock_reset_and_no_context),
            ('sampling_throttle_native_haptic_failure', throttle_and_native_callback_failure),
            ('readonly_query_error_recovery_scope_budget', readonly_query_recovery_requires_clear_contact_and_preserves_budgets),
            ('reaction_refusal_independent_features', reaction_rejection_and_independent_features),
            ('strict_configuration_sample_api_validation', strict_config_samples_and_missing_interfaces)]:
        try:
            cases.append({'name': name, 'passed': True, 'details': check()})
        except Exception as exc:
            cases.append({'name': name, 'passed': False, 'error': str(exc),
                          'traceback': traceback.format_exc()})
    unchanged = SOURCE_PATH.read_bytes() == SOURCE
    result = {
        'scope': 'actual touch_feedback.lua via Lupa with strict adapter and finite native-callback fixtures',
        'passed': all(case['passed'] for case in cases) and unchanged,
        'cases': cases,
        'source_sha256': {'touch_feedback.lua': hashlib.sha256(SOURCE).hexdigest()},
        'source_unchanged_during_verification': unchanged,
        'limits': 'Offline state/callback tests do not verify real collision queries, character reaction permissions, finite haptic construction, game/headset dispatch, or comfort.'}
    (ROOT / 'touch-feedback-verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    run()
