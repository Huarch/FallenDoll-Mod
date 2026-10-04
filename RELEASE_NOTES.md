# v0.6.0-candidate · Grip 三轴移动与 Demo H 操作

- 修正实际日志中的视角移动误禁用：角色操作标志不再阻止待机、H 自由视角及已校准第一人称的 Grip 三轴移动。保留所属、菜单、追踪、转场、碰撞和钢管舞边界。
- H 场景摇杆左右调整原生动画姿势混合，上下调整速度；视角转向改为松开 Grip、握住 Trigger 后水平转动手柄。原 Grip＋Trigger 第一人称组合、A 菜单、摇杆按压切视点、B 退出保持。
- 新操作复用同一个输入 context，H 中消费原生轴与 Trigger，菜单及待机恢复原入口。参数变化走真实开放的原生回调，不直接调用未反射的内部方法。
- 修复实际日志里的身体重叠查询输出参数：使用四个独立可写 table，并从 HitResult 读取骨骼。
- 保留旧配置，新增模块缺少配置项时使用默认值；旧候选包和安装备份保留。

**离线检查不证明真实 Quest 输入消费或舒适性。重新启动游戏后测试 Grip、摇杆动作、Trigger 转向及菜单点击。**

# v0.5.3-candidate · 修复实际 VR 输入与触碰入口

- v0.5.2 实际单人 VR 日志已确认 POV 校准与主手挂接／恢复运行，单手按键准备却因 `AddMappingContext` 不可调用而失败。
- Enhanced Input 接口的添加、移除及状态查询统一通过反射 UFunction 显式传入 subsystem，覆盖单手、共享 Grip、旧组合与菜单状态查询；模拟成员默认不可调用，防止同类漏检。
- 移除对未反射 `GetMainBodyPart` 的依赖，沿原生身体选择顺序读取现有服装组件 MainMesh 或角色 BodyParts 首项，保留类型、所属和世界核对。
- 角色原动作入口缺少反射或调用失败时只跳过新增动作，保留接触震动；不强开待机或打断 H／舞蹈。
- POV 按键仅在全部构建成功后缓存；失败后退出重进可完整重建。
- 扩大审查后，菜单／POV／结束抓取和舞蹈机位改用真实开放的原生回调，Grip 球形碰撞改用引擎接口；舞蹈菜单保留原动画生命周期及输入栈顺序。
- 当前构建未开放安全角色反应入口，新增触碰以震动为主；舞者主动换装刷新及旧原生 Grab 补充模式尚不支持，不再直接调用内部 helper。

**修复后的实际按键消费、身体碰撞、Quest 震动与角色动作仍需实测。** 下载 `FallenDoll-BetterVR-Playtest-v0.5.3-candidate.zip`，关闭游戏后备份卸载旧版，再更新并保留原配置。

# v0.5.2-candidate · 修复 UE4SS FName 构造器兼容

- v0.5.1 实机日志已确认普通 VR 的本地 Owner／VRPawn 绑定可用，但单手和 Grip 初始化被 `FName/FKey constructor unavailable` 拒绝。
- 修复对 FName 构造器类型的错误要求：接受真实可调用的类型对象及普通函数，调用后验证返回 FName；不使用字符串替代。
- 同步修复单手按键、Grip、POV 操作、旧组合入口和 POV 手部挂接的同类检查。
- 回归使用可调用类型对象及真实 Name 形状，覆盖不可调用或无效返回值在输入／挂接写入前被拒绝。

保留 v0.5.1 的 VR Owner 修复。**实际按键消费、Quest 震动及角色动作尚待头显验证。** 下载 `FallenDoll-BetterVR-Playtest-v0.5.2-candidate.zip`，关闭游戏后备份卸载旧版，再用右手或左手安装按钮更新。

# v0.5.1-candidate · 修复 VR 控制对象识别

- 修复“日志显示已加载、进入单人 VR 后全部操作仍无效”：原游戏拥有并使用 VRPawn 作为视角对象，没有直接 Possess 它；旧版错误用直接操控关系筛选，始终找不到上下文。
- 相机／菜单发现、观察及写入前检查，Grip 移动、触碰反馈和舞蹈菜单事务统一改用本地控制器、`VRPawn` 字段、Owner 及同世界关系。
- 保留原相机归属和操控关系，不调用 Possess；控制器正在操控其他 PlayerAvatar 或为空时不再阻塞 VR。
- 回归模拟使用未被操控的 VRPawn，旧 GetPawn／GetController／IsLocallyControlled 假设被显式禁止；非本地控制器、Owner／VRPawn 替换和不同世界仍拒绝。

原 v0.5.0 在本机实际单人 VR 的加载和等待故障已由日志确认。修正版通过相关离线回归；**修复后的真实 VR 输入、Quest 震动与角色动作仍需重新启动测试。**

下载 `FallenDoll-BetterVR-Playtest-v0.5.1-candidate.zip`，关闭游戏，完整解压。已安装旧版时先用旧版卸载按钮备份，再运行 `Install VR.cmd` 或 `Install VR Left Hand.cmd`。旧候选包保留。

# v0.5.0-candidate · 主手触碰反馈

- 增加主手触碰轻震和移动接触脉冲，无新增按键，默认右手、左手预设同步镜像。
- 使用有限时长、非循环原生震动 buffer；默认约 0.04 秒，幅度不超过 0.35，每秒最多四次，静止不持续震动。
- 角色已有原生待机组件及动作数据、处于正常待机时，复用已有头／胸／臀动作；缺少组件时只震动，不创建或强开待机状态。同角色间隔至少四秒；H／POV／钢管舞不切换角色动作。
- 菜单、追踪失效、调整视角及重新居中时暂停反馈；反馈接口错误不影响原 POV 和单手操作。
- 原角色反应可能显示/清理道具；不增加账号好感、配音或独立表情系统。动画自带面部效果需实测。

新增触碰状态机 7 组、原生适配层 10 组以及主循环集成 2 组离线检查通过，相关相机／菜单与隔离安装检查通过。**实际游戏、Mesh 接触、Quest 震动和角色动作尚未验证，未安装到实际游戏。**

下载 `FallenDoll-BetterVR-Playtest-v0.5.0-candidate.zip`，完整解压，关闭游戏，先卸载已安装旧版，再运行 `Install VR.cmd` 或 `Install VR Left Hand.cmd`。依赖已有兼容 UE4SS；详见 README 和触碰反馈说明。旧 v0.4.0 包保留。

# v0.4.0-candidate · Playtest VR 单手 Demo 操作

- 默认右手，无需键盘。A 打开／关闭菜单；同手 Grip＋Trigger进入第一人称，已进入时重居中；摇杆按压切人物视点／本人舞蹈机位；B 保留原生退出。
- Grip 只平移和调高度，POV 右摇杆回中后单次转 30°；只要求主手释放与追踪，POV只调整主手Hand／Aim，不依赖另一侧组件。
- 统一的输入消费映射共享给 Grip 平移，菜单里关闭 POV chord、保留原生 Trigger 点击；不用互相竞争的两个 Grip context。
- 保留第一人称重入校准、碰撞检查、本人钢管舞菜单换装及备份卸载。
- 提供默认右手、左手镜像、位置跟随实验三种安装按钮；旧的独立手势实验按钮从本包移除，Demo 组合默认启用。

**测试候选：12 项离线／隔离验证工具及包校验全部通过，未进行实际游戏、Quest头显或真实输入消费验证；未安装到实际游戏。**

下载 FallenDoll-BetterVR-Playtest-v0.4.0-candidate.zip，完整解压后，手动关闭游戏，先卸载已装旧版同名Mod，再运行 Install VR.cmd。左手选择 Install VR Left Hand.cmd。详细按键与头显测试步骤见 README.md。

ZIP SHA256：`bb28471cdb47564ea7dbd8d1c0f7fba3d324bd948625ae5c8a63b24ba66572cb`

# v0.3.0-candidate · Playtest VR 操作调整

- 默认自由 VR／POV 中 Grip 只平移和调高度，不按射线落点切换旋转；使用追踪局部位置防止自身移动产生反馈。
- 第一只手拥有拖动，第二只手松开不打断；菜单、模式、追踪或外部位置变化后，松开双 Grip 才重新启动。
- 第一人称右摇杆回中后单次转 30 度，围绕头显眼位；自由 VR 保留原摇杆转向和传送。
- 保留原碰撞检查、MoveSpeed 和握拳显示，以及第一人称校准、菜单与本人钢管舞换装功能。
- 原 Grip＋Trigger 安装按钮仍作为独立旧式实验，选择时会关闭新 Grip 消费器；本次请先测试 Install VR.cmd。

**测试候选：实际游戏、Quest 头显及真实输入消费尚未验证。** 11 项离线／隔离验证工具全部通过，打包校验通过。未安装到实际游戏。

下载 FDVRComfort-Playtest-v0.3.0-candidate.zip，解压后先手动关闭游戏，再运行 Install VR.cmd。已有 v0.2.0 同名 Mod 需先卸载；卸载会备份配置，不覆盖用户目录。支持的构建与测试步骤见 README.md。

ZIP SHA256：`a0dfdabb4f65bdaf1f09b4de3276a6f95c38cde604a38603cddae3c2dbed03b5`

# v0.2.0-candidate · Playtest VR 独立 Mod

- 修正反复进入第一人称时的原点位移与朝向叠加，恢复原生 Grip 移动、摇杆菜单及手眼追踪空间。
- 提供键盘快捷入口；Quest Grip＋Trigger 与动画眼位跟随保持为可选实验。
- 本人钢管舞中可临时打开原服装菜单；关闭后恢复机位和舞蹈输入，尝试刷新同一舞者服装。
- 提供独立安装／卸载及备份，校验当前 Playtest 构建和脚本哈希。

**预发布测试候选：实际游戏及 Quest 头显测试尚未完成。** 不适用于 Demo、Legacy 或桌面模式。

下载 `FDVRComfort-Playtest-v0.2.0-candidate.zip`，解压后优先运行 `Install VR.cmd`。依赖已有兼容 UE4SS；详见 README.md。

原包 SHA256：

```text
a7551ec6397a6a0fa9f9b697331c6f48ec43637f268b4e0bf8106fdffd8f672b
```
