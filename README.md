# Fallen Doll BetterVR — Playtest v0.5.2 测试候选

当前构建的 Playtest 原生单人 VR 独立 Mod，默认 Quest/Oculus Touch 右手操作。按用户确认的 Demo 操作对齐，VR 全程不需要键盘。v0.5.0 增加主手触碰反馈，v0.5.1 修复 VR 对象识别，v0.5.2 修复可调用 FName 构造器兼容，旧候选包保留。

## VR 加载与构造器修复

v0.5.1 实机日志确认普通 VR 的控制器所属关系已识别，但又因 `FName/FKey constructor unavailable` 拒绝输入准备。当前 UE4SS 将 FName 暴露为可调用类型对象，旧版误要求它必须是普通 function。v0.5.2 改为调用并验证返回的 FName，覆盖单手、Grip、POV、旧组合及 POV 手部挂接，不使用字符串替代原生 FName。修复后的按键和头显效果仍需实际确认。

实际单人 VR 日志显示 v0.5.0 已加载但一直等待 VR 控制对象。原游戏将 VRPawn 设置为本地控制器的所属视角对象，没有直接 Possess 它；旧版错误要求 VRPawn 必须是控制器正在操控的 Pawn，导致菜单、移动和触碰功能均无法建立上下文。v0.5.1 改为核对本地 VR 控制器、`pc.VRPawn`、VRPawn 的 Owner 和同世界关系，不修改原游戏的操控或相机归属。详见 [修复说明](docs/vr-operations/VR-HELPER-BINDING.md)。修复后的头显操作尚需重新启动测试。

## 新增触碰反馈

- 有效接触轻震；持续移动接触时发较弱短脉冲，静止不持续震动。无需新增按键，左手预设同步使用左手反馈。
- 菜单、失去追踪、Grip 调视角和重新居中时暂停反馈；恢复后先离开，再触碰。
- 角色具有可用的原生待机组件且正常待机时，复用已有头、胸、臀反应动作；缺少组件或动作数据时只震动。同角色最多每四秒一次；H／POV／钢管舞中的触碰只提供震动，不切换角色动作。
- 反应沿用原动画及其道具清理，不修改账号好感。没有新增独立表情或配音系统，动画自带面部效果需实测。
- `config.lua` 中的 `touch_feedback.haptics`／`reactions` 可分别关闭，`enabled=false` 关闭全部新增触碰反馈。修改后重启。

实际 Mesh 命中、Quest 震动、角色动作及头显舒适性尚未验证。详见 [触碰反馈说明](docs/vr-operations/TOUCH-FEEDBACK.md)。

## 默认右手操作

| 按键 | 功能 |
|---|---|
| **A** | 普通 VR、H 场景第一人称、本人钢管舞：打开／关闭菜单 |
| **Grip＋Trigger，同一只手** | H 场景中进入第一人称；已在第一人称时重新对准人物眼位 |
| **Grip＋移动手柄** | 平移视点、调整高度，保持朝向；不再按射线落点选择旋转 |
| **摇杆左右** | 转向；第一人称每次回中后拨动单次转 30°；自由 VR 保留原生转向／传送 |
| **摇杆按压** | 第一人称切换人物视点；本人钢管舞切换原舞蹈机位 |
| **B** | 保留原生退出：第一人称退出 POV；其他活动沿原生返回／退出路径 |
| **Trigger** | 菜单点击、滑条拖动保持原生；菜单中不触发第一人称组合 |

组合建议先握住 Grip 再按 Trigger，或同帧按下。每次组合后松开本手 Grip／Trigger才再次触发。切视点、菜单关闭或追踪恢复后，Grip 也须松开再握；未使用手的按键或追踪状态不作为恢复条件。菜单显示／转场／UI 拖动期间暂停本 Mod 的 Grip 平移与 POV 转向。

左手版镜像为 X 菜单、Y 原生退出、左 Grip＋Trigger 进入／重居中、左摇杆转向与切视点。第一人称进入须已有原生 H 场景及可用人物视点；组合不把普通空房间强行改为 H 场景。钢管舞是独立相机路径，不运行 H-POV 重居中。

## 保留的改善

- 第一人称每次进入独立校准完整 Scene／VROrigin 父级变换，防止横移或转头后再次进入位置与方向叠加。
- 校准一次后保留真实头显移动、转头、俯仰和侧倾；退出恢复同次进入前的 Scene 原点。
- Grip 使用手柄追踪局部位置差，避免 Pawn 自身移动反馈；保留原生 MoveSpeed 与 8 cm 球形碰撞检查。只移动位置，不用 Grip 写入旋转。
- 单手版只挂接、验证与恢复主手原生 Hand＋Aim 两组件。另一侧未追踪或组件不可用不阻塞本 Mod 的主手流程。
- 本人钢管舞按 A 打开服装菜单，临时暂停原舞蹈输入并在必要时切回 VRPawn；关闭完成后恢复原机位与输入，尝试更新同一舞者服装。保持原角色、舞蹈、拥有状态和操作限制。

## 安装

先手动退出游戏，解压整个包；若已有同名旧版 Mod，先运行旧版卸载按钮，再安装。

| 文件 | 安装内容 |
|---|---|
| `Install VR.cmd` | 默认右手 Demo 式菜单／POV 组合、Grip 纯平移、单手追踪与舞蹈服装菜单 |
| `Install VR Left Hand.cmd` | 同一套功能的左手版 |
| `Install VR Follow Test.cmd` | 右手版＋动画眼位位置跟随实验；建议最后测 |
| `Uninstall VR.cmd` | 卸载，并将脚本／配置保留到备份 |

依赖已有兼容 UE4SS。默认游戏目录为 `D:\SteamLibrary\steamapps\common\Operation Lovecraft Fallen Doll Playtest`；其他路径用 `Install-Mod.ps1 -GameRoot <游戏根目录>`，主手参数为 `-PrimaryHand Right/Left`。安装器校验 EXE、Pak02、Pak29 和十三脚本的哈希，不启动或结束游戏，不覆盖已有同名 Mod。备份保留在游戏目录 `FDFirstPerson-backups`。

## 输入保护与验证边界

默认通过一个本 Mod 的瞬态 Enhanced Input context，统一左右原生 Grip 屏蔽、主手组合与 A／摇杆按压，避免把互相竞争的 Grip context 叠加。只有 H 场景菜单完全关闭、当前主手追踪有效时开放同手 Trigger chord；菜单／非 H／失追踪时关闭 chord，原生 Trigger 的菜单点击继续可达。B／Y 不被映射或读取，保留原生退出。

映射注册、字段和数组读回、作用域切换、失败回滚与单手状态机有离线验证，但**真实引擎是否正确消费原 Grip／Trigger／A 动作，以及 Quest 实际效果尚未验证**。尤其要确认组合不会同时导航人物或调整动作、A 不再原生切镜头、菜单 Trigger 点击不被组合吞掉。未使用手关机后的整游戏表现仍需现场测试；本 Mod 不依赖它的输入或追踪组件，原游戏是否有其他双手要求尚未确认。

## 头显测试顺序

1. 默认右手版，另一手闲置：A 开菜单，用右 Trigger 点击／拖滑条，A 关闭；普通 VR、第一人称、本人钢管舞分别测试。
2. H 场景内先松开本手 Grip／Trigger，再握 Grip 并按 Trigger 进入第一人称；重复组合只重居中。摇杆按压切视点，B 退出。全程不用键盘。
3. 自由 VR 和第一人称均握 Grip 抬高／降低／前后移动手柄；射线指地面时不能旋转，静止手柄不能继续漂移。POV 摇杆左右拨动每次只转 30°，按住／直接反向不重复。
4. Grip 拖动中按 A，菜单应先停止拖动；Grip＋Trigger不能在菜单里触发进入或重居中。关闭和追踪恢复后松开本手即可恢复，不须操作另一手。
5. 本人钢管舞中 A 打开服装页、Trigger换装、A关闭；舞蹈继续、衣服更新、原机位恢复。摇杆按压切舞蹈机位，B 仍可原生退出。
6. 另一手关闭／未追踪，重复前五项；再安装左手版对照。位置跟随实验最后单独测试，有不适回默认版。
7. 先让主手离开角色，再触碰主体：首次轻震，静止不连续震动，移动接触产生较弱脉冲。打开菜单或握 Grip 调高度时暂停反馈。正常待机且已有 IdleManager 的角色可触发头／胸／臀动作；H、POV、钢管舞不切换动作。

若没有效果，查看游戏 `Paralogue/Binaries/Win64/ue4ss/UE4SS.log` 的 `[FD-VRFirstPerson]`、`SINGLE HAND`、`GRIP CONTROLS`、`TRACKING`、`DANCE MENU` 与 `TOUCH` 日志。准备成功不等于真实输入消费或触碰反馈通过。

当前实现详见 [单手 Demo 控制设计](docs/vr-operations/SINGLEHAND-DEMO-CONTROLS.md)、[Grip 纯平移设计](docs/vr-operations/GRIP-TRANSLATION-DESIGN.md)；其余原生 VR 操作审查见 [清单](VR_OPERATIONS_AUDIT.md) 和 [分析](ANALYSIS.md)。
