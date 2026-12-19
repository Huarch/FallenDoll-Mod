# FallenDoll-Mod

[English](README.md) | 简体中文

面向 **Operation Lovecraft: Fallen Doll Playtest（`0.9.1`）** 的 UE4SS 功能与体验优化 Mod 聚合仓库。
每个 Mod 独立维护在各自对应的分支中并完整保留 Git 提交历史，安装包统一发布在 [Releases](https://github.com/Huarch/FallenDoll-Mod/releases)。

## Mod 目录

| Mod | 分支 | 最新版本 | 功能简介 |
| --- | --- | --- | --- |
| **FD-LocalUnlocks** | [`local-unlocks`](https://github.com/Huarch/FallenDoll-Mod/tree/local-unlocks) | [`local-unlocks-v0.8.92`](https://github.com/Huarch/FallenDoll-Mod/releases/tag/local-unlocks-v0.8.92) | 本地服装、预设、姿势、角色与外观隔离解锁；房间稳态零主线程尖峰 |
| **FD-ExperimentAnywhere** | [`experiment-anywhere`](https://github.com/Huarch/FallenDoll-Mod/tree/experiment-anywhere) | [`experiment-anywhere-v1.0.12`](https://github.com/Huarch/FallenDoll-Mod/releases/tag/experiment-anywhere-v1.0.12) | 解除实验摆放碰撞限制，支持任意位置部署 |
| **FallenDoll-BetterVR** | [`better-vr`](https://github.com/Huarch/FallenDoll-Mod/tree/better-vr) | [`better-vr-v0.6.19`](https://github.com/Huarch/FallenDoll-Mod/releases/tag/better-vr-v0.6.19) | Playtest 0.9.1 VR 视角稳定、单手操控与触碰反馈；桌面模式自动安全静默 |
| **FD-SkipStartup** | [`skip-startup`](https://github.com/Huarch/FallenDoll-Mod/tree/skip-startup) | [`skip-startup-v1.0.1`](https://github.com/Huarch/FallenDoll-Mod/releases/tag/skip-startup-v1.0.1) | 跳过启动 Logo 画面（支持桌面与 VR 模式） |
| **FDExitFix** | [`exit-fix`](https://github.com/Huarch/FallenDoll-Mod/tree/exit-fix) | [`exit-fix-v1.0.0`](https://github.com/Huarch/FallenDoll-Mod/releases/tag/exit-fix-v1.0.0) | 修复游戏退出卡死，实现快速干净退出 |

## 快速安装

1. 前往 [Releases](https://github.com/Huarch/FallenDoll-Mod/releases) 下载所需 Mod 的压缩包。
2. 完整解压后运行包内安装脚本（或将对应 Mod 目录复制到 `Paralogue\Binaries\Win64\ue4ss\Mods\`）。
3. 确保游戏 `Paralogue\Binaries\Win64\` 已安装 UE4SS（部分 Mod 也提供了 `-with-UE4SS.zip` 一体包）。
4. 各 Mod 的详细配置、按键说明与排查方式请切换至对应分支查看其 `README.md`。

## 相关项目

- **[MotionBridge](https://github.com/Huarch/MotionBridge)** — 桌面端动作桥接、3D 预览与 TCode 设备输出工具（`v2.2.0+` 支持命名管道零磁盘传输）。
- **[MotionBridge-GameMod](https://github.com/Huarch/MotionBridge-GameMod)** — Fallen Doll Playtest / 社区版 0.9.0b / Demo 的 TCode 骨骼采集 Mod（`v1.1.0`）。

---

*非官方社区项目，不包含任何游戏原始资源文件。*
