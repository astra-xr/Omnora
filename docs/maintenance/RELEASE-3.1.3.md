# 万象 3.1.3 · Windows x64

[GitHub 发行页](https://github.com/astra-xr/Omnora/releases/tag/v3.1.3) · [完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.3/Omnora-3.1.3-Windows-x64-Full-Setup.exe) · [SHA-256](https://github.com/astra-xr/Omnora/releases/download/v3.1.3/Omnora-3.1.3-Windows-x64-Full-Setup.exe.sha256) · [安装与升级](../INSTALL.md)

本版保留 184 项工具，离线帮助覆盖 366 个可见参数和 42 篇页面指南。[拾光 2.0.8](../NETWORK-MEDIA.md) 与[飞渡、掠影、摘星 0.9.0](../WORK-WINDOWS.md) 随万象分发。原生抖音任务和历史继续可用。

## 发布流程

在 Windows x64 上使用 Qt 6.8.3、MSVC、Go 和 Python 3.13 构建正式 NSIS 包。开发用的并行安装包与正式安装包格式和哈希不同。核对正式下载时，请使用本页链接的校验文件。版本更新源及官网目录保持不变。

安装器先在专用 Windows 标准账户中验收。手动触发的[本机包验证](https://github.com/astra-xr/Omnora/actions/workflows/verify-local.yml)读取同一草稿，核对提交和安装包摘要，执行历史版本升级和回滚测试。它也会核对既有的三份引擎源码和 Whisper 模型。发布状态以 GitHub 正式发行页为准。

## 2026-12-29 · 正式安装包验收

发布提交为 [ecaeca3](https://github.com/astra-xr/Omnora/commit/ecaeca3ed0f7ea5a7273f164ea19824c58ab066d)。Windows 本机从 [b7df029](https://github.com/astra-xr/Omnora/commit/b7df029e6554a6282bc58ecbf24d6324bae92b6e) 编译，两个后续提交仅修正工作流平台、分支触发条件和对应的测试断言。[文件差异](https://github.com/astra-xr/Omnora/compare/b7df029e6554a6282bc58ecbf24d6324bae92b6e...ecaeca3ed0f7ea5a7273f164ea19824c58ab066d)不含程序或打包资源。

| 检查 | 实际结果 |
| --- | --- |
| `scripts/test-release-worker.ps1` | 使用随包引擎，2,161 通过，0 失败，26 跳过。跳过涉及 Windows 文件系统与链接权限、相机样本、HEIF、ffprobe 和 ONNX 依赖。 |
| `node --test --test-reporter=spec (Get-ChildItem tests/test_*.mjs).FullName` | 63 通过。 |
| `cmake --build build/release --config Release --parallel 6` 和 `ctest --test-dir build/release -C Release --output-on-failure --no-tests=error` | Windows x64 编译成功，30 组全部通过。主程序文件版本和产品版本均为 3.1.3。 |
| `scripts/test-windows-ocr-sandbox.ps1 -Sandbox build/release/Release/OmnoraOcrSandbox.exe` | 通过。确认 AppContainer、私有文件隔离、运行目录只读、回环访问受限。 |
| `scripts/package-windows.ps1` 和 `scripts/run-release-test.ps1 -Setup $setup -Case smoke` | 使用专用标准账户验证安装注册、快捷方式、文件导入、桌面自检、内置引擎、卸载与用户文件保留。工具冒烟 182 通过、0 失败，跳过可选的 HEIC 和 ONNX 人声处理。本机未启用 4 项 PDF 剪贴板写入检查。 |
| [后端 CI](https://github.com/astra-xr/Omnora/actions/runs/52447493403) | Windows 2,131 通过、56 跳过，Ubuntu 2,170 通过、15 跳过，两边各有 44 条警告。桌面和 OCR 已在本机编译、测试，云端跳过这两个编译任务。 |

正式文件 `Omnora-3.1.3-Windows-x64-Full-Setup.exe` 共 439,601,377 字节。SHA-256 为 `081fd65d24542bd5773061c1a23d37cac14279b47526c18cef44e0fa74a935d6`。

[本机包验证](https://github.com/astra-xr/Omnora/actions/runs/52451248518)全部 19 项通过。GitHub 从草稿完整取回安装包并重算 SHA-256，核对 3 份源码和 1 个模型的固定摘要。17 个历史版本分别通过拒绝另选目录、占用回滚、原目录重试、数据保留及卸载，包括 [3.1.2 → 3.1.3](https://github.com/astra-xr/Omnora/actions/runs/52451248518/job/162257920430)。

公开发行页和校验文件均可匿名访问，GitHub 最新版为 v3.1.3，六个附件的摘要均已核对。校验文件与本机一致。公开安装包返回正确总长度，起始 900,399 字节、中段和末尾各 4,096 字节与原包逐字节相同。本机匿名整包下载及续传因速度过低未完成，未对公开链接另做整包哈希复算。

## 测试边界

[拾光本机验收](SHIGUANG-2.0.8.md)和[三个模块的验收](MODULES-3.1.3.md)记录了本地样例、实测条件及限制。未以私人账号测试真实平台登录与在线采集。局域网多设备传输、真实屏幕和麦克风采集、系统 OCR、多显示器和公网网页提取仍需在对应环境验证。安装器未做 Authenticode 签名。
