# Demo 动作调节与当前平滑修正

2026-10-04；范围是 H 场景选定主手摇杆。默认 Right，未选中的 Left 不由这两个 pose 模块读写。此次只完成源码及离线验证，未安装或启动游戏。

## 原始证据

Demo 当前安装解析出的有效资源视图中，`VRManager.ThumbstickCheck` 读取左右四轴，阈值为 −.5 / +.5。X 负/正分别改变 AnimBlend −.01 / +.01，范围 0..1；Y 负/正分别增减 AnimSpeed .01。动作状态必须为 4，任一 QuickBoard 可见时四轴路径均暂停。这里的 blend 是原生姿势混合，不是相机角度。

可复查资料是 [VRManager.compact.txt](D:/zhifu/Desktop/code/MotionBridge-GameMod/outputs/playtest-firstperson-20261003/analysis/demo/VRManager.compact.txt:2135) 的 ThumbstickCheck、[Way 分派](D:/zhifu/Desktop/code/MotionBridge-GameMod/outputs/playtest-firstperson-20261003/analysis/demo/VRManager.compact.txt:387) 的节点 384–406，以及[轴入口](D:/zhifu/Desktop/code/MotionBridge-GameMod/outputs/playtest-firstperson-20261003/analysis/demo/VRManager.compact.txt:479) 的节点 476–503。四个轴事件分别从字节 24774/24779/24784/24789 进入，都调用整套四轴检查，没有独立的重复计时门槛。

这说明 Demo 采用轴事件连续更新结构。若一帧触发多个轴事件，可能重复多次 .01；静态证据不能确定设备实际回调频率。该资源视图可能包含其他 Mod，不能自动视作干净原版。

## Playtest 路径与延迟的区别

原实现每帧调用 pose_sample 获取选定主手输入，随后用约 33 毫秒门槛合并原生回调。门槛是 Mod 的输出节奏，不是输入每 33 毫秒才抽样，也不是已证明的原生回调限速。它会使连续 blend 成为 30Hz 小阶梯；它本身最多增加一个重复周期的等待，不能据此解释用户报告的全部左右手延迟差异。

Playtest blend 使用已反射 `A_ClientHController.EventDragBody(double Axis)`，函数在 performer 当前 blend 上加 Axis/8，再 clamp 到 0..1。速度使用已反射 `U_VR_UI_InGame_Speed.OnSliderValueChanged(float)`，原生滑条把归一化 0..1 转成 .5..2，并更新玩家数据。内部 Change_HSpeed 还走 SaveData_Player；本次不绕过保存或更改原生自动模式。回调元数据来源为本地 PrecompiledScript_Shipping.Cache：EventDragBody 6730544 / OnSliderValueChanged 18193778，isUFunction 均为 1；内部 Change_HSpeed 18195046 不可直接 Lua 调用。

## 修正

- Blend 每个有效的新时间样本都按真实 dt 更新，没有额外 30Hz 门槛，也没有低通滤波等待。
- 速度在初始 context 的第一个有效帧响应。原生速度回调限为至多 30Hz，避免提高玩家数据保存频率；普通回中/死区抖动也保留最近回调时间，其余帧累计带方向的增量。同帧 blend 和速度合并为一次 adapter 调用。
- 反向丢弃旧方向待执行速度增量；回中、按 Grip/Trigger、菜单/身份/模式/追踪变化、时钟倒退或间隔过大均丢弃 pending。松开后不会补一段旧输入。
- 此轮平滑修正保留 .5 阈值和当时默认归一化 .3/s，帧间 dt 仍最多 .1 秒。60/90/120Hz 下 blend 速率相同。后续 v0.6.3 的加速规则见下节。没有复刻 Demo 的每轴事件固定 .01，所以不承诺与某台 Demo 的 FPS 相关速度相同。
- 速度每次写入前仍核对当前唯一 performer；不缓存唯一性来削弱保护。Widget 的 .5 秒发现缓存仍保留。未选中左手的输入及原生映射保持原路径。

回中时丢弃的速度 pending 正常小于一个重复周期的增量；不会在松手后通过补写来凑总量。全程不关闭 Auto speed/Auto blend，也不写角色动画字段或发送 RPC。

## 验证及实机边界

`verify_pose_controls.py` 13 组、`verify_pose_adapter.py` 13 组通过，均执行实际 Lua，测试开始/结束的源码字节一致。覆盖 60/90/120Hz 恒定速率、首帧响应、速度重复预算、反向/释放/暂停不补偿、时钟与 scope 中断，以及原有回调读回和对象所有权保护。

联合 actual-controls + actual-adapter 的 120Hz mock 中，一秒产生 120 次 blend 回调、30 次速度回调；没有访问 Left 组件，速度写前发现新 performer 即拒绝。全局枚举跟随 widget 缓存刷新和速度写入检查，不随每个 blend 帧新增枚举。

这不能证明 UE4SS 实际帧钩子频率、真实 Enhanced Input 消费、原生保存开销或头显流畅度。重新启动后的验证应对比连续左右调姿势与上下调速度，确认松开即停、没有补偿尾巴，再分别检查菜单、握键暂停和左手原生功能。若实际 blend 标量变化但视觉无变化，仍需区分动作 MIN/MAX 资源、自动 blend 和当前角色动画；此次没有人为放大角度或强改 Auto。

## v0.6.3：满杆加快，轻推精细

用户确认 .3/s 仍太慢后，默认满杆速率改为 **1 归一化单位/秒**，约为原来的 3.33 倍。Blend 完整范围 0..1 约一秒；速度滑条完整范围 .5..2 同样约一秒，正常重复节奏可能保留不足一个周期的待执行量，松开时丢弃而不补写。

每轴独立采用 `max(0, (abs(axis) − deadzone) / (1 − deadzone))`，保留符号，幅度超过 1 时夹到 1。默认 .5 死区下，.5 不调整，.6 是 .2/s，.75 是 .5/s，1 是 1/s；Y 负仍增加速度，Y 正减速。这是直接幅度映射，没有滤波、长按蓄力或新增输入等待。它参考 Demo 的连续轴事件结构，未把未知的 Demo 事件实际频率假定成固定 30Hz 或 90Hz。

配置共同速率为 `pose_controls.rate`，可分别提供 `blend_rate` 与 `speed_rate`。例如 `rate=1, blend_rate=1.5, speed_rate=.6` 表示满杆姿势 1.5/s、速度 .6/s。速率范围为大于 0 且不超过 3；每次实际 native pose_apply 的两个归一化增量仍各不超过 .1。低帧率或高自訂速率触到步长上限时丢弃超量，不在未来补偿。

保留配置的迁移规则：缺少共同 rate 时使用新默认 1；共同 rate **数值恰好为旧默认 .3** 时按 1 解析；其他共同 rate 原值保留。显式 blend_rate/speed_rate 始终优先，包括显式 .3。模块不修改用户配置表或磁盘文件。共同 .3 若是用户有意设定，与旧默认数值无法区分；要明确保留 .3，可设置每轴覆盖为 .3。安装器若做持久迁移，只应改旧共同 rate 恰好为 .3 的字段，保留其余配置。

速度仍在新 context 首次立即响应、保持至多 30Hz 保存回调；姿势每个有效帧更新。Auto speed、Auto blend、菜单/握键/追踪/身份保护和左手原生路径未改变。

本轮 `verify_pose_controls.py` **16/16**、`verify_pose_adapter.py` **14/14** 通过，报告均确认验证期间源码字节未变。新增测试覆盖默认 60/90/120Hz 的 1/s、无等待的幅度映射、旧默认迁移与自订保留、每轴覆盖、.1 回调上限且无超量尾巴，以及新速率经过原反射回调并保持速度重复预算、Left 不访问和 Auto 不改写。仍未进行头显验证。

## 后续边界修复：死区抖动与快速重拨

只读审查的真实 Lua 复现发现：持续 X=.6 时，在 120Hz 下把 Y 交替设为 −.6/−.49，旧实现每次回到死区都会删除最近回调时间，导致一秒 60 次速度回调。两个轴都完整回中再快速重拨，也能绕过相同预算。这是保存频率的具体漏洞，不能归因于设备采样延迟。

普通回中/进入 Y 死区现在只丢弃 pending 与方向，保留最近速度回调时间；短于 33 毫秒的重新拨动不会产生额外保存。菜单/身份/追踪/时钟异常和明确 reset 则丢弃整个状态，不保留旧输入欠账。Blend 的每帧响应与新 context 首次速度响应不变。重复拨动可能要等最近一次回调预算恢复，但松手后的旧增量不会补发。

`verify_pose_controls.py` **17/17** 通过：新增同一 X gesture 的 Y 死区抖动，以及双方完全回中快速重拨，120Hz 一秒均只有 30 次速度回调；断言每次只有本次有效帧的增量而没有丢弃时间补偿，scope reset 后首帧仍立即响应。测试开始/结束源码字节相同；未安装或进行头显测试。
