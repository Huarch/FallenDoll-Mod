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
- 速度首次拨动在第一个有效帧响应。连续保持时原生速度回调仍限为至多 30Hz，避免提高玩家数据保存频率；其余帧累计带方向的增量。同帧 blend 和速度合并为一次 adapter 调用。
- 反向丢弃旧方向待执行速度增量；回中、按 Grip/Trigger、菜单/身份/模式/追踪变化、时钟倒退或间隔过大均丢弃 pending。松开后不会补一段旧输入。
- .5 阈值和默认归一化 .3/s 保留，帧间 dt 仍最多 .1 秒。60/90/120Hz 下 blend 速率相同。没有复刻 Demo 的每轴事件固定 .01，所以不承诺与某台 Demo 的 FPS 相关速度相同。
- 速度每次写入前仍核对当前唯一 performer；不缓存唯一性来削弱保护。Widget 的 .5 秒发现缓存仍保留。未选中左手的输入及原生映射保持原路径。

回中时丢弃的速度 pending 正常小于一个重复周期的增量；不会在松手后通过补写来凑总量。全程不关闭 Auto speed/Auto blend，也不写角色动画字段或发送 RPC。

## 验证及实机边界

`verify_pose_controls.py` 13 组、`verify_pose_adapter.py` 13 组通过，均执行实际 Lua，测试开始/结束的源码字节一致。覆盖 60/90/120Hz 恒定速率、首帧响应、速度重复预算、反向/释放/暂停不补偿、时钟与 scope 中断，以及原有回调读回和对象所有权保护。

联合 actual-controls + actual-adapter 的 120Hz mock 中，一秒产生 120 次 blend 回调、30 次速度回调；没有访问 Left 组件，速度写前发现新 performer 即拒绝。全局枚举跟随 widget 缓存刷新和速度写入检查，不随每个 blend 帧新增枚举。

这不能证明 UE4SS 实际帧钩子频率、真实 Enhanced Input 消费、原生保存开销或头显流畅度。重新启动后的验证应对比连续左右调姿势与上下调速度，确认松开即停、没有补偿尾巴，再分别检查菜单、握键暂停和左手原生功能。若实际 blend 标量变化但视觉无变化，仍需区分动作 MIN/MAX 资源、自动 blend 和当前角色动画；此次没有人为放大角度或强改 Auto。
