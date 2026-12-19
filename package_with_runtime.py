"""Bundle BetterVR with the clean Playtest UE4SS runtime."""
from pathlib import Path
import json
import shutil
import zipfile

ROOT = Path(__file__).resolve().parent
NAME = 'FallenDoll-BetterVR-Playtest-v0.6.19'
OUTPUT = NAME + '-with-UE4SS'
RUNTIME = ROOT / 'ue4ss-runtime'
CLEAN = ROOT.parent / 'FallenDoll-ExperimentAnywhere' / 'ue4ss-runtime'
RUNTIME_FILES = ('dwmapi.dll', 'ue4ss/LICENSE', 'ue4ss/UE4SS.dll',
                 'ue4ss/UE4SS-settings.ini', 'ue4ss/UE4SS_Signatures/FName_Constructor.lua',
                 'ue4ss/Mods/shared/Types.lua', 'ue4ss/Mods/shared/UEHelpers/UEHelpers.lua')
for relative in RUNTIME_FILES:
    destination = RUNTIME / relative
    if (CLEAN / relative).is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CLEAN / relative, destination)
    assert destination.is_file(), f'Missing UE4SS runtime file: {destination}'
runtime_manifest = {'edition': 'Playtest', 'engine': '5.7', 'game_version': '0.9.1',
                    'payload': {name.replace('/', '\\'): (RUNTIME / name).stat().st_size for name in RUNTIME_FILES}}
(ROOT / 'ue4ss-runtime-manifest.json').write_text(json.dumps(runtime_manifest, indent=2) + '\n', encoding='utf-8')
with zipfile.ZipFile(ROOT / (NAME + '.zip')) as source:
    entries = {name.removeprefix(NAME + '/'): source.read(name) for name in source.namelist()}
manifest = json.loads(entries['package-manifest.json'])
manifest['ue4ss_included'] = True
entries['package-manifest.json'] = (json.dumps(manifest, indent=2) + '\n').encode('utf-8')
readme = entries['README.md'].decode('utf-8')
readme = readme.replace('需要先安装兼容的 UE4SS；本包不包含 UE4SS。', '本包已包含兼容 UE4SS；安装按钮会先安装运行库，再安装 BetterVR。')
readme = readme.replace('默认游戏路径不同，可运行：powershell -NoProfile -ExecutionPolicy Bypass -File .\\Install-Mod.ps1 -GameRoot "你的 Playtest 目录"', '默认游戏路径不同，请先运行 Install-UE4SS.ps1 -GameRoot "你的 Playtest 目录"，再运行 Install-Mod.ps1 并传入同一个 -GameRoot。')
readme = readme.replace('First install: install compatible UE4SS, close the game, extract, and run Install VR.cmd.', 'First install: UE4SS is bundled. Close the game, extract, and run Install VR.cmd to install UE4SS and BetterVR.')
readme = readme.replace('The archive does not include UE4SS.', 'Existing UE4SS settings and shared helpers are preserved. For a custom game folder, run Install-UE4SS.ps1 and Install-Mod.ps1 with the same -GameRoot path.')
entries['README.md'] = readme.encode('utf-8')
for launcher in ('Install VR.cmd', 'Install VR Left Hand.cmd', 'Install VR Follow Test.cmd'):
    content = entries[launcher].decode('ascii')
    marker = '-Command "& (Join-Path'
    assert content.count(marker) == 1
    content = content.replace(marker, '-Command "$ErrorActionPreference=\'Stop\'; & (Join-Path $env:FDVR_PACKAGE_DIR \'Install-UE4SS.ps1\'); & (Join-Path')
    entries[launcher] = content.encode('ascii')
entries['Install-UE4SS.ps1'] = (ROOT / 'Install-UE4SS.ps1').read_bytes()
entries['ue4ss-runtime-manifest.json'] = (ROOT / 'ue4ss-runtime-manifest.json').read_bytes()
entries['THIRD_PARTY_NOTICES.md'] = b'''# Third-party notices

## UE4SS

The bundled runtime uses the UE4SS experimental 3.0.1 line with the Playtest
UE 5.7 compatibility build from Huarch/RE-UE4SS. UE4SS is licensed under MIT;
its complete license is included at ue4ss-runtime/ue4ss/LICENSE.

The package includes the loader, runtime, default settings, shared Lua helpers
and FName signature used by the Playtest compatibility runtime.
'''
entries.update({'ue4ss-runtime/' + name: (RUNTIME / name).read_bytes() for name in RUNTIME_FILES})
assert sum(name.lower().endswith('.dll') for name in entries) == 2
assert not any(name.lower().endswith(('.pak', '.cache', '.log', '.pdb', '.dmp', '.usmap')) for name in entries)
archive = ROOT / (OUTPUT + '.zip')
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as output:
    for relative, content in entries.items():
        output.writestr(OUTPUT + '/' + relative, content)
with zipfile.ZipFile(archive) as output:
    assert len(output.namelist()) == len(entries)
    for relative, content in entries.items():
        assert output.read(OUTPUT + '/' + relative) == content, relative
report = {'passed': True, 'archive': archive.name, 'game_version': '0.9.1',
          'files': len(entries), 'runtime_files': len(RUNTIME_FILES),
          'bytes': archive.stat().st_size, 'ue4ss_included': True, 'archive_readback_verified': True}
(ROOT / 'complete-package-verification.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report))
