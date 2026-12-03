# 接手指南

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

本轮沿用 `build/windows-3.0.0-library-index-extensions` 构建，暂存至 `build/Omnora-3.0.0-library-origins-local`。更新本轮改动时同时覆盖桌面程序与随包 worker 的来源记录、OCR、字幕和检索模块。资料库索引运行时需要 SQLite FTS5 三元组分词。扩展隔离诊断依赖可创建 Windows AppContainer 的会话和可用的回环测试端口。[本轮测试记录](../TESTING.md) · [声明式插件 API](../EXTENSIONS.md)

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

发布前对齐 CMake 项目版本、worker 模块与包版本、README 和发行说明。发布工作流可在主分支手动触发，修改 `packaging/windows/release-notes.md` 也会触发。它先构建并验证安装，再用已发布的安装包并行验证升级回滚。3.0.0 增加了 2.2.2 基线。最后校验安装包摘要并发布 Release。更新 FFmpeg 或 Whisper 模型时，同步更新发布工作流里的下载地址与摘要。发版前确认用户授权及标签是否存在。[第三方依赖与分发](../DEPENDENCIES.md)

## 本机 x64 安装器

本机 NSIS 无法启动时，`scripts/package-windows.ps1` 可选择 `-LocalNative`。它使用同一份完整包运行时、内置引擎和安装事务，生成可独立运行的 x64 Setup.exe 和 SHA-256。2.2.2 常规安装会注册到当前用户的 Windows 应用列表，并添加开始菜单、桌面和「发送到」快捷方式。卸载按安装清单删除程序文件，并清理仍指向该安装的快捷方式。发布流程使用现有 NSIS 配置。

`scripts/test-windows-native-setup.ps1 -Setup` 可在未注册的测试目录验证首次安装、锁定文件后的回滚、重试和卸载。提供 `-PreviousSetup` 可从较旧的原生安装包测试覆盖升级。测试目录模式的安装参数为 `--quiet --side-by-side --directory PATH`。干净 Windows 的常规界面安装及实机休眠验收步骤见[下一步](NEXT.md)。
