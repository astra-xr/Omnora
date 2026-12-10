## 万象 3.0.2 · Windows x64 完整版

- **批量归档。** 可从任务结果快速选中整批扫描 PDF。预演会区分新增、已引用、重复和不可用条目，确认后才将勾选的新增项加入资料库。[归档说明](https://github.com/astra-xr/Omnora/blob/v3.0.2/docs/DESKTOP.md#从任务结果归档)
- **从资料库继续处理。** 可为勾选项批量增删标签、载入当前工具，或打开已保存的工作流。预演会显示各节点的输入和分支，确认后提交。[工作流预演](https://github.com/astra-xr/Omnora/blob/v3.0.2/docs/DESKTOP.md#从资料库预演已保存的工作流)
- **检查与修复引用。** 可集中检查异常引用、重新关联或批量移出。整目录搬迁后可按相对路径预演并批量关联。导出的 JSON 维护报告默认省略路径和文件名。[引用维护](https://github.com/astra-xr/Omnora/blob/v3.0.2/docs/DESKTOP.md#检查与修复引用)

### 下载与升级

下载 `Omnora-3.0.2-Windows-x64-Full-Setup.exe` 和同页的 SHA-256 校验文件。关闭万象后运行安装向导，升级时沿用当前安装目录。支持 Windows 10（1809 及以上）和 Windows 11 x64。安装器未做 Authenticode 签名。[官网下载与安装](https://astra-xr.github.io/Omnora/download/)

完整包内置 Qt、Python、FFmpeg、带英文及简体中文语言包的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需要可选组件。许可证和第三方声明随包提供，对应源码见发行附件。[LibreOffice 对应源码](https://mirrors.ibiblio.org/libreoffice/src/26.8.3/)

### 验收范围

本地 Windows 后端 209 项回归通过，暂存版七项桌面自检和本地覆盖后的三项启动自检通过。公开安装包由 GitHub Actions 构建，并经过安装、发送到快捷方式、卸载和升级回滚检查。升级验证覆盖上一正式版 3.0.1。干净 Windows 普通用户操作、实机休眠唤醒和完整「学习资料归档」留待现场验收。[测试记录](https://github.com/astra-xr/Omnora/blob/main/docs/maintenance/RELEASE-3.0.2.md) · [现场验收步骤](https://github.com/astra-xr/Omnora/blob/v3.0.2/docs/maintenance/NEXT.md)
