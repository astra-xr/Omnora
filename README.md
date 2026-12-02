# 万象（Omnora）

万象是一个免费、开源的 Windows 文件处理工作台。它把图片、PDF、音视频、文档、数据与归档工具放进同一个工作空间，也支持串联操作和本地项目管理。文件在本机处理，无需注册账号。

**万象 2.2.2 · Windows x64**。支持 64 位 Windows 10（1809 及以上）和 Windows 11。

[v2.2.2 Release](https://github.com/astra-xr/Omnora/releases/tag/v2.2.2) · [2.2.2 验收记录](docs/TESTING.md)

## 2.2.2 更新内容

- 文件自动化支持托盘运行、按资源类别并行、节点试跑、产物报告和原生命令行。工作流可以在人工审阅节点暂停，确认后沿用原任务编号续跑。
- 「扫描 PDF 一键入库」按批处理扫描件，生成可搜索副本与索引，可以定位搜索结果并只重试选中的失败项。
- 改进 PDF 预览首屏、大批文件导入和队列刷新，复核了长篇扫描 PDF 反复打开和关闭的内存表现。
- 本地原生安装器支持开始菜单、桌面和「发送到」快捷方式，并在卸载时清理指向该安装的链接。

## 文件自动化

在「文件自动化 → 模板」选「学习资料归档」，把扫描 PDF、Office 文档和图片拖入，选择独立的输出目录并运行。PDF 生成可搜索副本和索引，Office 导出 PDF，图片压缩为 WebP。任务中心显示各节点进度，完成后可打开工作流报告。使用「办公正文脱敏与审阅」模板可在提交脱敏副本前暂停并确认。

「自动触发」可为模板配置监听目录和时间规则。勾选「关闭窗口后在系统托盘继续运行」后，关窗时继续执行已启用的规则。命令行入口和续跑方式见[工作流说明](docs/WORKFLOWS.md)。

## 扫描 PDF 一键入库

1. 拖入扫描 PDF，从推荐工具或「PDF 转换与 OCR」选择「扫描 PDF 一键入库」，提交任务。每批最多 12 份 PDF，每份最多 300 页、256 MiB。
2. 打开任务结果，点「搜索这批资料」，输入中文或英文关键词，再点结果的「打开这一页」。
3. 个别文件失败时，在入库记录旁点「重试失败项」，勾选要处理的文件。重试生成新的批次结果，继续使用原批已成功的副本。

输出包含可搜索 PDF 副本、SQLite 索引和入库记录。索引关联同目录内的 PDF，迁移时可整体移动该目录。默认识别简体中文连续正文。可以用 `eng` 识别英文，或者选择自动分区识别多栏页面。

## 专业工具与任务队列

| 工作台 | 功能 |
| --- | --- |
| 本地资料 | 索引 PDF、DOCX 和文本正文，也可勾选图片 OCR。搜索结果显示片段，可跳到 PDF 对应页。 |
| 文件整理 | 按扩展名或年份预演，检查重名后导出副本。通过整理记录校验副本，再撤销或恢复。 |
| 扫描件 | 原图与处理后对照，调整旋转、阴影和压缩，支持导出带可搜索文字层的 PDF。 |
| 文件对照 | 比较 PDF、DOCX 正文、XLSX 原始单元格或目录内容。XLSX 可按选定的键列对齐。 |
| Word 导出 | 将原始 PDF 页面以图像嵌入 Word，保留视觉布局。另有可编辑文字导出。 |
| Windows 快捷操作 | 安装后通过资源管理器右键的「发送到」合并 PDF、转 WebP 或选择预设。Windows 11 可从「显示更多选项」进入。 |
| 任务队列 | 哈希、格式识别及轻量文本任务最多同时运行两个，其余任务独占执行。等待中的任务可暂停排队和继续。 |
| 本地图片处理 | 提供矩形引导抠图、FSRCNN 两倍超分，以及将按毫秒命名的字幕图片转为 SRT。超分的公开模型可勾选下载，校验后离线运行。 |

2.2.2 共 **122 项工具**。功能边界和验收记录见[路线图](ROADMAP.md)及[版本状态](docs/maintenance/STATUS.md)。

## 主要功能

| 工作区 | 新增内容 |
| --- | --- |
| 桌面界面 | 一体化标题栏与可折叠导航，收藏和最近使用，`Ctrl+K` 命令面板，按需显示的属性栏、独立任务中心和统一设置。可选曜石紫、瓷白或跟随系统。 |
| 图片 | 压缩前后对照、同步缩放、裁剪与调色、文字或图片水印、从多帧 GIF/TIFF 选帧导出。 |
| PDF | 连续阅读、书签、文字搜索、区域高亮和便签、批注导出。新增转可编辑 DOCX、文字差异、带字词坐标和置信度的版面 OCR。 |
| 视频、音频和字幕 | 视频精确选段、定位帧、H.264 编码器探测与进度。按音轨显示波形、试听和剪辑、离线转写，支持 SRT/VTT 编辑和内嵌文字字幕轨提取及写入。 |
| 文档和数据 | Markdown 编辑、预览与导出，Office/OpenDocument 同类互转、模板和 EPUB 章节提取。支持 JSON、CSV、XML、YAML 互转、表格筛选与字段映射、正则替换及编码检测。 |
| 文件、归档、隐私和项目 | 查重分组并导出目录副本、相似图片、正则改名、归档筛选和校验。清理 PDF 与 Office 常见文档属性，可确认候选识别区域并导出遮盖副本，按项目整理输入、任务和产物。人脸候选需要可选 OpenCV。 |

## 下载安装

1. 下载 [v2.2.2 Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v2.2.2/Omnora-2.2.2-Windows-x64-Full-Setup.exe) 和对应的 [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v2.2.2/Omnora-2.2.2-Windows-x64-Full-Setup.exe.sha256)。
2. 关闭正在运行的万象，再运行中文安装向导。升级时沿用当前安装目录，设置、预设和任务历史继续保存在原位置。安装日志位于 `%LOCALAPPDATA%\Omnora\installer.log`。
3. 安装完成后，从桌面或开始菜单打开「万象」。卸载入口在 Windows「设置 → 应用」。

**完整包内置 Qt、Python、FFmpeg 8.1.2、Tesseract 5.5.4（英文和简体中文语言包）、LibreOffice 26.8.3.1、whisper.cpp 和 OpenCV。** 装一次万象即可使用音视频转换、图片和扫描 PDF OCR、Word / Excel / PPT 转 PDF，无需单独安装或手动配置这些引擎。

安装包暂未签名，Windows SmartScreen 可能显示未知发布者。可使用 Release 的 `.sha256` 文件核对下载。对应源码附件供开发者查阅，日常使用下载完整安装包即可。

## 使用万象

万象支持动图转换、多页 TIFF、二维码读取、降噪和纯色背景抠图。视频可重封装为 MKV，音频支持多轨混音、标签封面和自选采样率、声道。PDF 阅读器可修改原有便签或从副本移除批注。文档支持 Excel 转 Word 表格、EPUB 章节转 PDF 和 DOCX 正文脱敏副本。

二维码识别、矩形引导抠图和超分使用 OpenCV，HEIC 导出使用可选的 pillow-heif 组件。收到 Windows 恢复通知后，自动触发规则会重新确认文件稳定。工作流支持分支、预演和失败恢复。[文件自动化工作流](docs/WORKFLOWS.md) · [实机验收状态](docs/maintenance/NEXT.md)

首页提供文件拖入区、常用工具和最近任务。点工具卡片的星标可以收藏，「编辑常用」可以调整顺序。左栏可浏览分类、收藏、最近使用及任务中心。顶部搜索查找全部工具，`Ctrl+K` 打开命令面板，支持方向键选择及 Enter 打开。

拖入文件后，万象会推荐适用的操作和预设。选中工具后可在右侧切换参数、输出位置和工作流。设置及引擎管理在侧栏底部。

拖动顶栏空白区域可移动窗口，双击可最大化或还原，拖动边缘或四角可缩放。图片与 PDF 工作台保留预览画布和编辑面板，使用统一的边框、控件和状态反馈。

- **图片与文档**。框选 OCR 后直接复制文字，按毫米规格制作报名照并生成 6 英寸冲印排版。支持 Word、Excel 或 PPT 转 PDF。
- **PDF**。合并、拆分、加页码、加文字水印或裁白边。页面工作台支持拖动排序、旋转、移除和插入页面，也可以在导出前按目标大小预览压缩结果。扫描件整理支持纠偏、去暗边、确认空白页及添加 OCR 文字层。还可以并排对比两版 PDF、预览规则文字表格并导出 Excel、在指定区域做永久遮盖。遮盖版为重新渲染的 PDF。压缩和 OCR 支持未加密的 PDF，每份最多 300 页、256 MiB。裁白边保留底层内容。
- **音视频与字幕**。可按文件大小压缩视频、预览切点后剪切拼接或生成带时间戳的缩略图总览。音频可试听静音段后删除或缩短，也能在本机转写成 TXT 或 SRT。语音转写首次需勾选下载约 75 MiB 的模型，之后可离线使用。
- **批量文件**。按后缀筛选一个文件夹，预览后转换，可保留子目录并在重新打开后继续未完任务。7z、TAR、TAR.GZ、GZ 和 ZIP 可浏览并选择成员提取。资源管理器右键的「发送到」还可以直接把 Office 文档转 PDF 或把一批图片压到 100 KiB。

[路线图](ROADMAP.md) · [测试记录](docs/TESTING.md) · [安全边界](docs/SECURITY.md) · [全部发布版本](https://github.com/astra-xr/Omnora/releases)

**开发维护** · [接手项目](docs/maintenance/README.md) · [当前进度](docs/maintenance/STATUS.md) · [下一步](docs/maintenance/NEXT.md)

## 项目结构

```
CMakeLists.txt           Qt 桌面构建
 desktop/                C++ 控制器 + QML 界面
 worker/formabox/        独立文件处理进程及工具注册表
 worker/pyproject.toml   Python 依赖与 CLI
 tests/                  真实文件夹具与安全回归测试
 scripts/                开发构建脚本
 docs/                   架构、测试、安全、第三方依赖
 .github/workflows/      持续集成和 Windows 安装包发布
 AGENTS.md               Codex 接手约定
 ROADMAP.md              完整目标与实际实现状态
```

## 从源码开发

需要 Visual Studio 2022 C++ 工具链、CMake 3.21+、Qt 6.5+（建议同一架构的 MSVC 2022 版本）、Python 3.11 或更高版本。Windows 安装包使用 Python 3.13。若使用 Qt 官方安装器，确认安装 Qt Quick / Quick Controls 所需组件。使用有 CMake/MSVC 环境的 PowerShell：

```powershell
# 仅测试后端
.\scripts\build-windows.ps1 -TestOnly
# 测试、编译、安装开发构建（按实际 Qt 路径修改）
.\scripts\build-windows.ps1 -QtPrefix 'C:\Qt\6.8.3\msvc2022_64'
.\Omnora.exe
```

FFmpeg、Tesseract（含所需语言包，例如 eng / chi_sim）可通过 PATH 检测。万象会自动查找 Windows 默认安装位置的 LibreOffice。自定义目录可通过 `FORMABOX_SOFFICE` 指定 `soffice.com` 或 `soffice.exe` 的绝对路径，配置后重开万象。开发版可把 ffmpeg 等可执行文件放在 `dist/engines`，同时准备其运行时依赖。构建脚本支持 `-Python` 指定创建虚拟环境的 Python，`-Wheelhouse` 使用本地 wheel，`-WithHeic` 启用可选 HEIC 扩展。

Qt 桌面程序优先使用 `FORMABOX_PYTHON` 指定的 Python，也可查找 `python/python.exe`、与 `dist` 同级的 `.venv` 和系统 Python。构建脚本会在当前 PowerShell 环境设置 Python 和工作进程路径。Python 模块和环境变量沿用原名，已有脚本可继续使用。

## 仅运行后端（已验证）

```bash
python -m pip install -e './worker[test]'
python -m formabox list
python -m formabox doctor
python -m formabox run --request request.json
python -m pytest -q -ra tests
python tests/smoke_tools.py
```

`request.json` 示例（请修改实际路径）：

```json
{
  "tool": "image.compress",
  "inputs": ["C:/Pictures/demo.png"],
  "output": "C:/Users/Me/Documents/Omnora Output",
  "params": {"format": "jpg", "quality": "85", "target_kib": "100"}
}
```

也可用 `run --request -` 从 UTF-8 stdin 读取（桌面端采用此方式，密码不经命令行参数）。不要把包含密码的请求写入文件或提交 Git。

工作流请求用 `steps` 替代 `tool` 与 `params`，如：

```json
{"inputs":["input.png"],"output":"output","steps":[{"tool":"image.resize","params":{"width":1000,"height":1000}},{"tool":"image.convert","params":{"format":"webp"}}]}
```

工作流为线性传递前一步所有输出，尚不支持分支、文件夹监听与类型匹配。输出目录中保留中间步骤。请先用副本测试。

## 产品与安全边界

Windows 完整包的 Tesseract 进程使用无网络能力的 AppContainer。Python 解析器及其他外部引擎仍使用任务进程隔离和各自的输入校验。适用范围见[安全边界](docs/SECURITY.md)。

项目源码采用 [MIT 许可](LICENSE)。第三方组件的版本与许可见[安装包依赖说明](docs/DEPENDENCIES.md)。
