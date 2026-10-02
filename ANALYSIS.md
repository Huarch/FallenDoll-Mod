# Demo / Playtest 第一人称与 VR 操作分析

调查日期：2026-10-03。用户设备：Quest／Oculus Touch。当前安装包重新提取的静态证据与头显实际效果分开记录。

当前 v0.4.0 默认操作按用户确认的 Demo 方案对齐：A 菜单、同手 Grip＋Trigger 进入／重居中、摇杆按压切视点、B 保留原生退出。详见 [当前单手方案](docs/vr-operations/SINGLEHAND-DEMO-CONTROLS.md)。下文保留原生及早期候选分析背景。

## 核心结论

用户补充的“Demo 定位后可以继续移动相机、呼出菜单；Playtest 不可以”，与当前输入路径完全吻合。Demo 只做眼位定位，原自由观察输入保持有效；Playtest 移除默认输入表，POV 绑定只处理切换与退出，Grip 和菜单入口同时失效。这是本次 Mod 的主要修复范围。

Playtest 的进入算法保留了错误的水平头显偏移符号，没有消除进入时的头显 yaw，退出又把内部视角原点直接清零。这些代码机制与“移动或转头后再次进入，位置和方向偏离”的触发过程吻合；尚未通过头显 A/B 证明这是现场问题的全部原因。

另一个潜在来源是：被选人物的动画相机继续更新，VR 玩家相机只在切换时复制一次落位。已查脚本没有持续跟随人物眼位的路径；不能据此排除未查到的 C++ 路径。

## 四条路径比较

| 项目 | Demo Desktop | Playtest Desktop | Demo 原生 VR | Playtest 原生 VR |
|---|---|---|---|---|
| 主要对象 | BaseAnimCharacter、HSceneManager | A_BaseAnimCharacter、U_AC_CharacterCamera、U_ClientHPovCom | VRController、VRManager | A_VR_MainPawn、A_VR_HManager |
| 入口 | P 键→ChangeCamera | 原生 POV UI／输入 | 同手 Grip＋Trigger→EventPOV | 相机菜单→VR_POV_Enter；进入后换输入表 |
| 含义 | 人物相机视点切换 | 人物相机视点及朝向模式 | 当前人物眼位的一次定位／重居中 | 有明确进入、切换人物和退出状态 |
| 相机定位 | CameraSocket；直接附着或逐帧只更新位置 | CameraSocket；直接附着或 CameraRotator 逐帧更新位置 | Root 放眼位，重置头显追踪基准，VROrigin 取目标 yaw | Pawn 放人物 Camera＋前方 10 cm，Scene 做头显补偿 |
| 层级 | 人物 Mesh／socket | 人物 Mesh／CameraRotator | Root→VROrigin→Camera | Root→VROrigin→Scene→Camera；VROrigin 默认 −88 cm |
| 离开／恢复 | 返回 CameraPawn | POV 组件管理 | 读取当前动作／组的保存机位；没有则不动作 | OldPawnTransform 恢复玩家，Scene 写 identity |

Demo 的 Desktop P 键不能当成 Demo VR 的同款入口。当前 Demo VR 的 Quest 快捷方式是同手 Grip 后 Trigger；Index 则是 A＋Trigger，因为它的“Grip”动作实际映射到 A。

## 为什么 Demo 更顺手

- 核心眼位定位不用先打开相机菜单；重复同样组合即可再次定位。
- Grip 拖动视角，Trigger 在菜单关闭时用于转向；打开菜单后用于点击，转向条件被阻止。
- 菜单按视线位置摆放，默认水平朝向；左右菜单键循环主菜单、控制面板、关闭。
- 摇杆可调动作并使用 12 格快捷轮盘。不能把配置里的残留 Teleport 名称当成 Demo 实际传送操作。

Playtest 增加角色导航、动作混合、抓取平移／旋转和多个输入模式。Quest 普通 3D 主菜单用 X／A 开闭；Y／B 的 IA_Menu_Close 在已查脚本中用于 H 活动 ESC、预览退出和舞蹈退出，未找到普通主菜单关闭绑定。进入 POV 后 X／A 改为切换人物，Y／B 改为退出。Grip／Trigger 默认映射被移除，手部握合动画值可能停止更新，所以不能用握合值可靠实现重复快捷键。

POV 还隐藏整个 VR Pawn，手与射线也可能不可见。Camera 属于 Scene，但四个手／瞄准 MotionController 是 Scene 的兄弟节点。只改 Scene 不会同步校正手柄。候选在校准成功后将四个原生节点整体重挂到 Scene，保持相对变换与实时 XR 更新；退出只恢复仍属于本 Mod 的父节点关系，不恢复旧手柄坐标。

v0.2.0 将空闲摇杆按键用于原生 ToggleMenu，Grip 单独调用 GrabStart／Grabing／GrabEnd。v0.3.0 默认使用 [独立纯平移接管](docs/vr-operations/GRIP-TRANSLATION-DESIGN.md)，不回放原抓取；POV 右摇杆回中后单次转 30 度。菜单可见、碰撞未关闭或 UI 拖拽／悬停时暂停相机移动。菜单或自有抓取期间临时显示 VR Pawn，只在同一 POV、可见状态未被外部改写时恢复隐藏。默认没有恢复整张默认输入表。

## 偏移数学

在简化的单位旋转条件下，头显局部位置为 `(hx,hy,hz)`，原始进入写 Scene 为 `(hx,hy,−hz)`。Scene 加 Camera 后得到 `(2hx,2hy,0)`，再叠加父级 VROrigin。以横移 32 cm、侧移 −17 cm 为例，离开追踪原点越远，错误越大。原始玩家朝向取人物 Camera yaw，之后头显 yaw 又继续叠加，已转头的重入就会出现方向差异。

独立 Mod 在原生落位后使用当前完整父级 P、头显局部 H、目标世界位置 D／yaw A 解算：

`Q_scene = inverse(Q_parent) × yaw(A) × inverse(yaw(H_rotation))`

`L_scene = inverseTransformPosition(P,D) − rotate(Q_scene, SceneScale × H_location)`

仅进入、参与者切换或主动重居中时计算；退出恢复进入前快照。普通头显运动不重新归零。遇到非均匀父级缩放、未知组件关系、追踪失效或替换对象则停止校准。通常在下一次游戏帧观察到变化，实际调度延迟需进游戏确认。

## 钢管舞相机和换装菜单

钢管舞加入路径 `OnPlayerJoin` 会把 `VR_ViewIndex` 设为 −1，调用舞蹈视点刷新：−1 对应 VR 玩家 Pawn，0 对应 DanceSystem，1～4 选择舞蹈相机。它没有走 HManager 的 `bInPOV` 进入算法。因此，看上去进入第一人称，并不证明触发的是前面的 H 场景 POV。

菜单失效有直接代码证据：`A_VR_MainPawn.ToggleMenu` 检测 `DanceManager.MyDanceSystem` 后返回，日志原文为“跳舞中 → 忽略菜单切换”。原菜单按键同时被舞蹈输入改成切机位和退出舞蹈。

原主菜单展开动画使用实际 PlayerCameraManager 的位置／方向，将菜单放在前方 80 cm；但 `SetMotionControllerReference` 从当前 ViewTarget 查找 MotionController，没有 VRPawn 回退。DanceSystem 视角能摆放菜单，却可能没有可绑定的手柄。候选先暂时返回 VRPawn，确保原生手柄查找可用；这是菜单交互的设计选择，关闭完成后按当前相机归属与视点编号比较恢复原机位。

本次 v0.2.0 增加独立舞蹈菜单上下文，不以 HManager 是否存在作为入口。只接受同一 World、本地控制器持有的 VRPawn、所属 GameInstance 中唯一玩家子系统，以及与舞者 PlayerID 一致的身份。当前输入／角色状态未知则等待，不猜测原生子系统的模块名。

打开菜单时，仅调用原 `PopDanceInput(pc)` 暂时取下舞蹈自己的两个输入组件。衣服页转场完成后调用原页面刷新；保留操作禁用标记和换角色／卡片隐藏规则。完全关闭菜单碰撞、相关按键松开后再归还舞蹈输入，避免 Y／B 在菜单关闭边缘变成退出舞蹈。输入归还与相机恢复分别比较归属，其他合法相机改动不会造成输入一直失效。

服装 UI 的 `PlayerAvatar` 与舞台上重新生成的 `DanceSystem.Character` 是不同 Actor。候选保持 UI 原绑定，在菜单关闭后，对仍属本地玩家的同一个舞者调用一次原 `RefreshCharacter`。已解码函数只更新衣服／定制／穿着状态，不重建舞者或重播动作；不保证后台服装数据的实际同步时间。

`bOperateDisabled` 会阻止 AvatarMove，HBlendStart 没有同样的判断。本版保留该标记，要求非 H 模式且无正在进行的 HBlend，再允许舞蹈菜单；原菜单 Trigger 的实际消费顺序仍需头显测试，不能仅凭这一标记宣称全部 Trigger 副作用已经排除。证据和测试范围见 `analysis/vr/DANCE-MENU-CONTRACT.md`、`analysis/vr/DANCE-CAMERA-OUTFIT.md`。

## 扩大检查后的改善清单

| 优先级 | 当前发现 | 对 Quest 的意义 | 本次处理 |
|---|---|---|---|
| 高 | 水平偏移／yaw 叠加、退出丢原点 | 直接匹配复现过程 | 自动校准与恢复候选 |
| 高 | POV 去掉 Grip／菜单映射，绑定仅切换与退出 | 进入后无法移动机位或呼出菜单 | 默认恢复 Grip、摇杆按键菜单、Ctrl＋F4 备用 |
| 高 | 整个 Pawn 隐藏；手与相机追踪父级不同 | 菜单射线不可见、手眼位置可能不一致 | 默认追踪空间同步；菜单／自有抓取时临时显示 |
| 高 | 钢管舞明确拒绝普通菜单，菜单键另用于机位／退出 | 无法方便换衣，直接放开按键可能误退舞蹈 | 独立换装事务；临时 VR 视角、舞蹈输入暂停、关闭后恢复与服装刷新 |
| 高 | 人物动画 Camera 更新，VR 玩家一次落位 | 人物移动后眼位可能脱离 | 可选位置跟随；方向跟随关闭 |
| 高 | 快捷入口依赖菜单；输入模式改变按钮用途 | 多一步操作、需要记住模式 | 键盘快捷入口；可选 Quest 同手组合 |
| 高 | Trigger 同时导航角色与调整动作，Grip 同时抓取 | 简单组合补丁可能双触发 | 独立消费组合候选，默认实验关闭 |
| 中 | POV 输入表含摇杆，但绑定函数只接切换／退出 | 摇杆有映射也可能无反应 | 本版按键用于菜单；摇杆连续转向配置默认关闭 |
| 中 | 菜单关闭先变 bVisible=false，动画完成才关闭碰撞 | 关闭期间仍可能误点或拖拽 | 组合检查可见性、碰撞、拖拽、悬停 |
| 中 | 菜单在视线前 80 cm，并包含俯仰朝向 | 低头／抬头时可能不方便 | 建议可配置距离、水平朝向；本包未改菜单布局 |
| 中 | Grab 根据射线目标世界高度选择平移／旋转 | 同一手势可能表现不同 | 本版保留原生规则；后续适合加入明确模式选择 |
| 中 | 双手共用 GrabIndex，任一松手都能 GrabEnd | 可能取消另一手抓取 | POV 恢复只结束自身手的抓取；自由观察原路径未改 |
| 其他设备 | Index 左菜单 Trigger 漏映射，重复 Vive 左 Trigger | Quest 的 Trigger 映射存在 | 证实当前资源问题；本包未修改 Index 映射 |

这些项目中，部分属于确定的映射遗漏或状态逻辑，部分属于操作设计取舍。没有把“更舒服”的猜测当作实机结论。本次改善范围是第一人称校准、机位移动、菜单入口、手眼追踪空间、快捷入口及可选眼位跟随。菜单距离／朝向、转向舒适度与抓取模式是后续可改善项。

## 验证与来源

- 当前 Demo VRController／VRManager／VRMotionController 蓝图重新从安装包提取，字节码回读一致。
- 当前 Playtest Pak02 脚本缓存 SHA256：`642e4bda92ffd28c3f78b0a9b02917c4136193afc31049da3f52c05dc9c7d4c2`。
- 当前 Pak29 的 VR_MainPawn 与 IMC_Default／Menu／POV 共八个资产文件重新提取，逐文件哈希与已分析资产一致。
- 数学验证使用真实 Lua 与独立数值参考，覆盖父级 −88 cm、旋转、缩放、重入、退出、物理头部运动、替换对象及位置跟随。
- 输入构造与失败回滚使用模拟引擎接口；不能证明真实消费顺序。头显与实时 UE4SS 测试尚未执行。

Enhanced Input 的映射上下文、优先级和组合触发机制参见 [Epic 官方说明](https://dev.epicgames.com/documentation/en-us/unreal-engine/enhanced-input-in-unreal-engine?lang=en-US)。AS 直接 native 调用可能绕过 UFunction hooks，不能把 setter hook 当作完整观察证据，相关接口语义参见 [UE4SS 官方文档](https://docs.ue4ss.com/dev/lua-api/global-functions/registerhook.html)。独立候选采用游戏线程帧观察。

完整原始调查留在源工作目录的 `analysis/demo`、`analysis/playtest`、`analysis/vr`；打包只包含 Mod、自写说明及验证摘要。
