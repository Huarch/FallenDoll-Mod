# VR 接触查询读回修复

范围：Playtest 原生单人 VR 的主手触碰反馈。现有碰撞、人物显隐、视角、角色动作许可与反馈强度不变。

历史运行日志在 2026-10-04 18:21:46.0575175、18:21:50.5667038 记录 `mesh overlap has no blocking hit`。当时原生查询已经返回 true，证明至少有角色和主体进入查询；额外的 blocking-hit 门槛拒绝了这个结果。日志没有证明真实头显收到震动，也不能说明每种角色均能查询。

当前安装 EXE 的只读反汇编核对了两条路径：`K2_SphereOverlapComponent` exec thunk RVA `0x3a2d880` 调用 native RVA `0x4025040`；native 函数在 `0x4025040..0x4025156` 执行 OverlapMulti，成功且数组非空时从第一个 FOverlapResult 构造并复制 FHitResult 至 OutHit。它不写独立 HitLocation、HitNormal、BoneName 三个输出参数。HitResult 构造函数 RVA `0x396d000` 从 overlap 身份数据填充组件等字段及 blocking 位，没有提供皮肤表面的接触位置。运行 Mod 不使用这些地址。

修复后的接触条件是原生 overlap 明确返回 true，并且 `OutHit.Component:Get()` 得到有效组件，严格等于本次查询的已验证主体。组件必须仍属于目标人物、处于本地世界，且当前主体没有替换；两个角色同时命中仍拒绝猜测目标。false 返回仍是明确无接触，查询异常不产生反馈。

Component 的读取依据是 [Epic FHitResult 定义](https://dev.epicgames.com/documentation/unreal-engine/API/Runtime/Engine/FHitResult)：该字段是组件弱引用；[UE4SS FWeakObjectPtr 文档](https://docs.ue4ss.com/lua-api/classes/fweakobjectptr.html) 说明 Get 返回 UObjectDerivative，随后须检查 IsValid。本机 UE4SS `push_weakobjectproperty` 的 Get/GetNonTrivialLocal 分支也构造 FWeakObjectPtr。没有调用未开放反射的 HitResult GetComponent/GetActor helper，也不猜直接 UObject 或其他弱引用表示。

反馈样本中的 position 使用已验证的手球查询中心，**不是皮肤接触点**。球心、手位置必须有限，球半径保留原有有效范围检查。三个未填输出不再被解释成接触点或骨骼。HitResult.BoneName 有可靠名称时才按原精确骨名表分类；缺失、空或 None 时 part=nil，有效接触可震动，但不会尝试角色反应或根据距离猜骨。

弱引用缺失、失效或读取失败属于可重试的只读 query_error：清除接触证据，继续按原预算读取，恢复后必须先确认无接触再允许新反馈。有限震动调用失败仍遵循原写入失败保护。当前构建未开放安全的 PlayTouch 反射入口，新增角色动画仍不可承诺；这次修复解决接触震动查询，不增加角色反应入口。

诊断区分 context 的具体菜单/UI/Grip/Trigger/追踪/HBlend 拒绝原因、扫描得到的角色/主体数、实际候选/查询/成功重叠数，以及首次有限 haptic 调用派发的主手。候选统计还区分隐藏、隐藏字段未知、碰撞关闭和旧主体引用，避免把“发现主体”解释成“已经查询并命中”。context 与查询消息去重并最多每秒记录一次，目标数量只在变化时记录，成功派发每个生命周期只记录一次。日志节流使用的 CPU 时钟不参与接触采样、冷却或动作时间；派发日志不等于物理手柄已经震动。Actor 隐藏字段仍按原反射布尔值读取，不猜数值编码，也不调用未经当前构建证明为 UFunction 的 IsHidden。

实际 Lua 离线 adapter 回归 17/17 通过：默认模拟当前 native 的三个独立输出不写入、非阻挡重叠、缺骨仍震动、弱引用组件身份及错误恢复，并保留 false/foreign/ambiguous/菜单/追踪/有限 buffer 的保护。报告为 `touch-adapter-verification.json`。验证没有运行游戏、安装 Mod、测试物理碰撞或头显。
