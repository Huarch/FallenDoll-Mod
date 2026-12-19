"""Exercise real installers only in an isolated fake game; never write installed game."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,uuid
ROOT=Path(__file__).resolve().parent
FIXTURE=(ROOT/'_build'/('i-'+uuid.uuid4().hex[:12])).resolve()
assert FIXTURE.is_relative_to((ROOT/'_build').resolve())
PACKAGE=FIXTURE/'pkg';GAME=FIXTURE/'Fake Playtest';MODS=GAME/'Paralogue/Binaries/Win64/ue4ss/Mods'
PACKAGE.mkdir(parents=True);MODS.mkdir(parents=True)
for name in ['Install-Mod.ps1','Uninstall-Mod.ps1']:
    shutil.copy2(ROOT/name,PACKAGE/name)
shutil.copytree(ROOT/'fd_firstperson_stabilizer',PACKAGE/'fd_firstperson_stabilizer')
manifest=json.loads((ROOT/'package-manifest.json').read_text())
for name,key in [('Binaries/Win64/Paralogue-Win64-Shipping.exe','exe_sha256'),('Content/Paks/Pak02.pak','pak02_sha256'),('Content/Paks/Pak29.pak','pak29_sha256')]:
    path=GAME/'Paralogue'/name;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(('NONEXECUTABLE fixture '+name).encode());manifest[key]=hashlib.sha256(path.read_bytes()).hexdigest()
(PACKAGE/'package-manifest.json').write_text(json.dumps(manifest))
modsfile=MODS/'mods.txt';modsfile.write_text('fd_tcode_probe : 1\nfd_clothing_guard : 1\nfd_firstperson_stabilizer : 0\nKeybinds : 1\n')
TARGET=MODS/'fd_firstperson_stabilizer'
environment=os.environ.copy()
windows_directory=next((value for key,value in environment.items() if key.lower()=='systemroot'),r'C:\Windows')
# Match Install.cmd: test the Windows 5.1 executable, never a PowerShell 7 fallback.
shell=str(Path(windows_directory)/'System32/WindowsPowerShell/v1.0/powershell.exe');assert Path(shell).is_file()
# Python uppercases Windows environment keys. Keeping PSMODULEPATH plus a second
# mixed-case PSModulePath creates conflicting entries in CreateProcess's block.
# Give 5.1 its own modules, excluding the parent PowerShell 7 module directory.
for name in list(environment):
    if name.lower()=='psmodulepath':del environment[name]
environment['PSMODULEPATH']=str(Path(windows_directory)/'System32/WindowsPowerShell/v1.0/Modules')
version=subprocess.run([shell,'-NoProfile','-NonInteractive','-Command','$PSVersionTable.PSVersion.ToString()'],capture_output=True,text=True,env=environment,timeout=30)
assert version.returncode==0 and version.stdout.strip().startswith('5.1.'),(version.returncode,version.stdout,version.stderr)
checks=[]
def run(script='Install-Mod.ps1',*args,okay=True):
    assert script in ('Install-Mod.ps1','Uninstall-Mod.ps1')
    assert set(args)<= {'-DryRun','-EnableTouchGesture','-EnablePositionFollow','-LeftHand'}
    process_environment=environment.copy()
    process_environment.update(FDVR_PACKAGE_DIR=str(PACKAGE),FDVR_GAME_ROOT=str(GAME),
        FDVR_DRY_RUN='1' if '-DryRun' in args else '0',
        FDVR_ENABLE_TOUCH='1' if '-EnableTouchGesture' in args else '0',
        FDVR_PRIMARY_HAND='Left' if '-LeftHand' in args else 'Right',
        FDVR_ENABLE_FOLLOW='1' if '-EnablePositionFollow' in args else '0')
    # The command is constant; paths and flags are environment values, never
    # interpolated PowerShell text. This matches the reliable .cmd launch path.
    command="& (Join-Path $env:FDVR_PACKAGE_DIR '"+script+"') -GameRoot $env:FDVR_GAME_ROOT -DryRun:($env:FDVR_DRY_RUN -eq '1')"
    if script=='Install-Mod.ps1':
        command+=" -PrimaryHand $env:FDVR_PRIMARY_HAND -EnableTouchGesture:($env:FDVR_ENABLE_TOUCH -eq '1') -EnablePositionFollow:($env:FDVR_ENABLE_FOLLOW -eq '1')"
    result=subprocess.run([shell,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-Command',command],capture_output=True,text=True,encoding='utf-8',errors='replace',env=process_environment,timeout=60)
    assert (result.returncode==0)==okay,(script,args,result.returncode,result.stdout,result.stderr)
    return result
before=modsfile.read_bytes()
run('Install-Mod.ps1','-DryRun');assert not TARGET.exists() and modsfile.read_bytes()==before
checks.append('dry-run validates without installing or rewriting mods')
source=PACKAGE/'fd_firstperson_stabilizer/Scripts/controller.lua';original=source.read_bytes();source.write_bytes(original+b'\n--tamper\n')
run(okay=False);assert not TARGET.exists() and modsfile.read_bytes()==before
# Same-length 1-byte mutation must also be caught by SHA-256 verification.
mutated=bytearray(original);mutated[0]=ord('#') if mutated[0]!=ord('#') else ord('!')
source.write_bytes(bytes(mutated))
run(okay=False);assert not TARGET.exists() and modsfile.read_bytes()==before;source.write_bytes(original)
checks.append('tampered payload (size change or same-length byte flip) fails before target creation')
exe=GAME/'Paralogue/Binaries/Win64/Paralogue-Win64-Shipping.exe';exe_bytes=exe.read_bytes();exe.unlink()
run(okay=False);assert not TARGET.exists() and modsfile.read_bytes()==before;exe.write_bytes(exe_bytes)
checks.append('missing Playtest executable fails without mutation')
run('Install-Mod.ps1','-EnableTouchGesture','-EnablePositionFollow')
state=json.loads((TARGET/'install-state.json').read_text());assert state['touch_gesture_experiment'] and state['position_follow_experiment']
cfg=(TARGET/'Scripts/config.lua').read_text();assert 'follow_target_position=true' in cfg and 'enabled=true' in cfg.split('gesture={')[1]
assert cfg.split('grip_controls={')[1].split('},',1)[0].strip().startswith('enabled=false')
assert cfg.split('singlehand={')[1].split('},',1)[0].strip().startswith('enabled=false')
assert (TARGET/'enabled.txt').exists()
for relative,digest in state['payload'].items():assert hashlib.sha256((TARGET/relative.replace('\\','/')).read_bytes()).hexdigest()==digest
text=modsfile.read_text();assert text.count('fd_firstperson_stabilizer : 1')==1 and 'fd_tcode_probe : 1' in text and 'fd_clothing_guard : 1' in text
checks.append('installation enables only owned Mod and records exact experimental config hashes')
current=modsfile.read_bytes();run(okay=False);assert modsfile.read_bytes()==current
checks.append('existing directory is not overwritten')
run('Uninstall-Mod.ps1','-DryRun');assert TARGET.exists() and modsfile.read_bytes()==current
checks.append('uninstall dry-run leaves payload and mods unchanged')
with modsfile.open('a') as handle:handle.write('later_mod : 1\n')
(TARGET/'user-note.txt').write_text('preserve my local settings')
run('Uninstall-Mod.ps1');assert not TARGET.exists()
text=modsfile.read_text();assert 'later_mod : 1' in text and 'fd_firstperson_stabilizer : 0' in text and 'fd_clothing_guard : 1' in text
backups=list((GAME/'FDFirstPerson-backups').glob('uninstall-*/fd_firstperson_stabilizer/user-note.txt'));assert len(backups)==1
checks.append('uninstall preserves later unrelated Mod changes and all owned user data in backup')
run('Uninstall-Mod.ps1');assert not TARGET.exists()
checks.append('already-absent uninstall is harmless')
run();cfg=(TARGET/'Scripts/config.lua').read_text();assert 'follow_target_position=false' in cfg and 'enabled=false' in cfg.split('gesture={')[1]
assert cfg.split('grip_controls={')[1].split('},',1)[0].strip().startswith('enabled=true')
assert cfg.split('singlehand={')[1].split('},',1)[0].strip().startswith('enabled=true') and "hand='Right'" in cfg
assert 'shortcuts=false' in cfg
checks.append('default enables right-hand Demo controls and Grip translation, without keyboard shortcuts')
run('Uninstall-Mod.ps1')
run('Install-Mod.ps1','-LeftHand')
cfg=(TARGET/'Scripts/config.lua').read_text();state=json.loads((TARGET/'install-state.json').read_text())
assert "hand='Left'" in cfg and "hand='Right'" not in cfg and state['primary_hand']=='Left'
assert 'shortcuts=false' in cfg
checks.append('left-hand installation mirrors the entire preset and records exact installed configuration')
run('Uninstall-Mod.ps1')
source_installers={name:hashlib.sha256((PACKAGE/name).read_bytes()).hexdigest() for name in ['Install-Mod.ps1','Uninstall-Mod.ps1']}
assert all(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest for name,digest in source_installers.items())
assert all(hashlib.sha256((ROOT/'fd_firstperson_stabilizer'/name.replace('\\','/')).read_bytes()).hexdigest()==digest for name,digest in manifest['payload'].items())
result={'passed':True,'checks':checks,'fixture':str(FIXTURE),'shell':shell,'powershell_version':version.stdout.strip(),'invocation':'constant -Command with paths and switches passed as environment values','real_installation_written':False,'game_launched':False}
result.update(source_installers=source_installers,source_payload=manifest['payload'])
(ROOT/'installation-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(len(checks),'real PowerShell installer checks passed in isolated fixture')
