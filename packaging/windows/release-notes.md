## 万象 3.0.5 · Windows x64 完整版

- 首页、全部工具和设置采用透纹理玻璃界面。分类栏支持跟手柔光和选中凸镜滑动回弹。原视觉实验室入口和演示页已移除。
- 内置 172 项工具，本版加入图片切片与拼回、SRT 按起点拼接、PDF 插入空白分隔页、JSON 对比、目录扩展名统计、文件哈希清单和文本上下文查找等操作。
- PDF 阅读器改进快速翻页时的当前页恢复。支持固定参考页对读、搜索书签和整理批注，以及导出选页 PDF、Markdown 笔记和页码对照 CSV。
- 修复新版 Windows Python 下部分图片、表格和文本工具误判输入文件已变更的问题。

### 下载与升级

下载 `Omnora-3.0.5-Windows-x64-Full-Setup.exe` 和同页的 SHA-256 文件。关闭万象后运行安装向导，升级时沿用当前安装位置。支持 64 位 Windows 10（1809 及以上）和 Windows 11。安装器未做 Authenticode 签名。[官网下载与安装](https://astra-xr.github.io/Omnora/download/)

完整包包含 Qt、Python、FFmpeg、带英文、简体中文及 OSD 数据的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需可选组件。许可随包提供，对应源码与模型见发行附件。[依赖与许可证](https://github.com/astra-xr/Omnora/blob/v3.0.5/docs/DEPENDENCIES.md)

### Windows 验收

本机构建通过，视觉、工作台与运行时自检通过。Worker 回归去重后 629 项通过、7 项跳过。发布流程逐项检查安装后的工具，并单独验证「发送到」快捷方式与完整桌面运行时。[3.0.5 验收记录](https://github.com/astra-xr/Omnora/blob/v3.0.5/docs/maintenance/RELEASE-3.0.5.md)
