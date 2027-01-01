# 接手指南

## 3.1.6 · 本地旁装

本机验收目录为 `build/Omnora-3.1.6-local-x64`，安装包与配套清单位于 `build/Omnora-3.1.6-delivery`。构建目录为 `.dev/p316/release`。先读[本机记录](LOCAL-3.1.6.md)和[未结项](NEXT.md)。本地环境没有 Git 元数据，按[变更清单](FILES-3.1.6.md)和本地快照追踪。公开版本为 [3.1.5](RELEASE-3.1.5.md)。

重新验收时使用独立的空目录，保持交付目录和原安装不变。应从新安装包生成并比对 SBOM，同时核对 Go 模块、实际 Python 依赖与源码。桌面恢复、安装器、安装态冒烟及性能测量应串行执行，另存压力测试结果。

## 3.1.5 · 历史开发目录

保留 `build/Omnora-3.1.5-dev` 用于兼容性对照。见[本机记录](LOCAL-3.1.5.md)。用对应目录的 Python 执行 `tests/check_packaged_pdf_preview.py` 和 `tests/check_packaged_pdf_render.py` 验证真实 AppContainer。只运行源码测试不会进入 Windows 隔离路径。

桌面端可以用 `Omnora.exe --verify-pdf-workbench` 单独重跑工作台和工作流审批，覆盖扫描质量报告对比、页码回跳和源文件变化后的拒绝操作。用 `--verify-pdf-reader` 单独运行阅读器、图片工作台及关联项目检查。随包 Python 运行 `tests/check_packaged_pdf_reader.py`，对照合并首屏和分开请求的结果及时间，核对隔离渲染与直接渲染的像素、坐标和批注。复测时同时查看退出码和标准错误日志。完整桌面回归另跑 `--verify-runtime`。见[测试命令](../TESTING.md)。

## 3.1.4 · 独立开发目录

本机直接启动 `build/Omnora-3.1.4-dev/Omnora.exe`。根启动器、原安装包和原运行目录仍保留 3.1.3。开发目录复用了本机引擎和 Python，模型测试目录仅在测试进程中指定。常规启动会使用当前账户的万象数据，做自动验收请使用自检开关。[构建命令、测试结果和限制](LOCAL-3.1.4.md)

3.1.4 随包 Office 要保留同系列 Python 与 LibreOffice 程序目录内的 UNO 桥接文件。先执行 `scripts/test-windows-ocr-sandbox.ps1 -Sandbox <开发目录>/OmnoraOcrSandbox.exe -Office`，再将最后一个参数改为 `-Parser`。用开发目录中的 `python/python.exe -B -X utf8 tests/check_packaged_office.py` 验证真实路径。同一解释器执行 `tests/check_broker_owner.py <开发目录>/OmnoraOcrSandbox.exe` 验证 worker 强退。源码 pytest 成功不能替代随包测试。

使用 Python 3.11 或更新版本执行 `scripts/runtime_sbom.py <静止的开发目录> <目录外新清单路径>`。生成后追加 `--check` 重算。勿将用户正在使用的安装目录当作构建来源。清单只用于离线比对。

## 3.1.3 · 拾光 2.0.8 当前本机构建

双击根目录 `Omnora.exe` 启动 `build/Omnora-3.1.3-SG208/Omnora.exe`。本机安装包在 `build/Omnora-3.1.3-SG208-Full/`。开发与打包时保留 Go 1.26+、现有 Qt 和随包运行环境。共享引擎不需要另外安装 Go。在隔离配置运行 `--verify-shiguang` 时可通过 `OMNORA_TEST_HANDOFF` 指定本地测试清单，开启两轮真实窗口并验证追加、取消与去重。[构建命令、哈希和回退](SHIGUANG-2.0.8.md)。

## 3.1.3 三模块本地构建（上一构建）

双击根目录的 `Omnora.exe` 启动 `build/Omnora-3.1.3-Modules/Omnora.exe`。保留同目录中的 `OmnoraNetworkMedia.exe`、`modules` 和 `licenses/modules`。三个独立模块各为 0.9.0。见[工作窗口说明](../WORK-WINDOWS.md)。重建本地启动器时使用 CMake 参数 `"-DOMNORA_LAUNCHER_DIR:STRING=build/Omnora-3.1.3-Modules"`，保留双引号。用 PowerShell 传递未加引号的版本化路径可能截断目录。核对 CMakeCache.txt 后，用根目录的 `Omnora.exe --verify-workspaces` 核实子进程路径和工作窗口的关闭重开。正式安装包使用独立的 NSIS 流程。

Windows 构建机需在 PATH 中提供 Go 1.26 或更高版本（WebP 解码依赖已随源代码提供），或向 CMake 传入 `-DOMNORA_GO_EXECUTABLE=<go.exe 完整路径>`。本机使用临时工具链 `.dev/sg110/go/bin/go.exe`，未安装到系统。用全新构建目录，特别是修改 Qt 控制器头文件后。运行 `Omnora.exe --verify-network-media` 离线检查入口、识别、去重、反选和 TXT。打包时需包含同目录的 `OmnoraNetworkMedia.exe`，终端用户无需安装 Go。

## 本机回退与旧版清理

当前回退副本为升级拾光前的同版本 `build/Omnora-3.1.3-Modules/Omnora.exe`。需要回退时先正常退出万象，再直接打开回退版。

下一次本地交付时，先验证新程序、根目录启动器和安装包摘要，再将本次使用的程序留作唯一回退副本。核对路径后清理更早的闲置构建、重复安装包和本轮临时副本。遇到在用文件，等正常退出后再核对清理。不要强制结束进程，也不要按版本号批量删除源码、工作树、依赖、用户文件或历史文档。

## 3.1.1 回归入口

运行 `python -m pytest -q tests/test_r13_feedback.py tests/test_tool_preflight.py tests/test_independent_batch.py` 并按[操作说明](ERROR-FEEDBACK-R13.md)复验。仅在隔离的 Windows 测试机设置 `OMNORA_VERIFY_EXCERPT_CLIPBOARD=1`，避免自检覆盖日常剪贴板。

## 在新电脑上启动开发

从 Windows x64 开始。准备 Git、PowerShell 7、Visual Studio 2022 的「使用 C++ 的桌面开发」工作负载、CMake 3.21+、Qt 6.8.3 的 MSVC 2022 x64 套件和 Python 3.11+。Windows 安装包流水线使用 Python 3.13。克隆地址和 Qt 路径示例如下，Qt 路径按新电脑的安装位置替换。

```powershell
git clone https://github.com/astra-xr/Omnora.git
Set-Location Omnora
git status --short --branch
git log -5 --oneline
git describe --tags --always

.\scripts\build-windows.ps1 -TestOnly
.\scripts\build-windows.ps1 -QtPrefix 'C:\Qt\6.8.3\msvc2022_64'
.\Omnora.exe
```

构建脚本在项目内创建 `.venv`，部署程序到 `dist`，另在仓库根目录放置启动器。开发启动和自检应保留这两个位置的相对关系。发布的安装向导从[正式下载页](https://github.com/astra-xr/Omnora/releases)获取。旧机器的绝对路径、虚拟环境和构建缓存随各自机器管理。

3.0.1 扫描入库重试使用 `build/windows-3.0.1-scan-retry` 构建，暂存至 `build/Omnora-3.0.1-scan-retry-local`。专项后端用例在 `tests/test_scan_library.py`，桌面交互用例由 `--verify-runtime` 执行。资料库索引运行时需要 SQLite FTS5 三元组分词。扩展隔离诊断依赖可创建 Windows AppContainer 的会话和可用的回环测试端口。[本轮测试记录](../TESTING.md) · [声明式插件 API](../EXTENSIONS.md)

原生插件协议改动可在同一构建目录增量编译 `OmnoraExtensionIsolation` 目标，编译会同时更新随包探针。将两者一同暂存后执行 `OmnoraExtensionIsolation.exe --verify`。本轮暂存目录为 `build/Omnora-3.0.1-extension-protocol-local`。[原生传输协议](../EXTENSIONS.md#windows-可执行插件协议原型)

签名包准入由 `worker/formabox/native_extension.py` 实现。本地命令为 `dist/omnora-cli.exe verify-native-plugin`，由现有 CLI 转交 worker。签名准入暂存目录为 `build/Omnora-3.0.1-native-signing-local`，专项测试位于 `tests/test_native_extension.py`。[签名包准入](../EXTENSIONS.md#windows-签名插件包准入)

签名插件生命周期由 `worker/formabox/native_plugin.py` 和 Windows 隔离宿主实现。本轮暂存目录为 `build/Omnora-3.0.1-native-lifecycle-local`。重跑专项时使用独立 Windows 用户数据目录和 `examples/extensions/native-uppercase.cpp` 编译的签名样本。[安装与运行](../EXTENSIONS.md#安装与运行签名插件)

签名插件桌面入口位于 `desktop/qml/NativeExtensionManager.qml`。暂存目录为 `build/Omnora-3.0.1-native-desktop-local`。用正常版本、定义 `OMNORA_SAMPLE_WAIT` 的版本及定义 `OMNORA_SAMPLE_FAIL` 的版本分别编译示例，再使用同一测试公钥签名三份包。`FORMABOX_VERIFY_NATIVE_FIXTURES` 指向包含 `uppercase.omnora-native.zip`、`slow.omnora-native.zip`、`failure.omnora-native.zip` 和 `publisher.pem` 的目录。示例清单的编号前缀为 `example.native-`，后缀为文件名的首段。运行 `Omnora.exe --verify-native-plugins` 可单独复验，该命令使用临时用户数据目录。带夹具时 `--verify-runtime` 也覆盖此项。[测试记录](../TESTING.md)

图片隐私工作台位于 `desktop/qml/ImagePrivacy.qml`，暂存目录为 `build/Omnora-3.0.1-image-privacy-local`。`Omnora.exe --verify-image-privacy` 可独立复验桌面检测、提交、报告和原子覆盖；`tests/test_image_privacy.py` 覆盖容器保真、批处理、工作流和安全用例。[使用说明](../IMAGE_PRIVACY.md)

签名插件更新与回退暂存在 `build/Omnora-3.0.1-native-updates-local`。在既有签名夹具目录加入同一发行方、同一编号的 `uppercase-update.omnora-native.zip`，版本为 1.10.0，样本将 ASCII 转小写。这样 `--verify-native-plugins` 会额外核对隔离产物、旧任务摘要与回退重试。并行运行中更新的 CLI 检查使用 `.dev/verify-301-native-updates/check-updates.py`。[更新与回退](../EXTENSIONS.md#同一发行方更新与回退)

本地权限撤销暂存在 `build/Omnora-3.0.1-native-revocation-local`，沿用上轮七个签名样本。运行 `--verify-native-plugins` 检查运行中任务、排队任务及重新授权后的旧任务。`.dev/verify-301-native-revocation/check-revocation.py` 通过两个进程验证撤销与回退。[撤销签名插件授权](../EXTENSIONS.md#撤销签名插件授权)

离线目录暂存在 `build/Omnora-3.0.1-native-catalog-local`。同一签名夹具目录存在 `community.json`、`community.sig`、`curator.pem` 和记录维护者、发行方两个指纹的 `community-fingerprints.txt` 时，`--verify-native-plugins` 还验证目录浏览及手动安装。CLI 可用 `.dev/verify-301-native-catalog/check-catalog.py` 复跑。[离线社区目录](../EXTENSIONS.md#离线社区目录)

目录签发与接收方验收暂存在 `build/Omnora-3.0.1-catalog-author-local`。通过 `.dev/verify-301-catalog-author/check-author.py --gui-fixtures <CLI 路径>` 可复跑真实签发、另一个目录中的离线接收，并准备桌面专项的公开夹具。[签发离线社区目录](../EXTENSIONS.md#签发离线社区目录)

3.0.1 本地安装预检使用 `build/windows-3.0.1-scan-retry` 构建，暂存到 `build/Omnora-3.0.1-release-preflight-local`。单图 AVIF 容器实现位于 `worker/formabox/image_privacy_avif.py`，专项用例覆盖主图与 Alpha 位流一致、方向与 ICC、EXIF 与 XMP 清理、未引用数据清零、定位模式和未知结构拒绝。使用 `scripts/package-windows.ps1 -LocalNative` 生成的完整安装包及 SHA-256 位于 `build/installers-3.0.1-local`。可用 `scripts/test-windows-native-setup.ps1 -Setup <安装器> -PreviousSetup <旧版安装器>` 复跑并行目录升级、回滚和卸载保留。去掉 `-PreviousSetup` 可从新版本首次安装。社区目录候选交接文件位于 `build/Omnora-3.0.1-community-candidate`。[格式边界](../IMAGE_PRIVACY.md#格式支持) · [测试记录](../TESTING.md)

3.0.1 的独立桌面重构暂存在 `build/Omnora-3.0.1-ui-local`。运行 `Omnora.exe --verify-ui` 检查主导航、分类、拖放、搜索、真实任务、收藏、自动化和设置。若把 `FORMABOX_VERIFY_UI_CAPTURES` 设为可写目录，专项测试会输出合成文件的界面截图。[桌面使用说明](../DESKTOP.md)

命令行测试通过 PATH、引擎环境变量或已部署的引擎目录查找 FFmpeg、Tesseract、LibreOffice 和 whisper.cpp。桌面另有引擎设置。OCR 需要对应的语言包，简体中文用 `chi_sim`。优先按[依赖文档](../DEPENDENCIES.md)检查配置。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m formabox check-engines
.\.venv\Scripts\python.exe -X utf8 -B tests/smoke_tools.py
$test = Start-Process -FilePath (Resolve-Path .\Omnora.exe).Path -ArgumentList '--verify-runtime' -PassThru -Wait
$test.ExitCode
```

逐工具实跑中的「阻塞」通常需要补引擎或测试素材。语音转写验收还需 `FORMABOX_TEST_AUDIO` 和 `FORMABOX_TEST_MODEL`。本机默认临时目录遇到权限问题时，可为测试进程指定仓库允许写入的独立临时目录，再复查失败项。

## 找到要改的代码

| 关注点 | 当前入口 |
| --- | --- |
| 桌面界面、任务提交与取消 | [desktop/qml](../../desktop/qml) · [controller.cpp](../../desktop/controller.cpp) |
| 工具清单、引擎探测与预览 | [toolregistry.cpp](../../desktop/toolregistry.cpp) · [engineregistry.cpp](../../desktop/engineregistry.cpp) · [previewservice.cpp](../../desktop/previewservice.cpp) · [tools-manifest.json](../tools-manifest.json) |
| 任务历史与文件提交恢复 | [taskstore.cpp](../../desktop/taskstore.cpp) · [committedoutput.cpp](../../desktop/committedoutput.cpp) · [core.py](../../worker/formabox/core.py) |
| 文件处理协议与回归 | [worker/formabox](../../worker/formabox) · [协议说明](../ARCHITECTURE.md) · [tests](../../tests) |
| 内置 OCR 隔离 | [ocrsandbox_win.cpp](../../desktop/ocrsandbox_win.cpp) · [Windows 隔离验收](../../scripts/test-windows-ocr-sandbox.ps1) · [安全边界](../SECURITY.md) |
| Windows 安装与发布 | [installer.nsi](../../packaging/windows/installer.nsi) · [打包脚本](../../scripts/package-windows.ps1) · [安装包验收脚本](../../scripts/test-windows-installer.ps1) · [发布流水线](../../.github/workflows/release-windows.yml) |

## 换 AI 时先对齐范围

给新的维护者仓库地址和具体任务。可以用下面这段话开始。

> 请先读根目录的 AGENTS.md 和 docs/maintenance 下的维护文档，核对当前分支、已经发布的版本和未完成项。按这轮需求做最小改动，完成后记录 Windows 实测结果和下一步。

源码相同版本可从标签检出。任务历史位于本机 `%LOCALAPPDATA%\Omnora\tasks.sqlite`，用户偏好也保存在本机。需要迁移私人数据时，在两台设备之间单独备份。提交到 GitHub 的测试资料应使用公开素材或合成样本。

### 同步源码与发布

默认使用[本机直发](LOCAL-RELEASE.md)。在独立 Git 工作树中准备以 `[local-release]` 开头的发布提交，运行本地构建、标准测试账户验收和摘要检查。通过后正常快进同步、核对 CI 及同版本任务，再上传已验收的附件。云端安装包仅保留[手动入口](../../.github/workflows/release-windows.yml)，不得并行触发。首次同步这批改动时也要保留发布标记。本机入口为 `scripts/release-local.ps1`，基线仓库在 `.dev/direct/repo`。下方第 5、6 步仅适用于明确选择的云端备用流程。

1. 本机项目根目录是源码副本。同步前先核对目标 Git 仓库、远端 `main` 和基线提交。在源码根目录运行 `python -X utf8 scripts/preview_sync.py <本地目标仓库路径>`。这一步只读取本机文件，不联网、不暂存。用 `--json` 查看全部路径。比较依据是目标仓库的 HEAD，不能代替核对远端或解决冲突。
2. 逐项核对 `changed` 和 `new`，尤其注意本机旧文档是否落后于远端。跳过 `eol_only`，保留 `missing` 所列的远端文件。单独复核大文件和链接等 `review` 项。`pages` 和 `release` 分别包含可能触发部署和发布的文件，只在对应操作获授权时纳入。不要把整个源码目录覆盖到 Git 工作树。
3. 用干净的同步工作树准备一次增量提交，校对差异后正常快进推送。若遇到超时，先回读远端提交和 Actions 状态，再决定是否重试。不要因登录窗口卡住就逐文件重新上传。工作流、配套脚本与测试需一起同步。仅根目录 Markdown、文档 Markdown 或站点改动时跳过普通推送 CI，PR 和手动检查保留。站点工作流独立运行。
4. 发布前对齐 CMake、worker 模块、包版本、README 和发行说明，核对既有任务、标签、草稿和正式版。本地直发使用 `packaging/windows/release-notes.md` 作为发布说明。工作流更新同步后，推送该文件不再触发云端安装包构建。[第三方依赖与分发](../DEPENDENCIES.md)
5. 构建产物保留三天。全新安装冒烟和各历史版本升级回滚并行，逐项验证同一安装包摘要，全部通过后才能发布。OCR 程序和对应源码成套缓存。变更引擎配方会使旧缓存失效，需强制重建时更新缓存键。变更 FFmpeg 或 Whisper 时同步核对引擎脚本和发布工作流中的文件名、来源与摘要。
6. 如果同一提交只有安装、升级或发布环节临时失败，优先在原任务选「Re-run failed jobs」。未过期且构建成功时可复用其安装包。仅补传与原提交、标题和说明一致的自动化草稿所缺的附件。已有文件按 SHA-256 核对，禁止覆盖。遇到残留未完成的附件、不同提交、已有标签或正式版时停止核对。修复源码后必须重建。发布后复核公开页面及下载。

## 本机 x64 安装器

本机 NSIS 无法启动时，`scripts/package-windows.ps1` 可选择 `-LocalNative`。它使用同一份完整包运行时、内置引擎和安装事务，生成可独立运行的 x64 Setup.exe 和 SHA-256。2.2.2 常规安装会注册到当前用户的 Windows 应用列表，并添加开始菜单、桌面和「发送到」快捷方式。卸载按安装清单删除程序文件，并清理仍指向该安装的快捷方式。发布流程使用现有 NSIS 配置。

`scripts/test-windows-native-setup.ps1 -Setup` 可在未注册的测试目录验证首次安装、锁定文件后的回滚、重试和卸载。提供 `-PreviousSetup` 可从较旧的原生安装包测试覆盖升级。测试目录模式的安装参数为 `--quiet --side-by-side --directory PATH`。干净 Windows 的常规界面安装及实机休眠验收步骤见[下一步](NEXT.md)。
