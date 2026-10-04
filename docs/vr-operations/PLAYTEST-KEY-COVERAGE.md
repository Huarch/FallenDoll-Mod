# Playtest VR 主要按键覆盖检查

检查日期：2026-10-04。对象：取消 TriggerYaw 后的当前工作源码，原生单人 Playtest VR、Quest/Oculus Touch。默认主手 Right；Left 预设将主手 A/B 对应为 X/Y。本表记录代码及原生绑定范围，不是完整头显验证报告，不适用于 Demo、Desktop 或 UEVR。

当前 BetterVR 输入只存在于部署完成的实验场景。实验中主 Grip 纯平移；主摇杆调整动作混合和速度，按住 Grip 后摇杆改为连续偏航／俯仰；A 开关菜单；Grip＋Trigger 进入／退出第一人称；摇杆按下切 POV 参与者。待机、部署预览和舞蹈没有 BetterVR context，全部走原生。另一手没有 Mod 映射或轮询；B/Y 始终原生。

## 原生映射与当前处理

当前资源的 Touch 映射共 20 条：IMC_Default 10、IMC_Menu 2、IMC_POV 8。表中左右各一；资源存在映射不证明脚本已绑定功能。

| 原生 context | Touch 映射 | 当前主手处理 | 非主手处理 |
|---|---|---|---|
| Default | Thumbstick 2D → Move_JoyStick | 已授权 H 动作作用域内消费，改为混合/速度；作用域外原生 | 无新增映射，原生 |
| Default | Grip Axis → Move_Grab | 消费主 Grip，替代为 XYZ 纯平移 | 无新增映射，原生抓取/旋转 |
| Default | X/A → Menu_Open | 主 A/X 统一菜单入口 | 原生菜单入口 |
| Default | Y/B → Menu_Close | 不消费、不轮询，原生退出/返回 | 原生 |
| Default | Trigger Axis → Click_Trigger | 仅有效同手 Grip chord 或自有 UI 点击消费；H 动作/视角转向不再启用 plain Trigger 消费 | 无新增映射，原生 |
| Menu | Trigger Axis → Menu_Click | 消费确认和本地主指针有效后，派发原 Started/Triggered/Completed；已按下 UI 指针暂停视角转向 | 原生 |
| POV | X/A → POV_Change | 主 A/X 改菜单，切参与者改为主摇杆按下 | 原生切参与者 |
| POV | Y/B → POV_Close | 原生 POV 退出 | 原生 |
| POV | Thumbstick X/Y → POV_JoyStick_X/Y | 当前 H 动作控制优先；未找到原 SetupPOVInputBindings 的 X/Y 处理绑定 | 无新增映射；映射不等于可用功能 |

singlehand.lua 只在部署完成的实验中即时创建一个自有 context，包含 **9 项映射**，默认优先级 30000：

1. 主 Grip 非消费条件 gate。
2. 主 Grip 消费 action。
3. 主 Trigger 同手 Grip chord 消费 action。
4. 主 A/X 消费 action。
5. 主摇杆按下消费 action。
6. 主 Thumbstick X 有条件消费 action。
7. 主 Thumbstick Y 有条件消费 action。
8. 主 Trigger 有条件消费 action。
9. 主 Thumbstick 2D 有条件消费 action。

没有非主手 Grip、B/Y 或非主手其他按键映射。待机、有效部署预览、舞蹈、追踪丢失及退出实验会物理移除整个 context，并丢弃该代对象；不是依靠高阈值假装透传。实验稳定期间不重建 context。H 动作作用域启用 X/Y/2D；Grip 按住且任一摇杆轴超过 0.25 死区时启用主 X/Y/2D 连续视角控制。第 8 项 plain Trigger 只在实验菜单点击作用域启用。构造及属性读回不能证明实际 Enhanced Input 消费顺序。

## 功能与释放条件

| 功能 | 当前路径 | 条件及覆盖边界 |
|---|---|---|
| 菜单开关 | 实验主 A/X → 原生菜单事件 wrapper | 仅已部署实验；待机、预览和舞蹈完全原生 |
| POV 进入/退出 | 同一主手 Grip＋Trigger | 仅就绪 H；两输入先释放至 ≤0.25，再按至 ≥0.8；持住不重复切换。已在 POV 时调用原生 Leave |
| 切 POV 参与者 | 主摇杆按下 → 原 POV Change 输入 wrapper | 菜单关闭、状态就绪、Grip/Trigger 释放；不直接调用非反射 VR_POV_Change helper |
| 退出 POV | B/Y → 原 POV Close | 无 Mod B/Y 消费 action；原生状态和输入栈条件仍适用 |
| 平移/调高度 | 主 Grip＋手柄 XYZ 位移 | 仅已部署实验／实验 POV；待机、预览和舞蹈原生 |
| H 连续视角 | 主 Grip＋摇杆 X/Y | Grip ≥0.8 启动、≤0.25 释放；可沿用上一帧已确认的 Grip 平移持有状态。X 默认 90°/秒偏航，Y 默认 60°/秒俯仰，俯仰限制 ±90°；持续偏转持续旋转。保持平移抑制直到松开 Grip。不读取手柄朝向，也不新增 Trigger 转向 |
| H 动作混合/速度 | 主摇杆 X / Y | 有效 H 动作作用域；X 调混合，负 Y 加速、正 Y 减速；回中后开始新操作。不同时解释为 POV 转向 |
| 待机摇杆转向/传送 | 原 Default 路径 | 未新增视角轴消费；左右转向、前推传送及预览后拉保持原生 |
| 遗留 POV 摇杆转向 | pov_controls.turn 分支 | 配置 true 仍需未被 H 动作占用、Default 未恢复及其他条件满足；不能标为默认 H-POV 固定 30° 转向 |
| 菜单/浮动 UI 点击与拖动 | 主 Trigger → 原 Menu 点击回调 | 有效 UI 优先于 POV 组合；已按下本地主指针丢 hover 后保留至物理释放，失去拥有权则安全释放/丢弃 |
| 部署/预览确认 | 浮动 UI 走原 Menu；有效原生预览走 Trigger Started → PlaceH | 部署预览不创建 BetterVR context，由 Playtest 原生输入优先处理；不用 Pawn Trigger 导航/混合事件替代确认 |
| H 活动停止/退出 | B/Y → 原 HandleEscKeyDown 路径 | 原动作退出条件保留；不保证所有 Loop、过渡、特殊动作即时退出 |
| 舞蹈操作 | 游戏原生 Dance input stack | BetterVR 不映射 A/X、Grip、Trigger、摇杆或摇杆按压；B/Y 原生退出 |
| 握拳显示 | 主 Grip 更新对应 LowerClench | 不写另一手 LowerClench；Trigger 握拳显示受原 context 和当前消费作用域影响 |

## 互斥与中断

- Trigger 超过 0.25 暂停 Mod Grip 和新摇杆转向，防止原生 Trigger 交互同时移动视角。有效 H 中 Grip＋Trigger 是 POV 组合。
- H 中 Grip＋摇杆任一轴越过死区即拥有连续视角控制，并暂停平移；左右控制偏航，上下控制俯仰，对角同时生效。摇杆回中不立即恢复平移，必须再松开 Grip。H 单摇杆仍是动作混合/速度。待机没有新摇杆转向模块。
- 非主手原抓取设置共享 Pawn 的 GrabIndex；Mod 主平移、转向、相关 POV 操作暂停，防止抢写。没有屏蔽非主手输入；恢复需要释放主手输入。
- 主菜单可见、动画碰撞未结束或菜单拖动时暂停视角移动。隐藏 UI 陈旧 hover 不应全局阻止 Grip；新摇杆转向不依赖 Trigger hover，已拥有 UI 按压和有效原生预览仍阻止转向。
- 追踪丢失、模式切换、外部 Pawn/追踪父变换、超限跳跃解除自有抓取/旋转；恢复后释放再按，不累积欠账。另一手缺失/未追踪不应成为单手 Mod 的释放门槛。
- 原摇杆一次偏转锁定方向。前推后未回中直接后拉，不等于取消传送；原 Canceled 才是取消路径。Mod 没有接管所有原生移动或所有 UI。
- 舞蹈、H、预览分别有原生输入栈。“B/Y 未消费”不能证明换衣菜单期间舞蹈 B/Y 仍可退出。

## 证据与实机边界

原资源/脚本导出保留本机，未随本文上传。以下是缓存函数记录位置，**不是运行时地址**：

- SetupPOVInputBindings @17695450；POV Close @17688020/@17688418。
- H Close @6715200/@6715776 → HandleEscKeyDown @6747302。
- 预览 Close @6953642/@6954074；预览 Setup @6954508。
- 舞蹈 Close @8509385/@8509709 → VR_MenuClickQuit @8510681；循环机位 @8511049；输入暂停 @8512327。内部 helper 不因此成为 Lua 可调用 UFunction。
- SetupMenuInputBindings @17939121；MousePress @17941455、MouseMove @17940274、MouseRelease @17942153。Mod 派发实际反射输入 wrapper，不猜调用内部 helper。
- 摇杆 2D 锁存 @17778130/@17782706；Canceled @17779188/@17780328；Completed @17779698/@17780842；后拉 Triggered @17822069。

当前依据为 singlehand.lua 的 9 映射和第 5 项轴消费作用域契约、grip_controls.lua 的纯平移、view_rotation.lua 的 H Grip＋摇杆连续偏航／俯仰、pose_controls.lua/pose_adapter.lua 的 H 动作路径、pov_controls.lua 的遗留转向门控，以及 adapter.lua、dance_menu.lua 的实际反射入口。离线检查包含“平移已持有 Grip、转向原始采样为 0”的共享状态回归；只证明状态机、拥有权及容错，不代替头显输入消费和视觉结果。

2026-10-04 的早期实际日志曾记录首次 Grip 被菜单状态拦住及部署 Trigger 冲突；当前版本已将 BetterVR context 限制到部署完成的实验，并延迟共享 Grip 到首次实验作用域。19:12:45–19:12:50 属旧 TriggerYaw 路径，已取消，不能用来证明当前摇杆方案。Quest/Oculus Touch 后续实测已确认 Grip＋摇杆连续偏航和俯仰恢复。

仍需在游戏更新后回归：冷进入不先开菜单即可移动；待机原生摇杆转向/传送；部署确认与拖动跨 hover 丢失/恢复；POV 组合的按压顺序及 Trigger 原生透传；B/Y 在 POV/H/预览/舞蹈的原退出；非主手原操作与主手保护共存；另一手关闭后的单手完整流程。
