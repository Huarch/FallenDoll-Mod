"""Create the game-root drop-in ZIP, including UE4SS and installation README."""
from pathlib import Path
import json
import zipfile

ROOT = Path(__file__).resolve().parent
VERSION = '0.6.19'
NAME = f'FallenDoll-BetterVR-Playtest-v{VERSION}-with-UE4SS-drop-in'
BIN = 'Paralogue/Binaries/Win64/'
MOD = BIN + 'ue4ss/Mods/fd_firstperson_stabilizer/'
SCRIPTS = ROOT / 'fd_firstperson_stabilizer/Scripts'
FILES = ['main.lua', 'launch_mode.lua', 'adapter.lua', 'native_vr.lua',
         'controller.lua', 'math3d.lua', 'config.lua', 'input.lua', 'tracking.lua',
         'pov_controls.lua', 'dance_menu.lua', 'grip_controls.lua', 'singlehand.lua',
         'touch_feedback.lua', 'touch_adapter.lua', 'view_rotation.lua',
         'pose_controls.lua', 'pose_adapter.lua', 'pov_visibility.lua',
         'pov_visibility_adapter.lua']
RUNTIME_FILES = ['dwmapi.dll', 'ue4ss/LICENSE', 'ue4ss/UE4SS.dll',
                 'ue4ss/UE4SS-settings.ini', 'ue4ss/UE4SS_Signatures/FName_Constructor.lua',
                 'ue4ss/Mods/shared/Types.lua', 'ue4ss/Mods/shared/UEHelpers/UEHelpers.lua']
entries = {BIN + name: (ROOT / 'ue4ss-runtime' / name).read_bytes() for name in RUNTIME_FILES}
for name in FILES:
    destination = 'config.default.lua' if name == 'config.lua' else name
    data = (SCRIPTS / name).read_bytes()
    entries[MOD + 'Scripts/' + destination] = data
entries[MOD + 'enabled.txt'] = b''
readme = '''# BetterVR v0.6.19 安装说明 / Installation

适配 Fallen Doll Playtest 0.9.1，已包含 UE4SS，默认右手。
For Fallen Doll Playtest 0.9.1. UE4SS is included; right hand is the default.

## 安装

1. 完全退出游戏。
2. 打开游戏安装根目录，也就是能看到 `Paralogue` 文件夹的位置。
3. 将压缩包内的 `Paralogue` 文件夹拖入游戏根目录，选择合并文件夹并覆盖同名文件。
4. 按平时的方式启动游戏原生 VR 模式。

无需运行安装脚本。不要再套一层压缩包名称的文件夹。

正确位置：

```text
游戏根目录/
└─ Paralogue/Binaries/Win64/
   ├─ dwmapi.dll
   └─ ue4ss/
      ├─ UE4SS.dll
      └─ Mods/fd_firstperson_stabilizer/
         ├─ enabled.txt
         └─ Scripts/main.lua
```

## 更新与配置

- 升级也按上述步骤覆盖。已有的 BetterVR `config.lua` 会继续使用，本包不会覆盖它。
- 如果自己改过 `UE4SS-settings.ini`，覆盖时保留原文件。
- 自定义 BetterVR：在 `fd_firstperson_stabilizer/Scripts` 内，将 `config.default.lua` 复制为 `config.lua` 后编辑。左手模式把 `singlehand.hand` 改为 `'Left'`。
- 如果以前在 `ue4ss/Mods/mods.txt` 中手动禁用过本 Mod，把对应行改为 `fd_firstperson_stabilizer : 1`。

## 可调配置

配置目录：`Paralogue/Binaries/Win64/ue4ss/Mods/fd_firstperson_stabilizer/Scripts/`。

首次自定义时，把 `config.default.lua` 复制一份并命名为 `config.lua`，用文本编辑器打开，找到下面对应字段后修改右侧的值。已有 `config.lua` 就直接编辑它。保存后重启游戏生效；加载时优先使用 `config.lua`。

表中的点号表示配置分组，例如 `singlehand.hand` 是 `singlehand={...}` 内的 `hand` 字段。

| 设置 | 配置项 | 默认值 | 修改说明 |
|---|---|---|---|
| 操作主手 | `singlehand.hand` | `'Right'` | 右手为 `'Right'`，左手为 `'Left'` |
| Grip 触发力度 | `singlehand.press_threshold` | `0.65` | 支持大于 `release_threshold` 且不超过 `1`；越小越轻按触发 |
| 左右旋转速度 | `view_rotation.yaw_degrees_per_second` | `90` | 单位为度/秒，支持大于 0、最大 360 |
| 上下俯仰速度 | `view_rotation.pitch_degrees_per_second` | `60` | 单位为度/秒，支持大于 0、最大 180 |
| 俯仰范围 | `view_rotation.pitch_limit_degrees` | `80` | 默认上下各 80°，支持大于 0、最大 90 |
| 跟随头显朝向俯仰 | `view_rotation.hmd_aligned_pitch` | `true` | `true` 按当前头显水平朝向俯仰，避免侧头时产生侧倾 |
| 退出实验自动归平 | `view_rotation.auto_level_on_exit` | `true` | `true` 退出实验时自动水平归正；实验中也可按 Grip＋摇杆按下手动归平 |
| 反转上下俯仰 | `view_rotation.invert_pitch` | `false` | `true` 反转 Grip＋摇杆上下俯仰方向 |
| 旋转后回中恢复平移 | `view_rotation.resume_grip_after_center` | `true` | `true` 摇杆回中 0.15 秒后无缝恢复 Grip 平移，无需松手重握 |
| 转向摇杆死区 | `view_rotation.deadzone` | `0.25` | 支持 0 至小于 1；越小越敏感，越大越需要明显拨动 |
| 姿势/速度摇杆死区 | `pose_controls.deadzone` | `0.35` | 支持大于 0 至小于 1；配合 `cross_axis_deadzone`（默认 `0.55`）防斜推串轴 |
| 姿势、动作速度调节倍率 | `pose_controls.rate` | `1` | 支持大于 0、最大 3；越大调节越快 |
| 反转速度上下方向 | `pose_controls.invert_speed_y` | `false` | 默认下推加速、上推减速；改为 `true` 则上推加速、下推减速 |
| 触碰震动开关 | `touch_feedback.haptics` | `true` | `true` 开启，`false` 关闭 |
| 震动最大强度 | `touch_feedback.max_amplitude` | `0.35` | 支持 `0` 至 `0.35`（调低时会自动限制入触与抚摸强度，不会禁用模块） |
| 自动跟随目标位置 | `follow_target_position` | `false` | `true` 开启，`false` 关闭；只跟随位置，不强制跟随头部转向 |

需要分别调整姿势和动作速度时，可在已有 `pose_controls={...}` 中增加 `blend_rate`（姿势调节倍率）和 `speed_rate`（速度调节倍率），各自支持大于 0、最大 3；未设置时都使用 `rate`。

例如切换左手，只需把现有的 `hand='Right'` 改成 `hand='Left'`。降低左右转速可把现有的 `yaw_degrees_per_second=90` 改成 `yaw_degrees_per_second=60`。

## Installation

1. Fully close the game.
2. Open the game's installation folder, the one containing `Paralogue`.
3. Drag the ZIP's `Paralogue` folder into it; merge folders and replace matching files.
4. Launch the game's native VR mode as usual.

No installer script is needed. Do not add an extra folder named after the ZIP.

For updates, repeat the same steps. Existing BetterVR `config.lua` is preserved automatically. Keep your existing `UE4SS-settings.ini` if you customized it.

To customize BetterVR, copy `config.default.lua` to `config.lua` inside `fd_firstperson_stabilizer/Scripts`, then edit it. For left-hand controls, set `singlehand.hand` to `'Left'`. If you previously disabled the Mod in `ue4ss/Mods/mods.txt`, set its line to `fd_firstperson_stabilizer : 1`.

## Configuration

Configuration folder: `Paralogue/Binaries/Win64/ue4ss/Mods/fd_firstperson_stabilizer/Scripts/`.

For your first customization, copy `config.default.lua` to `config.lua`, open it in a text editor, and change the existing values. If `config.lua` already exists, edit it directly. Save and restart the game to apply changes. `config.lua` takes priority over the defaults.

Dots in the table indicate a group: `singlehand.hand` means the `hand` field inside `singlehand={...}`.

| Setting | Configuration key | Default | Options |
|---|---|---|---|
| Primary hand | `singlehand.hand` | `'Right'` | `'Right'` or `'Left'` |
| Grip press threshold | `singlehand.press_threshold` | `0.65` | Greater than `release_threshold`, up to `1` |
| Yaw speed | `view_rotation.yaw_degrees_per_second` | `90` | Degrees/second; greater than 0, up to 360 |
| Pitch speed | `view_rotation.pitch_degrees_per_second` | `60` | Degrees/second; greater than 0, up to 180 |
| Pitch limit | `view_rotation.pitch_limit_degrees` | `80` | Default ±80°; greater than 0, up to 90 |
| HMD-aligned pitch | `view_rotation.hmd_aligned_pitch` | `true` | Pitches along current HMD horizontal heading to avoid roll when turning your head |
| Auto-level on exit | `view_rotation.auto_level_on_exit` | `true` | Levels horizon automatically on experiment exit; Grip + stick-click levels manually anytime |
| Invert pitch | `view_rotation.invert_pitch` | `false` | Set `true` to invert Grip + stick vertical pitch |
| Resume Grip after center | `view_rotation.resume_grip_after_center` | `true` | Re-anchors Grip translation 0.15s after centering the stick without releasing Grip |
| View stick deadzone | `view_rotation.deadzone` | `0.25` | From 0 to less than 1; smaller values respond to lighter input |
| Pose/speed stick deadzone | `pose_controls.deadzone` | `0.35` | Greater than 0 and less than 1; paired with `cross_axis_deadzone` (`0.55`) to prevent diagonal bleed |
| Pose and animation-speed adjustment rate | `pose_controls.rate` | `1` | Greater than 0, up to 3; higher values adjust faster |
| Invert speed Y | `pose_controls.invert_speed_y` | `false` | Default down = faster, up = slower; set `true` for up = faster |
| Touch haptics | `touch_feedback.haptics` | `true` | `true` enables, `false` disables |
| Maximum haptic strength | `touch_feedback.max_amplitude` | `0.35` | `0` to `0.35`; lowering clamps enter/stroke amplitudes safely |
| Follow target position | `follow_target_position` | `false` | `true` enables, `false` disables; follows position without forcing head rotation |

For independent adjustment rates, add `blend_rate` for pose and `speed_rate` for animation speed inside the existing `pose_controls={...}` group. Each accepts values greater than 0 and up to 3; both use `rate` when omitted.

For example, change the existing `hand='Right'` to `hand='Left'` for left-hand controls. To reduce yaw speed, change `yaw_degrees_per_second=90` to `yaw_degrees_per_second=60`.

## 卸载 / Removal

退出游戏后移走 `ue4ss/Mods/fd_firstperson_stabilizer` 文件夹即可卸载 BetterVR。其他 Mod 仍在使用 UE4SS 时保留运行库。
Close the game and move the `ue4ss/Mods/fd_firstperson_stabilizer` folder out to remove BetterVR. Keep UE4SS when other Mods use it.
'''
(ROOT / 'README-安装说明.md').write_text(readme, encoding='utf-8')
entries['README.md'] = readme.encode('utf-8')
entries[BIN + 'ue4ss/BetterVR-THIRD-PARTY-NOTICES.txt'] = b'''UE4SS uses the MIT license; see LICENSE in this folder.
This package uses the Playtest UE 5.7 compatibility runtime from Huarch/RE-UE4SS.
'''
assert MOD + 'Scripts/config.lua' not in entries
assert not any(name.endswith(('mods.txt', '.ps1', '.cmd', '.log', '.pdb', '.dmp')) for name in entries)
assert all(name == 'README.md' or name.startswith(BIN) for name in entries)
archive = ROOT / (NAME + '.zip')
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as output:
    for name, content in entries.items():
        output.writestr(name, content)
with zipfile.ZipFile(archive) as output:
    assert len(output.namelist()) == len(entries)
    for name, content in entries.items():
        assert output.read(name) == content, name
report = {'passed': True, 'archive': archive.name, 'bytes': archive.stat().st_size,
          'files': len(entries), 'game_version': '0.9.1', 'ue4ss_included': True,
          'install_root': 'game root', 'installer_scripts': 0,
          'preserves_bettervr_config': True, 'includes_readme': True,
          'archive_readback_verified': True}
(ROOT / 'drop-in-package-verification.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report, ensure_ascii=False))
