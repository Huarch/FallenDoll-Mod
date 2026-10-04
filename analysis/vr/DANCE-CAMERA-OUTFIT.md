# Playtest native VR：钢管舞视角、菜单与服装绑定

2026-10-03。只读分析，没有运行游戏、头显、安装或修改候选 Mod。本次直接读取 `PrecompiledScript_Shipping.Cache` 并解码所列函数；源 SHA256 `642e4bda92ffd28c3f78b0a9b02917c4136193afc31049da3f52c05dc9c7d4c2`，现有 `source-manifest.json` / `current-script-comparison.json` 已证明它与当前安装一致。源路径：`outputs/playtest-unowned-outfit-20261001/current-install-cache/Pak02/Paralogue/Script/PrecompiledScript_Shipping.Cache`。

原始解码见本目录 `dance-camera-evidence/`；`inspect_dance_camera.py` 为可重现的只读提取脚本。下面的数字为函数名在 cache 的字节偏移；VM 数字为该函数字节码的 dword 下标。菜单动画原始解码还见同目录 `OpenMenuAnimationTimeline__UpdateFunc-17945466.txt`、`OpenMenuAnimationTimeline__FinishedFunc-17944271.txt` 和 `ShowUI-17949746.txt`。

## 已证实的原因

1. **舞蹈开头默认切回玩家 Pawn 视角，与 H 场景第一人称不是同一状态。** `A_DanceManager.OnPlayerJoin @8517275` 对本地玩家保存 `MyDanceSystem`，压入舞蹈输入，然后 VM220–226 将 `VR_ViewIndex=-1` 并执行 `VR_RefreshViewIndex`。后者 `@8523579` 的 VM161–195 对 -1 调用 `GetPlayerPawn(0)` / `SetViewTargetWithBlend`，不调用 `VR_POV_Enter`，也不写 `bInPOV` 或 Scene。因此用户观察到的“舞蹈强制第一人称”应先区分为玩家 Pawn 的默认视角；不能直接套 HManager 的 POV 校准。
2. **仍可切视角是原生设计。** `VR_StepViewIndex @8511049` 将 index 加 1，超过4回 -1；`VR_RefreshViewIndex` 的 0 分支把 `MyDanceSystem` 设为 ViewTarget，其他正数分支调用 `OnChangeCamera`，后者 `@8514921` 调用 `DanceSystem.ChangeCamera(index,false)`。`A_DanceSystem.ChangeCamera @6626279` 操作舞蹈 CineCamera 的附着点和镜头设置。VR 视角循环 -1→0→1→2→3→4→-1，与 H 场景 POV participant index 无关。
3. **菜单被明确禁止。** `A_VR_MainPawn.ToggleMenu @17858122` VM54–101 判断 `room.DanceManager` 和其 `MyDanceSystem` 非空；VM106 的原生调试字符串写明“跳舞中 → 忽略菜单切换”，VM111跳过后续显示菜单分支。只放宽 Mod 的 H-mode/POV gate、重新注入 Thumbstick 或调用 ToggleMenu，仍会被原生函数拒绝。
4. **服装显示 actor 与 UI 绑定 actor不同。** `DanceSystem.CreateCharacter @6629134` VM1/4 调用 HideDancerAvatarBeforeSpawn / ClearCharacter，VM31 SpawnActor、VM49保存新 `Character`。`HideDancerAvatarBeforeSpawn @6628671` 根据 PlayerID找到原Avatar并TryHidePawn。原服装 UI 的 `CustomManager.GetCurrentSuitCom @8447930` 在 `InHMode=false` 分支读 `PlayerAvatar.AC_Suit`；`RefreshAvatar @8456595` 对该 Avatar.ChangeSuit / RefreshAvatarData。因此显示中的舞者是另建 actor，而原始菜单仍合法绑定自己的 Avatar。

## Pawn / controller / HManager 生命周期边界

2026-10-04 修正：`VR_RoomManager.BeginPlay @17879739` 生成原生 VR_MainPawn，保存 `VRPawn`，执行 `VRPawn.SetOwner(this)` / `SetViewTargetWithBlend`，没有 Possess VRPawn。旧分析将所属／视点关系误记为直接操控，导致候选 Mod 的对象筛选无法匹配实际 VR；参见 [修复说明](../../docs/vr-operations/VR-HELPER-BINDING.md)。`VR_BPHudRoom.GetMainWidget @17745814` 直接 GetPlayerController(0)，cast到 VR_RoomManager，然后读取 `VR_MainWidget`；这里 VR_RoomManager 是 controller route。

本次已解码的 DanceManager.OnPlayerJoin / OnWatcherJoin / OnPlayerExit / VR_RefreshViewIndex 没有重新 Possess、DestroyPawn 或销毁 HManager。视角切换只换 PC.ViewTarget，PC.GetPawn 与 ViewTarget 可以不同。不过底层 StartDancePlay / RPC 的 native 实现没有在此 cache 中完整给出，因此不能把“所有舞蹈状态都保留 HManager”当已验证结论。

建议独立菜单上下文使用以下已证实字段，不依赖 HManager：

- 唯一当前 World 的 `/Script/Angelscript.A_VR_RoomManager`；local `pc` 应与此 room controller 一致。
- `room.VRPawn` 为有效 `/Script/Angelscript.A_VR_MainPawn`；要求 `pc:IsLocalController()==true`、`pawn:GetOwner()==pc`、`pc.VRPawn==pawn`、同 World，不要求直接操控 VRPawn。
- `room.VR_MainWidget` 为 `/Script/Angelscript.U_VR_UI_Main`。
- `room.customManager` 为 `/Script/Angelscript.A_VR_CustomManager`，服装对象保持原始 `PlayerAvatar`。
- `room.DanceManager` 为 `/Script/Angelscript.A_VR_DanceManager`（继承 A_DanceManager）；舞蹈状态读 `.MyDanceSystem`，显示 actor 读 `.MyDanceSystem.Character`。
- H first-person 校准继续使用独立 HManager binding / bInPOV。舞蹈状态不冒充 bInPOV，不改变 Scene/HMD origin。若菜单交互采用临时玩家 Pawn 视角，应单独保存原 ViewTarget，并只在 ViewTarget 仍为本 Mod 写入的 Pawn、相同 World/会话时恢复。

## 可绕过菜单拒绝而保留舞蹈动作的入口

原生 `A_VR_Actor_MainMenu.ShowUI(bool right) @17949746` 没有舞蹈 gate：设置 bVisible / active-hand，显示菜单 actor，打开 Widget collision，SetMotionControllerReference，然后 Play 菜单动画。`HiddenUI @17937964` 用原生反向关闭动画。可以在严格验证当前本地菜单绑定后直接调用这两条 UI 路径，而不伪造或暂时清空 DanceManager.MyDanceSystem。

显示后重用 `room.VR_MainWidget:ReassertCurrentPage()` 与 `room.customManager:RefreshTable(...)` 对应原生衣服页面数据刷新。`VR_CustomManager.ShowUI @18028759` 的 override 只有 RET，不能把它当真正打开菜单 API。

主菜单服装页是 `MenuIndex=2`，`SetOnSelected_Event @18084154` 进入该页时广播 `VR_UI_CustomMenuWidget.EventClickCustomButton(CurrentButtonType)`。`VREvent_Interactive_SetOperateDisabled_Event @18086416` 在 disabled=true 时隐藏 ChangeRole / SelectCard，若原页0/1则保存旧页并强制页2、RefreshUI、补服装事件；其调试字符串直接写明“强制切服装页”。因此 **打开衣服菜单无需解除舞蹈操作禁用**。不要设置 pawn.bOperateDisabled=false 或广播 disabled=false；那会解除原角色/卡片限制及恢复原页面。

`DanceManager.ShowUI @8522474` 另会向 VR HUD 广播 `VR_Event_Set_Widget` 来显示舞蹈 UI。直接展开主菜单还应复查真正绑定的 UserWidget 是 room.VR_MainWidget，以及页切换动画结束/关闭 collision，不能仅把某个 Widget 的 visibility改为可见。

### 菜单相机来源与交互组件附着的精确区别

`A_VR_Actor_MainMenu.OpenMenuAnimationTimeline__UpdateFunc @17945466` 的 VM36 为 `GetPlayerCameraManager(0)`，返回对象保存为 var12。VM49 的 GetActorForwardVector、VM75 的 GetCameraLocation 和 VM162 的 GetCameraRotation 均以该 var12 为 receiver。VM92 的 double 常量是80，VM97/103 构造 `camera location + camera-manager forward * 80cm`，VM115 对 Widget.SetWorldLocation；VM151/162/179–208 计算朝向并写 Widget.SetWorldRotation。这里不是 MainPawn.Camera，也不是 DanceManager.ShowUI。当前 cache 的17941383附近是 MousePress的前导数据，不是上述 Update 函数入口。

`SetMotionControllerReference @17947080` 却不从持有 Pawn 取手柄：VM5 GetPlayerController(0)，VM13 GetViewTarget，VM32 在 **当前 ViewTarget** 上 GetComponentsByClass(MotionControllerComponent)。VM40–89 的零组件分支打印“未找到 MotionController，菜单交互将失效”，并跳过引用更新，没有 GetPawn fallback；VM91–173 按 active hand / GetMotionSource 匹配后写 MotionControllerAimRef。舞蹈外部视角若是无 MC 的 DanceSystem，直接 ShowUI 因而可能保留旧引用或失去交互。该问题与菜单动画位置读实际相机并不矛盾。

`OpenMenuAnimationTimeline__FinishedFunc @17944271` 的 VM91–96 只在 Direction==1 时执行关闭分支。HiddenUI @17937964 VM19–26 明确设置 Direction=1 后 Reverse；ShowUI @17949746 VM65–72 设置 Direction=0 后 Play。Finished 的 VM103 GetWidgetInteractionComponent(bActiveMenuHandRight) 返回 var32（getter @17937747 读取 WidgetInteractionRefRight/Left）；VM139 读取 MotionControllerAimRef，VM141 压入 **var32 receiver**，VM142 AttachToComponent 将该 WidgetInteractionComponent 附回 MotionControllerAimRef、NAME_None。随后 VM149 隐藏菜单 Actor，VM163 将 Widget collision 设为0。不是菜单 Actor 或 Widget 在打开动画末尾挂到手柄，打开 Direction==0 时该附着分支不会运行。

因此临时将 PC.ViewTarget 切回经验证的本地 VRPawn，再调用 ShowUI，是为让原生手柄引用查找和可见追踪视角一致的设计选择；不能描述为修复“菜单依据 MainPawn.Camera 定位”。保持 Pawn 视角直到关闭动画/碰撞结束后再作 ViewTarget 比较恢复，可避免关闭期间的实际相机跳变与交互引用更新次序冲突。具体时序与射线效果仍需头显验证。

## 本地舞者身份与一次服装刷新

仅 `.MyDanceSystem` 存在不足以证明本地玩家在跳舞；Watcher 路径也保存它。

可信 native 本地 ID 源：`GetLocalPlayerId @4891342` 完整25 dwords：GetGameInstanceSubsystem(UPlayerClientInstance)→`GetPlayerId()`，subsystem不可用返回0。缓存只给出原生类型 `UPlayerClientInstance`，没有保留其 `/Script/<native-module>.PlayerClientInstance` 路径；不得猜模块名。

实现可在低频绑定/首次菜单操作时 `FindAllOf('PlayerClientInstance')`，只接受唯一 `GetOuter()==local pawn:GetGameInstance()` 的 subsystem，验证实际 native class 与 GetPlayerId 反射契约（由实际 GetClass().GetFullName 取路径），再读整数 ID。无法验证时跳过额外舞者刷新；仍可使用标准服装 UI。

关闭菜单时若需要补刷现有舞者，至少要求：

1. 当前 local-ID >0，且恰等 `room.DanceManager.MyDanceSystem.PlayerID`；system和Character均有效且同 World。
2. 菜单会话开始/关闭的 room、Pawn、DanceManager、MyDanceSystem、Character identity均一致。Watcher、换舞台、actor重建、地图切换均跳过。
3. `RefreshCharacter` 反射 UFunction 存在；只在确认一次关闭后调用，不逐帧刷、不更换 customManager.PlayerAvatar。

`A_DanceSystem.RefreshCharacter @6638053` 完整164 dwords已解码，直接调用列表为：GetGameState / GetCurrentFemale(PlayerID) / GetPlayerRoles(PlayerID)、Character.ChangeSuit、RefreshCustomizationParts、GetSuitCom、RefreshDressState、SuitCom.RefreshSpecialDressState 与 RefreshClothCustomData，以及局部数据构造/析构。**函数体没有 CreateCharacter / ClearCharacter / PlayDance / 动画切换、ChangeCamera / SetViewTarget / Pawn / Scene 写入。** 它是现有 Character 的衣服/自定义/脱衣状态刷新路线。

该函数读取原生 GameState 角色数据。UI请求与服务器/角色快照异步时，立即关闭可能仍读到旧衣服；候选不能把一次mock调用成功当“服装已同步”。换另一角色还可能需要 native Character 重新生成，不应承诺其舞蹈连续性；保持动作的改善先支持当前角色的服装页面及服装补刷。

## 未验证及实施边界

- 脚本外 native ChangeSuit 的 mesh/物理更新副作用、角色切换、后台延迟与最终穿衣效果，仍需当前游戏 A/B观察。
- VR_ViewIndex=-1由原生 VRPawn 摄像机出图；index0–4可由DanceSystem CineCamera出图。菜单动画按实际 PlayerCameraManager定位，但手柄引用查找使用当前 ViewTarget，眼睛与原VRPawn手柄坐标也不一定同一origin。在这些视角里菜单/射线是否对齐必须头显验证。临时 Pawn 菜单视角与 H POV校准/手柄重挂是独立状态；不要重置舞蹈动作或 Camera、伪造 bInPOV。
- 可以保留舞蹈camera/action，只恢复原生UI入口；需要把“能展开菜单”“当前服装页可点击”“服装实际同步到舞者”分别验证。
