# 万象 3.1.5 正式发布

2026-12-31 发布 Windows 10 和 Windows 11 x64 完整安装包，对应源码提交 [cf9f4cd](https://github.com/astra-xr/Omnora/commit/cf9f4cd69fdc2eae53eef9ff2431496c236a2cbc)。[GitHub Release](https://github.com/astra-xr/Omnora/releases/tag/v3.1.5)

- [完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.5/Omnora-3.1.5-Windows-x64-Full-Setup.exe)，440.1 MB（440,066,334 字节）
- [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.5/Omnora-3.1.5-Windows-x64-Full-Setup.exe.sha256)
- 安装包 SHA-256 为 `2565b85b0f9d139275304a7ab67365c8cde9e2c32dbce8c2f6b4f58a808470e8`。
- [GitHub Pages 下载页](https://astra-xr.github.io/Omnora/download/) · [安装与升级](../INSTALL.md)

## 验收

[Windows 构建及验收](https://github.com/astra-xr/Omnora/actions/runs/52943927964)通过后端回归、CTest、安装后冒烟和 19 版升级与回滚验证。原发布步骤失败后，[独立发布任务](https://github.com/astra-xr/Omnora/actions/runs/52954249665) 从该次运行取得同一安装包，验证 SHA-256 后上传 6 项附件，维护者账号核对并发布。安装后工具检查有 183 项通过，HEIC 导出及 ONNX 分轨缺少可选组件，未完成验证。

PDF 阅读器合并首屏请求，隔离页面预览、批注预检和多项检查。开发阶段的测试及回归范围见[测试记录](../TESTING.md)。

安装包未做 Authenticode 签名。其他解析器隔离、正式更新签名、加密格式独立审查以及工作窗口的真机复验继续按[路线图](../../ROADMAP.md)推进。
