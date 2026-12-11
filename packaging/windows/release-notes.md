## 万象 3.0.3 · Windows x64 完整版

- 提交前可检查缺失引擎、输出目录和可读的磁盘空间。任务历史可对照两批结果，并导出所选任务的脱敏诊断。
- 工作流可对比两份 JSON，也可另选 1–3 个文件试跑。支持的样本步骤仍保留人工审批，试跑产物进入会话临时目录。
- PDF 可检查纸型、装订边、扫描清晰度、曝光与方向。报告可回到原 PDF 的对应页。纸型和毫米装订宽度按 PDF 页单位、裁切和旋转换算。
- 字幕健康检查支持 SRT 和 WebVTT。多帧 TIFF 转 PDF 可生成页码对照。资料库新增动态集合，收藏和预设可查看成功使用次数和最近记录。
- 设置中的离线自检可试跑随包引擎短样本。本版还包含目录差异复制、带 SHA-256 清单的交付 ZIP、PDF 练习与答案分册、字幕对齐、CSV 体检和 XLSX 脱敏等累计更新。

### 下载与升级

下载 `Omnora-3.0.3-Windows-x64-Full-Setup.exe` 及同页的 SHA-256 校验文件。关闭应用后运行安装向导，升级时沿用现有安装目录。支持 64 位 Windows 10（1809 及以上）和 Windows 11。安装器未做 Authenticode 签名。[官网下载与安装](https://astra-xr.github.io/Omnora/download/)

完整包内置 Qt、Python、FFmpeg、带英文、简体中文及 OSD 方向数据的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需要可选组件。许可证与第三方声明随包提供，对应源码和 Whisper 小模型见发行附件。[依赖与许可证](https://github.com/astra-xr/Omnora/blob/v3.0.3/docs/DEPENDENCIES.md)

### 验收范围

本机 Windows 后端 266 项通过，2 项因符号链接权限跳过。已验证 Qt 自检、离线引擎、提交前检查、样本审批、PDF 原页复核、动态集合、批量诊断脱敏，以及从 3.0.2 的升级回滚和任务数据保留。公开安装包经过 GitHub Actions 构建、安装和升级验证。干净 Windows 11 普通用户操作、Explorer 一级菜单原型和真实休眠仍待现场复验。[3.0.3 验收记录](https://github.com/astra-xr/Omnora/blob/v3.0.3/docs/maintenance/RELEASE-3.0.3.md)
