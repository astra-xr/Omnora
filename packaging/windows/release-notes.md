## 万象 1.0.0

- **稳定核心与 79 项工具**。修复任务数据库并发迁移、长路径下的工作流产物登记、Office 临时配置清理和安装事务中断恢复。磁盘空间不足会报告原因，清理空间后可重试。
- **内置 OCR 隔离**。Tesseract 在无网络能力的 Windows AppContainer 中处理图像，使用只读运行副本。Windows 隔离验收和各工具的处理边界见[安全说明](https://github.com/astra-xr/Omnora/blob/v1.0.0/docs/SECURITY.md)。
- **覆盖升级**。关闭万象后在原目录运行安装包。启动校验失败会回滚，任务历史、设置和个人文件可继续使用。安装日志位于 `%LOCALAPPDATA%\Omnora\installer.log`。

下载 `Omnora-1.0.0-Windows-x64-Full-Setup.exe`，双击进入中文安装向导。支持 Windows 10（1809 及以上）和 Windows 11 x64。可使用同页的 SHA-256 校验文件核对下载。

完整安装包内置 Qt、Python、FFmpeg、Tesseract（含英文和简体中文语言包）、LibreOffice 及 whisper.cpp。语音转写的模型约 75 MiB，首次使用可勾选下载，之后可离线运行。音视频文件在本机处理。

安装目录的 `engines/NOTICES.txt` 列有内置引擎出处和许可证。FFmpeg 与 Tesseract 对应源码附件供开发者查阅，LibreOffice 26.8.3.1 的源码见其上游镜像。[LibreOffice 源码目录](https://mirrors.ibiblio.org/libreoffice/src/26.8.3/)
