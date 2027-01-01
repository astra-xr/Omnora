## 万象 3.1.6

适用于 Windows 10 和 Windows 11 x64。包含 185 项工具，日常文件处理默认在本机完成。

### PDF 阅读与处理

- 阅读器导出批注副本、选页、搜索命中页和复习包时，先在隔离进程中生成 PDF，再用独立容器复验。
- 随包合并、拆分、按组拆分、选页、无损流压缩和文本提取增加隔离处理。合并预检可按可用资源同时检查两份文档，仍按原顺序报告错误。
- 优化隔离解释器启动和资料库合并耗时。大文件仍需充足的临时空间。

### 隐私、安全与稳定性

- 交付前复核暂存目录、输入和输出身份。FBXENC v1 保留兼容性，先验证密文快照再写入明文。
- Office 正文脱敏增加隐藏格式、修订与跨段匹配检查，部分简单 DOCX 支持重建版式。分享前请自行核对结果。
- 加强拾光、飞渡、掠影、摘星的会话、配对、文件与网络检查，改进下载复验和更新身份策略。
- 升级 Python 和 Go 依赖。隐私与安全页集中提供更新信息、自检和诊断入口。

### 安装与校验

下载 `Omnora-3.1.6-Windows-x64-Full-Setup.exe` 和同名 `.sha256` 文件。安装包未做 Authenticode 签名，SHA-256 仅用于比对文件完整性。

HEIC 导出需另配兼容编码器，ONNX 分轨需另配兼容运行库与模型。其余附件供离线模型安装和开源组件核查使用。

[安装与升级](https://github.com/astra-xr/Omnora/blob/main/docs/INSTALL.md) · [安全边界](https://github.com/astra-xr/Omnora/blob/main/docs/SECURITY.md) · [拾光指南](https://github.com/astra-xr/Omnora/blob/main/docs/NETWORK-MEDIA.md) · [三个工作窗口](https://github.com/astra-xr/Omnora/blob/main/docs/WORK-WINDOWS.md)
