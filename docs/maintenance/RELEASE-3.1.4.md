# 万象 3.1.4 正式发布

2026-12-30 发布 Windows 10 和 Windows 11 x64 完整安装包，对应源码提交 [8d3ecc9](https://github.com/astra-xr/Omnora/commit/8d3ecc9158c5637dd3f764282e39cc585a5f45f6)。[GitHub Release](https://github.com/astra-xr/Omnora/releases/tag/v3.1.4)

- [完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.4/Omnora-3.1.4-Windows-x64-Full-Setup.exe)，440.0 MB（440,001,078 字节）
- [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.4/Omnora-3.1.4-Windows-x64-Full-Setup.exe.sha256)
- 安装包 SHA-256 为 `b7fd3e58625e0cc6311e4848ae2a1dfdb651df39681ac2afbe736ade7927b1ff`。
- [GitHub Pages 下载页](https://astra-xr.github.io/Omnora/download/) · [安装与升级](../INSTALL.md)

## 验收

发布工作流通过 Windows 构建、后端回归、CTest、安装后冒烟和历史 18 版的升级／回滚验证，最后发布 6 项附件。[运行记录](https://github.com/astra-xr/Omnora/actions/runs/52797167998)

随包 Office 转换与检查使用进程隔离，新增 DOCX、XLSX、PPTX 正文脱敏，队列处理临时空间不足。开发阶段的测试及回归范围见[测试记录](../TESTING.md)。

安装包未做 Authenticode 签名。其他解析器隔离、正式更新签名、加密格式独立审查以及工作窗口的真机复验继续按[路线图](../../ROADMAP.md)推进。
