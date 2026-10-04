# 第一人称遵循原生人物显隐设置

第一人称不再额外强制隐藏所选角色的整个 Actor。Mod 根据当前本地 H 场景的原生整体隐藏标志纠正 Actor 显隐，人物界面的身体、头部、透明度和局部显示仍由游戏原流程处理。默认开启，旧配置缺少 `pov_visibility` 项时也开启；设为 `{ enabled=false }` 可关闭此修正。

原生证据来自 Playtest 的脚本记录：

- `A_VR_HManager.VR_POV_Change @17689013`：VM92–129 先对 `PovComp.PovAnimInstanceList` 所有角色执行 `SetActorHiddenInGame(false)`，VM180–184 再对当前 POV 角色执行 `SetActorHiddenInGame(true)`。这一整角色隐藏不区分性别。
- `VR_POV_Leave @17693738`：VM91–128 将参与角色重新设为显示。这可能盖过原生 H 场景整体隐藏选择。
- `A_HPerformer.SetHideMode @7291174`：VM67–69 将布尔隐藏设置写入 `IsxHideModeT`，VM90–92 按该设置更新 `AnimInstanceList` 的 Actor 隐藏。`ApplyVisibilityStateToNewCharacters @7370396` VM200–205 同样使用此标志。它是本模块整体 Actor 显隐的依据。
- 男性人物显示选择的原生路径是 `OnMaleChange @8438190` 的 type 10 分支 → `ApplyMaleDisplayMode @8453173`。后者调用 `SetCustomization`、`EnableOpacityMode` 和 `GenitalOnlyMode`，控制身体网格和材质；Mod 不重放这些辅助函数，也不改这些组件。
- `GenerateCharacter @7193638` VM791–793 将新角色的 Owner 设置为 HPerformer，VM803–805 将其加入 `AnimInstanceList`，用于核对当前场景角色归属。

修正限定于有效本地 VR Room Controller 所有的 VRPawn、同 World 且 Owner 匹配的当前 VR HManager，以及其当前 `MyHPerformer`。要求原生 `IsMyHPerformer=true`、`CurrAnimState=4`、`IsDummy=false` 和明确的布尔 `IsxHideModeT`。只处理同时属于当前 performer 角色列表和 POV 角色列表、Owner 为该 performer 的角色。

每帧读取当前隐藏设置，仅在 Actor 的实际隐藏状态与设置不一致时调用真正可反射的 `/Script/Engine.Actor:SetActorHiddenInGame`。写入前重新核对角色、列表归属、世界、所有者、当前设置和实际状态；没有全局 Actor 扫描、`GetClass` 链或 BeginPlay 查询。第一人称进入、切换、退出后可以再次同步当前设置；停止 H、场景切换、失去有效对象或清理时不向旧角色写回任何历史状态。

Dummy H 缺少本模块所确认的同一隐藏设置依据，因此明确跳过；普通待机、舞蹈、衣柜及独立角色设置不在此修正范围内。模块不调用 Demo `ShowHead`，不写组件的隐藏／可见、透明度、服装或身体显示字段，也不修改原生隐藏设置本身。

`verify_pov_visibility.py` 执行真实 Lua 模块，8 组离线检查覆盖人物显示模式保留、即时设置更新、POV 切换／退出、归属与 Dummy 边界、完整列表预检、写入前状态复核、原生失败和清理不恢复旧角色。报告为 `pov-visibility-verification.json`。这些检查验证代码契约；游戏内人物设置与头显渲染效果仍需实测。
