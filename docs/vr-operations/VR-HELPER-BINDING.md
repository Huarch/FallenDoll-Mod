# v0.5.1／v0.5.2：修复 Playtest VR 对象识别与 FName 兼容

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
