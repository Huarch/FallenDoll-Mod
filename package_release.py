"""Create the Discord release from authored scripts and installation files."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = '0.6.19'
NAME = f'FallenDoll-BetterVR-Playtest-v{VERSION}'
MODULE = 'fd_firstperson_stabilizer'
FILES = ['main.lua', 'launch_mode.lua', 'adapter.lua', 'native_vr.lua',
         'controller.lua', 'math3d.lua', 'config.lua', 'input.lua', 'tracking.lua',
         'pov_controls.lua', 'dance_menu.lua', 'grip_controls.lua', 'singlehand.lua',
         'touch_feedback.lua', 'touch_adapter.lua', 'view_rotation.lua',
         'pose_controls.lua', 'pose_adapter.lua', 'pov_visibility.lua',
         'pov_visibility_adapter.lua']
SCRIPTS = ROOT / MODULE / 'Scripts'
manifest = {'version': VERSION, 'edition': 'Playtest-native-VR',
            'game_version': '0.9.1', 'ue4ss_included': False,
            'payload': {'Scripts\\' + name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest() for name in FILES}}
(ROOT / 'package-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
readme = '''# BetterVR Playtest v0.6.19

适配 / Compatibility: Operation Lovecraft: Fallen Doll Playtest 0.9.1, native VR.

## 安装 / Installation

- 需要先安装兼容的 UE4SS；本包不包含 UE4SS。
- 关闭游戏并解压安装包。首次安装运行 Install VR.cmd；左手模式运行 Install VR Left Hand.cmd。
- 默认游戏路径不同，可运行：powershell -NoProfile -ExecutionPolicy Bypass -File .\\Install-Mod.ps1 -GameRoot "你的 Playtest 目录"
- 更新已有版本：先备份现有 fd_firstperson_stabilizer 文件夹，再用本包 Scripts 覆盖原 Scripts；保留原 config.lua。无需改动其他 Mod。
- First install: install compatible UE4SS, close the game, extract, and run Install VR.cmd. Use Install VR Left Hand.cmd for left-hand controls.
- Upgrade: back up the existing fd_firstperson_stabilizer folder, then copy the new Scripts into it while keeping your existing config.lua. The archive does not include UE4SS.

## 操作 / Controls

- 默认右手，无需键盘；桌面启动自动停用 VR 功能。
- 待机、部署预览与舞蹈保留原生操作。
- 实验内 Grip + 移动手柄：平移与高度；Grip + 摇杆：连续左右转向与上下俯仰。
- 不握 Grip：摇杆左右调姿势，上下调速度。
- A：菜单；Grip + Trigger：进入／退出第一人称；摇杆按下：切换人物视角；B/Y：原生停止／退出。
- 第一人称人物显示遵循游戏内设置。
- Right hand is the default; no keyboard is required. BetterVR stays inactive during Desktop startup.
- Idle, deployment preview and dance keep native controls.
- During an experiment: Grip + controller movement translates the view; Grip + stick changes yaw and pitch continuously.
- Without Grip, the stick adjusts pose left/right and animation speed up/down.
- A: menu; Grip + Trigger: enter/leave first person; stick click: participant view; B/Y: native stop/exit.
- First-person character visibility follows the in-game settings.
'''
documents = ['Install-Mod.ps1', 'Uninstall-Mod.ps1', 'package-manifest.json',
             'Install VR.cmd', 'Install VR Left Hand.cmd', 'Install VR Follow Test.cmd', 'Uninstall VR.cmd']
entries = {relative: (ROOT / relative).read_bytes() for relative in documents}
entries['README.md'] = readme.encode('utf-8')
entries['RELEASE_NOTES.md'] = (ROOT / 'RELEASE_NOTES.md').read_text(encoding='utf-8').split('\n# v0.6.17', 1)[0].encode('utf-8')
entries.update({f'{MODULE}/Scripts/{name}': (SCRIPTS / name).read_bytes() for name in FILES})
archive = ROOT / (NAME + '.zip')
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as output:
    for relative, data in entries.items():
        output.writestr(NAME + '/' + relative, data)
with zipfile.ZipFile(archive) as output:
    assert len(output.namelist()) == len(entries)
    for relative, data in entries.items():
        assert output.read(NAME + '/' + relative) == data, relative
report = {'passed': True, 'archive': archive.name, 'version': VERSION,
          'game_version': '0.9.1', 'files': len(entries), 'bytes': archive.stat().st_size,
          'source_scripts': len(FILES), 'archive_readback_verified': True}
(ROOT / 'package-verification.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report))
