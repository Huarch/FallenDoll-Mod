# 主手首次菜单与 Trigger 点击修复

范围为当前 Playtest、本地单人 VR、配置选定的主手。右手配置保留左手原生菜单和输入；左手配置镜像。B/Y 映射不变。

## 已确认的代码问题

旧适配器把隐藏菜单的碰撞或悬停状态也用于 `menu_ready`。隐藏菜单只要 Widget collision 非零或射线仍有 hover，主手 A/X 就被拒绝。原生另一手菜单回调绕过这个 Mod 门槛。

原菜单 `BeginPlay_Implementation @17934704` 初始化时间轴，并设置 0.5 秒计时器；`BeginPlay_Delayed @17935062` 只做一次 `SetWidgetInteractionReferences @17948372`，按 `PlayerController.GetViewTarget()` 枚举 WIC。该初始化没有关闭 Widget collision。原 `HiddenUI @17937964` 清 `bVisible` 后反播时间轴；`OpenMenuAnimationTimeline__FinishedFunc @17944271` 在关闭方向分支才关闭 Widget collision。这个生命周期允许出现“先用原生另一手打开/关闭菜单，主手之后才可打开”的门槛问题；当前头显实例的首次 collision/hover 值没有在离线测试中测得。

`ShowUI @17949746` 设置活动手并重新选择 Aim，但不会重新初始化 WIC refs。适配器因此直接验证主手 Pawn 的 WIC/MC_Aim，绑定对应菜单 Ref。活动菜单由原生另一手打开时，其 Aim 仍由原生逻辑决定。

原菜单 `Init_EnhanceInput @17938220` 添加 IMC_Menu，优先级 1。Mod 共享 context 优先级为 30000，主手 Trigger 已用于消费型动作。仅把动作阈值抬高不能作为低优先级原生菜单点击必然恢复的证明。[Epic Enhanced Input 文档](https://dev.epicgames.com/documentation/unreal-engine/enhanced-input-in-unreal-engine?application_version=5.7)说明 context 优先级参与同键消费冲突处理；实际构建中的派发与消费仍须头显验证。

## 修复契约

`menu_toggle_ready` 只表示当前本地原生菜单的可见状态可读，供主手菜单切换使用。移动保留主菜单可见、碰撞和 drag 检查；Grip 平移不再受射线 hover 的影响。

启动隐藏碰撞修复只执行一次：菜单 `bVisible=false`、`bHidden=true`、双侧 drag 严格 false；Widget 和 Timeline 必须属于同一菜单、同 world、分别兼容原生 WidgetComponent/TimelineComponent。原生 `IsPlaying()` 必须为 false，`GetPlaybackPosition()` 必须为零，才通过原生 `SetCollisionEnabled(0)` 清理该 Widget 的碰撞并读回。没有调用 Finished，没有改时间轴方向或进度。活动动画、非零位置、未知反射接口保持移动保护；不反复尝试每帧反射调用。

以上引擎函数的当前 EXE native registration 已只读核对：Timeline `GetPlaybackPosition` thunk RVA `0x374b9b0`、`IsPlaying` `0x374bc30`、Primitive `SetCollisionEnabled` `0x39de590`。这些 RVA 是证据，运行代码不依赖硬编码地址。

`adapter.menu_trigger_tick(ctx)` 在主手活动菜单，或者主菜单隐藏且主手命中可见浮动 UI 时处理点击。有效本地 PC/Pawn/Menu/WIC、头显及主手追踪，以及 `ctx.menu_click_consumer_ready==true` 是共同前提。该确认由共享 context 的严格 UI 消费 scope 提供，避免依赖低优先级原生菜单输入派发，也避免有意同时运行两套点击。

主手 Trigger 第一次进入菜单若已按住，须释放到 0.05 以下，再按到 0.2 以上。这个滞回是 Mod 的候选交互阈值，不是原资产 Started 阈值。按下、持续和松开分别直接调用以下已确认 `is_ufunction=1` 的原生菜单回调，参数均为 `({},0,0,nil)`；保留 MousePress/Move/Release、菜单 drag 和 HUD 点击索引逻辑。

| 主手 | Started | Triggered | Completed/Canceled |
|---|---|---|---|
| Right | `...IA_Menu_Click_Right...Event_1 @17936915` | `...Right...Event_0 @17936497` | `...Right...Event_2 @17937329` |
| Left | `...IA_Menu_Click_Left...Event_4 @17935669` | `...Left...Event_3 @17935253` | `...Left...Event_5 @17936081` |

完整函数名格式为 `InpActEvt_IA_Menu_Click_<hand>_K2Node_EnhancedInputActionEvent_<index>`，所属类 `/Script/Angelscript.A_VR_Actor_MainMenu`。不调用没有反射的 MousePress/MouseMove/MouseRelease helpers。普通关闭菜单先配对松开；追踪或消费确认丢失也会配对松开，并要求重新释放后再按。替换对象、跨 world、reset/map discard 不调用旧对象。

## 验证与边界

`verify_menu_adapter.py` 执行实际 adapter Lua，包含左右主手、没有另一手对象、首次隐藏碰撞、动画保护、原生回调签名/顺序、初始 held、释放配对、反射缺失、追踪/消费丢失、对象替换和地图丢弃。完整 Grip/collision fixture 也验证了隐藏菜单清理后可通过实际移动回调做高度平移。

`menu-adapter-verification.json` 记录 37 个独立测试组通过，`singlehand-verification.json` 记录 18 组通过，`grip-adapter-verification.json` 记录 15 组通过。离线反射和消费 mock 没有证明真实 Quest 射线命中、物理同键消费或菜单点击效果；下一次头显检查应先确认首次 A 可独立打开，再验证 Trigger 点选、保持拖动、松开和左手原生菜单。

v0.6.4 在任何实际点击回调前标记状态可能变化，主循环随即重观察并保留输入消费门槛。未知 UI 查询暂停新增转向与 POV 组合；轻扣 Trigger 的指针按下所有权可暂停 Grip，防止 .2 点击阈值与 .25 移动暂停阈值之间发生双操作。

## v0.6.3：待机 Grip 与部署 UI

本次实机日志已保存在包外 `outputs/playtest-firstperson-20261003/runtime-failure-20261004/bettervr-0.6.2-before-0.6.3.log`。18:23:28–31 的 `selected hand UI hover is active or unknown` 与 `menu open` / `translation-only Right Grip owned` 交替，说明旧门控随射线悬停封锁移动。这个日志证明门控原因；它没有记录被命中的 WidgetComponent 身份。

原生 `GrabStart/Grabing` 不检查 WIC hover；`AvatarMove @17788306` 则在 `GetHoveredWidgetComponent()!=nil` 时返回。后者是 Trigger 导航入口，不能作为 Grip 平移的限制依据。v0.6.3 把 `menu_open` 限定为 MainMenu 可见、drag 或 Widget 碰撞保护状态，完全移除 Grip 的全局 hover 门槛，保留追踪、相机层级、碰撞修正、原生另一手抓取拥有权和 POV 校准检查。

原 `IMC_Menu` 常驻优先级 1，`MousePress @17941455` 不检查 MainMenu 的 `bVisible`，直接对对应 WIC 调用 `PressPointerKey(LeftMouseButton)`。因此其六个已反射回调也服务于浮动部署 UI。旧代理只在 MainMenu 可见时派发，遗漏了这个路径。Pawn 右 Trigger Started `...Event_12 @17770310` 调用 `AvatarMove` 和 `HBlendStart`，没有指针 Press，不能替代部署 UI 点击。

新增 `ctx.ui_trigger_hover` 的判断只读取选定主手：WIC 必须属于本地 Pawn/同 world，`IsOverHitTestVisibleWidget()==true`，当前 hovered component 必须是同 world 的 WidgetComponent，组件 owner 有效且 `bHidden==false`，组件 `IsVisible()==true`。正向 WIC hit-test 提供 Slate 可交互命中条件。背景、无组件、隐藏 owner/组件不参与 UI 消费；未知或 foreign 信息也不派发点击。没有调用未核实的 UserWidget getter。

这些引擎接口已在当前 EXE native registration 只读核对：`GetHoveredWidgetComponent` 有非零 exec thunk（其中 UMG 入口 RVA `0x24fece0`）；`IsVisible` 有 UMG/Engine native 入口（`0x24f0820`、`0x3a3c400`、`0x3a84370`）。运行代码使用反射对象，以上地址只作证据。

`menu_click_route_ready` 在主手活动 MainMenu 或主菜单隐藏、上述实际可见 UI 命中时为 true；消费确认后仍调用同一组原生 Started/Triggered/Completed 回调。已经派发 Started 的浮动 UI 指针可跨 hover 丢失保持到物理 Release；追踪/消费丢失仍配对 Release，重新进入须先释放 Trigger。另一手原生打开 MainMenu 时，其活动手和 Aim 保持权威。合法 UI hover 给 Trigger 点击优先级，不封锁单 Grip XYZ 平移；转向和 Grip+Trigger 进入 POV 由主循环依据该 UI 标志暂停，避免同一次 Trigger 同时点击和转向/进入。

新增测试覆盖左右浮动 UI 点击、初始 held、无另一手对象、hidden/background/foreign/unknown 拒绝新增点击、hover 丢失时保留已拥有指针，以及 idle/Hfree/POV 下所有 hover 状态仍可 XYZ 平移。真实部署按钮是否命中这个原生 WidgetComponent 路径、原始物理输入消费和 UI 的业务效果仍需头显验证。

## 已拥有浮动指针的有限保持

原 `SetupMenuInputBindings @17939121` 将 Started、Triggered、Completed/Canceled 绑定至六个点击回调，三个阶段分别调用 `MousePress @17941455`、`MouseMove @17940274`、`MouseRelease @17942153`。这些回调没有把 hover 丢失作为 Completed；`MouseMove` 保留原生拖动手势判断，`MouseRelease` 配对 Left/RightMouseButton 并清理 HUD drag 状态。这是保持已经派发的指针按下、等待物理松开的依据；不代表离线代码已证明 Slate 内部的捕获结果。

运行态只保持本 Mod 已派发 Started 的 `state.pressed=true`。必须继续匹配同 world、本地 PC/Pawn、原生 Menu、WIC、配置主手和主手 Ref；任意 raw Trigger held 都不能建立该状态。MainMenu 指针还要求同主手活动且 `bVisible=true`，浮动 UI 指针要求 MainMenu 保持隐藏。浮动 hover 变 false 或查询未知时，`menu_pointer_pressed` 和 `menu_click_route_ready` 保持 true，让原共享 context 持续消费主手 Trigger，并沿原 Triggered 回调继续处理。不会重建 context，也不会重复 Started。物理轴释放至 0.05 时完成一次 Completed。

追踪/消费失效或原生菜单关闭时终止拥有权；显式打开/关闭菜单都先配对释放，避免从浮动 UI 延续到主菜单。另一手原生打开 MainMenu 同样结束浮动主手按下，保留另一手 Aim。换主手只清理旧的本地已拥有按下，不读取旧手 raw 输入；外来 WIC/owner/world、替换对象和地图 discard 不向旧或外来引用发回调。重观察检测到外来 Ref 时也不先修复它来复活旧按下。未知 hover 只允许延续已验证拥有权，不允许新增 Start。

新增离线组验证了悬停丢失及重新命中期间只有一次 Started、直到物理释放才 Completed；未知 query 的延续/新增区别；菜单开关、追踪失效、换手、外来 Ref 和另一手菜单的终止；以及共享 context 保持 Trigger 消费且不消费 H 摇杆、不重复添加映射。真实 Quest 指针、Slate 捕获和原生输入消费仍需现场验证。

## 19:08 场次后的部署与首次启动修复

19:10:55 日志出现 `native menu visibility, drag or collision is active`；19:11:11 首次 A 打开再关闭菜单后，19:11:12 才出现 Grip ready/translation owned。共享输入 consumer 已在 gate 判断之前建立，日志没有 consumer 初始化失败。源码中的首次碰撞修复却在 Timeline 尚未创建、仍播放或位置非零时提前置 attempted，之后永不重试。这可解释需要先开关一次菜单的启动问题。现在只对本地原生菜单 `bVisible=false`、双手 drag=false、所属 Timeline 停止且位置零的情况清理所属 Widget 碰撞；未就绪或播放中每 31 次观察重试一次，成功只执行一次，反射缺失/写异常仍隔离。不改变时间轴或伪造 Finished，不再依赖实机读出未知的 Actor `bHidden`。

部署确认不是 Widget 射线悬停的同义词。`A_ClientHPreviewManager.SetupEnhancedInputBindings @6954508` 明确绑定左右 Trigger Started（TriggerEvent=2）；Right `InpActEvt_IA_Click_Trigger_Right_K2Node_EnhancedInputActionEvent_1 @6953246` 的函数体只调用 `PlaceH`，Left 为 Event_0 @6952852。该函数还绑定左右 B/MenuClose 去 CleanUp。此处没有 A、摇杆或 Grip 手柄绑定。`PlaceH @7003268` 自己检查 bVRClickUI、preview 有效性和 IsPostAble，然后发原生部署请求；Mod 不代替这些条件、不调用 PlaceH 内部 helper。

活动证据来自本地 Room 的 `hPreviewManager`（`UpdatePreviewPosition @17905395` VM176/195/215），exact `A_VR_HPreviewManager` 及其同 world 的 `preview`，exact `A_VR_PreviewGroup`。`CreatePreview @6995560` VM362–371 创建该 VR group 并写 preview；基类字段偏移 0x2f0。代码只通过反射字段取值，不使用这些偏移。`ctx.native_trigger_priority` 在该活动成立时为 true；缺少 manager/group 为 false；外来类、world 或读取异常为 unknown，禁止新增自定义 Trigger 所有权。

原先只有 WIC hover gate，部署射线没有命中 Widget 时自定义 Trigger 转向仍可消费 Trigger，原生部署 Started 因此没有等价代理。现在有效预览使新相机组合/旋转和浮动 UI 点击代理让出 Trigger，原生确认和原生 UI 路径自行分发。可见主菜单及本 Mod 已派发 Started 的有效按下仍保留所有权和配对释放，避免在同一次持续按住期间突然把 Trigger 交给部署。A 主菜单开关、B 原生退出、左手原生路径不被新部署逻辑重绑。用户后来要求取消 Trigger 转向，摇杆转向由独立模块处理；本处的预览保护仍适用。

另对已关闭的本地 MainMenu stale hover，只在 owner==Menu、widget==Menu.Widget、bVisible=false、双 drag=false、NoCollision 都成立时确定它是非活动命中，无需访问不可用的 Actor bitfield。一般浮动 UI owner 的未知 bHidden 不被宽放，仍暂停新增点击。19:12:53 的 `hovered UI owner is unknown` 证明读取问题，但日志没有记录命中的具体 actor，因此不能据此声称所有未知命中都是隐藏菜单。

`verify_menu_adapter.py` 当前 42 组真实 Lua 离线检查通过，新增预览无 hover/有 hover、外来身份和读取异常、原生部署与自定义点击不双派发、延迟初始化与动画重试、未知 bitfield 的本地隐藏菜单过滤。它验证候选代码和 mock 反射契约，尚未证明实机物理按键消费、真实部署成功或头显内转向效果。
