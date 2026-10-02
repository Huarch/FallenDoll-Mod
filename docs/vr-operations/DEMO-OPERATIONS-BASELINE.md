# Demo VR 操作基准：实际事件、状态与可复查边界

作者：Codex 并行子代理 demo_camera；复核日期：2026-10-03。

本说明只整理现有只读证据，未修改 Mod 运行代码、安装文件，未启动游戏或验证头显。它描述本次导出的 **当前已安装 Demo 资源视图**；安装目录含已有 Mod，不能自动称为完全原版。Demo 与 Playtest、普通桌面 P 第一人称与 VR 一次定位分别处理。

## 阅读证据的方法

本文件的“节点 index”指 compact 中每个函数的语句序号；“入口偏移”指 Blueprint Ubergraph 的执行字节偏移，**不是 Playtest AngelScript 的 VM dword**。VRController / VRManager 的 `*.offsets.json` 可把节点 index 对回字节偏移；`*.bytecode.json` 保留原始表达式和输入绑定。

- 既有范围说明（本地证据 `analysis/demo/FINDINGS.md:3`）。
- 输入绑定与入口原始证据（本地证据 `analysis/demo/controls-evidence.json:931`）：按下/松开、consume、paused 等字段；物理键来自 DefaultInput.ini（本地证据 `analysis/demo/vr-shortcut/raw/Paralogue/Config/DefaultInput.ini:158`）。配置键名说明静态映射，不能证明某个头显当前实际送出了该事件。
- `vr-shortcut/current-cache-hashes.json`：当前 VRManager 与旧缓存不同，VRController 相同。本次复核使用 analysis/demo 的当前 compact/bytecode，不能套旧 VRManager 节点索引。
- 本说明的 `analysis/demo/controls-evidence.json` 与 compact/bytecode 来自本轮当前安装解析。早先 VR-ANALYSIS.md（本地证据 `analysis/vr/VR-ANALYSIS.md:3`） 的 Demo JSON/readable 来源是9月菜单调查缓存；它可解释机制，但不能单独证明当前资源及绑定。其 Playtest 当前Pak匹配证据与Demo历史来源也须分开判断。

## 设备按键映射

以下为 DefaultInput.ini 行158–194、213–218的当前映射；所有动作左右各有独立命名。并非运行时重新推断设备型号。

| 设备配置 | VR_Grip | VR_Trigger | VR_Menu | VR_Press（快捷轮盘） | VR_HOME |
|---|---|---|---|---|---|
| Vive | Grip_Click | Trigger_Click | Menu_Click | Trackpad_Click | System_Click |
| OculusTouch | Grip_Click | Trigger_Click | 左Y / 右B | Thumbstick_Click | 左Menu / 右System |
| ValveIndex | **左右A_Click** | Trigger_Click | 左右B_Click | Thumbstick_Click | System_Click |
| MixedReality | Grip_Click | Trigger_Click | Trackpad_Click | Thumbstick_Click | 未见这一动作的设备映射 |

因此 Index 的“Demo 握键加扳机”在这份配置里实际是 **同手 A + Trigger**。不能把它直接说成所有设备的物理握柄传感器，也不能把上述静态映射当成候选 Mod 已识别 Index 控制器。

## 视角移动、转向与眼位快捷定位

| 操作 | 已确定的逻辑 | 函数、入口和本地证据 |
|---|---|---|
| 握住左/右 Grip，移动该手 | Grip Pressed 设置共享 HoldGrip=true 和对应 HoldGripL/R=true。Tick 按对应手 current world location 减上帧 loc，乘 **-5**，K2_AddActorWorldTransform 移动整个 VRController；没有菜单可见性 gate，也没有旋转计算。松开对应手清除其手标志。 | Grip输入/释放（本地证据 `analysis/demo/VRController.compact.txt:51`）, Tick移动（本地证据 `analysis/demo/VRController.compact.txt:150`）；L Pressed `InpActEvt_VR_Grip_L…_14` 入口610；R Pressed `_12` 入口710；L Released `_15` 入口5648；R Released `_13` 入口660；ReceiveTick入口2856，移动节点130–136 / 158–164。 |
| 无 Grip，握住 Trigger 旋转手柄 | 在 **!HoldGrip && !WidgetMain.IsVisible()** 下，取手柄 world yaw 减上帧 OldRot，乘 **2**，只把 yaw 增量写 VROrigin.K2_AddRelativeRotation。这是手柄旋转驱动转向，不是头显自身旋转或摇杆 snap turn。R Trigger 持有时先走右手分支；只有右手不持有才走左手分支。 | 转向条件与两手分支（本地证据 `analysis/demo/VRController.compact.txt:160`）；节点137–157；字节3113开始，R条件3265，左手入口3585。Trigger Pressed L `_10` 入口799 / R `_8` 入口989；Released L `_11` 入口760 / R `_9` 入口950。 |
| 先同手 Grip，再按 Trigger | Trigger Pressed 只检查 **对应手** HoldGripL/R；满足时广播 EventGripAndTrigger，并清掉对应 HoldGripL/R，避免该手继续平移。不是“先按任意 Trigger，再按任意 Grip”检测，也没有 hold 定时或组合键自动重复。想再次触发需新的 Trigger Pressed，同时对应 Grip 状态须再次为true。 | 左手组合（本地证据 `analysis/demo/VRController.compact.txt:66`）, 右手组合（本地证据 `analysis/demo/VRController.compact.txt:79`）, 委托绑定（本地证据 `analysis/demo/VRManager.compact.txt:225`）, 快捷入口（本地证据 `analysis/demo/VRManager.compact.txt:821`）；VRManager.BindEvent 节点222–223，GripAndTrigger入口24727→节点779 jump24712→EventPOV。 |
| 组合键 / 主菜单 POV 按钮到角色眼位 | VRManager.EventPOV入口21560。先检查 CurrentTarget.IsVisible?；取 BodyParts[0].CameraSocket world transform，把 Controller.DefaultSceneRoot world location 放到 socket，ResetOrientationAndPosition(0,2)，VROrigin relative rotation 只取 socket yaw、roll/pitch=0。之后保留真实 HMD 移动和转头；本函数没有持续绑定 head、旧位置快照或 POV enter/leave 状态机。再触发是重新定位，不是一键退出。 | EventPOV完整节点（本地证据 `analysis/demo/VRManager.compact.txt:678`）；节点675–689；菜单 MenuVR.EventPOV→同函数的绑定节点261–262。 |

**眼位路径还有一项必须保留的副作用边界：** EventPOV先压入字节22329的后续分支，节点690–694 cast MaleB并调用 `MaleB.ShowHead(!MaleB.POVMesh.bHiddenInGame)`。当前证据能确定调用及参数，不能从本目录未解码的 ShowHead 函数体断言最终 visibility 如何变化。因此不能把整个 EventPOV说成“仅改坐标的无副作用recenter”。同样，`EventHoldGripAndPressTrigger__DelegateSignature` 只有委托声明，在本次 Controller/Manager 图中未见发送/绑定实现，不作为另一种快捷键依据。

## 菜单循环与射线点击

左右 `VR_Menu` Pressed 分别走 `InpActEvt_VR_Menu_L…_7`（入口1140）或 `…R…_6`（1205），先 `OpenMenu(-1)`，再只对 **发出按键的那只手** `LeftController/RightController.ChangeType(MenuIndex)`。证据：左右菜单事件（本地证据 `analysis/demo/VRController.compact.txt:89`）。

`OpenMenu`入口6109、节点227–248：参数非-1才直接写 MenuIndex；-1根据当前 MenuIndex循环：

| 当前全局 MenuIndex | 按菜单后的结果 | 可见UI |
|---|---|---|
| 0 | 1 | WidgetMain 主菜单 |
| 1 | 2 | WidgetController 动作控制面板 |
| 2 | 0 | 两个面板均隐藏 |

证据：完整菜单循环（本地证据 `analysis/demo/VRController.compact.txt:250`）。不是一个按钮仅“开/关主菜单”；第二次按进入另一类面板。`ShowWidgetMain/Controller` 都执行 FixMenuRot，并为显示/隐藏设置对应 collision；MainRoot位置对齐 **当前 Camera world location**。Tilt=false时仅camera yaw，Tilt=true时可采用全camera rotation。这里设置的是菜单根，Widget的局部布局距离须另读资产，不能把根在眼位误述成UI平面距离为0。证据：面板可见/碰撞/视点定位（本地证据 `analysis/demo/VRController.compact.txt:272`），FixMenuRot入口7222、节点260–274；Tilt保持yaw（本地证据 `analysis/demo/VRManager.compact.txt:774`）。

每手 `VRMotionController.ChangeType(index)` 只在index>0时显示 Point/PointController、WidgetInteraction.SetActive(true)、启用 bEnableHitTesting。射线启停（本地证据 `analysis/demo/VRMotionController.compact.txt:92`）。`LineTrace` 仅在 PointController visible 时，从 VivePreControllerMesh world transform 向前1000cm进行对象射线，把 hit传给 WidgetInteraction.SetCustomHitResult。自定义射线（本地证据 `analysis/demo/VRMotionController.compact.txt:116`）, hit绑定（本地证据 `analysis/demo/VRMotionController.compact.txt:143`）。左右用户/指针独立：**右 VirtualUserIndex/PointerIndex=1，左=2**，见 左右索引（本地证据 `analysis/demo/VRMotionController.compact.txt:154`）。

Trigger Pressed/Released 同时承担 pointer LeftMouseButton 的 PressPointerKey / ReleasePointerKey，允许拖动式UI交互：按下/松开指针（本地证据 `analysis/demo/VRMotionController.compact.txt:18`）。左 Pressed `_2`入口10、Released `_3`入口463；右 Pressed `_0`入口305、Released `_1`入口210。Controller 与 MotionController 的 Trigger绑定均 consume=false，因此逻辑上允许同一按键进入两类接收者；不能默认 Trigger在UI内只调用点击。

三个已确定的冲突边界：

1. 转向只被 **WidgetMain** 可见阻止；MenuIndex2控制面板显示时 WidgetMain隐藏，代码没有同等 gate。因此“任何菜单内 Trigger都禁止转向”不成立。
2. Grip平移及 Grip+Trigger眼位组合都没有菜单 gate。Grip+Trigger和 pointer press 可以同键并行；实际执行顺序/是否点到UI需头显观察，不能据图断言用户体验一定冲突。
3. ChangeType仅更新按菜单的那只手。交替左右手切换全局菜单时，另一手 currentType/射线状态可能仍为旧值；ChangeType本身也没有补发 ReleasePointerKey。关闭菜单的 collision=0不能当作“两个手指针全部松开”的同义词。

## 摇杆、快捷轮盘和动作参数

| 操作 | 已确定逻辑 | 可复查证据 |
|---|---|---|
| 按下左/右摇杆或Vive触摸板 | VR_Press Pressed 设置 HoldThumbstikL/R，并广播 EventSelectQuickBoard(leftBool)。VRManager.EventShowQuickBoard入口10269：若同侧QuickBoard当前隐藏，就显示，按 AnimState==0选择刷新动作列表或动作状态；若已显示，就 GetSelectData→SelectPoseState→隐藏。**第二次按下确认，不是松开摇杆确认。** Released只把对应HoldThumbstik=false；此三图中没有据该变量作释放提交。 | 左右Press/Release（本地证据 `analysis/demo/VRController.compact.txt:95`）, 打开/提交轮盘（本地证据 `analysis/demo/VRManager.compact.txt:331`）；L Pressed入口1309、Released1270；R Pressed1407、Released1368；Controller.EventSelectQuickBoard委托绑定Manager节点230–231。 |
| 轮盘显示时摇杆选格 | 每帧读取同侧X/Y；**两轴绝对值都小于0.2**才选-1（方形死区，不是半径0.2）。其余用atan2、30°扇区、ceil与倒序索引计算。左右偏角不同：右加270°，左加180°，不能直接使用同一角度表。公式目标为12格布局；角度边界/无效index的UI容错仍需Menu_VR_QuickPanel验证。 | 右轮盘选格（本地证据 `analysis/demo/VRManager.compact.txt:276`）, 左轮盘选格（本地证据 `analysis/demo/VRManager.compact.txt:307`）；ReceiveTick入口9398，节点273–327。 |
| 任一轮盘可见时 | 四个轴事件路径都检测 **QuickBoard_L OR QuickBoard_R可见**，跳过ThumbstickCheck，避免动作参数和轮盘选格并发；这是“任一侧可见抑制两侧参数”。 | 双轮盘gate（本地证据 `analysis/demo/VRManager.compact.txt:479`）；节点476–503；四个 InpAxisEvt入口24774、24779、24784、24789转这些gate。 |
| 轮盘都隐藏时拨摇杆 | ThumbstickCheck轮询左右四轴；阈值<=-0.5 / >=+0.5。X负发Way0→AnimBlend-0.01，X正Way1→AnimBlend+0.01，blend clamp0–1；Y负Way2→AnimSpeed+0.01，Y正Way3→AnimSpeed-0.01。只在GetCurrentAnimState()==4时执行。不是移动、传送或摇杆转向。 | 轴阈值（本地证据 `analysis/demo/VRManager.compact.txt:2135`）, Way参数对应（本地证据 `analysis/demo/VRManager.compact.txt:387`）；EventThumbsticks入口11968；Way0到字节12479（节点404），Way1到12322（400），Way2到12280（398），Way3到12238（396）。 |

还有旧式 Generic key兼容入口：`MotionController_Left/Right_Thumbstick` Pressed/Released，以及 `MotionController_Left/Right_FaceButton1`。FaceButton1 的快捷轮盘路径显式要求 `GetHMDDeviceName()!=SteamVR`；不能把这些Generic键直接命名为所有设备的A键。证据：Generic兼容与SteamVR gate（本地证据 `analysis/demo/VRController.compact.txt:224`）及 controls-evidence.json输入绑定。

动作参数调节不是一次拨动严格0.01的已验证交互节奏：四个轴回调均调用**整套**ThumbstickCheck，没有edge/repeat计时门控；JSON的InputAxisDelegateBinding_0也确有四个具名函数绑定。若运行时在一帧分发多个轴回调，就可能多次调节。这里确定调用结构，实际频率/手感需输入日志。轮盘的额外Generic与VR_Press入口是否在同设备同时触发，同样尚未实机确认。

## 动作停止 / 返回 与观察机位恢复

**动作返回路径：** 控制面板 `MenuController.EventSelectState`→Manager.EventSelectState（入口22569），或轮盘 GetSelectData→SelectPoseState。`RefreshPoseState`为多种当前动作状态构造 ID=-1、Name=Back 的选项（例如节点35–38、210–213、329–332、444–447），并刷新左右轮盘。`SelectPoseState` 按负ID / 字符串state路由，Back switch目标字节1924；该函数的返回普通状态路径请求 `AnimManager.PlayAnim(0,0,CurrentGroup,false,false)`，刷新动作列表并 SetCameraPosition。证据：Back动作项（本地证据 `analysis/demo/VRManager.compact.txt:639`）, 动作选择与返回（本地证据 `analysis/demo/VRManager.compact.txt:992`）；该函数节点31–32 / 62–66。它是动作状态返回，不是把一个持续“第一人称模式”置false。没有在这三类中找到专用物理“停止舞蹈”按键，不能把该Demo H动作返回跨用为Playtest舞蹈退出。

**观察机位恢复路径：** 菜单 `MenuVR.EventResetCamera`在Manager.BindEvent节点245–246绑定 EventResetCamera，入口11953直接调用 SetCameraPosition。注意 `VRManager.ResetCamera`同名函数本体只有Return，是空函数；应追EventResetCamera，不按名字猜实现。保存/恢复菜单委托（本地证据 `analysis/demo/VRManager.compact.txt:248`）, ResetCamera空函数（本地证据 `analysis/demo/VRManager.compact.txt:2131`）, 实际恢复（本地证据 `analysis/demo/VRManager.compact.txt:2258`）。

`SaveCamPos`保存 Controller actor位置的X/Y，**Z固定150**，另保存VROrigin.RelativeRotation，按当前AnimID+CurrentGroup写入 `Saved/VRCamPos.config`。`LoadCamPos`加载此文件；`GetCameraPosition`按同AnimID+CurrentGroup查找，未匹配时返回零Loc。`SetCameraPosition`仅在Loc非零时：Root.SetWorldLocation(savedLoc)→ResetOrientationAndPosition(0,2)→EventDelaySetCamRot(savedRot)。后者入口24387经过0.5秒Delay，再归零Root relative rotation、写VROrigin rotation、Tilt=false、FixMenuRot和MenuVR.ResetTilt。保存的具体数据（本地证据 `analysis/demo/VRManager.compact.txt:2183`）, 延迟恢复与Tilt重置（本地证据 `analysis/demo/VRManager.compact.txt:84`）, 恢复延迟（本地证据 `analysis/demo/VRManager.compact.txt:772`）。

所以菜单“恢复相机”恢复的是**该动作/组保存的机位**，不是进入眼位前的瞬时位置，也不保证无保存项时有动作。眼位后可直接Grip拖离；组合键本身没有OldPawnTransform或退出快照。

## 双手、释放与暂停的完整边界

- 左右 HoldGripL/R分别管理移动，但共享 HoldGrip不是OR：任一Grip Release会直接把HoldGrip=false，而另一手HoldGripL/R可能仍true。此时转向总gate和实际一侧拖动状态可能不一致。Grip+Trigger清对应手HoldGripL/R，却**不清共享HoldGrip，也不清HoldTriggerL/R**；通常需要正常Grip Release才能解除共享转向抑制。确定语句见Controller节点28–64、197–200，不应把这套Demo状态机原样搬进新Mod。
- 两手Grip平移分支由Tick执行流分别调度；这里没有专门两手缩放/双手旋转或互斥GrabOwner。两手Trigger转向则右手分支优先，右分支执行后直接PopExecutionFlow，不累加左手转向。同手Grip/Trigger的先后顺序和新的Pressed边沿是组合触发条件。
- Trigger输入在VRController中 `bExecuteWhenPaused=true`，Pressed若IsGamePaused即SetGamePaused(false)、ShowErrorHUD(false)；VRMotionController的pointer Press/Release却 `bExecuteWhenPaused=false`。Grip/Menu/Press绑定也不在paused执行。暂停过程丢了某次Release是否导致旧Hold或pointer状态，要实机日志验证；图中没有统一“暂停/失追踪清全部手输入”的函数。
- VR_HOME左右System/Menu配置入口1766/1466都jump83，在Controller节点6–8切换IsGamePaused状态。但它们输入绑定executeWhenPaused=false；不能承诺HOME在暂停后还能原路解暂停。Trigger提供明确恢复路径。MotionController Tick检测tracking状态变化→EventOnTracking，Controller.OnVRTracking(false)显示错误HUD并延迟0.1秒到SetGamePaused(true)。这些路径是暂停/追踪恢复，**不是动作停止或返回机位**。
- Keyboard Escape在VRController入口7273 jump6061，执行QuitGame；不是通用VR“退出POV/停止动作”快捷键。证据：HOME暂停函数及状态（本地证据 `analysis/demo/VRController.compact.txt:29`）, 失追踪/错误HUD（本地证据 `analysis/demo/VRController.compact.txt:301`）, Escape退出游戏（本地证据 `analysis/demo/VRController.compact.txt:246`）, tracking状态事件（本地证据 `analysis/demo/VRMotionController.compact.txt:40`）。

## 可借鉴设计与不能直接继承的部分

可以借鉴：把视角拖动、手柄转向、当前视野中的菜单、快捷动作轮盘分成明确入口；用同手组合直接到目标眼位；UI点击保持Press/Release成对；轮盘可见时抑制参数调节。以上是从代码推导的设计用途，**不是已经测得的舒适度或可靠性**。

不能原样继承：共享Grip两手释放缺陷、仅WidgetMain阻转向、两手菜单射线更新不对称、组合键与UI pointer并发、无持续目标跟随/无瞬时退出快照、按保存动作机位且固定Z的恢复。Playtest的持续POV、舞蹈ViewTarget和新输入组件具有不同生命周期，必须逐项对照，不能用Demo一次定位替代所有状态。

## 本次复核文件指纹

以下指纹用于复查所读证据，不是新安装校验或实机结果：

- `VRController.compact.txt` SHA256 `1b463b22ed9f1ebb82789f21d37f394480c857058666bb1062a70156917110fb`。
- `VRManager.compact.txt` SHA256 `b07a9e8c7dfab35a8ae215faddff7e85177a149febc5c79aefe6d33b999bbeef`。
- `VRMotionController.compact.txt` SHA256 `0d6ebee578d7bcdec5391e301da3199ff92686f179ccbd3cda625cb892f3350d`。
- `controls-evidence.json` SHA256 `3a27d06d799ecca7dcddf9bcee3a3821b9b46361471ad7bead302ba753350d17`。
