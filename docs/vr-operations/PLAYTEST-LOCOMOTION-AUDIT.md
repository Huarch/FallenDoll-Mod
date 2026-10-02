# Playtest VR 自由观察、移动、抓取与动作混合审计

2026-10-03。此轮仅分析原生 Playtest；没有修改 Mod、安装内容或运行游戏。以下“确定”指当前安装资源中可解码的调用/字段/分支；“体验风险”是这些机制可能造成的结果，不等于已经在头显现场复现。已有 Lua mock 只验证 Mod 的接口与隔离，不证明原游戏的事件顺序、摄像头表现或舒适度。

## 证据范围与定位方式

- 当前 AS cache：`D:/zhifu/Desktop/code/MotionBridge-GameMod/outputs/playtest-unowned-outfit-20261001/current-install-cache/Pak02/Paralogue/Script/PrecompiledScript_Shipping.Cache`，SHA256 `642e4bda92ffd28c3f78b0a9b02917c4136193afc31049da3f52c05dc9c7d4c2`。
- 解码工具：同目录任务的 `inspect-cache.py`，对 opcode 215 使用 `Unknown215_LocalPropertyRef/rW_W_DW_ARG/3`。函数名后的十进制数字是 cache 记录位置；`op N` 是函数内部 DWORD 指令位置，二者均不是可直接用于运行时 hook 的 EXE 地址。
- 当前输入资源：本任务 `analysis/vr/current-raw/Pak29/.../Input/IMC_Default、IMC_Menu、IMC_POV`。使用 当前映射摘要（本地证据 `analysis/vr/Playtest-input-current-summary.txt`） 和 完整当前导出（本地证据 `analysis/vr/Playtest-IMC-current.txt`），不把旧提取目录的映射当作当前安装证据。
- 文中属性偏移来自该 cache 的符号标注；用于审计定位，不建议把偏移写死进 Mod。未单独保存的短函数通过同一工具只读解码，并列出记录位置及 op。

## 当前 Quest/Oculus Touch 的输入职责

| 模式 | 物理输入 | 当前原生职责 | 操作一致性问题 |
|---|---|---|---|
| Default | 左/右 Grip Axis | 同一个抓取系统：平移或绕射线落点旋转 | 两手争用共享状态；功能取决于指向的世界高度 |
| Default | 左/右 Trigger Axis | 开始回调依次调用 AvatarMove、HBlendStart；另有手指动画值更新 | 导航移动、角色射线操作与 UI 点击共用 Trigger，保护条件不一致 |
| Default | 左/右摇杆二维轴 | 同一套四方向离散派发；上=传送瞄准/释放传送，左右=PawnRotate，预览状态有其他分支 | 并非左杆自由平移、右杆独立转向；两手职责接近 |
| Default | X/A | 原生 ToggleMenu | 进入 POV 后同键变成切换视点 |
| Menu | 左/右 Trigger Axis | UI 点击/释放 | 上下文优先级 1；是否完全消费低优先级 Trigger 仍须现场检查 |
| POV | X/A，Y/B | 切换参与者，退出 POV | 原 Default 被移除；Grip、Trigger 和菜单入口没有替代映射 |
| POV | 左/右摇杆 X/Y | 资源中存在 8 个轴 action、共 16 条跨控制器映射 | 当前 SetupPOVInputBindings 只绑定 4 个 Change/Close action，未绑定这些轴 |

Default/Menu/POV 总映射数分别为 40/8/32，Touch 条数为 10/2/8。Quest Grip 两条映射各有 DeadZone modifier，`LowerThreshold=0.5`、`UpperThreshold=0.9`，见完整当前导出 547–574 行。原始 Grip 轴与经 modifier 处理的 ActionValue 不可直接等同；未检查 InputAction 自身的阈值/Trigger 定义前，不能断言原 Started 的准确物理力度。当前候选 Mod 的 raw Grip 0.8/0.25 滞回与原路响应不同，是待对齐项。

## 抓取不是单纯“按住 Grip 拖世界”

`A_VR_MainPawn.GrabStart(Type)`，记录 **17817447**：`GrabIndex@0x688 > 0` 立即返回；否则先保存 Type。Type=1 指向 `L_MC_Hand@0x358` 和 `LeftDrawEndPos@0x4b0`，Type=2 指向 `R_MC_Hand@0x368` 和 `RightDrawEndPos@0x4e0`。随后比较射线终点的 **世界 Z 与 10 cm**：Z≥10 选 `GrabType@0x68c=1` 平移，Z<10 选 2 旋转，并把射线终点存为 `CenterPosition@0x450`。见 GrabStart（本地证据 `analysis/vr/GrabStart-17817447.txt:3`），op 66–103；10.0 的 double 常数位于文件 41 行。

这不是手相对头显的高度，也不是“Grip 强按/轻按”区分。`DrawHandRay` **17806221** 从 Aim 的 world location/forward 构造射线，用 hit.Location 或未命中的 world 终点更新 Left/RightDrawEndPos（op 84、492、500）。因此相同握键、相似手姿，在指向地面/高台/墙或不同世界高度的场景里可能选择不同功能。模式只在开始抓取时选择，后续移动不会根据高度重新切换。证据见 DrawHandRay（本地证据 `analysis/vr/DrawHandRay-17806221.txt:302`）。

`Grabing(Type)` **17815081** 只接受 Type==GrabIndex；`GetGrabLocation` **17813792** / `GetGrabRotation` **17814157** 读取已选 motion controller 的 world location/rotation，无 controller 时返回 zero。平移以每次 controller world 位移乘约 `-4*Lerp(0.5,1.5,MoveSpeed@0x648)` 更新 Pawn location；旋转用 controller 的 normalized yaw 差乘同一速度系数，围绕开始时的射线 CenterPosition 绕世界 UpVector 转动，并同步更新 Pawn yaw。两种操作都先在 Pawn location+世界 Z 100 的检测位置运行碰撞修正，再减去该 100 cm 偏移写回。见 Grabing（本地证据 `analysis/vr/Grabing-17815081.txt:25`），op 31–135、147–299。具体倍率的舒适度和边界效果待头显测量。

**双手共享状态存在确定的结束路径不对称。** 第二手开始时若另一手已经抓取，只会返回；但是左结束回调 **17774480** 与右结束回调 **17775658** 都直接调用无参数 `GrabEnd()`，没有核对释放的是 GrabIndex 所属手。左结束（本地证据 `analysis/vr/InpActEvt_IA_Move_Grab_Left_K2Node_EnhancedInputActionEvent_5-17774480.txt:4`）、右结束（本地证据 `analysis/vr/InpActEvt_IA_Move_Grab_Right_K2Node_EnhancedInputActionEvent_2-17775658.txt:4`）。`GrabEnd` **17814522** 清 GrabIndex/GrabType、GrabMotionController、位置和旋转。因此若左手先抓、右手之后按下再触发结束，结束回调可以清掉左手抓取；左手仍保持握住时是否立即重新 Started，取决于 Enhanced Input 事件，不能以静态代码宣称实机已发生。应专门测试两手交换和不同释放顺序。

原 `GrabStart/Grabing` 完整解码里没有菜单可见、Widget hover、bOperateDisabled、bInPOV 或 IsTracked gate。Default 中菜单只额外映射 Trigger，不映射 Grip，所以“菜单开着仍按 Grip 改变视点”是原函数允许的路径；实际输入栈是否阻止它需观察。把自由视点恢复到 POV 时不能仅恢复整个 Default，否则会同时带回其他操作。

## 碰撞移动、导航移动与传送是三套不同路径

**抓取的 IsValidMoveLocation 不是 NavMesh 约束。** `IsValidMoveLocation` **17838399** 以半径 **8 cm** 做 `SphereTraceSingleForObjects(OldLocation,NewLocation,...)`；命中返回 `Hit.Location + Hit.Normal`，否则返回 NewLocation。函数内没有 ProjectPointToNavigation。见 碰撞检测（本地证据 `analysis/vr/IsValidMoveLocation-17838399.txt:41`），op 59–109。之前把这条原路笼统称为“导航约束”不准确，本审计作此修正。它能阻止/修正穿墙，但不等价于限制在可行走地面，也不保证头显真实位置保持在安全空间。

`AvatarMove(xx,WidgetInteraction,Location)` **17788306** 先检查 `GetHoveredWidgetComponent()!=nil`，再检查 `bOperateDisabled@0x5f5`；两者任一为真都返回。随后 ProjectPointToNavigation(Location)，投影成功才向 room HUD 的 `VR_Event_MoveToLocation` 广播 projected location 和一个由成功请求间隔<500 ms计算的布尔值。见 AvatarMove（本地证据 `analysis/vr/AvatarMove-17788306.txt:10`），op 0–127。接收者 `A_VR_RoomManager.VR_Event_MoveToLocation_Event` **17898785** 调当前 room/controller 的 `SimpleMoveToLocation`、`S_SimpleMoveToLocation`、`VR_Move_State`、`S_VR_Move_State`（op 60/65/69/73）；不能把它等同于直接 Camera/Scene 写入。

**菜单保护是悬停保护，不是全局菜单打开保护。** AvatarMove 没有读取主菜单 bVisible。若 Default Trigger 仍可到达且射线未 hover widget，单纯菜单打开并不在该函数里阻止导航请求。另一方面，hover 到任何 WidgetComponent 就会阻止，范围也不局限于主菜单。菜单 context 的实际消费可改变事件能否到达，所以这是保护条件差异，尚非现场双触发证明。

摇杆上方向走另一套 `StartTeleportTrace` **17853655** → `IA_Move_Up_Triggered` **17823919** → `ExecuteTeleportTrace` **17811576** → `IsValidTeleportLocation` **17846863**，最后 `IA_Move_Up_Complete` **17823174** 先 EndTeleportTrace 再 TryTeleport。Canceled 回调 **17779188/17780328** 只结束瞄准、不调用 TryTeleport；这条区分已实现，不应一概认定所有松杆都会传送。有效传送目标使用 ProjectPointToNavigation。上方向在预览模式改走 PreviewRotate，向下也主要用于预览；左右方向派发 PawnRotate。`GetDir` **17813375** 用二维方向的比较分为 1/2/3/4，非连续二维平移；左右摇杆均由各自二维回调 **17778130/17782706** 调相同方向函数。LeftDir@0x690、RightDir@0x694 是独立方向 latch，而 teleport valid flag/落点为共享字段，双手传送须另测。

## 转向和“重置观察位置”的参考空间

`PawnRotate(bLeft)` **17847368** 以 RotateSpeed@0x680 的 MapRangeClamped 结果乘 **3 度**形成每次调用的 yaw 增量，bLeft 取正，否则取负；没有 DeltaSeconds 参数。左右方向 Triggered 函数 **17822520/17822997** 直接调用它。因此这是每个事件固定角度，原 handler 并无自身 snap-latch 或按帧时长缩放；若每帧触发，角速度会依赖触发频率。必须以 72/90/120 Hz 与不同游戏帧率的转角记录验证，不能根据 mock 给出实际角速度。

该转向先读取 Camera 世界位置，旋转 Pawn，再以 Camera relative transform 和新 Pawn transform 的组合计算补偿，平移 Pawn 尝试保持转前头显世界位置。见 PawnRotate（本地证据 `analysis/vr/PawnRotate-17847368.txt:41`），op 41–212。代码使用 Camera 的 relative transform 而非完整 Scene/VROrigin 父链，是否在非 identity 中间层仍正确须单独验证，不能仅因为函数意图“绕 HMD 转”就认定世界位置完全保持。

`ResetCamera` **17850771** 各取一个 A_HPerformer、A_AvatarPawn；HPerformer 存在且 IsPlaying 时选它，否则选 AvatarPawn。这是 GetActorOfClass 选实例，不是显式本地 actor 身份匹配。它把 Pawn yaw 设为目标 ActorYaw−180，保留原 Pawn pitch、roll 置 0；函数没有读取 HMD yaw 用于抵消。因此用户当前头部偏转仍可叠加到“重置后的正面方向”，静态解码支持此参考空间差异。见 ResetCamera（本地证据 `analysis/vr/ResetCamera-17850771.txt:19`），op 31、68–85。

同一 ResetCamera 读取玩家 Pawn **当前世界 Z**，用 `oldPawnZ+100` 作为沿目标 forward 的距离；输出 X/Y 为 `targetActorLocation + targetForward*(oldPawnZ+100)`，最后输出 Z 保持 oldPawnZ。见同文件 110 行、op 185–284。因此世界高度会改变回到目标前方的距离，甚至在 oldPawnZ<−100 时改变符号；是否常见场景真的取到这种 Z 值待测。它不是固定 cm 的观察距离，也不是由 HMD 当前高度计算。此处是独立解码复核，并非实机偏移复现。

## TryTeleport 的高度策略与父链假设

`TryTeleport` **17859615** 先要求 bValidTeleportLocation@0x5f7；随即清该 flag。令 oldZ 为原 Pawn Z、goalZ 为 ProjectedTeleportLocation@0x4c8.Z：仅当 oldZ−goalZ<−100 时采用 goalZ+100，否则仍保留 oldZ。随后以 Camera.RelativeLocation.XY 经 **Pawn actor yaw** 旋转的值从 projected goal XY 中扣除，送给 CorrectTeleportPosition 后写 Pawn actor location；保留 Pawn pitch/yaw、roll置0。见 TryTeleport（本地证据 `analysis/vr/TryTeleport-17859615.txt:70`），op 59–100、120–205。

这是明确可达的原生传送路径，但 Camera relative location 不含完整父链。若 Scene/VROrigin 有非 identity 的平移/旋转，或 POV/其他 Mod 曾改变中间层，减去的 XY 不一定等于真正“Pawn 到 HMD”世界偏移。`CorrectTeleportPosition` **17794200** 并没有补算父链；它是 `VR_Room_Club` 地图专用限高区判定，在指定 XY 矩形内且 Z>300 时钳到 Z=300，其余位置透传。见 地图修正（本地证据 `analysis/vr/CorrectTeleportPosition-17794200.txt:2`），op 0–25、225–291。重居中、父链和目标高度应联合观察；不能先断言完整层级一定错误或可无条件替换原策略。

## Trigger 动作混合与导航/UI gate 不一致

左 Trigger 开始回调 **17768594**、右 **17770310** 都先调用 AvatarMove，再无条件调用 HBlendStart。AvatarMove 返回不会阻止第二个调用；因此其 hover/bOperateDisabled gate 并不自动保护 HBlend。见 Trigger 开始路径（本地证据 `analysis/vr/InpActEvt_IA_Click_Trigger_Left_K2Node_EnhancedInputActionEvent_14-17768594.txt:2`）。

`HBlendStart(MotionController)` **17819280** 以 Aim 的 world location/forward 做约 **1500 cm** LineTraceSingleForObjects，要求命中可 cast 的女性角色；若等于当前 MyHPerformer 的 SecondCharacter 就跳过，否则设置 `bHBlending@0x5f4=true`、`HBlendingMotionControllerAnim@0x348`、`HBlendingPreForward@0x498`。完整函数没有主菜单 bVisible、Widget hover、bOperateDisabled、bInPOV 或有效追踪检查。见 HBlendStart（本地证据 `analysis/vr/HBlendStart-17819280.txt:59`），op 95、242、270–288。射线点击 UI 与操作混合是否实际竞争还取决于 IMC_Menu 消费；此处仅证明函数保护不同。

`HBlending` **17818539** 在 bHBlending 且 controller 非空时，用每次 controller forward.Z 与上次之差乘 **−3**、Clamp 到 **[−0.7,0.7]**，调用 ClientHManager.AdjustHBlend，然后更新 previous forward。MainPawn Tick **17768107** 仅以 bVRReady 为首要 gate，每帧先调用 HBlending，再 TickVR；没有菜单/POV/disabled 状态 gate。见 HBlending（本地证据 `analysis/vr/HBlending-17818539.txt:3`）、Pawn Tick（本地证据 `analysis/vr/Tick_Implementation-17768107.txt:10`）。

混合也为双手共享：左右 Trigger 结束回调 **17769034/17770752** 均直接写 bHBlending=false；没有所属 hand 检查。第二手 Trigger 开始成功可覆盖 HBlendingMotionControllerAnim，另一手结束又能全局停止。与 Grab 一样，代码状态机支持交叉影响；实际事件派发、消费与完成顺序需双手测试。

## POV 切换、停止动作与残留状态边界

`VR_POV_Enter` **17691754** 加 IMC_POV(priority 2)、移除 IMC_Default，设置/隐藏 Pawn 并切参与者；没有显式 GrabEnd、bHBlending=false、EndTeleportTrace 或 clench 清零。`VR_POV_Leave` **17693738** 恢复 old Pawn transform、Scene identity、Pawn/参与者可见，再移除 POV、加 Default(priority 0)；也没有这些显式释放。见 进入（本地证据 `analysis/vr/VR_POV_Enter-17691754.txt:132`）、退出（本地证据 `analysis/vr/VR_POV_Leave-17693738.txt:133`）。

进入 POV 后 L/R Upper/LowerClench 只能依靠 Default 的 Trigger/Grip 回调更新；TickVR **17855437** 继续向这些值插值、驱动手模型，并没有重新采样物理按钮。所以在缺少结束事件时，值会保持此前目标而不是自动归零。bHBlending 即使没有对应 Trigger 输入，仍可由 Pawn Tick 执行。**不能据此宣称一定残留**：RemoveMappingContext 是否产生 Completed/Canceled，以及该事件是否仍送到 Pawn，是待运行验证的关键条件。

原 `StopPlay` **17686482** 已有“仍在 POV 则 VR_POV_Leave”的兜底，然后调用基类 StopPlay、广播 VR_Event_StopPlayH 和 SetOperateDisabled(false)。见 StopPlay（本地证据 `analysis/vr/StopPlay-17686482.txt:12`）。因此不能把“停止动作必定不退 POV”列为新发现。该 wrapper 自身没有 Grab/HBlend/Teleport 状态清理；基类、mapping rebuild 和 input completion 是否完成释放，应记录后再下结论。

当前 `SetupPOVInputBindings` **17695450** 仅 ChangeLeft/Right 与 CloseLeft/Right 四个绑定；资源里的摇杆轴有映射、没有该函数中的 handler 注册。EnhancedInputComp@0x1250 若存在即跳过；Leave 没有 PopInputComponent，仅移除上下文。见 POV 绑定（本地证据 `analysis/vr/SetupPOVInputBindings-17695450.txt:37`）。保留 component 本身不等于 bug，但跨 controller 重用、POV退出后的旧绑定参与度、重复进入的事件次数值得验证。不要在没有证据时修改 bBlockInput 或整栈优先级。

## 按 Demo 实用性参考应优先验证的改进方向

| 改进目标 | Playtest 证据支持的候选 | 验证方法与边界 |
|---|---|---|
| 每个手势职责明确 | 自由视点拖拽与角色导航/动作混合分开；同一 Grip 不由世界 Z 隐式切平移/旋转 | 固定房间、地面/台面/墙和左右手 A/B；保留碰撞，不默认开放穿墙 |
| 双手操作互不误结束 | Grab/HBlend 都建立 owner hand，非 owner 的结束不清共享状态；换手有明确交接 | 左先/右先、第二手按而不成功、先松非 owner、两手同帧松；需 native event 时间顺序 |
| 菜单打开就是 UI 操作范围 | 对自由移动、导航和 HBlend 使用一致菜单/hover gate；UI Trigger 优先处理且 single Trigger 保持原功能 | ray 在 UI 内/外/穿透角色、menu 动画尚未结束、两手点击；不能仅 raw poll Trigger |
| POV保留自由观察 | 仅补菜单和视点 Grip/明确转向 action，不把 Default 的 AvatarMove/HBlend一并放回 | 原Change/Close键不冲突；进入/退出及停止动作检查 mapping、held input release、ray可见 |
| 转向速度可预期 | 若原 Triggered 每帧触发，提供按 DeltaSeconds 的连续转向或明确 snap-latch二选一 | 72/90/120Hz、掉帧、按住杆与轻拨；暂不以固定每帧3度作为通用默认 |
| 重定位与身体高度无关 | ResetCamera 使用明确观察距离，按完整父链得到 HMD世界偏移/朝向，再与目标对齐 | standing/seated、头部已偏转、玩家位于不同楼层；不能修改舞蹈原相机作为POV假设 |
| 模式转换无残留 | 显式、按所属输入清理 Grab/HBlend/Teleport，并等物理释放后再 arm | Grip/Trigger/上杆保持时enter/leave/StopPlay；原 mapping 删除完成事件是否送达先记录 |

以上是分析候选，未在本轮改变已交付 Mod 的输入、阈值、转向、动作混合或相机逻辑。Demo 的具体手柄行为应由 Demo 原版证据单独确认后与此表对照，不把 Demo 的同名方法或旧 Blueprint 行为直接套到 Playtest。

## 补充：用户所说的“Drag 调高度”存在三条不同路径

用户新报告“VR drag 操作（调整高度）经常触发角度旋转”，随后确认实际操作是 **握住 Grip，抬高或降低手柄来移动视角**。因此此次反馈应优先对应前文 GrabStart 的射线世界 Z<10 cm 旋转分支；相机滑块与菜单 Pointer 路径仅作为独立发现保留。具体现场 GrabType 和事件顺序仍需头显日志确认，不把静态机制当成所有意外旋转的已实测归因。

**相机页确有独立滑块，而且高度与俯仰被同一数值直接耦合。** `U_VR_UI_Camera.OnSliderValueChanged(In_Value)` **18110837** 不经过 GrabStart/Grabing。它取一个 A_VR_MainPawn，把滑块 0..1 映射为 −85..+85 度，将该值写为 Pawn actor **Pitch**，保留原 Yaw、Roll（op 26–66）；随后保留 Pawn actor X/Y，把**世界 Z 直接改为 Abs(Pitch)**（op 154–180）。见 完整滑块函数（本地证据 `analysis/vr/xref-OnSliderValueChanged-18110837.txt:17`）及位置写入（本地证据 `analysis/vr/xref-OnSliderValueChanged-18110837.txt:90`）。因此，若用户是拿 Trigger 拖这个滑块，“调高度同时变角度”是该函数本身的明确行为；无需经过 Grip 的世界射线 Z<10 cm 旋转分支，也无需 HBlend 干扰。

| 滑块值 | Pawn pitch | Pawn 世界 Z |
|---|---:|---:|
| 0 | −85° | 85 cm |
| 0.25 | −42.5° | 42.5 cm |
| 0.5 | 0° | 0 cm |
| 0.75 | +42.5° | 42.5 cm |
| 1 | +85° | 85 cm |

这是 Pawn actor 高度，不是相机世界高度或 HMD 相对地面高度；函数也没有加原 Pawn Z、目标地面高度或保存的基准高度。滑块跨过中心时，Z 先下降再上升而 pitch 持续单向改变。父链/HMD 的实际最终视点仍需现场记录，但可以确定这不是独立的纯高度调节实现。

`OnSliderCaptureBegin` **18109655** 设置 `bLockMenu@0x3d0=true`，保存 Menu Widget 相对 Camera 的位置 `RelativeLoc@0x3a8`、旋转 `RelativeRot@0x390`（op 99/124）；ValueChanged 在移动 Pawn 后按新 Camera world transform 重算 Widget world location/rotation（op 240–259），保持菜单随视点变动。见 捕获开始（本地证据 `analysis/vr/xref-OnSliderCaptureBegin-18109655.txt:5`）。`OnSliderCaptureEnd` **18110636** 仅解除 bLockMenu。该 capture 锁并不在这三个函数中设置 bOperateDisabled、Grab owner 或清 bHBlending；是否另有上下文消费保护仍须查实际输入事件，不能仅凭菜单锁推断所有移动/混合都已暂停。

**菜单拖动区域是另一条 Pointer 路径。** `A_VR_Actor_MainMenu.MousePress` **17941455** 发 LeftMouseButton Press 并保存 2D 命中点。`MouseMove` **17940274** 在 HUD `bClickDragRegion@0x490=true`、尚未拖动时，将 2D 命中位移长度 **>30 pixels** 视为拖动：置 `Out_bDrag=true` 与 `bDraging@0x491=true`，先释放 LeftMouseButton，再按下 RightMouseButton（op 73–144）。见 菜单拖动门槛（本地证据 `analysis/vr/MouseMove-17940274.txt:53`）和鼠标键转换（本地证据 `analysis/vr/MouseMove-17940274.txt:83`）。`MouseRelease` **17942153** 根据是否已拖动释放 Right/LeftMouseButton，再清这两个 HUD 标志。这条函数本身没有调用 SetActorRotation、GrabStart 或 HBlendStart；它后续落到哪个具体 UI 控件/拖动接收者，此次有界核查未追完，不能把 Pointer 拖动直接归因为相机旋转。

**Grip 抓取仍是本报告第一节的隐式二选一。** 若用户指的是握键拉动世界，则应记录 GrabStart 当帧的 EndPosL/R 世界 Z 与锁定的 GrabType；若是相机滑块，则应记录滑块值、Pawn pitch/Z，先验证其明确耦合。两者需要不同改进：前者应把平移与旋转改成明确手势，后者应把高度与俯仰拆成独立控制并使用保存的高度基准。此补充仅更新分析文档，没有改运行代码、安装状态或已交付包。
