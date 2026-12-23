# 万象 Omnora

免费、开源、隐私优先的 Windows 一站式文件处理与自动化工作台。

**3.1.2 · Windows x64 · MIT** | [English](README.en.md) | [官网](https://astra-xr.github.io/Omnora/) | [下载与安装](https://github.com/astra-xr/Omnora/releases/tag/v3.1.2) | [文档中心](docs/README.md)

[184 项工具](docs/features/README.md) · [查看器支持格式](docs/user/viewer.md) · [用户手册](docs/user/README.md) · [常见问题](docs/user/faq.md)

把扫描讲义变成可搜索的 PDF，给整批照片统一格式，或把反复使用的操作保存为工作流。日常处理在本机完成，无需账号，默认保留原件。

![万象 Windows 工作台实拍](site/assets/workbench-glass.webp)

## 核心功能

| 工作区 | 可以做什么 |
| --- | --- |
| PDF 与 OCR | 合并、拆分、排序、压缩、扫描件文字识别、批注、书签、固定参考页、小册子拼版 |
| 图片 | 格式转换、批量压缩、裁剪、调色、水印、抠图、元数据检查与清理 |
| [网络媒体](docs/NETWORK-MEDIA.md) | 抖音分享链接与 TXT 导入、关键词搜索、封面预览、批量下载和后续转码 |
| 音视频与字幕 | 转码、剪切、拼接、音轨混音、离线语音转写、字幕编辑 |
| 文档与数据 | Office 转 PDF、Markdown 编辑与导出、CSV 关联和汇总、JSON/XML/YAML 转换 |
| 万能文档查看器 | 多文档会话、全文查找、目录检索、文本对照、阅读回跳；大文件及未知格式有受限预览 |
| 文件与资料管理 | 批量重命名、查重报告、归档解压、哈希核验、项目资料库、可选本地正文索引 |
| 自动化工作流 | 可视化分支、预演、人工确认、失败恢复、目录监听与定时触发 |
| 学习与复习 | 讲义拆分与合订、难点筛选、分轮遮词自测、PDF 选页复习包 |
| 隐私与扩展 | 图片和文档属性清理、人工确认遮盖、脱敏诊断、本地声明式及签名插件 |

查看器对 PDF 显示原页面；Office、电子书和网页主要采用结构化阅读，不保证原版排版。部分格式或工具需要可选组件、模型或特定输入条件。详见[用户手册](docs/user/README.md)。

## 两个常用场景

**批量转换照片**　拖入多张图片，一次设置格式和质量。运行后从历史记录打开副本，核对画质和大小。

![图片格式转换的批量输入、输出格式和质量设置](site/assets/batch.webp)

**整理课程资料**　在「自动化」中选择「学习资料归档」模板。预演时检查分支，扫描 PDF 做文字识别，Office 文档转为 PDF，图片单独压缩。[查看操作步骤](docs/user/study.md)

![学习资料归档工作流的三条分支](site/assets/automation.webp)

## 下载与安装

[Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.2/Omnora-3.1.2-Windows-x64-Full-Setup.exe) · [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.2/Omnora-3.1.2-Windows-x64-Full-Setup.exe.sha256) · [正式发行页](https://github.com/astra-xr/Omnora/releases/tag/v3.1.2) · [安装与覆盖升级](docs/INSTALL.md)

支持 64 位 Windows 10（1809 及以上）和 Windows 11。完整包内置 Qt、Python、FFmpeg、Tesseract、LibreOffice、whisper.cpp 和 OpenCV；部分模型和 HEIC 等可选组件另有要求。安装器暂未做 Authenticode 签名，Windows 可能显示未知发布者；SHA-256 只能核验文件一致性，不能证明发布者身份。

升级时先退出万象，使用原安装账户运行安装器，无需先卸载。应用内可主动检查、下载及核验稳定版（已登记的 Windows x64 安装版）；安装由用户手动执行。

## 快速开始

1. 拖入文件或文件夹，或用 Ctrl+K 搜索工具。
2. 选择推荐操作或打开全部工具，确认参数及输出目录。
3. 提交任务，在历史记录中查看进度、产物或脱敏诊断。重复操作可保存为预设或工作流。

[桌面工作台](docs/DESKTOP.md) · [工作流](docs/WORKFLOWS.md) · [文档查看器](docs/user/viewer.md) · [本地插件](docs/EXTENSIONS.md)

## 3.1.2 更新

从侧栏打开「网络媒体」，粘贴分享链接，或输入关键词搜索。勾选作品后，选择画质偏好和保存目录即可下载。完成后可接着转码、提取音频或压缩。只保存自己的作品或已获授权的内容。安装包已包含拾光引擎，无需安装 Go。[操作与限制](docs/NETWORK-MEDIA.md) · [发布验收](docs/maintenance/RELEASE-3.1.2.md)

## 3.1.1 更新

拆分 PDF 时，工作台会提示越界页码和有效范围。47 项工具支持保留已成功的文件，修正输入后只重试失败项。可从任务记录查看原因并复制脱敏诊断。[操作与限制](docs/maintenance/ERROR-FEEDBACK-R13.md) · [3.1.1 发布验收](docs/maintenance/RELEASE-3.1.1.md)

## 3.1.0 新增

从 3.0.6 正式版的 172 项工具增至 184 项。新增讲义拆分合订、跨文档阅读和分轮自测，以及 PDF 双页拆分、小册子拼版、CSV 关联和汇总、交付核验、脱敏日志与手动更新等能力。[完整更新日志](CHANGELOG.md) · [发布验收与未验事项](docs/maintenance/RELEASE-3.1.0.md)

## 隐私、开源与安全边界

文件内容默认本地处理；主动使用网络媒体、检查更新和下载模型时需要网络。可选正文索引在本机以明文 SQLite 保存，可关闭并清除。任务进程隔离不等于所有解析器均具备 OS 沙箱；处理不可信文件仍应谨慎。

万象源码采用 [MIT 许可](LICENSE)，随包第三方组件按各自许可分发。[隐私说明](docs/user/privacy.md) · [安全边界](docs/SECURITY.md) · [第三方依赖与许可](docs/DEPENDENCIES.md) · [漏洞报告](SECURITY.md)

## 开发与贡献

桌面端使用 C++20、Qt 6、QML，文件处理使用独立 Python worker 与成熟第三方引擎。

[开发指南与构建](docs/developer/README.md) · [贡献指南](CONTRIBUTING.md) · [路线图](ROADMAP.md)
