# 万象 3.0.4 验收记录

3.0.4 对工作进程生命周期、队列和历史结果处理做了内部整理，并修复 PDF 主动跳页、XLSX 重叠脱敏、预设预检和历史对照的问题。[正式发布](https://github.com/astra-xr/Omnora/releases/tag/v3.0.4) · [官网下载](https://astra-xr.github.io/Omnora/download/) · [依赖与许可](../DEPENDENCIES.md)

## GitHub 正式发布

正式标签 `v3.0.4` 指向 `4ea8055`。GitHub Windows 发布后端 265 通过、0 失败、4 跳过，CTest 10 通过、0 失败。正式安装包逐工具实跑 139 通过、0 失败，HEIC 和 ONNX 分轨缺少可选组件。11 组公开旧版的升级和回滚全部通过，包含 3.0.3。常规 CI 四项全部通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/48828854475) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/48828854554)

正式 Windows x64 完整安装包的 SHA-256 为 `c28927e5c456b346982117273ba091d554bbc8264684c3b8d51daa606fb481e4`。官网已部署 3.0.4 下载说明，Release 提供正式安装包、校验文件、对应引擎源码和 Whisper 小模型。[公开 Release](https://github.com/astra-xr/Omnora/releases/tag/v3.0.4) · [Pages 部署](https://github.com/astra-xr/Omnora/actions/runs/48822309671)

## Windows 本机验收

- MSVC、Qt 6.8.3 与 Ninja Release，启用 `OMNORA_BUILD_TESTS`。Release 构建与 CTest 10 项通过。Windows 后端 267 通过、0 失败、2 项因符号链接权限跳过，Node 回归 6 项通过。
- `--verify-recovery`、`--verify-queue`、`--verify-runtime`、`--verify-ui` 均退出 0。覆盖运行中取消、无已提交的半成品、Windows 子进程回收、同任务编号重试、旧 SQLite 历史与回执以及重新打开审批。
- PDF 验证了跳页、正文搜索、高亮、原有批注删除、另存为新文件和原件保留。软件渲染与 D3D11 各完成 240 页、20 轮打开和释放。滚动调度另做了 QML 函数回归。
- 独立 Native 安装测试验证了 3.0.2 至 3.0.4 的锁定回滚、解锁后升级和卸载，真实哈希任务的编号、事件、产物及个人文件保留。

正式安装包的构建、安装、升级回滚和公开附件由发布工作流核对。干净 Windows 的交互注册安装、实机休眠唤醒、原生滚轮及触控板和签名插件生命周期仍待现场验证。[Windows 发布工作流](https://github.com/astra-xr/Omnora/actions/workflows/release-windows.yml)
