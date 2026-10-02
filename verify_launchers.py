"""Run actual cmd buttons against inert parameter probes in an isolated folder."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,uuid
ROOT=Path(__file__).resolve().parent
fixture=ROOT/'_build'/('buttons-'+uuid.uuid4().hex[:10])/"VR package O'Brien 中文"
fixture.mkdir(parents=True)
environment=os.environ.copy()
environment['FDVR_PROBE']=str(fixture/'received.json')
windows=next((v for k,v in environment.items() if k.lower()=='systemroot'),r'C:\Windows')
cmd=str(Path(windows)/'System32/cmd.exe')
probe="""param([switch]$EnableTouchGesture,[switch]$EnablePositionFollow)
$result=@{touch=[bool]$EnableTouchGesture;follow=[bool]$EnablePositionFollow;script=[IO.Path]::GetFileName($PSCommandPath)}
[IO.File]::WriteAllText($env:FDVR_PROBE,($result|ConvertTo-Json),[Text.UTF8Encoding]::new($false))
"""
for script in ['Install-Mod.ps1','Uninstall-Mod.ps1']:
    (fixture/script).write_text(probe,encoding='ascii')
buttons={'Install VR.cmd':('Install-Mod.ps1',False,False),
         'Install Quest Gesture Test.cmd':('Install-Mod.ps1',True,False),
         'Install Quest Follow Test.cmd':('Install-Mod.ps1',True,True),
         'Uninstall VR.cmd':('Uninstall-Mod.ps1',False,False)}
checks=[]
for name,(script,touch,follow) in buttons.items():
    shutil.copy2(ROOT/name,fixture/name)
    received=fixture/'received.json'
    if received.exists():received.unlink() # One exact disposable probe file.
    result=subprocess.run([cmd,'/d','/c',str(fixture/name)],input=b'\n',capture_output=True,env=environment,timeout=30)
    assert result.returncode==0 and received.is_file(),(name,result.returncode,result.stdout,result.stderr)
    data=json.loads(received.read_text(encoding='utf-8'))
    assert data==dict(script=script,touch=touch,follow=follow),(name,data)
    checks.append(name+' launches the expected inert script and switches through spaces, apostrophe and Unicode path')
report=dict(passed=True,checks=checks,source_launchers={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in buttons},
            actual_cmd_execution=True,probe_scripts_only=True,real_installation_written=False,game_launched=False)
(ROOT/'launcher-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(len(checks),'actual cmd buttons passed with inert PowerShell probes')
