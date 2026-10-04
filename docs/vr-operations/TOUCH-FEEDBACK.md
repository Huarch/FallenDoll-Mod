# BetterVR v0.5.0：主手触碰反馈候选

范围：当前支持构建的 Playtest 原生单人 VR、Quest/Oculus Touch。默认右手；左手安装预设同步选择左手反馈。既有 Demo 式操作不变，无需新增按键。

## 接触反馈

- 第一次有效接触轻震。手不动时不会连续震动；持续接触并移动主手时，每秒最多四个较弱脉冲。
- 同角色重新接触至少间隔 0.5 秒；跨角色也受全局频率限制。默认幅度 0.16、摩擦 0.08，约 0.04 秒；硬上限幅度 0.35、时长 0.06 秒。
- 使用瞬态 `HapticFeedbackEffect_Buffer`，有限样本以零结束，`PlayHapticEffect(..., bLoop=false)` 自动结束。不使用需要后续停振回调的持续 `SetHapticsByValue`。
- 菜单、手势调整视角、POV 校准未就绪、追踪失效、目标切换、传送/重新居中和明显位置跳变时取消接触状态。恢复后先离开角色，再触碰。
- 浮动 UI 的 Trigger hover 和菜单点击路由必须明确为 false，未知状态也暂停；实际 ViewTarget 必须是当前本地 VRPawn。相机切到原舞蹈机位或其他对象时，不用旧手柄世界坐标制造触碰反馈。

接触查询使用选中手原生 `CollisionSphere` 的实际球心/半径，对本地女性角色的主体执行 `K2_SphereOverlapComponent`。v0.5.2 实际日志证明内部 `GetMainBodyPart()` 未开放反射；v0.5.3 从角色已有 `U_AC_Suit.MainMesh` 或角色 `BodyParts` 首项获取主体，与内部函数前两个选择分支相同。每次使用检查组件类型、所属和同世界，不任选服装或猜测未确认的标签备用路径。每秒刷新一次最多 16 个角色引用，采样最多 30 Hz。只接受有效主体、明确成功的查询与一致的弱引用组件身份；不要求 blocking hit 或未填充的皮肤接触点。样本位置是已验证的手球中心；骨名缺失仍可震动，但不会尝试角色反应。两角色同时命中时不猜测目标。见 [当前原生读回修复](TOUCH-OVERLAP-REPAIR.md)。

这是主体 Mesh 接触反馈，不是原软组织的实际受力测量。衣服/主体配置和 UE4SS 输出参数兼容性会影响命中；没有命中不会用最近骨距离制造反馈。原碰撞球和身体物理开关保持原样。

## 角色已有反应

仅复用原生 Head/Breast/Hip 三组触摸动作。骨名来自原桌面触摸函数分组，按 FName 不区分大小写比较，不按骨名片段猜测部位。

Playtest 的 VR 预览管理器 `ChangeCharacter` 是空实现，不能依赖桌面模式的 `preview.Character`／`IdleCom` 已经初始化。新 VR 路径只读取角色已有的 IdleManager 组件；角色自身没有时，查找同世界、唯一指向该角色的已有组件。不会创建组件、启动待机管理器或强开桌面触摸许可。**角色没有可用组件时只震动，不触发动作。**

触碰同一区域稳定至少 0.25 秒后，每次接触最多尝试一次，同角色至少间隔四秒。调用前重新检查：

1. 已有 IdleManager、其所属 Actor 和命中角色有效且在当前世界；组件的 `Character` 正是命中角色，匹配没有歧义。
2. 主体未被换装替换、角色仍可见，并在调用前重新确认主手实际命中同一骨骼／部位。
3. 不在 H、POV、钢管舞、操作禁用、菜单或视角移动手势中。
4. IdleManager 的 `currentState=1`，是原 `IsNormalIdlePlaying` 的保守子集。原函数是 void＋bool 输出参数，本候选不依赖不确定的 bool-out 封送，也不扩大到状态 2。
5. 对应已有 montage 列表非空。

当前构建的 IdleManager `PlayTouch(false)` 未标记为 UFunction，缺少安全的本地角色反射入口，因此本版尚不能提供新增角色反应，新增反馈以震动为主。预留的反应路径只有在原入口开放反射时才会被调用；缺少或调用失败返回拒绝，不关闭接触震动。通过时设置原 AnimType，成功动作及结束回待机由原状态机管理；不强停当前动作，不借用测试关卡脚本、`PlayTouchPart`、完整桌面 `TouchCharacter`、账号好感代理或镜头覆盖。

原 `PlayTouch` 可能显示/清理角色已有道具，这是原待机动画行为，不能承诺只改变表情。原 `PlayFirstMontage` 没有读取 Exp 参数；本候选不新增独立表情系统、配音或兴奋值。动画自带面部曲线需实际确认。小腿和其他未知骨名目前不新增角色动作；有效主体接触仍可震动。

## 配置与测试

`fd_firstperson_stabilizer/Scripts/config.lua` 中：

```lua
touch_feedback={
    enabled=true,   -- false：关闭全部新增触碰反馈
    haptics=true,   -- false：关闭新增震动
    reactions=true,-- false：仅保留震动
    -- 保留其他原配置项
}
```

修改后重启游戏。默认右手、左手安装按钮自动选择对应主手；游戏内无需键盘。首次测试先确认菜单和震动，再在角色房间待机时测试反应；正在进行的 H/舞蹈不应被触碰切换。

离线实际 Lua 测试覆盖接触/停留/摩擦、频率/冷却、位置跳变、错误隔离、主手选择、原生输出参数、有限震动 buffer、碰撞结果拒绝、动作许可及 main 接入。安装器回归在假游戏目录测试。实际 Quest 头显、Mesh 命中、震动、montage 加载与舒适性尚未验证；本包为测试候选。v0.5.1 的 VR 所属关系修正见 [修复说明](VR-HELPER-BINDING.md)。

接口不可用时停止新增反馈，原 POV 和单手操作继续运行。角色引用和原生对象变化时不写旧对象；有限震动无需旧世界停振回调。

v0.6.4 后续检查修复了纯读取碰撞查询抛错后永久停用的问题：这类异常只清掉接触证据，继续遵守原 30Hz 读取预算；后续必须读到明确无接触，才允许新的接触反馈。查询期间 binding identity/ready 变化也丢弃返回的旧 contact，不补发 pulse 或延续旧 dwell。feedback 层收到震动/反应写 callback 抛错后仍永久拒绝重试；adapter 原有的反应拒绝/有条件回滚后返回 false 继续保留 haptics。本轮不扩大当前未开放 PlayTouch 的入口或修改该回滚路径。

本轮实际 Lua 回归 **feedback 8/8、adapter 14/14** 通过，覆盖浮动 UI true/unknown 无 query/无 pulse、离开 UI 后须无 contact 再恢复、foreign ViewTarget 对旧读取/输出 callback 的拒绝，以及只读 query throw/有效 overlap 抖动、查询时 stale world、新 identity、查询中 binding 替换、采样和冷却预算。报告确认验证期间源码字节一致。通过结果仅是离线 mock 证据；未安装、未启动游戏或验证头显。

原生接口依据：[Epic 组件球形查询](https://dev.epicgames.com/documentation/en-us/unreal-engine/API/Runtime/Engine/Components/UPrimitiveComponent?application_version=5.5)、[有限震动 buffer](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/Haptics/UHapticFeedbackEffect_Buffer?application_version=5.5)、[PlayHapticEffect](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/GameFramework/APlayerController/PlayHapticEffect?application_version=5.5)。本机构建的注册与脚本证据留在本地，包中不含游戏资产。
