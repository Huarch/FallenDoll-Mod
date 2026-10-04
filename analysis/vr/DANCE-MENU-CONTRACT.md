# Playtest 原生 VR：舞蹈中打开服装菜单的实现契约

2026-10-04 v0.5.3 反射审查修正：下文记录的 PushDanceInput／PopDanceInput、ShowUI／HiddenUI、VR_StepViewIndex、ReassertCurrentPage、RefreshTable、RefreshCharacter 是内部脚本 helper，不能直接 Lua 调用。当前候选通过已注册的 PlayerControllerInputScriptMixinLibrary 管理原两个输入组件，以现有菜单字段和 Timeline 复现原 Show／Hide 生命周期，切机位走原已反射输入回调。衣服页只使用已反射 SetOnSelected_Event 自带刷新广播；不再主动调用 RefreshCharacter。因此打开菜单不保证舞者即时换衣，原服装应用和回舞蹈后的外观需实测。原 ToggleMenu 舞蹈 guard 保留，不以移除 MyDanceSystem 的方式绕过。

调查日期：2026-10-03。范围为当前安装的 Playtest，原生 VR，钢管舞/舞蹈交互。本文给出静态证据和候选实现边界；未启动游戏，未验证真实头显、菜单点选、联网同步或换衣后的实际外观。

## 当前版本来源

当前安装 Pak02 新抽出的 `PrecompiledScript_Shipping.Cache` SHA256 为 `642e4bda92ffd28c3f78b0a9b02917c4136193afc31049da3f52c05dc9c7d4c2`，与本次解码使用的缓存相同，见 `current-script-comparison.json`。当前 Pak29 新抽出的 VR_MainPawn、IMC_Default、IMC_Menu、IMC_POV 全部 uasset/uexp 也逐文件比对相同，见 `current-asset-comparison.json`。下文不是把旧缓存未经比对当作当前版本。

## 实际行为与问题原因

1. `A_DanceManager.OnPlayerJoin`（8517275）确认本地 PlayerID 后写入 `MyDanceSystem`、`MyInteractiveBox`，在 VR 调用 `PushDanceInput(PC)`，并令 `VR_ViewIndex=-1` 后刷新视角。它没有使用 HManager 的 `bInPOV`。因此用户观察到的舞蹈视角不能直接按普通 H-POV 解释。
2. `VR_StepViewIndex`（8511049）循环 `-1,0,1,2,3,4`。`VR_RefreshViewIndex`（8523579）把 -1 指向本地 Pawn，0 指向 MyDanceSystem，1..4 交给 `OnChangeCamera(index)` / `MyDanceSystem.ChangeCamera(index,false)`。开始默认 -1；用户后续会进入独立舞蹈相机。
3. `A_VR_MainPawn.ToggleMenu`（17858122）发现 `room.DanceManager.MyDanceSystem` 有效就返回。舞蹈期间普通呼菜单受明确 guard 阻止。
4. `A_DanceManager.BeginPlay_Implementation`（8504331）建立舞蹈专属键盘及增强输入组件。它把普通菜单 Open 动作改为循环舞蹈视角，Close 动作改为 `VR_MenuClickQuit`（8510681），后者退出交互。简单移除 ToggleMenu guard 仍会产生切视角、退出与菜单输入竞争。
5. `A_VR_Actor_MainMenu.ShowUI(bool bRight)`（17949746）本身无舞蹈 guard，会设置可见、激活手、Actor 显示、Widget QueryOnly 碰撞、原手柄引用并播放原菜单动画。交叉审查后确认 `OpenMenuAnimationTimeline__UpdateFunc`（17945466）使用当前 PlayerCameraManager0 的 GetCameraLocation/GetCameraRotation 和 GetActorForwardVector*80cm 定位，**不是 MainPawn.Camera**。因此没有静态证据支持“菜单必定位在另一个Pawn相机而看不到”。独立舞蹈镜头与实体手柄射线是否同坐标、有无可交互问题仍需实测。
6. 主 UI 的交互禁用事件保留衣服入口，隐藏换角色与卡牌选择；原禁用处理在当前页0/1时自动转页2（服装）。此行为应保留。不能为打开菜单全局清除 `bOperateDisabled`，也不能绕过原换角色限制。

## 精确对象、字段与调用

| 对象 | 字段或方法 | 用途/参数 |
|---|---|---|
| 本地 A_VR_RoomManager（PlayerController） | `DanceManager` | 当前房间舞蹈管理器 |
| 同上 | `VR_MainWidget` | U_VR_UI_Main；比 HUD out 参数更适合适配器读取 |
| A_DanceManager / A_VR_DanceManager | `MyDanceSystem`, `MyInteractiveBox`, `VR_ViewIndex` | 当前交互与视角标记 |
| 同上 | `DanceKeyInputComp`, `DanceEnhancedInputComp` | 本管理器创建的两个输入组件 |
| 同上 | `PushDanceInput(In_PC)` | 依次 PushInputComponent(Key,Enhanced)，无 IMC 改动 |
| 同上 | `PopDanceInput(In_PC)` | 依次 PopInputComponent(Enhanced,Key)，无 IMC 改动 |
| A_DanceSystem | `PlayerID`, `Character` | 舞者所有者整数ID与单独生成的舞者角色 |
| 同上 | `RefreshCharacter()` | 无参数；从 GameState 的本玩家当前角色/服装配置刷新已有舞者 |
| 本地场景菜单 Actor | A_VR_Actor_MainMenu | 原 ToggleMenu 用 GetActorOfClass 获取；未证明 MainPawn 有 Actor_Menu 字段，适配器缓存须校验同世界/本地手柄引用 |
| A_VR_Actor_MainMenu | `ShowUI(bRight)`, `HiddenUI()` | 复用原开关菜单动画与碰撞；HiddenUI（17937964）无参数 |
| 同上 | `bVisible`, `Widget`, `bActiveMenuHandRight` | 菜单状态、WidgetComponent、射线使用手 |
| U_VR_UI_Main | `MenuIndex`, `ClickIndex`, `bShowingUI`, `bHidingUI`, `VR_UI_CustomMenuWidget` | 原分页/转场状态 |
| 同上 | `SetOnSelected_Event(In_Index)` | 参数整数，服装页为2；同页或转场中会返回 |
| 同上 | `ReassertCurrentPage()` | 无参数；转场期间返回；静止后重申当前页并 RefreshUI(true) |
| custom manager | `RefreshTable(0)` | 原服装表刷新；不新增拥有状态或购买逻辑 |

`A_VR_BPHudRoom.GetMainWidget`（17745814）是 `Out_MainWidget` 出参，它获取 PlayerController0 并转 A_VR_RoomManager，返回 `room.VR_MainWidget`。优先直接读取这个已确认字段。

原 `GetLocalPlayerId`（4891342）从 `GetGameInstanceSubsystem(__WorldContext, UPlayerClientInstance)` 取得本地 GameInstance 子系统，再调用 `GetPlayerId()`，无效时返回0。对 Lua 的可靠模块路径尚需已装运行时类清单/反射确认；不要猜 native class package。可以先定位唯一有效 PlayerClientInstance 并校验其 World，读取 GetPlayerId，或调用已反射可用的原 GetLocalPlayerId。ID 必须正值并与 `MyDanceSystem.PlayerID` 一致，失败则拒绝刷新或悬挂舞者输入。

## 舞蹈输入与快捷键冲突

舞蹈 BeginPlay 的12个原始键为 `A,E,Escape,One,Two,Three,Four,SpaceBar,P,Gamepad_FaceButton_Right,MouseScrollUp,MouseScrollDown`。增强输入只注册四个已有 Default 路径的 `IA_Menu_Open_Left/Right` 与 `IA_Menu_Close_Left/Right` 的 Started 回调。此函数未创建 DanceIMC，未改 priority/bBlockInput，未绑定 Grip、Trigger 或 Thumbstick_Click。

当前 Default/Menu/POV 映射也未占用 Thumbstick_Click。因此 Touch/Index/WMR 摇杆按压可作为新菜单开关候选，须做按下沿、释放再武装、设备识别，并在原键未知/不支持时使用键盘快捷键。它的可用性仅得到当前静态映射支持，未得到手柄实测。原 P 已用于舞蹈，新增通用 P 第一人称快捷必须在舞蹈期间避让。

菜单打开时仅暂停上述两舞蹈输入组件，保留默认移动/射线和原菜单组件。不得 RemoveAllMappings，不必建立或删除未知 DanceIMC。新 Mod 开关手势不得借用舞蹈原 Open/Close 键而双触发换视角/退出。

## 最小可逆菜单事务

1. Gate：原生 VR、本地 Room/PC/Pawn、当前有效 DanceManager/System、系统属于本地玩家；菜单当前关闭、无原菜单转场。建议要求 Pawn.bOperateDisabled==true，不要求 bInPOV；这与正常进入活动的原禁用状态一致，未知入口未设置时拒绝打开并诊断，不自行设置或清除禁用状态。
2. 保存 Room、PC、Pawn、DanceManager、System、两个输入组件身份、`VR_ViewIndex`、`PC.GetViewTarget()`。验证全部必需调用存在，再执行写入。
3. 对已证明本地舞者的管理器调用 `PopDanceInput(PC)`，只处理这两个本管理器输入组件。候选设计可随后 `PC.SetViewTargetWithBlend(Pawn,0,原同参数)` 暂时回本地跟踪视角，让实体手柄与眼处于通常的本地交互空间，保持 DanceSystem、舞蹈播放与 VR_ViewIndex 不变。回Pawn是交互设计选择，不能把它称为修复已证明的原菜单相机定位错误；原动画本来使用active PlayerCameraManager。也可先保留当前ViewTarget直接ShowUI，但必须实测手柄射线及独立舞蹈镜头的一致性。
4. 原 `Actor_Menu.ShowUI(activeRight)` 打开菜单。保留 bOperateDisabled，让原 UI 限制保留衣服入口。等待 bShowingUI/bHidingUI 结束后，用 `SetOnSelected_Event(2)`（若需）选服装页，再在转场结束时 `ReassertCurrentPage()`，通过原 custom.RefreshTable(0) 更新衣服表。
5. 原 `HiddenUI` 关闭。等待 `Actor_Menu.bVisible==false`、Widget 碰撞 NoCollision 和 UI 转场结束，避免在动画或仍按住扳机时切回相机。
6. 视角恢复 CAS：同 Room/PC/Pawn/System、保存 ViewTarget 仍有效、`VR_ViewIndex` 未变且当前 ViewTarget 仍为本事务设置的 Pawn 时，恢复保存 ViewTarget。若其他系统合法改变视角，则不覆盖它。
7. 输入恢复与相机 CAS 分开：若仍是同一有效本地舞者 System，且本事务确实悬挂过该两组件，应恢复舞蹈输入，即使另一流程改了 view/index。若舞蹈已退出、房间/Pawn/System换了，不 Push 旧组件。禁止循环每帧重复 Push。
8. 确认同一 System、Character 有效、System.PlayerID==localId 后，调用一次 `System.RefreshCharacter()`。保留原服装选择/拥有状态/同步流程，不直接修改衣服ID或其他玩家。

存在 `OnWatcherJoin`（8519840）陷阱：本地观看者也会写入 MyDanceSystem/MyInteractiveBox，但不调用 PushDanceInput。因此仅 MyDanceSystem 有效不能证明自己是舞者。默认本事务只支持明确同ID的自己舞者。若后续支持观看者，必须保留不 Pop/Push 舞者输入、绝不 RefreshCharacter 的独立分支。

关闭失败、重新载入 Mod 和中途退出需有恢复路径；在同实例仍可识别时归还本事务的输入，不能以相机 CAS 失败为理由永久丢弃舞蹈输入。若无法证明输入确实由当前事务移除或对象身份已变化，保守终止并记录原因。

## 换衣目标证据与局限

`CustomManager.GetCurrentSuitCom`（8447930）非 HMode 返回 `PlayerAvatar.AC_Suit`，没有直接返回 DanceSystem.Character。原服装 UI 更新本地 Avatar 及其持久/同步外观流程；舞者由 DanceSystem 另外生成。因此仅打开菜单不能据此保证舞者立即换衣。

`A_DanceSystem.RefreshCharacter`（6638053）先验证已有 Character，通过 `GetCurrentFemale(PlayerID)` 和 `GetPlayerRoles(PlayerID,role)` 获得角色设置，然后调用 ChangeSuit、RefreshCustomizationParts、RefreshDressState、特殊服装状态及色彩刷新。本函数没有重建 DanceSystem 或主动重启舞蹈。关闭菜单后执行一次是低侵入候选；如果原角色数据经异步服务器确认才更新，可能需要后续事件触发刷新。未实测前不应承诺即时外观和联网一致性。

## HManager 生命周期与适配器

`A_ClientHManager.Setup`（6817711）在有效 Room 调用 SpawnHController，VR override（17679821）创建 A_VR_HManager 并 SetOwner(Room)。检查到的舞蹈加入/退出没有销毁它，正常初始化的房间可预期仍有实例，但静态分析不能证明每个舞蹈场景都存活。菜单事务应该直接通过本地 VR Pawn/Room/DanceManager绑定，作为现有 HManager context 缺失时的独立 fallback，不得仅因 `in_h_mode=false` 阻断舞蹈菜单。

## OperateDisabled 来源和 Trigger 边界

本次全缓存验证的函数扫描见 `inspect_dance_disabled.py` 及 `disabled-*.txt`。Pawn 的 `VREvent_Interactive_SetOperateDisabled_Event`（17786598）直接赋值 bOperateDisabled，调用 ApplyInteractiveClickPointsBlocking，并在 true 时收起已开主菜单。`U_VR_UI_Click.OnStartClicked`（18158689）先调用 PC.VR_Interactive_Start，再对交互 Type=1/2/3/6 广播 HUD VREvent_Interactive_SetOperateDisabled(true)。`OnPlayerExit`（8516294）广播 false。此链证明普通交互UI进入会禁用操作，未证明每个外部进入路线都执行此广播；因此 runtime requiretrue 是窄范围、可诊断的保护。

`AvatarMove`（17788306）先检查 hovered Widget，再读取 bOperateDisabled 并在 true 时直接返回，可防原 Trigger 导航。不要把此flag当作所有 Trigger 功能的保护：`HBlendStart`（17819280）与 `HBlending`（17818539）均未检查 bOperateDisabled 或主菜单可见。HBlendStart 命中女性角色后可以令 bHBlending=true，HBlending 再走 ClientHManager.AdjustHBlend。因此菜单 IMC 的原 consume/priority 和新控件 mapping scope 仍需保持；必要时针对本事务严格限制 HMode/bHBlending，不能宣称 bOperateDisabled 解决全部双触发。

## 必须实测的验证场景

- 自己跳舞的 -1、0、1..4 六种视角：开菜单可见、正确手射线、原衣服页可点选；关闭回原视角，舞蹈不中断。
- 多次打开关闭、一直按住新菜单键、一直按住扳机、动画中再按键：没有重复Push、退出舞蹈或越过转场。
- 菜单中修改拥有的衣服/颜色/脱穿状态：关闭后自己的舞者更新；未拥有的衣服仍遵守原UI能力，其他玩家不受影响。
- 打开菜单后别人/服务器停止舞蹈、换房间、Pawn重建、角色离开、视角被其他流程改变：旧ViewTarget和旧输入组件均不复活。
- 观看他人舞蹈：本地ID不等于舞者ID时不刷新其Character、不补入舞者输入。
- HManager不在场或HMode关闭时仍可绑定独立菜单；关闭恢复保留原HMD真实移动，完全不ResetOrientationAndPosition。

本机候选未安装，以上运行时结果全部待真实游戏与头显验证。
