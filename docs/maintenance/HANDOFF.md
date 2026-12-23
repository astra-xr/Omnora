# 接手指南

## 3.1.2 回归入口

运行 `Omnora.exe --verify-network-media` 做离线检查。实际联网验证请按[网络媒体说明](../NETWORK-MEDIA.md)使用有权保存的作品。

## 3.1.1 回归入口

运行 `python -m pytest -q tests/test_r13_feedback.py tests/test_tool_preflight.py tests/test_independent_batch.py` 并按[操作说明](ERROR-FEEDBACK-R13.md)复验。仅在隔离的 Windows 测试机设置 `OMNORA_VERIFY_EXCERPT_CLIPBOARD=1`，避免自检覆盖日常剪贴板。

## 在新电脑上启动开发

从 Windows x64 开始。准备 Git、PowerShell 7、Visual Studio 2022 的「使用 C++ 的桌面开发」工作负载、CMake 3.21+、Qt 6.8.3 的 MSVC 2022 x64 套件、Python 3.11+ 和 Go 1.26+。Windows 安装包流水线使用 Python 3.13。克隆地址和 Qt 路径示例如下，Qt 路径按新电脑的安装位置替换。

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

使用[本地直发](LOCAL-RELEASE.md)或[云端安装包工作流](../../.github/workflows/release-windows.yml)，同一版本只选择一条路径。推送发行说明默认触发云端发布。本地直发提交标题以 `[local-release]` 开头。先核对分支、任务、草稿、版本与标签，禁止覆盖已发布附件。发布任务中断后优先复用已验证产物，按摘要补传缺件。

## 本机 x64 安装器

本机 NSIS 无法启动时，`scripts/package-windows.ps1` 可选择 `-LocalNative`。它使用同一份完整包运行时、内置引擎和安装事务，生成可独立运行的 x64 Setup.exe 和 SHA-256。2.2.2 常规安装会注册到当前用户的 Windows 应用列表，并添加开始菜单、桌面和「发送到」快捷方式。卸载按安装清单删除程序文件，并清理仍指向该安装的快捷方式。发布流程使用现有 NSIS 配置。

`scripts/test-windows-native-setup.ps1 -Setup` 可在未注册的测试目录验证首次安装、锁定文件后的回滚、重试和卸载。提供 `-PreviousSetup` 可从较旧的原生安装包测试覆盖升级。测试目录模式的安装参数为 `--quiet --side-by-side --directory PATH`。干净 Windows 的常规界面安装及实机休眠验收步骤见[下一步](NEXT.md)。
