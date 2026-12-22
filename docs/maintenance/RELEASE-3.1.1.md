# 万象 3.1.1 · Windows x64 发布验收

[v3.1.1 正式版](https://github.com/astra-xr/Omnora/releases/tag/v3.1.1) 对应 [3b7b36d](https://github.com/astra-xr/Omnora/commit/3b7b36dc2df8dc29f59f424db97fdac6b3cb1c7f)。[持续集成](https://github.com/astra-xr/Omnora/actions/runs/50983105524) 四项通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/50983105552) 的构建、15 组升级和发布共 17 项全部通过。

## 下载与核验

[完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.1/Omnora-3.1.1-Windows-x64-Full-Setup.exe) · [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.1/Omnora-3.1.1-Windows-x64-Full-Setup.exe.sha256) · [安装与升级](../INSTALL.md) · [更新日志](../../CHANGELOG.md)

正式安装包共 432,257,166 字节。公开校验文件中的 SHA-256 与 GitHub 发行附件摘要一致。

```text
76bed66fe370dcb431a87c6026791f165be5897339cbdceaac8f76dd670fa98e  Omnora-3.1.1-Windows-x64-Full-Setup.exe
```

## 使用场景

- [错误反馈与重试](ERROR-FEEDBACK-R13.md)覆盖提交前提示、任务错误详情与逐文件重试。本机 Windows 专项用一页 PDF 尝试拆分第 2 页，提示有效页码 1，无任务和输出。修正后提示清除，执行得到第 1 页。不同内容的两份 PDF 按输入顺序合并，共三页。
- 三个 JSON 中第二个失败。修复后只重试第二个，原有成功文件的字节和修改时间均未改变。独立批次的 47 项工具另用真实文件测试一项缺失、后一项有效的场景。
- [接续阅读](READING-CONTINUITY-R4.md)和[检索与 CSV](OPTIMIZATION-3.1.0-R1.md)保留原有说明。候选阶段的性能数据仅适用于当时的环境。

## 发布验证 · 2026-12-22

- [持续集成](https://github.com/astra-xr/Omnora/actions/runs/50983105524) 的 Windows 后端 2053 通过、56 跳过，Ubuntu 后端 2093 通过、14 跳过。桌面构建、开发启动器、安装器模板和 OCR 隔离检查通过。仅指定 QA 分支执行的三步未在 main 运行。
- [Windows Server 2022 发布构建](https://github.com/astra-xr/Omnora/actions/runs/50983105552/job/157395663368) 使用 Qt 6.8.3 和 Python 3.13。内置引擎环境执行 `python -m pytest -q -ra tests`，2099 通过、0 失败、10 跳过。跳过涉及系统文件名、FIFO、链接、文件系统差异、外部样本、pillow-heif、ffprobe 和 ONNX。图片、PDF 两项 OCR 混合输入测试通过。`ctest --test-dir build/release -C Release --output-on-failure` 通过 27/27。
- `scripts/test-windows-installer.ps1` 验证安装登记、「发送到」导入、桌面启动、快捷操作、队列恢复、内置 worker 与卸载。安装态实跑 182 通过、0 失败，HEIC 和 ONNX 分轨因缺可选组件跳过，未提供签名插件样本，跳过对应生命周期检查。
- `scripts/test-windows-upgrade.ps1` 对 15 个旧版本逐一验证。包括[从 3.1.0 升级](https://github.com/astra-xr/Omnora/actions/runs/50983105552/job/157424561441)，已登记安装拒绝新目录，文件占用时回滚、解锁后原目录重试成功。收藏、历史样本及个人文件保留。

[测试明细与前两次失败记录](../TESTING.md)包含本机测试和正式构建结果。发布包由 Windows 工作流使用 NSIS 生成。本机原生测试包的校验值只适用于本机测试包。

## 尚未逐项验证

设置保留检查覆盖收藏项。全部偏好、物理多屏、触控板、中文输入法、跨应用剪贴板、从旧版客户端联网下载及取消仍待人工复验。安装包未做 Authenticode 签名。
