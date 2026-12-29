# Windows 本地构建、验收和直发

默认在本机生成正式 NSIS 安装包。GitHub Release 接收已验收的文件。安装包工作流只保留手动入口，普通开发提交与拉取请求保留原有检查。推送带 `[local-release]` 前缀的发布提交时，跳过 Windows 桌面和 OCR 编译，保留后端 CI。版本标签不再触发第二次编译。工作流改动在同步到仓库后生效。

## 本机入口

在日常源码根目录用 Windows PowerShell 运行 [release-local.ps1](../../scripts/release-local.ps1)。脚本自动转交本机配置的 PowerShell 7。默认命令只检查环境。把不同版本的正式候选放在独立的 Git 工作树中，通过 `-Checkout` 指定。工具路径在本机 `.dev/direct/paths.json` 中，这个文件和登录凭据不进 Git。

```powershell
powershell.exe -NoProfile -File scripts/release-local.ps1 doctor -Offline
powershell.exe -NoProfile -File scripts/release-local.ps1 doctor
powershell.exe -NoProfile -File scripts/release-local.ps1 preview
```

需要重新登录时运行 `powershell.exe -NoProfile -File scripts/release-local.ps1 login`，在 GitHub 官方设备页完成授权，确认账号能写入 `astra-xr/Omnora`。同步工作流需要相应的权限。使用系统凭据管理器，避免把访问令牌保存在项目或命令历史中。每台新电脑都需要独立登录。未能查询到当前账号和仓库写权限时，停止在环境检查。

## 一次构建

1. 从最新的远端 main 建立干净工作树。逐项核对预览差异，跳过行尾差异，不删除远端独有文件。核对应用、后端、文档和发行说明的版本，确认授权、许可和上一正式版的升级覆盖。保留历史记录。除非用户明确要求，不动 Pages。
2. 将本轮变更提交到本地，最终提交标题以 `[local-release]` 开头。检查本地与待推送的文件树一致。发布目录须有当前脚本和工作流，初次构建前不能已有 build 目录。不得重用已公开的版本号。
3. 设置 `$candidate` 为该工作树的绝对路径，运行下列命令。构建会检查仓库、标签、草稿和运行中的发布任务，再运行后端回归、CMake、CTest 和正式 NSIS 打包。依赖发生变化时用 `-FreshEngines` 从头准备引擎与源码。

```powershell
powershell.exe -NoProfile -File scripts/release-local.ps1 build -Checkout $candidate
powershell.exe -NoProfile -File scripts/release-local.ps1 test -Checkout $candidate -Case all
powershell.exe -NoProfile -File scripts/release-local.ps1 verify -Checkout $candidate
```

本机缓存只复用已验证的引擎、配套源码和测试素材。复用前检查引擎配方和完整目录摘要。首次使用时补齐缺少的源码附件，包括约 2 GB 的 FFmpeg 依赖源码。下载中断后先核对临时文件的 SHA-256，完整文件可直接转入缓存，未完成的文件继续下载，完成后校验不符会停止。包内的程序和拾光引擎会从当前源码重新编译。

## 隔离验收

日常账号负责构建和上传，安装、卸载和升级脚本由独立的 Windows 标准账户 `OmnoraReleaseQA` 运行。该账户不应登录 GitHub，不得用于个人工作。运行前检查账户、权限及测试目录。出现账户过期、历史数据或既有安装时先查明原因，禁止改用日常账户试装。运行 `doctor -Offline` 可查看密码到期时间。测试凭据由 Windows 当前用户保护，存放在项目外。更换系统用户后需要重新配置。

专用账户按版本依次执行升级测试。若中断，可用相同命令继续，已通过且证据匹配的用例会跳过。验收覆盖全新安装、启动、引擎、卸载和历史版本升级回滚。指定 `-Case smoke` 或具体旧版本可以复验单项。通过记录放在候选目录 `build/local-validation`。只有同一提交、版本和附件摘要才允许复用。缺失的项目必须完成，禁止复制其他版本的验收记录。

## 发布

仅在获授权后将 `$tag` 设为目标标签，运行 `sync` 正常快进推送已验收的提交。核实远端 main、CI、同版本标签和草稿后，再执行 `publish` 直传。不需要重新编译或安装。已有正式版或同名但不匹配的草稿会阻止发布。

```powershell
powershell.exe -NoProfile -File scripts/release-local.ps1 sync -Checkout $candidate -ConfirmTag $tag
# 确认远端提交和 CI 后再执行下一行
powershell.exe -NoProfile -File scripts/release-local.ps1 publish -Checkout $candidate -ConfirmTag $tag
```

发布会复核 6 个附件的摘要。暂时查不到新草稿或上传成功的附件时，会等待并重新读取列表。上传报错后仅补传同一草稿中仍缺少的附件。同一次发布过程中，已经核对过的附件不会因后续列表缺项而重传。列表持续不一致、摘要不符或存在未完成的同名附件时停止，保留草稿供核查。最后核对正式版标志、标签提交、下载和 SHA-256，补记验收结果。

## 仅复用远端附件和升级环境

当本机下载历史依赖或多个旧版安装包过慢时，可使用 [verify-local.yml](../../.github/workflows/verify-local.yml)。它只允许仓库所有者从 main 手动启动，输入经本机测试的安装包 SHA-256 和对应发行草稿的数字 ID。这个入口没有编译或公开发布步骤。

1. 使用正式工具链进行本机编译、后端测试、CTest、NSIS 打包和独立账户冒烟测试。核对引擎配方与目录清单。保留本地安装包摘要和测试日志。
2. 核对 main 和 CI，在同一提交上建立草稿并上传安装包与校验文件。若已存在同名正式版、标签或不匹配的草稿，则停止检查。
3. 工作流从草稿取回安装包并重新计算 SHA-256，按正式矩阵在独立 Windows 环境运行升级和回滚。另一个任务在 GitHub 侧从 3.1.2 取回未变化的附加文件，按固定摘要校验，只补齐当前草稿缺少的文件。
4. 所有验证完成后，逐一核对六个附件、摘要、草稿归属、版本、说明、CI 和待发布提交。只有验证齐全时才可把同一份草稿转为正式版。此路径的证据包括 Actions 记录，不写入纯本地流程的验收文件。

## 其他机器

使用 Windows x64、Visual Studio 2022、CMake、Qt 6.8.3 MSVC、Go 1.26 或以上、NSIS、7-Zip、PowerShell 7、独立的 Python 3.13 x64 虚拟环境及 PyYAML。具体命令见 [local_release.py](../../scripts/local_release.py)。在没有本机配置的独立测试虚拟机中可使用 `test --isolated-windows --case all`。虚拟机必须具有同一提交、安装包、源码附件和测试素材。
