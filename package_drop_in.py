"""Package SkipStartup with the shared Playtest UE4SS runtime for direct installation."""
from pathlib import Path
import json,zipfile
ROOT=Path(__file__).resolve().parent
VERSION='1.0.1'
BIN='Paralogue/Binaries/Win64/'
RUNTIME=ROOT.parent/'FallenDoll-VRComfort/ue4ss-runtime'
RUNTIME_FILES=['dwmapi.dll','ue4ss/LICENSE','ue4ss/UE4SS.dll','ue4ss/UE4SS-settings.ini','ue4ss/UE4SS_Signatures/FName_Constructor.lua','ue4ss/Mods/shared/Types.lua','ue4ss/Mods/shared/UEHelpers/UEHelpers.lua']
entries={BIN+n:(RUNTIME/n).read_bytes() for n in RUNTIME_FILES}
source=ROOT/'package/fd_skip_startup/Scripts/main.lua'
assert 'FDSkipStartup 1.0.1' in source.read_text(encoding='utf-8')
entries[BIN+'ue4ss/Mods/fd_skip_startup/Scripts/main.lua']=source.read_bytes()
entries[BIN+'ue4ss/Mods/fd_skip_startup/enabled.txt']=b''
readme='''# FDSkipStartup v1.0.1 安装说明 / Installation

适配 Fallen Doll Playtest 0.9.1，支持桌面版和游戏原生 VR 模式。已包含 UE4SS。
For Fallen Doll Playtest 0.9.1, Desktop and native VR. UE4SS is included.

## 功能 / Features

- 默认跳过启动时的厂商 Logo／内容提示片头，无需快捷键。
- 保留游戏原有的场景加载、语言初始化和登录检查。资源加载仍需正常等待。
- 仅在启动阶段工作，不修改存档或云端数据。

- Automatically skips the startup logo/content-warning intro; no hotkey is required.
- Preserves scene loading, language initialization and login checks. Loading time still applies.
- Runs during startup only; does not modify saves or cloud data.

## 安装或更新

1. 完全退出游戏。
2. 在 Steam 中打开游戏的安装目录，确认里面有 `Paralogue` 文件夹。
3. 将压缩包内的 `Paralogue` 文件夹拖入游戏安装目录，选择合并文件夹并覆盖同名文件。
4. 按平时的方式启动桌面版或原生 VR 模式。

无需运行安装脚本，不要把压缩包名称的外层文件夹一起放进去。
如果你自行修改过 `UE4SS-settings.ini`，覆盖时保留原文件。
如果以前在 `ue4ss/Mods/mods.txt` 中手动禁用了本 Mod，将对应行改为 `fd_skip_startup : 1`。
本 Mod 无需配置；升级时直接覆盖即可。

## Install or update

1. Close the game completely.
2. Open the game's installation directory in Steam; it contains the `Paralogue` folder.
3. Copy the ZIP's `Paralogue` folder into that directory, merge folders and replace matching files.
4. Launch Desktop or native VR as usual.

No installer script is needed. Do not add an extra folder named after the ZIP.
Keep your existing `UE4SS-settings.ini` if you customized it.
If you previously disabled this Mod in `ue4ss/Mods/mods.txt`, change its line to `fd_skip_startup : 1`.
No Mod configuration is needed; overwrite the files to update.

## 正确路径 / Expected layout

```text
Game directory/
└─ Paralogue/Binaries/Win64/
   ├─ dwmapi.dll
   └─ ue4ss/
      ├─ UE4SS.dll
      └─ Mods/fd_skip_startup/
         ├─ enabled.txt
         └─ Scripts/main.lua
```

## 卸载 / Uninstall

完全退出游戏后，将 `Paralogue/Binaries/Win64/ue4ss/Mods/fd_skip_startup` 文件夹移出游戏目录即可。
其他 Mod 仍在使用 UE4SS 时，请保留运行库。

Close the game and move `Paralogue/Binaries/Win64/ue4ss/Mods/fd_skip_startup` out of the game directory.
Keep UE4SS when other Mods use it.
'''
(ROOT/'README-安装说明.md').write_text(readme,encoding='utf-8')
entries['README.md']=readme.encode('utf-8')
entries[BIN+'ue4ss/SkipStartup-THIRD-PARTY-NOTICES.txt']=b'UE4SS uses the MIT license; see LICENSE in this folder.\nIncludes the Playtest UE 5.7 compatibility runtime from Huarch/RE-UE4SS.\n'
assert not any(n.endswith(('mods.txt','.ps1','.cmd','.log','.pdb','.dmp')) for n in entries)
assert all(n=='README.md' or n.startswith(BIN) for n in entries)
dist=ROOT/'dist';dist.mkdir(exist_ok=True)
archive=dist/f'FDSkipStartup-Playtest-v{VERSION}-with-UE4SS-drop-in.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
 for name,data in entries.items():z.writestr(name,data)
with zipfile.ZipFile(archive) as z:
 assert set(z.namelist())==set(entries)
 assert z.read(BIN+'ue4ss/Mods/fd_skip_startup/Scripts/main.lua')==source.read_bytes()
report={'version':VERSION,'game_version':'0.9.1','archive':str(archive),'bytes':archive.stat().st_size,'files':len(entries),'ue4ss_included':True,'install_root':'game root','installer_scripts':0,'readme_included':True}
(ROOT/'drop-in-package-verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
