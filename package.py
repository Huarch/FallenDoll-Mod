"""Build and hash-check the standalone v1.0 release using an explicit allowlist."""
from pathlib import Path
import hashlib, json, shutil, zipfile

ROOT=Path(__file__).resolve().parent
PACKAGE=ROOT/'package'
VERSION='1.0'
MOD='fd_skip_startup'
NAME='FDSkipStartup'
FILES=[f'{MOD}/Scripts/main.lua','Install-SkipStartup.ps1',
       'Uninstall-SkipStartup.ps1','README.md','package-manifest.json']

def digest(data): return hashlib.sha256(data).hexdigest()

shutil.copyfile(ROOT/'README.md', PACKAGE/'README.md')
manifest={'mod_name':MOD,'version':VERSION,
          'main_sha256':digest((PACKAGE/f'{MOD}/Scripts/main.lua').read_bytes()),
          'runtime_verified':True,'desktop_verified':True,'vr_verified':True,
          'verification_basis':{'desktop':'runtime log and user confirmation',
                                'vr':'user confirmation'}}
(PACKAGE/'package-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')
dist=ROOT/'dist';dist.mkdir(exist_ok=True)
archive=dist/f'{NAME}-Playtest-v{VERSION}.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for relative in FILES: z.write(PACKAGE/relative,relative)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None and set(z.namelist())==set(FILES)
    for relative in FILES: assert z.read(relative)==(PACKAGE/relative).read_bytes(),relative
report={'archive':str(archive),'bytes':archive.stat().st_size,
        'sha256':digest(archive.read_bytes()),'manifest':manifest,'entries':FILES}
(ROOT/'package-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
