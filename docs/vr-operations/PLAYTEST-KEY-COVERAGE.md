# Playtest VR 主要按键覆盖检查 — v0.4.0 candidate

检查日期：2026-10-03。对象：当前校验构建的原生单人 Playtest VR、Quest/Oculus Touch，默认右手，左手预设镜像 A/B 为 X/Y。被审查代码提交：`d10c13acec300e23c477306f2e0b206d47588ccc`。

结论：主手常用操作已找到原生或 Mod 替代路径；不能据此宣称全部原生 VR 行为、双手功能或头显输入消费已经验证。三路独立检查分别审查了原生移动/菜单、H/预览/舞蹈状态和 Mod 输入消费范围。

## 原生绑定清单

对照当前资源导出的 `IMC_Default`、`IMC_Menu`、`IMC_POV`，共有 20 条 Touch 映射：Default 10、Menu 2、POV 8。其他品牌映射不计入此次检查。资源存在映射不等于脚本已绑定并执行功能。

| 原生 context | Touch 映射（左右各一） | 默认右手版处理 |
|---|---|---|
| Default | Thumbstick 2D → Move_JoyStick | 保留原生轴输入 |
| Default | Grip Axis → Move_Grab | 消费两手原 Grip；只替代主手平移 |
| Default | X/A → Menu_Open | 主手 A 接管为统一菜单入口 |
| Default | Y/B → Menu_Close | 保留原生退出/返回路径 |
| Default | Trigger Axis → Click_Trigger | 非组合输入保留；有效 Grip 组合条件下消费主手 Trigger |
| Menu | Trigger Axis → Menu_Click | 保留原生菜单点击、拖动、释放 |
| POV | X/A → POV_Change | 主手 A 改菜单；原切视点移到主摇杆按下 |
| POV | Y/B → POV_Close | 保留原生 POV 退出 |
| POV | Thumbstick X → POV_JoyStick_X | 主手新增回中后单次 30° 转向 |
| POV | Thumbstick Y → POV_JoyStick_Y | 未新增功能；当前脚本未找到这些 X/Y action 的绑定 |

Mod 共享 context 创建六项映射：主手 Grip 非消费 gate、左右 Grip 消费 action、主手条件 Trigger、主手 A/X、主摇杆按键。它不映射 B/Y 或摇杆轴。非主手 X/Y、Trigger、摇杆仍走原生逻辑；非主手 Grip 被屏蔽以避免抢占原 GrabIndex。

## 按功能核对

| 功能 | v0.4.0 路径 | 覆盖边界 |
|---|---|---|
| 菜单开关 | A；Left 预设为 X | 普通 VR、H-POV、本地本人钢管舞均有入口；预览仍受原状态条件限制 |
| 第一人称进入/重新定位 | 同手 Grip＋Trigger | H 场景外不执行 H-POV 进入；已经 POV 时重居中；退出仍用 B |
| 切 POV 参与者 | 主摇杆按下 → 原 `VR_POV_Change` | 菜单关闭、状态就绪并释放相关输入后执行 |
| 退出 POV | B → 原 `VR_POV_Leave` | Mod 不消费 B；不是新的退出状态机 |
| 视角平移/调高度 | 主手 Grip＋手柄 XYZ 位移 | 普通 VR、就绪的 H-POV；忽略手柄朝向和射线绕点旋转；保留原移动速度换算与球形碰撞查询 |
| 普通转向 | 原摇杆左右 → `PawnRotate` | 原生行为保留 |
| POV 转向 | 主摇杆 X → 30° 转向 | 必须先回中；受菜单、追踪、校准、Grip、部分 Trigger 门控 |
| 传送 | 普通模式前推瞄准、释放执行、Canceled 取消 | 原生完整路径保留；POV 没有新增 Y 轴传送 |
| 原 Trigger 导航/交互 | Default 中的 AvatarMove、HBlendStart/持续/End、UpperClench | 非组合保留；POV 没有重新启用整个 Default context |
| 菜单点选/滑条 | Trigger 原 Menu_Click | 组合 gate 在菜单中关闭；实际消费时序仍需头显确认 |
| 动作预览 | 原 Trigger 放置/确认、B 取消并清理 | 不重新实现预览状态机；摇杆后拉的原预览旋转保留 |
| H 活动停止/退出 | B → 原 `HandleEscKeyDown` | Loop、过渡、特殊动作仍遵循原退出条件；不能承诺每种动作立即退出 |
| 钢管舞循环机位 | 主摇杆按下 → 原 `VR_StepViewIndex` | 循环到玩家视角时舞蹈继续；未新增独立的一键返回玩家视角按钮 |
| 钢管舞退出 | 菜单关闭时 B → 原 `VR_MenuClickQuit` | 换衣菜单事务期间暂停；先 A 关闭菜单，完成恢复并松键后，再按 B |
| 钢管舞换装 | A 打开原服装菜单，Trigger 点选，A 关闭 | 临时暂停舞蹈输入，恢复同一舞者；服装实际刷新需实机验证 |
| 握拳动画 | 主手 LowerClench 替代更新；Default 原 Trigger UpperClench 保留 | 非主手 Grip 被消费但未重建其 LowerClench；POV 不承诺恢复原 Trigger 握拳动画 |

原生摇杆在一次偏转期间锁定方向：前推后不回中直接后拉，不能称为取消传送。普通模式原后拉没有倒退或取消功能；预览模式下用于旋转。真正取消走原 Canceled 回调。

## 明确保留的限制

- 本候选实现的是主手常用流程，不是所有双手输入统一接管。另一手缺失不构成 Mod 自己的追踪/释放门槛，但不能证明整游戏没有其他双手要求。
- Grip 的射线绕点旋转按设计取消，转向改用摇杆。平移使用局部追踪差、25 cm 每步上限和防外部变换冲突校验，不是逐帧复刻原拖动算法。
- 菜单保护覆盖 Mod Grip 平移、POV 转向及组合操作。普通模式原生摇杆转向/传送没有统一菜单门控；原 Trigger 的不同交互路径也仍依赖原 context 分发。不能声称菜单期间全部移动/交互均被锁定。
- 钢管舞换衣事务调用 `PopDanceInput` 暂停整套舞蹈输入，因此菜单打开期间原 B 退出也暂停。A 关闭菜单后，等待碰撞/悬停消失和主手相关按钮释放，再恢复原输入。
- 当前 `SetupPOVInputBindings` 只找到左右 Change/Close 四项绑定；未找到 POV X/Y action 的脚本引用。POV Y 没有新增功能，但也没有证据表明遗漏了一个原本可用的 Y 轴功能。
- `pov_controls.lua` 文件首注释和 `config.lua` 的 `pov_controls.menu` 行注释描述的是遗留双手分支。当前默认 `singlehand.enabled=true` 时，实际是 A/X 菜单、摇杆按下切视点；请以运行分支及本文为准。

## 证据与验证范围

原始资源/脚本导出留在本机分析目录，未上传游戏资产。以下数字是缓存函数记录位置，不是运行时地址：

- `SetupPOVInputBindings @17695450`；POV Close `@17688020/@17688418`。
- H Close `@6715200/@6715776` → `HandleEscKeyDown @6747302`。
- 预览 Close `@6953642/@6954074`；预览 Setup `@6954508`。
- 舞蹈 Close `@8509385/@8509709` → `VR_MenuClickQuit @8510681`；机位循环 `@8511049`；暂停输入 `@8512327`。
- 摇杆 2D 方向锁存 `@17778130/@17782706`；Canceled `@17779188/@17780328`；Completed `@17779698/@17780842`；后拉 Triggered `@17822069`。

Mod 路径见 `singlehand.lua`、`pov_controls.lua`、`grip_controls.lua`、`dance_menu.lua` 与 `adapter.lua`。全部 11 个脚本与 v0.4.0 包清单及离线验证报告哈希匹配。已有 12 类离线验证通过；本次检查没有修改运行代码、安装到实际游戏或运行头显。

仍需头显确认：A 与原切机位不同时触发；Grip＋Trigger 不泄漏原 Trigger；两种按压顺序；菜单 Trigger 点选/拖动；B 在 POV/H/预览/钢管舞的状态退出；舞蹈换衣关闭后输入恢复；另一手关闭时完整流程；Grip 高度移动和重复 POV 进入无漂移。离线映射构造、模拟和哈希校验不能代替这些实机结果。

发布包已统一命名为 `FallenDoll-BetterVR-Playtest-v0.4.0-candidate.zip`，解压目录同样使用 `FallenDoll-BetterVR`。SHA256 `bb28471cdb47564ea7dbd8d1c0f7fba3d324bd948625ae5c8a63b24ba66572cb`。此次改名只调整归档目录与 README 标题，11 个运行脚本及安装器内容保持一致；本文是独立审查附件。
