## 万象 3.0.0 · Windows x64 完整版

以下更新以 2.2.2 为基线。

- **本地项目与资料库**支持多个资料库共享原件引用，各自保存标签。原件移动后可重新定位，任务输入和产物仍可追溯。
- **资料库检索**支持文件名、路径、扩展名、大小和修改日期的组合筛选，并可独立开启 FTS5 正文索引。搜索可定位 PDF 页码，新入库的 OCR 和转写产物可返回原件或原音选段。
- **声明式插件 API 1**支持安装、启用、运行、禁用和卸载内置工具组合。Windows LPAC 探针已验证受限句柄、文件访问、回环和子进程隔离。独立第三方可执行插件需后续接入。
- **任务诊断**可导出脱敏的失败和中断记录，便于复查任务状态和错误码。

### 下载与升级

下载 `Omnora-3.0.0-Windows-x64-Full-Setup.exe` 和同页的 SHA-256 校验文件。关闭万象后运行安装向导，升级时沿用当前安装目录。支持 Windows 10（1809 及以上）和 Windows 11 x64。安装包暂未签名。

完整包内置 Qt、Python、FFmpeg、带英文及简体中文语言包的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需可选组件。许可证和第三方声明随包提供，FFmpeg 和 Tesseract 的对应源码见发行附件。[LibreOffice 对应源码](https://mirrors.ibiblio.org/libreoffice/src/26.8.3/)

### 验收范围

Windows 本地构建的 137 项后端回归、四项桌面自检和独立 LPAC 探针通过。发布工作流在构建完整安装包后验证安装、卸载、内置引擎和旧版升级回滚。干净 Windows 的普通用户验收、实机休眠唤醒和完整「学习资料归档」工作流仍待补测。[测试记录](https://github.com/astra-xr/Omnora/blob/v3.0.0/docs/TESTING.md) · [实机验收步骤](https://github.com/astra-xr/Omnora/blob/v3.0.0/docs/maintenance/NEXT.md)
