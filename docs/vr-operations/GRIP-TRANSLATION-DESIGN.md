# v0.3.0：Grip 平移与摇杆转向

2026-10-04 v0.5.3 修正：本文下方的 `IsValidMoveLocation` 是内部脚本 helper，不能从当前 UE4SS 直接调用。默认 Grip 现用已反射的引擎 SphereTraceSingleForObjects，保持半径 8 cm、对象类型 10、Z+100、命中 Location+Normal／未命中目标位置的原规则。输入 Add／Remove／HasMappingContext 同步改显式接口 UFunction 调用。原辅助 Grab／PawnRotate 补充模式不支持，默认独立主手移动与 POV 摇杆转向保留。

v0.4.0 当前更新见 [单手 Demo 控制设计](SINGLEHAND-DEMO-CONTROLS.md)：主手 Grip／Trigger／A 已统一消费映射；只等待主手释放，只校验主手 Hand＋Aim。下文保留 v0.3.0 的双手基线。

范围是当前校验构建的 Playtest 原生单人 VR、Quest/Oculus Touch。Demo 的实用分工作为参考，Demo 的全局双手状态等缺陷不照搬。游戏和头显测试尚未完成。

## 原因与改法

原 `GrabStart` 用射线落点的世界 Z 判断类型：Z≥10 平移，Z<10 绕中心旋转。类型在握住时锁定；低落点时抬高手柄仍属于旋转拖动，手腕方向变化便写入 Pawn 角度。这个判断与用户调高度的意图无关。原生两手 End 都可清除全局 GrabIndex，另一只手松开也可能打断拖动。

新模块不调用 `GrabStart`、`Grabing`、`GrabEnd` 或 `PawnRotate`。它使用独立状态拥有第一只按下的手；第二只手不能接管或结束它。仅计算 MotionController 的 RelativeLocation 差，以其父级的旋转和缩放转到世界方向，再按原 MoveSpeed 增益移动 Pawn。忽略手柄旋转和射线落点。

手柄世界位置包含 Pawn 自身的移动，直接用它作下一帧输入可能形成反馈；这里使用追踪局部位置避免该反馈。移动前检查 Pawn 和追踪父级是否符合上一次写入预期。外部传送、重居中、父级偏移或旋转变化会结束拖动，等待双 Grip 松开。

## 输入与生命周期

单独创建瞬态 Enhanced Input context，只有左右 Touch Grip_Axis 两项，Axis1D、bConsumeInput=true、无额外触发阈值。优先级 20000，不映射 Trigger、摇杆、X/A/Y/B，不删改游戏原 context。注册和读回一次，在同一 World/PC/Pawn 生命周期内跨菜单与 free/POV 保持。失效或替换时移除自己的实例，不接管旧 Pawn 抓取状态。

原 Grip 动作同时更新 LowerClench，因此新消费映射准备好后按 raw Grip 更新这两个握拳显示字段。UpperClench 与 Trigger 完全保留。

HasMappingContext 与 action 字段读回只证明准备成功。真实引擎是否屏蔽原 Grip 回调必须用头显验证；若原 GrabIndex 仍出现，新移动暂停，不抢写。旧 Grip＋Trigger 实验 context 与新消费者冲突，实验安装器关闭新 Grip，手动同时启用则新 Grip 拒绝启动。

首次绑定、模式／人物变化、菜单、追踪丢失、外部位置变化后必须双 Grip 释放才重新武装。首帧只建立手柄基准，不移动。每帧平移最大 25 cm，超界不积累到下一帧。无效向量、未知菜单、本地身份或追踪不满足时不写位置。

## 碰撞与转向

平移保留原 `IsValidMoveLocation(OldLocation, NewLocation, Out_Location)` 路径：查询位置加 Z=100，原函数执行半径 8 cm 的 SphereTrace，输出去掉偏移后再移 Pawn。FVector out 参数传空 Lua table，直接读 X/Y/Z；缺失或超界结果拒绝写入。只改 Pawn 平移，Camera/HMD 姿态不写。

自由 VR 保留原摇杆转向与向前传送。POV 在原 Default 映射确认移除后读右摇杆 X，回中后每次拨动转 30 度；按住／直接换方向不重复。绕当前相机的世界眼位旋转完整 Pawn 变换，补偿位置，使头显眼位不绕 Pawn 中心画弧。菜单打开或 Grip 持握时暂停，并要求摇杆回中。

## 接口依据与实测

[UE4SS UFunction](https://docs.ue4ss.com/dev/lua-api/classes/ufunction.html)、[UE4SS out 参数实现](https://github.com/UE4SS-RE/RE-UE4SS/blob/main/UE4SS/src/LuaType/LuaUObject.cpp)、[维护者的 out 参数说明](https://github.com/UE4SS-RE/RE-UE4SS/issues/920) 支持反射调用与结构体输出处理；[Epic UInputAction](https://dev.epicgames.com/documentation/unreal-engine/API/Plugins/EnhancedInput/UInputAction) 描述优先级输入消费。这些不证明此游戏未绑定事件的瞬态 action 已正确消费输入。[UE-361208](https://issues.unrealengine.com/issue/UE-361208) 是 UE5.7 重复添加 context 重置 action 的依据，本模块保持已添加实例。

离线验证覆盖局部位移无反馈、碰撞输出、双手所有权、释放后重武装、输入构造／失败回滚、菜单和舞蹈回归。实际还需验证低落点 Grip 不旋转、原 GrabIndex 不被触发、手势显示／菜单点击和单次转向的舒适性。未对实际游戏安装、启动或声称已实测。
