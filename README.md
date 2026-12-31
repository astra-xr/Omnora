# 万象 Omnora

免费、开源、隐私优先的 Windows 一站式文件处理与自动化工作台。

[3.1.5 本地开发记录](docs/maintenance/LOCAL-3.1.5.md) · [3.1.4 发布验收](docs/maintenance/RELEASE-3.1.4.md) · [开发路线图](ROADMAP.md)

[飞渡 · 局域网互传、掠影 · 截图与录屏、摘星 · 网页采集](docs/WORK-WINDOWS.md) 已加入 3.1.3。

**3.1.5 本地开发版 · Windows x64 · MIT** | [English](README.en.md) | [官网](https://astra-xr.github.io/Omnora/) | [下载正式版 3.1.4](https://github.com/astra-xr/Omnora/releases/tag/v3.1.4) | [文档中心](docs/README.md)

[185 项工具](docs/features/README.md) · [查看器支持格式](docs/user/viewer.md) · [用户手册](docs/user/README.md) · [常见问题](docs/user/faq.md)

把扫描讲义变成可搜索的 PDF，给整批照片统一格式，或把反复使用的操作保存为工作流。日常处理在本机完成，无需账号，默认保留原件。

![万象 Windows 工作台实拍](site/assets/workbench-glass.webp)

## 核心功能

| 工作区 | 可以做什么 |
| --- | --- |
| PDF 与 OCR | 合并、拆分、排序、压缩、扫描件文字识别、批注、书签、固定参考页、小册子拼版 |
| 图片 | 格式转换、批量压缩、裁剪、调色、水印、抠图、元数据检查与清理 |
| [网络媒体](docs/NETWORK-MEDIA.md) | 拾光 2.0.8 支持 B 站、抖音、批量采集和清单交接，保留原生抖音搜索与任务队列 |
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

[Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.4/Omnora-3.1.4-Windows-x64-Full-Setup.exe) · [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.4/Omnora-3.1.4-Windows-x64-Full-Setup.exe.sha256) · [正式发行页](https://github.com/astra-xr/Omnora/releases/tag/v3.1.4) · [安装与覆盖升级](docs/INSTALL.md)

支持 64 位 Windows 10（1809 及以上）和 Windows 11。完整包内置 Qt、Python、FFmpeg、Tesseract、LibreOffice、whisper.cpp 和 OpenCV；部分模型和 HEIC 等可选组件另有要求。安装器暂未做 Authenticode 签名，Windows 可能显示未知发布者；SHA-256 只能核验文件一致性，不能证明发布者身份。

升级时先退出万象，使用原安装账户运行安装器，无需先卸载。应用内可主动检查、下载及核验稳定版（已登记的 Windows x64 安装版）；安装由用户手动执行。

## 快速开始

1. 拖入文件或文件夹，或用 Ctrl+K 搜索工具。
2. 选择推荐操作或打开全部工具，确认参数及输出目录。
3. 提交任务，在历史记录中查看进度、产物或脱敏诊断。重复操作可保存为预设或工作流。

[桌面工作台](docs/DESKTOP.md) · [工作流](docs/WORKFLOWS.md) · [文档查看器](docs/user/viewer.md) · [本地插件](docs/EXTENSIONS.md)

## 3.1.4 更新

随包 Office 转换和文档检查加入 Windows 进程隔离。新增 Office 正文脱敏，默认生成统计，可另存 TXT。临时空间不足时，队列会显示原因并定时复查。

## 3.1.3 更新

从侧栏打开「拾光 · 视频采集」。点「打开拾光」使用 2.0.8 完整窗口，支持 B 站和抖音，可用交接清单把作品追加至工作台。也可以在原生抖音面板粘贴分享链接，或输入关键词搜索。勾选作品后，选择画质偏好和保存目录即可下载。完成后可接着转码、提取音频或压缩。只保存自己的作品或已获授权的内容。安装包已包含拾光引擎，无需安装 Go。[操作与限制](docs/NETWORK-MEDIA.md) · [3.1.3 发布记录](docs/maintenance/RELEASE-3.1.3.md)

## 3.1.2 更新

首次集成拾光 1.1.0，支持原生抖音搜索、批量下载和后续处理。[发布验收](docs/maintenance/RELEASE-3.1.2.md)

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

## 本地保留的早期版本说明

## 3.0.0 项目与诊断

- 在「本地项目管理 → 正文搜索」搜索已保存的项目输入和文件产物，支持有文字层的 PDF、DOCX 及常见文本文件。PDF 命中结果可直接跳页。经常搜索同一项目时，可点「开启本地索引」。下次搜索会核对当前文件，只重新提取新增或内容变化的文件，并清理失效引用。点「关闭并清除索引」可删除本机保存的该项目正文缓存。
- 原件改名或移动后，在「项目文件」的对应输入点「重新定位」，再选择文件或文件夹的新位置。已有任务和产物记录可继续查看。
- 在「项目管理 → 本地资料库」新建资料库并添加文件，也可从已保存的项目输入或已完成任务的文件产物点「入库」。同一项可加入多个库。项目原件重新定位后，各库同步显示新位置。点「载入本库输入」即可在工作台使用这一库的成员。移出成员或移除资料库都会保留磁盘文件。
- 在成员旁点「标签」添加或移除本库标签。同一文件在不同库可以使用不同标签。用「来源」和「标签」一起筛选，例如找出标为「待复习」的任务产物。「未标记」可找出本库还没加标签的成员。「载入筛选结果」只把列表中命中的成员送到工作台。
- 在资料库点「搜索正文」查找本库的 PDF 文字层、DOCX 和文本。已选择标签或来源时，只搜索筛选出的成员。点「跳到这一页」打开 PDF 的命中页，或点「预览原文」查看文本。「开启本库索引」可复用经校验的正文缓存，索引可重建、关闭和清除。
- 从项目里将新生成的 OCR PDF、图片 OCR 文本或转写 SRT 点「入库」，正文命中可返回扫描原件的对应页、预览原图或在原音工作台选中该段时间。定位原件前会核对它的大小和修改时间。搜索结果可以继续打开命中的产物。
- 在资料库点「查找文件」，可组合文件名片段、路径片段、扩展名、大小和修改日期，也可以勾选「无扩展名」。大小使用字节，日期使用本机的 `YYYY-MM-DD`。两个范围均包含边界，允许只填写一端。查找包含文件夹成员下的文件，并沿用当前标签和来源筛选。结果显示路径、大小和修改时间，可预览对应原件。
- **3.0.1 保存查询。** 在「查找文件」点「保存当前查询」，给当前的文件条件、标签和来源起一个名称。回到同一个资料库后，从列表选择它并点「复跑查询」，会按当前成员和文件状态重新查找。每个库可保存 24 条，支持删除已保存的条件。
- 在「本地插件」安装并启用声明式工具清单，通过现有任务引擎执行组合工具。插件可以独立禁用或卸载。[插件编写说明与示例](docs/EXTENSIONS.md)
- **3.0.1 签名插件。** Windows x64 在「设置 → 隐私与安全 → 本地插件」可安装、隔离运行、更新和回退签名插件。可撤销单个插件的授权并停止正在运行的隔离任务。[安装与运行](docs/EXTENSIONS.md#安装与运行签名插件) · [更新与回退](docs/EXTENSIONS.md#同一发行方更新与回退) · [撤销授权](docs/EXTENSIONS.md#撤销签名插件授权)
- 可导入第三方签名的社区目录，在本机搜索并手动核对、安装匹配的插件包。维护者可用 CLI 校验插件包并签发目录。[离线社区目录](docs/EXTENSIONS.md#离线社区目录) · [签发说明](docs/EXTENSIONS.md#签发离线社区目录)
- 在项目的「任务和产物」中点「查看来源」，查看任务提交时的输入、重新定位后的当前路径和生成产物。把已登记的产物用作另一个任务的输入后，可以返回查看它的生成任务。
- 在失败、取消或中断任务的「执行记录」中点「导出诊断」。先预览脱敏报告，再保存 JSON。报告包含应用版本、相关引擎目录状态、错误码与执行阶段。

## 2.2.2 更新内容

- 文件自动化支持托盘运行、按资源类别并行、节点试跑、产物报告和原生命令行。工作流可以在人工审阅节点暂停，确认后沿用原任务编号续跑。
- 「扫描 PDF 一键入库」按批处理扫描件，生成可搜索副本与索引，可以定位搜索结果并只重试选中的失败项。
- 改进 PDF 预览首屏、大批文件导入和队列刷新，复核了长篇扫描 PDF 反复打开和关闭的内存表现。
- 本地原生安装器支持开始菜单、桌面和「发送到」快捷方式，并在卸载时清理指向该安装的链接。

## 文件自动化

「图片隐私清理」可在本机查看和分类检查元数据，批量生成保持原格式的清理副本，并提供逐张复验报告。受支持的单图 AVIF 可保留原始 AV1 位流、方向、色彩和透明度。[图片隐私清理](docs/IMAGE_PRIVACY.md)

在「自动化 → 工作流模板」选「学习资料归档」，把扫描 PDF、Office 文档和图片拖入，选择独立的输出目录并运行。PDF 生成可搜索副本和索引，Office 导出 PDF，图片压缩为 WebP。历史记录显示各节点进度，完成后可打开工作流报告。使用「办公正文脱敏与审阅」模板可在提交脱敏副本前暂停并确认。

「自动触发」可为模板配置监听目录和时间规则。勾选「关闭窗口后在系统托盘继续运行」后，关窗时继续执行已启用的规则。命令行入口和续跑方式见[工作流说明](docs/WORKFLOWS.md)。

## 扫描 PDF 一键入库

1. 拖入扫描 PDF，从推荐工具或「PDF 转换与 OCR」选择「扫描 PDF 一键入库」，提交任务。每批最多 12 份 PDF，每份最多 300 页、256 MiB。
2. 打开任务结果，点「搜索这批资料」，输入中文或英文关键词，再点结果的「打开这一页」。
3. 个别文件失败时，在入库记录旁点「重试失败项」，勾选要处理的文件。重试生成新的批次结果，继续使用原批已成功的副本。

把重试的产物从项目加入资料库后，原件仍可核对时，正文命中可跳回原 PDF 的同一页。原件已移动或改写时，仍可搜索并打开已识别的副本。若任务提示入库记录已变化，可恢复原记录后重试，或重新提交源 PDF。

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

功能边界和验收记录见[路线图](ROADMAP.md)及[版本状态](docs/maintenance/STATUS.md)。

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

1. 下载 [v3.1.0 Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.0/Omnora-3.1.0-Windows-x64-Full-Setup.exe) 和对应的 [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.0/Omnora-3.1.0-Windows-x64-Full-Setup.exe.sha256)。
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
.\scripts\build-windows.ps1 -QtPrefix $env:QT_ROOT_DIR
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
  "inputs": ["C:/OmnoraExample/demo.png"],
  "output": "C:/OmnoraExample/Output",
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
