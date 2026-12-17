## 万象 3.1.0

这次更新把拆分讲义、对照原文、合订笔记和分轮自测放进了同一个工作台。从 3.0.6 升级后，内置工具从 172 项增至 184 项。离线帮助覆盖全部工具，另有 38 篇页面指南。

- **整理讲义**。按 Markdown 标题拆分，在队列里检查重号和缺号，再按编号拼回或合并独立笔记。需要原样拼回时，请先确认首尾章节都已选齐。
- **阅读和复习**。在多个文档中检索，比较两份文本，用 Alt + 左右键回到阅读位置。筛选难点后可遮词自测，下一轮只练没记住的条目。
- **PDF 和表格**。拆分双页扫描件、排版打印小册子，按书签或批注复习。CSV 支持按键关联、分组汇总和宽表转长表。
- **交付和排障**。按 SHA-256 清单核验目录、比较两份清单、核验交付 ZIP 或汇总报告。复制目录或打包交付前会复查目录成员，发现变化时停止交付。工作流可先预演，历史记录支持预览和保存脱敏 TXT、JSON 日志。
- **手动更新**。在「设置 → 版本更新」检查官方稳定版。已登记的 Windows x64 安装版可在确认后下载和核验新版完整包。退出应用后手动运行安装器，软件不会自行安装。

### 下载与升级

下载 [Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.0/Omnora-3.1.0-Windows-x64-Full-Setup.exe) 和 [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.0/Omnora-3.1.0-Windows-x64-Full-Setup.exe.sha256)。支持 64 位 Windows 10（1809 及以上）和 Windows 11。安装器未做 Authenticode 签名。请关闭万象后运行安装器，保留原安装位置，无需先卸载。个人设置、任务历史和项目文件留在原处。

完整包包含 Qt、Python、FFmpeg、带英文、简体中文及 OSD 数据的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需可选组件。许可随包提供，对应源码与模型见发行附件。

[官网下载与安装](https://astra-xr.github.io/Omnora/download/) · [桌面使用说明](https://github.com/astra-xr/Omnora/blob/v3.1.0/docs/DESKTOP.md) · [依赖与许可证](https://github.com/astra-xr/Omnora/blob/v3.1.0/docs/DEPENDENCIES.md)
