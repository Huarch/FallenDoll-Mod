# ExperimentAnywhere v1.0.12 / 随意实验

## v1.0.12：启动跳板预留与部署挂钩有界重试

修复启动或进房间加载峰值时 `VirtualAlloc2` / rel32 窗口短暂耗尽（`MH_ERROR_MEMORY_ALLOC`）导致永久降级为仅解锁卡片、摆放仍提示“请放置在高亮显示的物体上”的问题：
- 启动预留在 `±1 GiB` 瞬时占满时回退至 `±1.5 GiB`（仍保留全镜像安全余量），并在空闲探测阶段进行有界重试。
- 摆放确认挂钩与卡片挂钩遇到瞬时内存分配失败时返回 `ready_placement_retry`，由观察器按 2 秒间隔有界重试，恢复后自动启用完整自由摆放；重试耗尽则明确上报 `ready_confirmation_unavailable`，不再与私有脚本布局未匹配混淆。
- 已在游戏内实测验证摆放正常。

## v1.0.11 候选：启动时预留部署挂钩内存

v1.0.10 在进入房间后申请附近内存仍失败。本版在启动阶段一次性预留 4 KiB 页面；实际挂钩仍等待本地场景及接口验证。没有新增轮询，原有高亮提示保留。实际部署效果待重启确认。

## v1.0.10 候选：放置处理初始化修复

修复挂钩内存分配失败后只剩卡片场景处理、部署仍要求设施或靠墙的问题。改用有地址范围约束的系统内存分配，并保留旧方式作为回退。补充确认部署入口的失败原因日志，无新增定时检测；保留原有高亮和预览提示。实际部署效果待重启确认。

## v1.0.9 候选：确认部署碰撞结果覆盖

当前客户端会在确认部署期间重新计算位置有效性，覆盖旧版仅修改颜色状态的处理。
v1.0.8 临时放宽所选卡片字段后，游戏仍会执行普通碰撞检查并重写不可部署状态。本版在原判定执行完毕后，仅于受限实验的同步确认期间放宽其结果；通过独立解析的颜色字段核对入口，保留资源加载等待、VR UI 检查及正常预览提示，不增加轮询。
候选安装后需游戏内确认；下方 v1.0.7 下载信息仍是上一正式发布包。

适配 Fallen Doll **Playtest 0.9.1**，支持桌面版与游戏原生 VR。默认启用，无快捷键。
For Fallen Doll **Playtest 0.9.1**, Desktop and native VR. Enabled by default; no hotkey.

## 功能 / Features

- 解除已拥有实验的场景、靠墙及设施放置限制。
- 去掉场景限制导致的灰色遮罩和锁图标，保留原来的场景图标、条件文字和预览提示。
- VR 部署保留游戏原本选定的位置；桌面与 VR 分别使用各自的部署入口。
- Removes scene, wall and facility placement restrictions for experiments you own.
- Removes the scene-lock overlay while preserving scene icons, condition text and preview hints.
- Preserves native VR placement and uses separate Desktop / VR deployment events.

**不解锁尚未拥有的实验，不修改购买或云端所有权。** 不生成缺失的设施，姿势可能悬空或穿模。未逐项测试全部姿势。
**Does not unlock unowned experiments or change purchases / cloud ownership.** Missing facilities are not spawned; floating or clipping is possible. Not every pose has been tested.

## 安装或更新 / Install or update

1. 完全退出游戏。
2. 下载 `FDExperimentAnywhere-Playtest-v1.0.7-with-UE4SS-drop-in.zip`，将包内 `Paralogue` 文件夹放入游戏安装目录，合并并覆盖同名文件。
3. 正常启动桌面版或原生 VR。

1. Close the game completely.
2. Download `FDExperimentAnywhere-Playtest-v1.0.7-with-UE4SS-drop-in.zip`. Copy its `Paralogue` folder into the game installation directory; merge folders and replace matching files.
3. Launch Desktop or native VR as usual.

**已包含 UE4SS，无需运行安装脚本。** 自行修改过 `UE4SS-settings.ini` 时请保留原文件。若曾在 `mods.txt` 手动禁用，请将对应项设为 `fd_experiment_anywhere : 1`。
**UE4SS included; no installer script is needed.** Keep your existing `UE4SS-settings.ini` if customized. If previously disabled in `mods.txt`, set `fd_experiment_anywhere : 1`.

正确路径 / Expected path:
`Paralogue/Binaries/Win64/ue4ss/Mods/fd_experiment_anywhere/Scripts/main.lua`

## 卸载 / Uninstall

完全退出游戏，移出 `Paralogue/Binaries/Win64/ue4ss/Mods/fd_experiment_anywhere` 文件夹。其他 Mod 使用 UE4SS 时请保留运行库。
Close the game and move the folder above out of the installation. Keep UE4SS if other Mods use it.

## v1.0.7

适配 Playtest 0.9.1 的运行时字段和函数布局；使用运行时能力检查替代旧的固定版本校验。保留卡片缓存、每轮最多四张卡片的复核上限，以及原有视觉提示。
Updates runtime field and function bindings for Playtest 0.9.1, using runtime capability checks instead of the old fixed-build check. Preserves card caching, the four-card maintenance budget and original visual hints.

不适用于 Demo 或 Legacy。开发和打包见 `BUILDING.md`，第三方许可见 `THIRD_PARTY_NOTICES.md`。
Not for Demo or Legacy. See `BUILDING.md` and `THIRD_PARTY_NOTICES.md` for development and licenses.
