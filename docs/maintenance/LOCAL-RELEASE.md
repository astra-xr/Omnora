# 本地构建并直接发布 Windows 版

用同一提交在本地打包和验收。通过后将这份安装包及配套文件交给 GitHub Release。发布命令不编译，也不推送源码、修改官网或安装应用。普通发布仍可使用[云端工作流](../../.github/workflows/release-windows.yml)。

## 准备

- 使用获授权的独立 Git 工作树和短路径。先核对远端、同版本任务、标签和草稿。版本必须高于已发布版本，升级矩阵应含最新正式版。不得复用已发布版本号或覆盖现有附件。
- 准备 Windows x64、Visual Studio 2022、CMake、Qt 6.8.3 MSVC、Go 1.26 或更高版本、NSIS、7-Zip、PowerShell 7 以及专用的 Python 3.13 虚拟环境，预装 PyYAML。发布时需要已登录且有仓库发布权限的 GitHub CLI。不要把令牌写入项目。
- 对齐 CMake、worker、发布说明及许可证，先确认拾光再分发授权。在新版本最终提交的标题开头写 `[local-release]`。本批工作流必须随源码一起同步。这个标记仅用于明确选择本机发布的提交。推送到 main 时会跳过 Windows 重编和安装包自动发布，同时保留后端 CI。手动启动云端发布仍可重编，不要并行启动两条发布路径。
- [本地入口](../../scripts/local_release.py) 必须在干净的发布工作树根目录运行。不要在日常源码副本中清空 build 或替换现有安装。

## 构建与验收

在专用虚拟环境运行以下命令。路径按打包机的 Qt 和 NSIS 位置调整。

```powershell
python scripts/local_release.py build --qt C:/Qt/6.8.3/msvc2022_64 --nsis "C:/Program Files (x86)/NSIS/makensis.exe"
```

构建阶段使用正式引擎准备、后端回归、CMake、CTest 和 NSIS 打包脚本。成功后在 `build/local-validation/build.json` 记录提交、版本、安装器、校验文件、对应源码及模型摘要。开发用的 `-LocalNative` 并排安装包不能替代这份正式候选。

**以下安装、卸载和升级测试只在一次性 Windows 测试账户或虚拟机中执行。** 它们会写注册表、快捷方式、剪贴板和测试数据。不要在日常使用账户执行。测试环境需检出同一提交，准备相同的 `build/installers`、`build/engine-sources`、`build/local-validation`，包含测试模型和音频。

```powershell
python scripts/local_release.py test --isolated-windows --case all
python scripts/local_release.py verify
```

单机 all 会串行执行升级和全新安装测试。要缩短等待时间，可在不同一次性环境并行指定 `--case 3.1.1` 等各个旧版本和 `--case smoke`。将同一候选的测试记录汇总至 `build/local-validation` 再 verify。部分失败时重试原命令，已通过且摘要一致的项目会跳过。记录只用于核对本地流程，不能证明来源可信，应保留真实测试日志。

## 获授权后发布

确认最新源码和文档已正常快进推送，核对同一提交的 CI 结果。用 `python scripts/local_release.py publish --confirm-tag vX.Y.Z` 指定真实新版本。发布前会检查测试记录、远端 main 提交、正在执行的发布任务、上一版升级覆盖、标签和草稿。只给当前登录账号、同一提交及发布说明完全一致的草稿补传缺失附件，摘要不一致或已有正式版时停止。上传中断后先回读公开状态，仍为匹配草稿时再运行原命令。

发布后从公开页面核对正式版状态、标签提交、安装包实际下载和 SHA-256 文件。云端构建耗时可省去，下载历史样本、本地测试及实际上传仍需时间。
