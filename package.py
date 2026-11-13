"""Package the standalone scripts and authored docs only; never install or launch."""
from pathlib import Path
import hashlib, json, zipfile, sys
ROOT=Path(__file__).resolve().parent
MOD=ROOT/'fd_firstperson_stabilizer'
FILES=['main.lua','launch_mode.lua','adapter.lua','native_vr.lua','controller.lua','math3d.lua','config.lua','input.lua','tracking.lua','pov_controls.lua','dance_menu.lua','grip_controls.lua','singlehand.lua','touch_feedback.lua','touch_adapter.lua','view_rotation.lua','pose_controls.lua','pose_adapter.lua','pov_visibility.lua','pov_visibility_adapter.lua']
manifest={'version':'0.6.19','edition':'Playtest-native-VR',
          'exe_sha256':'290760a7b8c57d4a841fb3484f3159aec8f3164cb9a797e185c60f851b51f57d',
          'pak02_sha256':'1bd834d1bd5992e8c65436b21687527a53c3ad2e58aa7651e877a876738978ea',
          'pak29_sha256':'c307c372a19451433d83b5d9229e4526eab5ab652c12ca53a44ae994f411caaf',
          'runtime_verified':False,'headset_verified':False,
          'default_touch_gesture':False,'default_position_follow':False,
          'default_pov_grip':True,'default_pov_menu':True,'default_shared_tracking_origin':True,
          'default_local_dance_wardrobe':True,
          'default_grip_translation':True,'default_continuous_yaw_degrees_per_second':90,
          'default_continuous_pitch_degrees_per_second':60,'default_pitch_limit_degrees':90,
          'default_h_stick_pose_speed':True,'default_h_trigger_hand_yaw':False,
          'default_idle_trigger_hand_yaw':False,'default_pose_full_stick_rate':1,
          'default_h_grip_stick_view_turn':True,'default_idle_stick_view_turn':False,
          'default_idle_stick_native':True,'default_native_preview_trigger_priority':True,
          'default_pov_visibility_follows_character_settings':True,
          'default_singlehand':True,'default_primary_hand':'Right','default_keyboard_shortcuts':False,
          'default_demo_menu_and_pov_gesture':True,
          'default_touch_haptics':True,'default_permitted_idle_reactions':True,
          'current_build_idle_reaction_entry_available':False,
          'touch_native_dispatch_verified':False,
          'continuous_view_runtime_verified':True,
          'continuous_view_headset_verified':True,
          'pov_visibility_runtime_verified':True,
          'payload':{'Scripts\\'+name:hashlib.sha256((MOD/'Scripts'/name).read_bytes()).hexdigest() for name in FILES}}
(ROOT/'package-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
launchers={'Install VR.cmd':('Install-Mod.ps1',False,'Right'),
           'Install VR Left Hand.cmd':('Install-Mod.ps1',False,'Left'),
           'Install VR Follow Test.cmd':('Install-Mod.ps1',True,'Right'),
           'Uninstall VR.cmd':('Uninstall-Mod.ps1',False,'Right')}
for name,(script,follow,hand) in launchers.items():
    # Package paths stay data in environment variables, never interpolated PS code.
    command="& (Join-Path $env:FDVR_PACKAGE_DIR '"+script+"')"
    if script=='Install-Mod.ps1':
        command+=" -PrimaryHand $env:FDVR_PRIMARY_HAND -EnablePositionFollow:($env:FDVR_ENABLE_FOLLOW -eq '1')"
    body='@echo off\nsetlocal DisableDelayedExpansion\nset "PSModulePath=%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\Modules"\nset "FDVR_PACKAGE_DIR=%~dp0"\nset "FDVR_PRIMARY_HAND='+hand+'"\nset "FDVR_ENABLE_FOLLOW='+str(int(follow))+'"\npowershell.exe -NoProfile -ExecutionPolicy Bypass -Command "'+command+'"\nif errorlevel 1 echo Installation or removal did not complete. Read the error above.\npause\n'
    (ROOT/name).write_bytes(body.replace('\n','\r\n').encode('ascii'))
if '--manifest-only' in sys.argv:
    print('Generated current manifest and launchers; archive unchanged.')
    raise SystemExit(0)
reports=['offline-verification.json','input-verification.json','offline-tracking-verification.json',
         'pov-controls-verification.json','integration-verification.json','dance-menu-verification.json',
         'dance-adapter-verification.json','installation-verification.json','launcher-verification.json','grip-controls-verification.json','grip-adapter-verification.json','singlehand-verification.json',
         'touch-feedback-verification.json','touch-adapter-verification.json',
         'view-rotation-verification.json','pose-controls-verification.json','pose-adapter-verification.json','menu-adapter-verification.json','pov-visibility-verification.json']
for name in reports:
    data=json.loads((ROOT/name).read_text(encoding='utf-8'))
    assert data.get('passed') is True, 'Verification failed: '+name
    if isinstance(data.get('source_sha256'),dict):
        expected={key.split('\\')[-1]:value for key,value in manifest['payload'].items()}
        assert all(expected.get(script)==digest for script,digest in data['source_sha256'].items()), 'Stale source report: '+name
        if name in ['offline-verification.json','integration-verification.json']:assert set(data['source_sha256'])==set(expected)
    elif name in ['input-verification.json','offline-tracking-verification.json','pov-controls-verification.json','dance-menu-verification.json','grip-controls-verification.json','singlehand-verification.json']:
        script={'input-verification.json':'input.lua','offline-tracking-verification.json':'tracking.lua','pov-controls-verification.json':'pov_controls.lua','dance-menu-verification.json':'dance_menu.lua','grip-controls-verification.json':'grip_controls.lua','singlehand-verification.json':'singlehand.lua'}[name]
        assert data['source_sha256']==manifest['payload']['Scripts\\'+script], 'Stale module report: '+name
    if name=='installation-verification.json':
        assert data['source_payload']==manifest['payload']
        for script,digest in data['source_installers'].items():
            assert hashlib.sha256((ROOT/script).read_bytes()).hexdigest()==digest
    if name=='launcher-verification.json':
        for script,digest in data['source_launchers'].items():
            assert hashlib.sha256((ROOT/script).read_bytes()).hexdigest()==digest
deliver=['README.md','ANALYSIS.md','Install-Mod.ps1','Uninstall-Mod.ps1','package-manifest.json',
         'VR_OPERATIONS_AUDIT.md','docs/vr-operations/GRIP-TRANSLATION-DESIGN.md',
         'docs/vr-operations/SINGLEHAND-DEMO-CONTROLS.md',
         'docs/vr-operations/DEMO-POSE-SMOOTHNESS.md',
         'docs/vr-operations/MENU-CLICK-REPAIR.md',
         'docs/vr-operations/POV-VISIBILITY-SETTINGS.md',
         'docs/vr-operations/TOUCH-FEEDBACK.md','docs/vr-operations/TOUCH-OVERLAP-REPAIR.md','docs/vr-operations/H-CONTROLS.md',
         'docs/vr-operations/VR-HELPER-BINDING.md',
         'docs/vr-operations/DEMO-OPERATIONS-BASELINE.md','docs/vr-operations/PLAYTEST-KEY-COVERAGE.md','docs/vr-operations/PLAYTEST-LOCOMOTION-AUDIT.md',
         'docs/vr-operations/PLAYTEST-INTERACTION-AUDIT.md','docs/vr-operations/OPERATION-MAPPING-AUDIT.json',
         'analysis/vr/DANCE-MENU-CONTRACT.md','analysis/vr/DANCE-CAMERA-OUTFIT.md',
         'offline-verification.json','input-verification.json','offline-tracking-verification.json',
         'pov-controls-verification.json','integration-verification.json','dance-menu-verification.json','dance-adapter-verification.json',
         'installation-verification.json','launcher-verification.json','grip-controls-verification.json','grip-adapter-verification.json','singlehand-verification.json',
         'touch-feedback-verification.json','touch-adapter-verification.json',
         'view-rotation-verification.json','pose-controls-verification.json','pose-adapter-verification.json','menu-adapter-verification.json','pov-visibility-verification.json',*launchers]
package_name='FallenDoll-BetterVR-Playtest-v0.6.19'
archive=ROOT/(package_name+'.zip')
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for relative in deliver:
        assert (ROOT/relative).is_file(), 'Missing package document: '+relative
        z.write(ROOT/relative,package_name+'/'+relative)
    for name in FILES:z.write(MOD/'Scripts'/name,package_name+'/fd_firstperson_stabilizer/Scripts/'+name)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert len(z.namelist())==len(set(z.namelist()))
    assert not any(x.lower().endswith(('.uasset','.uexp','.pak','.dll','.cache','.key')) for x in z.namelist())
    for name in FILES:
        data=z.read(package_name+'/fd_firstperson_stabilizer/Scripts/'+name)
        assert hashlib.sha256(data).hexdigest()==manifest['payload']['Scripts\\'+name]
    for name in launchers:
        data=z.read(package_name+'/'+name)
        assert data.isascii() and b'\n' not in data.replace(b'\r\n',b'')
result={'passed':True,'archive':archive.name,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
        'files':len(z.namelist()),'bytes':archive.stat().st_size,'source_scripts':len(FILES),
        'payload_hashes_verified':True,'archive_readback_verified':True,
        'game_assets_in_package':False,'installed':False,'runtime_verified':False}
(ROOT/'package-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,indent=2))
