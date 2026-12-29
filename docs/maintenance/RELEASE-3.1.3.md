# 万象 3.1.3 · Windows x64

[GitHub 发行页](https://github.com/astra-xr/Omnora/releases/tag/v3.1.3) · [完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.3/Omnora-3.1.3-Windows-x64-Full-Setup.exe) · [SHA-256](https://github.com/astra-xr/Omnora/releases/download/v3.1.3/Omnora-3.1.3-Windows-x64-Full-Setup.exe.sha256) · [安装与升级](../INSTALL.md)

本版保留 184 项工具，离线帮助覆盖 366 个可见参数和 42 篇页面指南。[拾光 2.0.8](../NETWORK-MEDIA.md) 与[飞渡、掠影、摘星 0.9.0](../WORK-WINDOWS.md) 随万象分发。原生抖音任务和历史继续可用。

## 发布流程

在 Windows x64 上使用 Qt 6.8.3、MSVC、Go 和 Python 3.13 构建正式 NSIS 包。开发用的并行安装包与正式安装包格式和哈希不同。核对正式下载时，请使用本页链接的校验文件。版本更新源及官网目录保持不变。

安装器先在专用 Windows 标准账户中验收。手动触发的[本机包验证](https://github.com/astra-xr/Omnora/actions/workflows/verify-local.yml)读取同一草稿，核对提交和安装包摘要，执行历史版本升级和回滚测试。它也会核对既有的三份引擎源码和 Whisper 模型。发布状态以 GitHub 正式发行页为准。

## 测试边界

[拾光本机验收](SHIGUANG-2.0.8.md)和[三个模块的验收](MODULES-3.1.3.md)记录了本地样例、实测条件及限制。未以私人账号测试真实平台登录与在线采集。局域网多设备传输、真实屏幕和麦克风采集、系统 OCR、多显示器和公网网页提取仍需在对应环境验证。安装器未做 Authenticode 签名。
