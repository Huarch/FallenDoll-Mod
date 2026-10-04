# 主手首次菜单与 Trigger 点击修复

范围为当前 Playtest、本地单人 VR、配置选定的主手。右手配置保留左手原生菜单和输入；左手配置镜像。B/Y 映射不变。

## 已确认的代码问题

旧适配器把隐藏菜单的碰撞或悬停状态也用于 `menu_ready`。隐藏菜单只要 Widget collision 非零或射线仍有 hover，主手 A/X 就被拒绝。原生另一手菜单回调绕过这个 Mod 门槛。

原菜单 `BeginPlay_Implementation @17934704` 初始化时间轴，并设置 0.5 秒计时器；`BeginPlay_Delayed @17935062` 只做一次 `SetWidgetInteractionReferences @17948372`，按 `PlayerController.GetViewTarget()` 枚举 WIC。该初始化没有关闭 Widget collision。原 `HiddenUI @17937964` 清 `bVisible` 后反播时间轴；`OpenMenuAnimationTimeline__FinishedFunc @17944271` 在关闭方向分支才关闭 Widget collision。这个生命周期允许出现“先用原生另一手打开/关闭菜单，主手之后才可打开”的门槛问题；当前头显实例的首次 collision/hover 值没有在离线测试中测得。

`ShowUI @17949746` 设置活动手并重新选择 Aim，但不会重新初始化 WIC refs。适配器因此直接验证主手 Pawn 的 WIC/MC_Aim，绑定对应菜单 Ref。活动菜单由原生另一手打开时，其 Aim 仍由原生逻辑决定。

原菜单 `Init_EnhanceInput @17938220` 添加 IMC_Menu，优先级 1。Mod 共享 context 优先级为 30000，主手 Trigger 已用于消费型动作。仅把动作阈值抬高不能作为低优先级原生菜单点击必然恢复的证明。[Epic Enhanced Input 文档](https://dev.epicgames.com/documentation/unreal-engine/enhanced-input-in-unreal-engine?application_version=5.7)说明 context 优先级参与同键消费冲突处理；实际构建中的派发与消费仍须头显验证。

## 修复契约

`menu_toggle_ready` 只表示当前本地原生菜单的可见状态可读，供主手菜单切换使用。移动仍保留碰撞、drag、hover 检查。

启动隐藏碰撞修复只执行一次：菜单 `bVisible=false`、`bHidden=true`、双侧 drag 严格 false；Widget 和 Timeline 必须属于同一菜单、同 world、分别兼容原生 WidgetComponent/TimelineComponent。原生 `IsPlaying()` 必须为 false，`GetPlaybackPosition()` 必须为零，才通过原生 `SetCollisionEnabled(0)` 清理该 Widget 的碰撞并读回。没有调用 Finished，没有改时间轴方向或进度。活动动画、非零位置、未知反射接口保持移动保护；不反复尝试每帧反射调用，也不放宽 hover。

以上引擎函数的当前 EXE native registration 已只读核对：Timeline `GetPlaybackPosition` thunk RVA `0x374b9b0`、`IsPlaying` `0x374bc30`、Primitive `SetCollisionEnabled` `0x39de590`。这些 RVA 是证据，运行代码不依赖硬编码地址。

`adapter.menu_trigger_tick(ctx)` 仅在主手活动菜单、有效本地 PC/Pawn/Menu/WIC、头显及主手追踪有效，并且 `ctx.menu_click_consumer_ready==true` 时读取主手 Trigger。该确认由共享 context 的严格菜单消费 scope 提供，避免依赖低优先级原生菜单输入派发，也避免有意同时运行两套点击。

主手 Trigger 第一次进入菜单若已按住，须释放到 0.05 以下，再按到 0.2 以上。这个滞回是 Mod 的候选交互阈值，不是原资产 Started 阈值。按下、持续和松开分别直接调用以下已确认 `is_ufunction=1` 的原生菜单回调，参数均为 `({},0,0,nil)`；保留 MousePress/Move/Release、菜单 drag 和 HUD 点击索引逻辑。

| 主手 | Started | Triggered | Completed/Canceled |
|---|---|---|---|
| Right | `...IA_Menu_Click_Right...Event_1 @17936915` | `...Right...Event_0 @17936497` | `...Right...Event_2 @17937329` |
| Left | `...IA_Menu_Click_Left...Event_4 @17935669` | `...Left...Event_3 @17935253` | `...Left...Event_5 @17936081` |

完整函数名格式为 `InpActEvt_IA_Menu_Click_<hand>_K2Node_EnhancedInputActionEvent_<index>`，所属类 `/Script/Angelscript.A_VR_Actor_MainMenu`。不调用没有反射的 MousePress/MouseMove/MouseRelease helpers。普通关闭菜单先配对松开；追踪或消费确认丢失也会配对松开，并要求重新释放后再按。替换对象、跨 world、reset/map discard 不调用旧对象。

## 验证与边界

`verify_menu_adapter.py` 执行实际 adapter Lua，包含左右主手、没有另一手对象、首次隐藏碰撞、动画保护、原生回调签名/顺序、初始 held、释放配对、反射缺失、追踪/消费丢失、对象替换和地图丢弃。完整 Grip/collision fixture 也验证了隐藏菜单清理后可通过实际移动回调做高度平移。

`menu-adapter-verification.json` 记录 21 个独立测试组通过。离线反射和消费 mock 没有证明真实 Quest 射线命中、物理同键消费或菜单点击效果；下一次头显检查应先确认首次 A 可独立打开，再验证 Trigger 点选、保持拖动、松开和左手原生菜单。
