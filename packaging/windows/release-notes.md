## 万象 3.0.1 · Windows x64 完整版

- **桌面工作台**重新组织了首页、文件导入、工具分类、命令面板、收藏、自动化、历史和设置。
- **图片隐私清理**支持批量检查、四种清理模式和逐文件复验。受支持的单图 AVIF 保留原始 AV1 位流、方向、色彩与透明度。复杂 AVIF 可检查，HEIC / HEIF 检查依赖可选解码器。[格式和使用说明](https://github.com/astra-xr/Omnora/blob/v3.0.1/docs/IMAGE_PRIVACY.md)
- **资料库**支持按库保存并复跑文件查询。扫描入库重试会核对原批记录和来源。[桌面使用说明](https://github.com/astra-xr/Omnora/blob/v3.0.1/docs/DESKTOP.md)
- **签名插件**支持 Windows x64 隔离运行、同一发行方更新和回退、权限撤销，以及离线签发和导入社区目录。安装后默认禁用，由用户核对发行方并启用。[插件说明](https://github.com/astra-xr/Omnora/blob/v3.0.1/docs/EXTENSIONS.md)

### 下载与升级

下载 `Omnora-3.0.1-Windows-x64-Full-Setup.exe` 和同页的 SHA-256 校验文件。关闭万象后运行安装向导，升级时沿用当前安装目录。支持 Windows 10（1809 及以上）和 Windows 11 x64。安装器未做 Authenticode 签名。

完整包内置 Qt、Python、FFmpeg、带英文及简体中文语言包的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需要可选组件。许可证和第三方声明随包提供，对应源码见发行附件。[LibreOffice 对应源码](https://mirrors.ibiblio.org/libreoffice/src/26.8.3/)

### 验收范围

本地 Windows 全量回归 209 项通过，安装态逐工具实测 122 项通过、零失败，HEIC 导出因缺可选组件跳过。已复验独立目录初装、从 2.2.2 升级、锁定回滚、重试和卸载。干净 Windows 普通用户验收、实机休眠唤醒和完整「学习资料归档」仍待现场验证。公开版安装包由 GitHub Actions 构建，通过发布工作流的安装、发送到快捷方式、卸载与升级检查后发布。升级检查包含上一公开版本 3.0.0。[测试记录](https://github.com/astra-xr/Omnora/blob/v3.0.1/docs/TESTING.md) · [现场验收步骤](https://github.com/astra-xr/Omnora/blob/v3.0.1/docs/maintenance/NEXT.md)
