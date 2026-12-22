## 万象 3.1.1

- **拆分 PDF 前检查页码**。对只有一页的文档输入第 2 页，工作台会提示总页数和有效范围。改回第 1 页后提示消失，再点「开始处理」即可。被拦截的请求不会入队或写出文件。
- **只重试失败的文件**。47 项支持逐文件处理的工具会保留已成功的结果。在原位置修正失败的文件后，点击「仅重试失败项」即可沿用参数创建新任务。合并 PDF 等依赖完整顺序的操作仍按整批处理，重试时请保留全部输入和原有顺序。
- **从任务查找失败原因**。工作台、任务中心和历史记录显示对应任务的原因与建议。「技术详情」可查看错误代码，也可以复制脱敏信息用于反馈。
- **阅读与数据处理**。从文档列表打开 PDF 后可返回原列表，在同一会话切换文档后能接续查找。改进大文档和资料库检索，CSV 关联、分组和宽表转长表会逐行写出结果。

### 下载与升级

下载 [Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.1/Omnora-3.1.1-Windows-x64-Full-Setup.exe) 和 [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.1/Omnora-3.1.1-Windows-x64-Full-Setup.exe.sha256)。支持 64 位 Windows 10（1809 及以上）和 Windows 11。安装器未做 Authenticode 签名。请关闭万象后运行安装器，保留原安装位置，无需先卸载。个人设置、任务历史和项目文件留在原处。

完整包包含 Qt、Python、FFmpeg、带英文、简体中文及 OSD 数据的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需可选组件。许可随包提供，对应源码与模型见发行附件。

[安装与升级](https://github.com/astra-xr/Omnora/blob/v3.1.1/docs/INSTALL.md) · [桌面使用说明](https://github.com/astra-xr/Omnora/blob/v3.1.1/docs/DESKTOP.md) · [依赖与许可证](https://github.com/astra-xr/Omnora/blob/v3.1.1/docs/DEPENDENCIES.md)
