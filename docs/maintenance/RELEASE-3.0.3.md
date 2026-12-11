# 万象 3.0.3 验收记录

万象 3.0.3 包含自 3.0.2 以来的累计改动。系统要求为 Windows 10（1809 及以上）和 Windows 11 x64。安装包、SHA-256、相应的引擎源码和 Whisper 模型通过 GitHub Release 提供。[发布页](https://github.com/astra-xr/Omnora/releases/tag/v3.0.3) · [官网下载](https://astra-xr.github.io/Omnora/download/) · [依赖及许可](../DEPENDENCIES.md)

## GitHub 发布验收

公开标签 `v3.0.3` 指向提交 `00aee9f`。Windows 发布环境后端 264 通过、0 失败、4 跳过。安装态逐工具实跑 139 通过、0 失败，HEIC 和 ONNX 分轨缺少可选组件。覆盖 10 个公开旧版的升级及回滚全部通过，包括 3.0.2。常规 CI 的 Windows 桌面、OCR 隔离和双平台后端均通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/48750437192) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/48750437232)

正式安装包 SHA-256 为 `4a87183923761b40a4351b19a0629d9149b4c5021d7a014e046e861f08a1423d`。Release 同时提供校验文件、FFmpeg 与 Tesseract 对应源码和 Whisper 多语种小模型。官网下载页已部署 3.0.3 说明，安装包和校验入口使用最新正式版资产。[GitHub Pages 部署](https://github.com/astra-xr/Omnora/actions/runs/48719297796) · [安装包与校验文件](https://github.com/astra-xr/Omnora/releases/tag/v3.0.3)

## 新增与改进

- 提交前检查引擎、输出目录及可用空间，两批任务可按相对路径和执行状态对照。所选任务的诊断导出省略源文件名、路径、参数和原文。
- 工作流 JSON 可对比结构，支持对少量样本进行受限试跑。人工审批继续生效，样本产物留在会话临时目录，正常退出或清空历史时清理。
- PDF 支持纸张与装订检查、扫描质量初筛及原件跳页。纸型和毫米装订宽度处理 `/UserUnit`、裁切与旋转。字幕可检查时间和阅读速度，多帧 TIFF 转 PDF 可导出输入帧和页码的对照。
- 资料库支持动态集合和常用工作流收藏，收藏名称、最近成功使用时间和次数可在本机查看。内置引擎自检区分可用性、版本和短样本结果。
- 其他累计改进包括保留目录结构复制、目录差异交付、带摘要的 ZIP、PDF 分册与批注导出、双语字幕对齐、打印校样、XLSX 脱敏和 CSV 体检。各工具的输入限制与适用场景见[桌面说明](../DESKTOP.md)。

## Windows 本机验收

使用 Windows x64、MSVC、Qt 6.8.3 与锁定运行时依赖。发布前 Windows 后端 266 通过、0 失败、2 跳过，两项均缺少符号链接创建权限。Qt Release 构建通过，资料库、规则暂停、提交前预检和任务对照四项 Qt 测试通过。完整包的启动、界面和运行自检通过。FFmpeg、Tesseract、LibreOffice 和 Whisper 均运行短样本，随包 23 项 Python 依赖与锁定清单一致。

独立安装态验证了工作流样本审批、源 PDF 第 2 页、动态集合与所选任务脱敏。学习资料归档在同一中文扫描样本上贯通 OCR 入库、正文检索、原件跳页、审批和诊断。PDF 阅读压力测试在 D3D11 和软件渲染下分别通过 240 页样本的 20 轮开关。3.0.2 至 3.0.3 的独立目录升级通过锁定文件回滚、解锁重试和卸载，测试任务库、哈希产物及个人文件摘要保持一致。[本机测试详情](../TESTING.md)

## 发布验收与现场待验

Windows 发布工作流负责正式安装包的构建、安装自检、旧版升级回滚、摘要核对和附件上传。常规 CI 验证后端与桌面，Pages 部署官网。干净 Windows 11 交互安装、实际休眠唤醒、原生选择器现场操作和实体打印仍待验证。Explorer 一级菜单保留独立测试原型。[发布工作流](https://github.com/astra-xr/Omnora/actions/workflows/release-windows.yml) · [后续验收](NEXT.md)
