# 第一人称遵循人物显示设置

v0.6.14 只解除当前 POV 角色被原生强加的整 Actor 隐藏，让身体、头部、透明度和局部显示由原生组件与材质设置继续决定。整体隐藏模式开启、非当前参与角色、退出 POV、待机、舞蹈及 Dummy 均不写入。默认开启，旧配置缺少 pov_visibility 项时也开启；设为 enabled=false 可关闭。

原生依据：

- A_VR_HManager.VR_POV_Change @17689013 VM92–129 先显示 POV 列表所有角色，VM180–184 再隐藏 POVCurrentIndex 对应的整个 Actor，不区分性别。
- VR_POV_Leave @17693738 VM91–128 重新显示参与角色。
- A_HPerformer.SetHideMode @7291174 VM67–69 写入 IsxHideModeT，VM90–92 更新全体参与 Actor 隐藏。它是整体隐藏保护开关，不能代表男性身体显示模式。
- 男性显示走 OnMaleChange @8438190 type 10 → ApplyMaleDisplayMode @8453173，调用 SetCustomization、EnableOpacityMode 和 GenitalOnlyMode。Mod 不重放这些函数，不写 Mesh／材质设置。
- GenerateCharacter @7193638 VM791–793 设置角色 Owner 为 HPerformer，VM803–805 加入 AnimInstanceList，用于确认本地归属。

主循环在相机命令后重新观察，再通过独立只读 visibility_context 补全 H／舞蹈模式，不依赖菜单、指针或输入消费初始化。v0.6.13 直接传入原始观察，遗漏 in_h_mode，因此实机显隐模块始终拒绝工作；本版修复此断点。

要求当前本地 VR Controller、VRPawn、HManager、Performer、POV 组件同世界且归属匹配，IsDummy=false，整体隐藏设置明确且关闭。只选择有效 POVCurrentIndex 对应、同时在 Performer 列表内的角色。每帧读取并比较，仅实际整 Actor 隐藏时调用 /Script/Engine.Actor:SetActorHiddenInGame(false)；稳定帧零写。写前重查当前选择、归属、设置与实际状态，写后确认结果。原生帧尾再次隐藏会在下一帧纠正。

有效同步记录 POV VISIBILITY SYNC，实际修正记录 POV VISIBILITY WRITE。清理和场景替换不向旧角色恢复任何历史快照。

10 组真实显隐 Lua 离线检查及真实主循环组合检查覆盖显示模式保留、整体隐藏保护、当前参与者选择、重复进入、原生延迟隐藏、下一帧纠正、稳定帧零写、归属与 Dummy 边界、写前复查和故障隔离。这些检查不证明 Quest 最终渲染；仍需至少两次进入并检查头显画面与同步日志。
