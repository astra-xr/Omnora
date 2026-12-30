# 万象 3.1.4 本地开发记录

2026-12-29 至 12-30，Windows x64。以 [3.1.3](RELEASE-3.1.3.md) 及主分支 `fc7f25b` 对照结果为基线。本机工作目录没有 Git 元数据。本轮没有提交、上传、签署正式产物、打安装包或变更正式下载。按[路线图](../../ROADMAP.md)编号继续验收。

## 本机使用

直接运行 `build/Omnora-3.1.4-dev/Omnora.exe`。根目录启动器仍指向 `build/Omnora-3.1.3-SG208`。两版正常启动时使用同一账户的本地数据。测试使用自检模式及专用临时目录。不要用开发目录覆盖旧安装，也不要复制旧版卸载器。

| 本地开发文件 | 本次 SHA-256 |
|---|---|
| Omnora.exe | `78E2850ED5BC8EAF7BD6DE870885D3DCDBBAD76185B4ED87054DD02909072489` |
| omnora-cli.exe | `383BE9B9507A16079B9672FBC44BBA1D0F003E9E503EFA9E654C0AB17280BB0D` |
| OmnoraOcrSandbox.exe | `E4280F852414978DAB4A366263264E1F978B56447E755C838FB89FCF039974CF` |

这些摘要仅用于区分本机二进制文件。本轮核对了部署的 146 个 worker 文件，内容与源码一致。仅凭 EXE 摘要无法验证全部文件或发布者身份。[各批测试结果和失败重试](../TESTING.md)

## 第一批 · 文件、进程与队列

- **P0-01** 随包媒体与语音复用 Windows 隔离启动器。每次只复制指定输入、运行文件和必要模型，按数组启动固定程序。AppContainer 不授予网络能力，运行目录只读，媒体输出单独授权。作业限制单进程和 1.5 GiB 内存。隔离组件缺失直接报错。回收结果时检查链接、普通文件、大小和复制期间变化。覆盖转写、媒体信息与波形、常规转码、混音、软字幕、静音检测、PGS 提取等路径。
- **Office** 在 LibreOffice 转换前检查暂存包，覆盖 DOCX、XLSX、PPTX、ODT、ODS、ODP。限制 20,000 项、声明展开总量 2 GiB、受检引用 XML 累计 64 MiB，拒绝受检内容中的 DTD、宏、活动控件及外部数据引用，保留普通网页超链接。二进制 Office 和 RTF 不在包检查范围。检查不能保证文档安全。
- **P0-03/05** 加解密使用有界读取和输入复核，输出以排他方式创建。模型安装只发布摘要匹配的完整文件，遇到并发同名文件先核验，不覆盖冲突内容。FBXENC v1 格式未变，仍需独立审查，不建议用作唯一存档。
- **P0-04** 非空自定义遮盖词不得写入新预设、可恢复工作流、重试参数或草稿。按竖线拆分后逐项遮挡反馈，提交后清空。CLI 单项工具使用 `--params-stdin`。旧版文件不自动清理。[旧流程处理方法](../WORKFLOWS.md#人工确认与脱敏审阅)
- **P1-10/13** 低内存时等 3 秒复查，按队列原顺序继续。首个轻任务、第二个轻任务、独占任务的初始门槛依次为 192、512、768 MiB。尚未在多机混合负载下调优。ONNX 分轨检查 FFmpeg、onnx、onnxruntime 和 NumPy，模型仍由使用者提供并核对摘要。
- **P1-12/15** 源码、工具版本和本地发布说明统一到 3.1.4。发布工作流配置将 3.1.3 加入升级来源，总计 18 版。没有执行这 18 版升级。

## 第二批 · 媒体序列、编码与兼容性

- 抽帧和音频分段仅接受从 0001 开始连续编号的 PNG 或 WAV。缺号、额外文件、超量和空文件均报错。保留原有逐任务数量与总时长限制。视频时间线从父进程持有的流读取编码进度，拼接列表只允许本轮编号片段。
- 两遍压缩复用同一份暂存输入。实测受限的 x264 无法改名，会在成功结束后留下两个 `.temp` 文件。父进程只接收规定的日志与 mbtree 文件，拒绝缺失、空文件或重名。第二遍只读分析副本，单独复核最终大小。没有给编码器增加删除权限。
- 实测合成视频包括中文路径、百分号文件名、有声与无声片段。两遍压缩输出 122,210 字节，低于 0.12 MiB。抽取 6 张按序画面，48 kHz 分段为 48,000、48,000、12,113 个采样帧。压缩和拼接输出均重新解码了视频及音轨。
- `tests/check_encryption_compatibility.py` 双向调用本机两版 worker。随机测试数据各 256 MiB 加 8 字节，3.1.3 写入由 3.1.4 读取及反向读取均通过 SHA-256 核对。两个方向的错误密码和截断样本都被拒绝，未交付明文，原件和密文未变。口令随机生成并经标准输入传入。

## 第三批 · 更新来源与崩溃后恢复

### P0-02 更新检查

桌面在安装包落盘校验或缓存复核通过后才保存本用户已核验的最高版本。多实例在最终确认前取锁复查。仅检查更新不会抬高版本记录。候选较低、记录损坏或发生并发冲突时停止内置下载。这个记录不阻止用户手动安装，清除账户设置可能使记录失效。

维护工具 `scripts/sign_update_manifest.py` 从标准输入读取加密 PEM 的口令，核对本地 Ed25519 私钥对应的公钥及安装器文件名。它按文件实际大小与 SHA-256 生成 `<安装包文件名>.update.json`，拒绝覆盖已有文件。清单有 `issued`、`expires` 和 `signature` 三个字段。签名覆盖产品、架构、稳定通道、官方安装包 URL、文件名、版本、大小、摘要与时间范围。默认有效期 30 天，最长 90 天。校验器只接受同一版本的官方附件，限制 4 KiB，拒绝重复字段。下载开始前、下载完成后和复用缓存时均重新检查。

当前源码没有指定正式公钥。只在离线测试进程中注入随机测试公钥，测试使用不可执行的样本。正式接入须独立核对并固定 `worker/formabox/update_signature.py` 的 `PINNED_KEY_HEX`，以受控私钥给最终安装包签发清单。固定公钥后，缺少清单也会拒绝内置下载。过渡期没有公钥且没有清单时沿用原有 SHA-256 检查。未做 Windows 证书签名、可信时间戳、密钥轮换或真实在线验收。

### P0-03 恢复校验

版本 1 回执新增普通文件修改时间。每次桌面读取在 64 份、合计 4 MiB 的预算内复核文件 SHA-256。超出预算仍检查路径、类型、长度和已有时间。旧工作流回执可以携带摘要但不带时间，目录摘要由工作流按目录树计算，桌面不读取目录内容。磁盘上的回执并非签名凭据。

真实子进程在发布后、写入历史前退出。验证了修改同长度文件并还原时间、只修改时间、SQLite 写入中断和重开恢复。测试保留原件，确认失败时不消费回执，恢复后不重复写入历史。

## 第四批 · P0-01 随包 Office

Windows 随包转换分为原件暂存、独立解析器检查、LibreOffice 转换和独立产物核验。每次使用新的 AppContainer、临时目录和只读运行副本，限制一个进程、1.5 GiB 内存，不授予网络能力。可写区为 out，只有 Office 转换可在其中改名及删除临时内容。文档正文和路径不作为程序参数传递。隔离组件缺失、解析器拒绝、取消和超时均停止，不能自动改用外置程序。外部指定的 LibreOffice 沿用原有调用方式。

- 启动器固定 Python 隔离选项和入口，转换进程核对运行目录、解释器和令牌。通过随包 LibreOfficeKit 初始化一次性配置，在应用事件线程调用 UNO，以隐藏、只读、禁止宏和外部更新的选项加载。接口依据见 [LibreOffice 初始化头文件](https://raw.githubusercontent.com/LibreOffice/core/master/include/LibreOfficeKit/LibreOfficeKitInit.h)和[接口定义](https://raw.githubusercontent.com/LibreOffice/core/master/include/LibreOfficeKit/LibreOfficeKit.h)。
- 启动器同时等待 worker 和受限进程，核对父进程创建时间后持有进程句柄。worker 先退出时取消整项 Job 并等待回收。此保护覆盖 Office、解析器、OCR 和媒体进程。强退时 worker 自身的临时文件清理逻辑仍可能来不及执行。
- 本机直接启动 soffice.bin 出现超时，早期直接加载表格和演示稿也超时。改用事件线程后 XLSX ↔ ODS 保留中文和公式，ODP ↔ PPTX 保留中文。内部 HTML 来自 EPUB 或 Markdown，文档关闭后本机卸载原生库会阻塞。仅对该路径在保存、关闭成功且结果非空后结束自身的一次性进程。父进程仍检查输出路径、大小、内容和读取期间变化。
- 压缩包输入仅检查已支持的六类格式。旧二进制、RTF 和内部 HTML 仍使用受限转换进程。Python 的文档预览、其他 PDF 操作、媒体解码和模型推理未因此全部隔离。测试环境为随包 Python 3.13 和同系列的 LibreOffice Python 桥接，升级其中任一项都要重跑样本。

## 第五批 · P0-04 Office 正文脱敏为纯文本

新增 `privacy.office_copy`，工具总数 185。默认只写不含原文、文件名或遮盖词的 JSON 统计。关闭仅报告后另存 UTF-8 TXT，每段或单元格一行，未命中的内容会保留。沿用词表与号码规则，合并重叠匹配。保留原来的 DOCX 正文和 XLSX 单表工具。

- 仅处理 DOCX 主体、XLSX 可见表普通值和 PPTX 已引用的可见幻灯片。跳过识别出的删除修订、直接隐藏标记、隐藏行列、公式、备注、批注和附件。不会把原 Office 压缩包内容复制到 TXT。
- 限制输入 32 MiB、展开 96 MiB、4000 项、单个受检 XML 16 MiB、40 万节点、正文 100 万字符和 10 万段。拒绝受检 XML 中的 DTD、重复包名、路径穿越和非法工作表或幻灯片引用。
- 统计只覆盖识别到的内容。工具无法判断继承样式、遮挡、复杂域、图片和跨段号码，输出不保留版式和单元格位置，分享前需逐行检查。旧预设、历史与用户导出的文件没有自动清理。

## 第六批 · P1-10 调度与 P1-15 物料清单

随包 Office 转换的临时空间起始门槛为 640 MiB，脱敏正文提取为 96 MiB。队列显示可用量和门槛，每 3 秒重试。未暂停的队首受阻时不越过。门槛没有预留容量，不保证大文件、系统配额和输出卷足够。仍需真实低盘、多盘和长时间混合负载。

`scripts/runtime_sbom.py` 为静止的 Windows 暂存目录生成 [CycloneDX 1.6 JSON](https://raw.githubusercontent.com/CycloneDX/specification/master/schema/bom-1.6.schema.json)。逐项核对安装的 Python 包与固定版本清单，记录包名、版本和各文件相对路径、SHA-256。拒绝链接、扫描期可见变化、覆盖已有清单和向安装目录内写清单。`--check` 离线重算并逐字节核对。清单无发布者签名，未做完整原生依赖图、许可证审计、正式安装包验证或可复现构建认证。

本机清单位于 `build/Omnora-3.1.4-dev.cdx.json`，最终校验值见[第四至六批测试](../TESTING.md)。开发目录可直接运行。完整工具样本在最后一次启动器生命周期调整前执行，随后复测了强退、权限、Office 样本及四个引擎。

## 构建与验证

在仓库根目录运行。Qt 6.8.3 MSVC x64、Visual Studio 2022、Python 3.13 和已有 Go 工具链。首次从工作区直接配置时 Qt 递归扫描历史构建，改用排除生成目录的源码副本。受限环境中的 MSBuild 停滞后改用本机普通用户执行。构建曾出现主机命令启动时的 VMware 路径警告，未改系统配置。Release 编译、增量编译、安装到本地暂存目录及启动成功。

```powershell
robocopy.exe . .dev/p314/src /e /xj /mt:4 /r:1 /w:1 /xd .dev .venv build .git .pytest_cache __pycache__ formabox_worker.egg-info /xf Omnora.exe
cmake -S .dev/p314/src -B .dev/p314/release -G "Visual Studio 17 2022" -A x64 `
  "-DCMAKE_PREFIX_PATH=D:/Assembler/Qt/6.8.3/msvc2022_64" `
  "-DOMNORA_GO_EXECUTABLE:FILEPATH=D:/tool/FormaBox/.dev/sg110/go/bin/go.exe" `
  "-DOMNORA_LAUNCHER_DIR:STRING=build/Omnora-3.1.4-dev" -DOMNORA_BUILD_TESTS=ON
cmake --build .dev/p314/release --config Release --parallel 5
ctest --test-dir .dev/p314/release -C Release --output-on-failure --no-tests=error
cmake --install .dev/p314/release --config Release --prefix .dev/p314/desktop
```

本机开发目录另配已有的 Python、运行库、引擎和许可证，覆盖安装本轮编译的桌面组件，同步根目录的 `worker/formabox`。测试时指定 `.dev/p314/models` 内的已校验语音模型与超分模型，语音样本为 `.dev/direct/assets/speech-test.wav`。没有下载模型或改动用户的模型目录。下面列出本次执行命令的等价相对路径，单独运行时需保留对应测试环境。

```powershell
$app = (Resolve-Path build/Omnora-3.1.4-dev).Path
$env:FORMABOX_MODEL_DIR = (Resolve-Path .dev/p314/models).Path
$env:FORMABOX_TEST_AUDIO = (Resolve-Path .dev/direct/assets/speech-test.wav).Path
$env:FORMABOX_TEST_MODEL = "$env:FORMABOX_MODEL_DIR/ggml-tiny.bin"
& "$app/omnora-cli.exe" --version
& "$app/omnora-cli.exe" list --check-engines
& "$app/omnora-cli.exe" check-bundled-engines
./scripts/test-windows-ocr-sandbox.ps1 -Sandbox "$app/OmnoraOcrSandbox.exe"
./scripts/test-windows-ocr-sandbox.ps1 -Sandbox "$app/OmnoraOcrSandbox.exe" -Media
& "$app/python/python.exe" -u -X utf8 tests/smoke_tools.py --report .dev/p314/smoke-batch2.json --scratch .dev/p314/temp
& .dev/direct/venv/Scripts/python.exe tests/check_encryption_compatibility.py build/Omnora-3.1.3-SG208 $app --mib 256
```

- CTest 30/30，含 Go 引擎、工作窗口、调度、重试和反馈等。CLI 返回 3.1.4 和 184 个工具。LibreOffice 转 PDF、FFmpeg 生成音频、Tesseract 文字识别与 Whisper 单秒静音推理都成功。另跑英语语音样本，生成 TXT 和 SRT。
- OCR 和媒体两次权限探针均通过，确认 AppContainer 身份、无关私有文件拒读、运行目录拒写和回环连接被拒。媒体探针另测输出可写。一次命令拼接错误导致路径丢失，修正后已重跑。
- 桌面启动参数 `--verify-install`、`--verify-queue`、`--verify-recovery`、`--verify-help`、`--verify-runtime`、`--verify-review-workflow`、`--verify-network-media`、`--verify-ui`、`--verify-workspaces`、`--verify-shiguang` 均退出 0。前八项覆盖实际版本、队列、进程树、帮助、历史、工作流、离线通信、拖放和设置等。验证模式使用软件渲染，界面检查缩放 1.5。帮助检查覆盖 184 篇工具说明、366 个参数和 42 个页面指南。
- 四个独立窗口各完成两轮本机打开和退出。拾光使用 `OMNORA_TEST_HANDOFF` 指向本地中文测试清单，取消、追加 5 份、重复导入校验通过。测试保留了正在运行的 3.1.3 进程。剪贴板提示无法获取，5 个需专用桌面的断言和签名插件生命周期样本跳过。拾光临时测试配置发生目录清理警告，留在测试区内，未删除用户目录。
- OCR 另用微软雅黑 94 像素单行「万象中文识别测试」实测。简体模式将「象」读为「稼」，默认双语误读为 `ARPS Mix`。仅改成单行布局无改善。将 960 × 180 的副本缩为 490 × 92 后，随包默认双语逐字匹配。尚无通用准确率结论，未强制缩放用户原图。

## 仍需验证

每次隔离会暂存引擎与输入，单个 FFmpeg 程序约 137 MiB，长视频和多片段会增加 I/O、等待时间及磁盘峰值。尚未对硬件编码、超大输入、强退与低磁盘进行完整组合测试。外置引擎、拾光、其余 Python 解码器及 ONNX 推理仍不在上述隔离范围内。还需独立签名与更新验证、真实授权平台、手机、物理录制、公网页面、干净系统和真实睡眠恢复验收。后续按[下一步](NEXT.md)执行。
