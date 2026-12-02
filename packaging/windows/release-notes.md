## 万象 2.2.2 · Windows x64 完整版

这一版收录 **122 项工具**。以下更新以 2.1.1 为基线。

- **文件自动化**增加托盘继续运行、按资源类别并行、节点试跑、产物报告和原生命令行。模板涵盖学习资料归档及办公正文脱敏审阅等场景。
- **人工审阅**可暂停工作流，确认当前产物后沿用原任务编号继续。暂存产物发生变化时需重新确认。
- **扫描 PDF 一键入库**批量生成可搜索副本和索引，在结果中定位相关页，并可只重试所选失败文件。
- **预览和转换**改进 PDF 首屏渲染、大批拖入和队列刷新。可编辑 Word 支持尝试重建对齐文字表格，自动选择的视频硬件编码失败后可改用软件编码。
- **本地原生安装器**补齐开始菜单、桌面和「发送到」快捷方式，卸载时清理指向该安装的快捷方式。

### 下载与升级

下载 `Omnora-2.2.2-Windows-x64-Full-Setup.exe` 和同页的 SHA-256 校验文件。关闭万象后运行安装向导，升级时沿用当前安装目录。支持 Windows 10（1809 及以上）和 Windows 11 x64。安装包暂未签名。

完整包内置 Qt、Python、FFmpeg、带英文及简体中文语言包的 Tesseract、LibreOffice、whisper.cpp 和 OpenCV。HEIC 导出需可选组件。许可证和第三方声明随包提供，FFmpeg 和 Tesseract 的对应源码见发行附件。[LibreOffice 对应源码](https://mirrors.ibiblio.org/libreoffice/src/26.8.3/)

### 验收范围

Windows 本地构建的 123 项后端回归、桌面自检和独立目录安装测试通过。发布安装包由 Windows CI 构建，完成安装、卸载、内置引擎和旧版本升级回滚检查后发布。干净 Windows 上普通用户的实机操作、真实休眠期间运行中转换的恢复仍待验收。[测试记录](https://github.com/astra-xr/Omnora/blob/v2.2.2/docs/TESTING.md) · [实机验收步骤](https://github.com/astra-xr/Omnora/blob/v2.2.2/docs/maintenance/NEXT.md)
