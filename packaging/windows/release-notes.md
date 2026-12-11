## 万象 3.0.4 · Windows x64 完整版

- 整理工作进程启动、取消、队列、消息解析和任务终态处理。运行中的任务取消后不会提交半成品，同一任务编号可重试。现有任务历史、人工审批和回执恢复继续兼容。
- PDF 主动跳到未缓存页时提前请求渲染，滚动仍保留防抖。已复验正文搜索、高亮、删除已有批注、另存为新 PDF 和原件跳页。
- 修复 XLSX 多条遮盖规则重叠时可能漏遮的情况，修复无关任务被误判为失败后成功。普通任务和预设统一进行提交前检查。

### 下载与升级

下载 `Omnora-3.0.4-Windows-x64-Full-Setup.exe` 和同页的 SHA-256 校验文件。关闭应用后运行安装向导，升级时沿用当前安装位置。支持 64 位 Windows 10（1809 及以上）和 Windows 11。安装器未做 Authenticode 签名。[官网下载与安装](https://astra-xr.github.io/Omnora/download/)

完整包包含 Qt、Python、FFmpeg、带英文、简体中文及 OSD 数据的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需可选组件。依赖许可随包提供，对应源码和 Whisper 小模型见发行附件。[依赖与许可证](https://github.com/astra-xr/Omnora/blob/v3.0.4/docs/DEPENDENCIES.md)

### Windows 验收

本机后端 267 项通过、2 项因符号链接权限跳过。10 项 CTest 和四项桌面主自检通过。软件渲染和 D3D11 均完成 240 页 PDF 的 20 轮打开和释放。独立 Native 安装通过 3.0.2 升级、锁定回滚、解锁重试及卸载，任务编号、两条历史事件及产物摘要保留。正式 Windows 安装包由 GitHub Actions 另行构建，升级验证使用历史公开安装包，覆盖 3.0.3。[3.0.4 验收记录](https://github.com/astra-xr/Omnora/blob/v3.0.4/docs/maintenance/RELEASE-3.0.4.md)
