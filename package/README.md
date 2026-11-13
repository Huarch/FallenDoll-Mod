# FDSkipStartup v1.0.1

独立的 Playtest 启动片头跳过 Mod，默认启用，无快捷键。

- 跳过桌面和 VR 的厂商 Logo / 内容提示片头。
- 保留原游戏的结束流程、准备场景加载、语言初始化和登录检查。
- 仅处理启动阶段，完成后停止检查，不修改存档、云端数据或签名脚本缓存。

## 安装与卸载

下载 Release ZIP 并解压。需要已安装兼容的 UE4SS；安装器严格校验游戏和运行库版本，ZIP 不包含 UE4SS。

完全退出游戏后，在解压目录运行：

```powershell
.\Install-SkipStartup.ps1 -GameRoot '你的 Playtest 游戏目录'
```

卸载运行 `Uninstall-SkipStartup.ps1`，使用同样的 `-GameRoot` 参数。升级前先卸载旧版；卸载会备份 Mod。

## 验证范围

原 v1.0 的桌面跳过由运行日志确认，VR 跳过由用户实测确认。v1.0.1 改用新版原生启动界面类型及原生完成计时，不再依赖旧蓝图类名和完成函数 GUID；VR 启动会继续等待并跳过 CW 前导之后的 VR Logo。21 项针对性逻辑检查通过，新版本实际播放效果待重启确认。资源加载耗时仍然保留。

开发与检查见 [BUILDING.md](https://github.com/Huarch/FallenDoll-SkipStartup/blob/main/BUILDING.md)。
