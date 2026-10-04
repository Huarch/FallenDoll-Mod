# 开发与验证

此仓库保存 Playtest 原生 VR 的独立 Mod v0.5.3 测试候选。下载包在本仓库的 v0.5.3-candidate 预发布页面；安装、配置及头显测试步骤见 README.md。

## 环境

Python 3.10 或更新版本，安装 requirements-dev.txt。安装器与按钮验证需要 Windows 自带 PowerShell 5.1 和 cmd.exe。Mod 运行需要兼容的 UE4SS，以及安装器校验通过的 Playtest 构建；没有附带 UE4SS。

## 离线验证与打包

在仓库根目录按顺序运行：

```powershell
python -m pip install -r requirements-dev.txt
python package.py --manifest-only
python verify_camera.py
python verify_input.py
python verify_tracking.py
python verify_pov_controls.py
python verify_grip_controls.py
python verify_grip_adapter.py
python verify_singlehand.py
python verify_view_rotation.py
python verify_pose_controls.py
python verify_pose_adapter.py
python verify_dance_menu.py
python verify_dance_adapter.py
python verify_integration.py
python verify_touch_feedback.py
python verify_touch_adapter.py
python verify_install.py
python verify_launchers.py
python package.py
```

Lua 验证工具在模拟接口中执行实际源码，相机数学使用独立 NumPy 对照。安装器和按钮验证只操作 _build 下的虚拟游戏目录或无安装行为的参数探针，不会启动、关闭或修改实际游戏。验证报告写到根目录，最后一步使用必需的包清单生成 ZIP 及 package-verification.json。

仓库保留已验证文件的原始字节，避免换行转换导致安装清单失配。打包生成必要的清单及报告，无需额外下载、重复计算摘要。旧版发布信息保留在 RELEASE_NOTES.md。

## 验证边界

v0.5.3 实际日志确认了第一人称组合与校准运行，同时暴露移动误禁用和触碰输出参数错误。v0.6.0 的移动修复及新增 H 操作经过离线模拟、安装器隔离验证与包校验，修复后的输入、接触与 Quest 头显测试尚未完成。不要将模拟接口通过视为真实输入消费、衣服同步或 VR 效果已经确认。

分析文档中提到的原始游戏提取资料保留在本地调查目录，未上传到此仓库。这里包含自写源码、分析说明与验证结果，不包含游戏资源或原始二进制。
