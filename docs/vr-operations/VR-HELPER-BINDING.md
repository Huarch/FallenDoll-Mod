# v0.5.1／v0.5.2／v0.5.3：Playtest VR 实际入口修复

## 实际故障

2026-10-04 本机用户测试日志包含 `v0.5.0 candidate loaded`，随后进入 `/Game/Core/Map/Room_SingleVRMain`。BetterVR 始终报告 `WAIT: local native VR camera context count=0`，单手、Grip、POV 和触碰模块都没有可用上下文。说明脚本启动成功，但控制对象筛选拒绝了正常 VR 场景。

## 原因与修正

原生 `A_VR_RoomManager.BeginPlay` 创建 VRPawn 后调用 `SetOwner(this)` 和 `SetViewTargetWithBlend(VRPawn)`，没有调用 `Possess(VRPawn)`。所属对象、当前视角和直接操控的 Pawn 是不同关系；控制器的 `GetPawn()` 可指向 PlayerAvatar 等其他对象，VRPawn 的 `IsLocallyControlled()` 也不能证明本地 VR 归属。

旧版错误地在发现、观察以及写入前要求 `pc:GetPawn()==VRPawn`、`VRPawn:GetController()==pc` 或 `VRPawn:IsLocallyControlled()`。普通 VR 菜单备用路径、Grip、舞蹈菜单事务及触碰反馈也有同类条件。

新契约统一检查：

- 原生 VRRoom 控制器类及 VRPawn 类有效；控制器 `IsLocalController()==true`。
- `pc.VRPawn` 就是当前 VRPawn，且 `VRPawn:GetOwner()` 就是该控制器。
- 控制器与 VRPawn 属于同一个有效 World。
- H 管理器、相机、主手组件和舞蹈对象继续保留各自的身份、所属、追踪与状态检查。

缓存失效和写入前均重新核对所属关系。修复不执行 Possess，不把 `GetViewTarget()==VRPawn` 当成所有模式的前提，保留钢管舞的原机位切换。

## 验证与复测

回归模拟改为 VRPawn 不被操控：控制器持有另一个 PlayerAvatar，VRPawn 仍被 Owner／VRPawn 字段双向指向。关键测试将旧的 GetPawn／GetController／IsLocallyControlled 查询设为报错，防止旧假设再次混入；非本地控制器、Owner 改变、VRPawn 字段替换或不同 World 继续拒绝。

这次实际日志确认了旧版加载及等待失败；修复后的绑定和头显操作仍需实际启动确认。重启后日志应从上述 WAIT 进入 BOUND 或明确的单手准备状态，再分别测试 A 菜单、Grip 纯平移、H 场景 Grip＋Trigger、POV 重入、钢管舞菜单及触碰反馈。

原生脚本提取证据和运行日志保留在本机，包中只包含自写代码、说明及离线验证报告。

`IsLocalController` 是已核对本机反射及原生注册的 `/Script/Engine.Controller:IsLocalController`。引擎接口说明见 [Epic Controller 文档](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/GameFramework/AController?application_version=5.5)。

## v0.5.2：实际输入准备的第二个阻塞点

v0.5.1 实机日志在 Room_SingleVRMain 报告 `managers=0; menu_binding=true`，说明普通 VR 所属关系已匹配。随后单手及 Grip 都报告 `FName/FKey constructor unavailable`：代码用 `type(FName)=='function'` 预判构造器，但 UE4SS 的 FName 是可调用的类型对象。

v0.5.2 移除这个类型假设，直接在保护调用中构造并验证返回值的 `ToString()`；保留原 FName 对象用于 FKey／socket 参数，不使用字符串回退。所有五条输入／手部挂接路径同步修正，模拟默认采用具有 `__call` 的类型对象。

## v0.5.3：接口调用与身体入口

v0.5.2 本机日志确认 `BOUND`、POV `ENTER`／`PARTICIPANT CHANGE`／`RESTORE`，主手 Hand／Aim 两组件在进入时共享校准 Scene，退出 `restored=2 skipped=0`。这些实际运行结果证明前两项修复使相机路径前进，不能据此声称输入消费或触碰反馈成功。

实际单手准备失败为 `attempt to call a TrivialObject value (method 'AddMappingContext')`。代码找到 EnhancedInputSubsystemInterface UFunction 后却丢弃它，仍用 subsystem 成员语法调用。v0.5.3 保留并显式调用反射函数，传入实际 subsystem；添加、移除、状态查询及回滚同步修正。回归让成员不可调用，反射函数核对实际接收对象。

触碰错误为 `reflection unavailable: /Script/Angelscript.A_CharacterFemale:GetMainBodyPart`。该 AngelScript 内部 helper 在已核对的本机构建角色类／基类反射表中不存在。v0.5.3 沿原 helper 前两个选择分支读取角色已有 U_AC_Suit 组件的 MainMesh 或角色 BodyParts 首项；不调用内部 GetSuitCom、不猜测备用标签或任选服装 Mesh。动作调用仅在原反射入口有效时尝试，缺少或失败不关闭接触震动。

POV 按键构造改为完整成功后发布缓存，避免首次失败留下缺项，导致退出重进仍不能恢复。上述修复已覆盖对应错误形状的离线模拟，修复后的实际操作需重新启动 VR 验证。

## 后续同类入口审查

继续读取当前脚本的 UFunction 标记发现，`ToggleMenu`、`VR_POV_Enter/Leave/Change`、`GrabEnd`、`IsValidMoveLocation` 以及舞蹈 Push／Pop、Show／Hide 等 helper 都是内部脚本方法；仅在离线 mock 上可直接调用不能证明它们可从 UE4SS 使用。

默认主手路径改用已开放的原生输入回调：菜单及抓取结束由 MainPawn 回调执行，POV 切换／退出由当前 HManager 回调执行，进入由本地 `VR_MainWidget.VR_UI_Camera.OnSwitchViewSelected(0)` 执行。进入前核对同世界唯一的 VRRoom／HManager、本地 UI 字段及控制器归属，避免内部 GetActorOfClass 选中其他对象。回调只用于执行原操作，不模拟键盘输入。Enhanced Input 回调未读取的参数仍按原签名传入默认结构体、两项时间及空 SourceAction。

Grip 的原 8 cm／对象类型 10／Z+100 球形检查通过引擎 `SphereTraceSingleForObjects` 重建，命中取 Location+Normal，未命中用目标位置，最后减去 Z 偏移；保留步长与对象检查。旧的原生 Grab／PawnRotate 补充模式因内部方法未开放而明确拒绝，默认独立主手 Grip 与摇杆转向不依赖它。

本人舞蹈菜单保留原 ToggleMenu 的舞蹈 guard，不通过暂时移除舞者关系来绕过它；以菜单现有字段、主手引用、碰撞和 Timeline 生命周期复现原 Show／Hide，保留原 Update／Finished 回调。舞蹈输入栈通过已注册的 PlayerControllerInputScriptMixinLibrary 暂停／归还原两个组件。衣服页使用原 SetOnSelected_Event 的刷新广播；未开放的 RefreshCharacter 不再调用，舞者即时换装同步仍待确认。
