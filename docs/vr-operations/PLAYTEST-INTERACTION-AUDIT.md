# Demo 对照下的 Playtest 原生 VR 菜单与互动审计

日期：2026-10-03。此次只增加本报告，未修改 Mod、游戏文件或配置，未启动游戏。对象为当前安装的 Playtest 原生 VR；**按用户确认，VR实际使用范围只有单人**。主结论与改进需求因此只针对本地玩家、舞者、菜单及场景，不推及 Demo、Desktop 或 UEVR。源码中的观看者分支放在附录，不据其存在宣称单人VR实际能进入观看功能。函数偏移是当前 `PrecompiledScript_Shipping.Cache` 的函数名字起始字节位置，VM 是对应解码文件里的 dword 指令位置，不是 EXE 地址。

## 证据与结论等级

当前 Pak02 脚本新提取后 SHA256 `642e4bda92ffd28c3f78b0a9b02917c4136193afc31049da3f52c05dc9c7d4c2` 与分析缓存一致，见 `current-script-comparison.json`。当前 Pak29 的 VR_MainPawn 与 Default/Menu/POV 三个 IMC 共8个 uasset/uexp 均新提取并比对一致，见 `current-asset-comparison.json`。设备键映射见 `Playtest-input-current-summary.txt` / `Playtest-IMC-current.txt`。Demo 对照采用同次调查 `../demo/VRController.compact.txt`、`VRMotionController.compact.txt` 和 `VRManager.compact.txt` 的当前抽取结果。

“代码确认”表示明确字段、分支或映射可见。“条件性风险”表示触发前提和缺失保护可见，尚不能断言实际调度一定触发。“体验待测”表示距离、舒适性、双手可靠性等需要游戏/头显测试。特别不把静态缺少某个回调等同于整个游戏一定没有其他 native 输入路径。

## 主要新发现

| 优先级 | 发现 | 等级 | 直接影响 |
|---|---|---|---|
| 高 | 菜单从 **当前 ViewTarget** 找 MotionController，非本地Pawn固定引用 | 代码确认，实际失效条件待测 | 舞蹈独立相机可显示面板，却找不到菜单使用的手柄引用；临时切回本地VRPawn有实际组件查找依据 |
| 高 | ToggleMenu 的舞蹈 guard 阻止本地舞者普通菜单 | 代码确认 | 单人舞蹈仍无法沿普通呼菜单流程换衣；要保持当前舞蹈而单独打开菜单 |
| 高 | 同一菜单/退出按键在普通房间、H-POV、舞蹈承担不同任务 | 代码确认 | 已学会的“菜单键”进入POV变成换角色/退出POV，进入舞蹈变成换镜头/退出舞蹈 |
| 中 | 隐藏菜单未主动清掉所有按压、拖动及手柄引用 | 代码确认缺少清理；残留症状待测 | 关闭动画期间碰撞仍活跃，丢失Released事件时可留下UI拖动/按压状态 |
| 中 | 两手UI共享HUD拖动状态，但释放没有验证当前拖动归属手 | 代码确认；双手症状待测 | 一只手释放可能影响另一只手仍在操作的拖动状态 |
| 中 | 菜单已打开时另一只手呼菜单会先关闭，不直接转移激活手 | 代码确认 | 换手操作需要关后重开，且中间受关闭动画影响 |
| 中 | GrabStart/Grabing没有菜单可见、UI悬停或OperateDisabled门槛 | 代码确认缺少保护；实际并发待测 | Grip可与UI射线/拖动竞争；把Demo同手Grip+Trigger直接叠加到原Default不安全 |
| 中 | 当前IMC_Menu漏Index左Trigger且重复Vive左Trigger | 代码确认资产异常 | Index左右菜单点击能力不对称；具体运行表现仍需Index测试 |

## Demo 的操作基线

Demo 原生 VR 在同手Grip后按Trigger触发 EventPOV 一次定位，没有Playtest bInPOV状态和单独POV输入上下文。定位后仍能沿原Grip拖视点、呼出菜单。Demo不是同组合进入/退出开关；重复组合主要是重新定位。

Demo `VRController.ExecuteUbergraph` 第227..258条执行菜单0/1/2的关闭/主菜单/控制菜单循环，`FixMenuRot` 对应260..274条：默认取 Camera 的 yaw，Pitch/Roll置零；Tilt开启才采用全旋转。`VRMotionController.ChangeType` 明确把射线显示、WidgetInteraction.SetActive 和 bEnableHitTesting 与当前菜单类型>0关联。两手的 WidgetInteraction 使用不同 VirtualUserIndex/PointerIndex（compact文件155..162行）。这些是有利于理解的模式关联，不证明Demo双手永远不会竞争：DemoGrip拖视点与UI点击也没有得到本次头显重测。

Playtest有房间角色导航、世界射线、H动作混合、独立POV和舞蹈相机。其功能更复杂，但键位语义和模式切换更碎。适合借鉴Demo的“进入视点后继续呼菜单”和清楚的射线激活反馈，不应移植Demo的硬件ResetOrientationAndPosition或无条件移动倍数。

## 菜单距离、朝向与激活手

`OpenMenuAnimationTimeline__UpdateFunc` @17945466：VM36取 GetPlayerCameraManager(0)，VM49取其 GetActorForwardVector，VM75取 GetCameraLocation，VM92常数80cm，VM115给 **WidgetComponent** SetWorldLocation。VM151通过FindLookAtRotation取得Pitch/Yaw，再读取CameraRotation的Roll并取负号构造面板旋转（VM162..208）。因此是当前相机前方80cm、保留俯仰并处理Roll的动画定位，不是仅yaw直立面板。

这与Demo默认yaw直立明显不同。抬头、低头、歪头时菜单可能更斜；80cm固定距离可能造成近距离阅读/指向不便。这是有依据的体验假设，**不能直接叫80cm或俯仰“bug”**。头显测试应分别比较坐姿/站姿、±30°俯仰、歪头、菜单内文字大小和手柄可达性。下一轮设计可提供“直立yaw面板”和距离选项，打开完成后固定世界位置，避免持续随头追逐。

MainMenu `BeginPlay` @17934704 VM8..13明确写WidgetRelativeScale=0.08；Update @17945466 VM5..28把动画In_Value×该scale写三轴WidgetComponent.RelativeScale3D。Finished @17944271根据Widget的PaintSpaceGeometry.GetAbsoluteSize/2计算CursorLocationLimitY/Z。因此面板的世界大小、光标限制和2D拖动阈值分属不同空间；不能拿0.08直接承诺“8cm宽”或只调scale而假设命中/拖动手感不受影响。原DrawSize/窗口内容尺寸、视场与有效hit-test需一起测量。

`ToggleMenu` @17858122 VM142读取bVisible，显示时直接HiddenUI，关闭时才ShowUI(bActiveMenuHandRight)。`ShowUI` @17949746 VM32写激活手、VM57调用SetMotionControllerReference。已打开时按另一只手菜单键会先隐藏，不会同次改激活手。左右Click回调仍分别使用WidgetInteractionRefLeft/Right；**激活手不等于只允许该手点击**，这些回调没有active-hand校验。两手是可以投射输入的结构，可靠性需实测。

### 新确认：当前视角决定手柄组件查找

`SetMotionControllerReference` @17947080（可用已有 `inspect-cache.py SetMotionControllerReference` 只读重现）：

- VM13：`PlayerController0.GetViewTarget()`。
- VM32：对该ViewTarget执行 `GetComponentsByClass(UMotionControllerComponent)`。
- VM36..42：组件数<=0走错误路径，VM47/76打印“菜单交互失效/No WidgetInteractionComponent”，随后返回。
- VM91..110：按bActiveMenuHandRight选择MotionSource名称；VM151..171匹配MotionSource并保存 MotionControllerAimRef。
- 失败路径未先清空旧 MotionControllerAimRef。实际ViewTarget没有组件时，可以既失败又保留上次引用；这是条件性旧引用风险，不能假称已复现。

舞蹈 `VR_RefreshViewIndex` @8523579 的 -1指本地Pawn，0指MyDanceSystem，1..4交由ChangeCamera。独立舞蹈Actor/相机是否真的具备手柄组件须在对象/头显测试确认；当前原查找逻辑确实会依赖它。菜单面板定位仍使用active PlayerCameraManager，**不是“定位在旧MainPawn.Camera所以不可见”**。将本地Pawn作为菜单临时ViewTarget有正确的手柄引用理由；关闭应保留/恢复原舞蹈视角，不能借此退出舞蹈。

## 关闭动画、悬停、按压与双手拖动

`HiddenUI` @17937964 VM10立刻bVisible=false，然后Reverse；`FinishedFunc` @17944271 仅Direction==1关闭完成分支隐藏Actor、Widget.SetCollisionEnabled(0)。关闭开始到结束有“bVisible=false但仍碰撞”的窗口；开菜单则 `ShowUI` 先置bVisible=true、Actor显示与QueryOnly碰撞，再播放动画。

Finished关闭分支 VM103取得当前手的 **WidgetInteractionComponent**，VM142把它AttachToComponent(MotionControllerAimRef)。**不是菜单Actor挂在手上**。不能把两者混淆为菜单整个场景节点错误挂接。

HiddenUI和Finished没有显式 ReleasePointerKey、清bLeftDrag/bRightDrag、清HUD bDraging/bClickDragRegion或清所有hover。左/右Menu Click回调 @17935253/@17936497（Triggered）、@17935669/@17936915（Started）、@17936081/@17937329（释放）直接调用MouseMove/Press/Release，没有bVisible保护。原IMC_Menu/输入组件初始化与打开关闭是不同生命周期；不能只靠bVisible判定已经不会收到UI输入。Widget碰撞、Engine hit-test和Released正常送达可能足以清理实际状态，真实是否残留仍待测。

`MousePress` @17941455 给当前手WidgetInteraction PressPointerKey(LeftMouseButton)，保存2D HitLoc，并写HUD LastClickIndex。`MouseMove` @17940274 当HUD bClickDragRegion=true且该手尚未drag时，检查2D HitLoc差值长度>30，开始拖动；释放LeftMouse并Press RightMouse，同时写HUD bDraging=true。**30是2D Widget坐标单位，不是世界30cm**。UI缩放、距离和手抖是否使阈值太敏感应测量，不能凭数值断言。

`MouseRelease` @17942153 在本手bDrag=true时清其drag和HUD bDraging，在非drag分支清HUD bClickDragRegion，随后更新LastClickIndex。未比较释放手是否就是仍活跃的另一手/当前拖动所有者，HUD状态又是共用字段。因此双手同时按压/拖动存在共享状态竞争机制。改进方向是同手拥有权及按压/释放配对，而不是每帧强清全局hover或鼠标状态。

建议后续状态门槛同时检查bVisible、Widget NoCollision、双手drag与hover/按压释放。关闭动画中再次呼菜单、握住Trigger关闭、换激活手后释放原手、菜单拖动中停舞/传送/换房间是必须覆盖的测试。

## Tracking失效的明确界限

Playtest Pawn `BeginPlay` @17765933 VM0先IsHeadMountedDisplayEnabled，非VR不初始化；VM254..256在初始化结束设bVRReady=true。每帧 `Tick_Implementation` @17768107只检查bVRReady，然后调用HBlending、左右TickVR和按bRayEnabled绘射线。已检查的GrabStart/Grabing/Menu.MousePress/Release及TickVR没有IsTracked/GetTrackingStatus/HasValidTrackingPosition保护；bVRReady是初始化完成，不等于当前仍有有效头显/手柄追踪。Engine MotionController或其他native层可能处理跟踪丢失，不能将脚本缺门槛等同于游戏肯定会持续移动。

Demo `VRMotionController.ReceiveTick`及Ubergraph检查CurrentTrackingStatus和prevState，并广播EventOnTracking；`VRController.OnVRTracking`/ShowErrorHUD与Trigger重新恢复路径显示它有跟踪状态提示/恢复机制。这里可以借鉴明确反馈和释放再武装；是否暂停整个单人场景应由丢追踪恢复测试决定，不只凭Demo源码照搬。新增操作的保护宜区分HMD位置有效、当前手IsTracked、指针按压所有权；丢追踪时暂停新移动/新点击，同时保障已由本系统持有的按压能够安全释放。是否需要原生全局修补，需要失追踪实测与native调度证据。

## Grip、Trigger与物体互动的区别

原 `GrabStart` @17817447 VM0..11只检查已有GrabIndex，再选L/R_MC_Hand；VM66..103按射线终点绝对世界Z>=10cm选择平移，否则选择围绕终点旋转。`Grabing` @17815081 主要检查手索引一致并计算Pawn位移/旋转，平移还走 IsValidMoveLocation。这里的Grab是**移动观看视点/Pawn**，没有本次证据证明它是任意场景物体的拾取功能。

这两个函数未检查菜单bVisible、Widget hover或bOperateDisabled。原Grip回调仍可直接调用GrabStart/Grabing/GrabEnd，单一GrabIndex又不具备两个独立拖动所有者。UI拖动使用Trigger转成右鼠标；原Default Trigger.Started同时有AvatarMove与HBlendStart。`AvatarMove` @17788306会因hoverWidget或bOperateDisabled返回，`HBlendStart` @17819280和`HBlending` @17818539没有同样flag/菜单门槛。IMC优先级与InputAction消费可能改变实际分发，**本轮不把这些并列回调当成已经发生的每次双触发**。

Demo式Grip+Trigger快捷必须协调输入消费与释放，不应只靠每帧轮询组合后再调用POV进入。普通移动、UI点击/拖动、进入POV应具有明确状态；Grip处于UI手势/原拖动时优先结束或避让。对已有互动则保留原导航/碰撞限制。

原场景互动进入走 `VR_Interactive_Start` @17911783：存在InteractiveTrigger才TryStartTrigger；`U_VR_UI_Click.OnStartClicked` @18158689调用进入后对Type=1/2/3/6广播OperateDisabled=true。Pawn监听 @17786598设置flag、封锁互动ClickPoint并收起已开主菜单；主UI监听 @18086416隐藏换角色/选卡入口、保留服装，并在必要时转服装页2。这是活动状态约束，不能为了通用菜单把flag全局清零。

## 本地舞者、退出与服装保持

`OnPlayerJoin` @8517275 比较本地ID，保存System/InteractiveBox，PushDanceInput，本地舞者拥有独立输入。单人范围仍需确认本地System、Character、Pawn、World同一实例，避免停舞、角色重建或换场景后误写旧引用；不把这些本地生命周期检查描述成防远程玩家的需求。

舞蹈Open左/右回调 @8510035/@8510357走VR_StepViewIndex；Close @8509385/@8509709走VR_MenuClickQuit @8510681。后者是退出交互，不是只关闭衣服面板。`OnExit` @8515344会PopDanceInput、广播ExitDance与本地退出、Destroy MyDanceSystem并清引用。实现菜单关闭不得复用这个出口。

`OnPlayerExit` @8516294本地分支返回index=-1及VR视角，并广播OperateDisabled=false。实际验证应覆盖本地停止舞蹈、菜单打开/关闭动画中停舞、换场景和舞者重建后的最终相机、flag与引用。

服装UI在非HMode `GetCurrentSuitCom` @8447930指向PlayerAvatar.AC_Suit，舞者却是独立Character。`RefreshCharacter` @6638053用System.PlayerID查GameState角色设置，将服装/DIY/脱穿状态/颜色刷新至已有舞者，没有重启DanceSystem。本地ID确认、同System/同Character和原操作限制保持是必要边界；原外观数据何时可读取到最新选择，需要单人换衣测试确认。`HideDancerAvatarBeforeSpawn` @6628671则根据PlayerID找到原Avatar并TryHidePawn，目的可能是避免重复Avatar；**不是随意隐藏/显示本地VR手柄Pawn的授权**。

菜单开/关应保持舞蹈、原ViewIndex、衣服脱穿状态及原拥有规则。本地舞者换衣可沿原UI与一次刷新。临时悬挂两舞蹈组件必须只针对本事务拥有的本地舞者，恢复输入与恢复相机的CAS条件分开，避免相机已被其他路径改变时把舞蹈输入永久留空。

## 场景切换与生命周期

`A_VR_DanceManager.BindEvent` @18030966订阅LevelLoadComplete；`OnLevelLoadComplete` @18031331保存RoomName并调用 `VR_Bind_Interactive_Event` @8520369，重新枚举场景舞池并绑定事件。已检查的函数未对重复绑定做显式去重；其他注册与delegate实现可能负责它。单人场景反复加载后本地加入/退出是否重复触发是验证点，不能证明跨场景必重复触发。

H活动的 `StopPlay` @17686482在bInPOV时调用VR_POV_Leave并广播OperateDisabled=false，证明正常结束具有清理路径。菜单显示、碰撞、手柄引用和指针按压又是另一套生命周期；进入H活动会自动收起面板，退出/停舞/换房间不应恢复旧世界中的Menu/System/ViewTarget/InputComponent。

原 `TryTeleport` @17859615依赖bValidTeleportLocation，消耗有效位、进行头部XY补偿和CorrectTeleportPosition。此次未证明所有互动状态都禁用传送/Grip；因此“活动中为什么不能移动”应区分原输入context被替换、OperateDisabled对AvatarMove的限制、实际nav/collision拒绝与具体视角对象。切场景和传送测试应记录这些状态，不能直接绕过导航或撞墙限制。

## 按键一致性、设备遗漏与可发现性

| 操作键 | 普通Playtest Default | H-POV | 舞蹈 |
|---|---|---|---|
| Touch左X/右A；Index左右A；Vive/MR Menu | MainPawn.Open回调调用ToggleMenu | IA_POV_Change：切参与者视点 | IA_Menu_Open：循环 -1..4 舞蹈镜头 |
| Touch左Y/右B；Index左右B；Vive/MR Trackpad_Down | IA_Menu_Close：普通主菜单关闭未见绑定；另有明确H活动ESC/预览退出实现（见下） | IA_POV_Close：退出POV | IA_Menu_Close：退出舞蹈交互 |
| Trigger | AvatarMove、HBlend与UI路径按映射/context分发 | Default被移除，Menu仍单独有context | 菜单被guard拒绝，舞蹈只额外绑定Open/Close，不提供新的普通衣服菜单 |
| Grip | 视点Grab，不是已证明的物体拾取 | Default移除后丢失原Grab路径 | 原活动/Default状态决定，未发现Dance专属Grip绑定 |

原SetUpPOVInputBindings @17695450只绑定4个Change/Close；IMC_POV虽有8个左右XY摇杆动作，但未在此接线。键有映射不代表有处理。同一个面键在多个模式完全改变含义，是“Playtest别扭”的结构原因之一，区别于手柄硬件漂移。

### 普通Close动作的全索引补查

对当前缓存的验证函数索引（本地调查目录 `outputs/playtest-unowned-outfit-20261001/cloud-call-audit.json`）和所有IA_Menu_Close_Left/Right短名称/完整asset路径标签做bytecode指针交叉引用，找到三个原输入setup：`A_ClientHController.SetupInputBindings` @6735204、`A_ClientHPreviewManager.SetupEnhancedInputBindings` @6954508、DanceManager.BeginPlay @8504331。H-POV是另一个IA_POV_Close动作，不计在此三个结果里。

- HController 左/右Close回调 @6715200/@6715776调用 `HandleEscKeyDown` @6747302。它先 `TryClosePopupsThenNotifyExit` @6741381（针对HWidgetNew.ResetStamina/UsePhilter弹窗，不是本次3D MainMenu.HiddenUI），CurrAnimState==4时走HWidgetNew.OnOut，非LoopAnims状态忽略，其他允许Loop状态走EventStateChange(6)+ExeExit。这里“关闭”是状态化H活动返回/退出，非统一关闭3D菜单。
- Preview左/右Close @6953642/@6954074：CleanUp，广播EventPreviewPoseMode(false)和EventQuitHPreviewState，是退出预览。Setup @6954508显式PushInputComponent并绑定这两个Close动作。
- Dance.Close沿上述VR_MenuClickQuit，是退出互动。

当前脚本全索引未发现普通A_VR_MainPawn/A_VR_Actor_MainMenu把IA_Menu_Close绑定到HiddenUI。普通主菜单确定的关法为Open面键再次调用ToggleMenu；不能再把Y/B笼统写成“普通房间关闭主菜单”，也不能在未审计全部C++native分发时承诺Y/B在空闲房间绝对无功能。这一结果提高了“关闭面板/退出活动”分离设计的优先级。

明确设备问题：当前IMC_Menu共8项，左Trigger项是Vive、Touch、Vive重复、MR，缺ValveIndex_Left_Trigger_Axis；右有Index。Index原Grab采用Trackpad_Force，不同于Touch Grip_Axis、Vive/MR Grip_Click；DemoIndex又把A_Click当Grip组合的一部分。不能把Touch体验或Demo组合名直接映射到全部设备。

当前Default/Menu/POV和已检查舞蹈输入均没有Thumbstick_Click，可作为候选新增菜单入口；在Demo它已经承担QuickBoard选择，跨版本使用者仍会有迁移差异。Ctrl+F4之类新快捷应附带当前模式可读提示或可查控制页，日志/外部说明不能替代戴头显时的可发现性。本轮没有全面检查游戏所有帮助页面，不声称原版完全没有教程。

## 下一轮设计与实测优先顺序（本轮未实施）

1. 固定“呼菜单”“关闭面板”“退出当前活动”“切视角”四个动作的语义；按当前模式显示键位，关闭面板不等价于退出POV/舞蹈。保持原快捷兼容时至少把新增菜单入口清楚展示。
2. 活动菜单从确认本地Pawn取得手柄引用，保留当前相机菜单定位；独立舞蹈视角需要暂时本地交互视角或可验证的射线坐标解算。不要以全局删dance guard解决所有身份。
3. 关闭菜单等待碰撞关闭及按压释放；为双手拖动添加明确拥有权，优先处理Started/Released配对。对缺失状态保持可诊断，勿清除其他系统的有效pointer状态。
4. 修复Index左菜单映射并分别验证Touch/Index/Vive/MR；Grip/UI竞争先确认真实EnhancedInput消费，再设计组合快捷。
5. 80cm与俯仰面板作为可选体验参数，A/B比较Demo默认直立yaw方案；保持世界固定、避免菜单持续追头。坐姿/站姿和不同控制器分别测量。
6. 保存服装/脱穿、原舞蹈视角、输入拥有权，并覆盖本地停舞、换场景、Pawn/舞者重建、菜单动画中切换和换衣数据刷新时机；日志采集实际对象身份与菜单碰撞/hover/drag，而不是只记bVisible。

## 附录：源码观看者分支（不列为单人VR需求）

代码存在 `OnWatcherJoin` @8519840（写MyDanceSystem/MyInteractiveBox但不PushDanceInput）、`OnWatcherExit` @8519665（清MyDanceSystem并广播WatcherExit）与OnPlayerExit的非本地分支。VR_Bind_Interactive_Event也绑定WatcherJoin。这些仅保留为源码结构事实，**未证明在用户的单人VR模式实际可达**，本报告不据此提出观看他人、他人退出、远程身份或联网同步改善需求。

当前实现仍以本地舞者、Pawn和World同一实例为必要条件；这一限制用于单人生命周期安全，不能因为删除观看者优先级就移除。未来若使用范围改变，观看者不拥有舞者输入、菜单guard与退出收尾的差异需另立任务验证。

本报告全部是当前静态审计。需要新鲜游戏日志和真实头显A/B才能把条件性风险与体验假设升级为实际故障或改善结果。
