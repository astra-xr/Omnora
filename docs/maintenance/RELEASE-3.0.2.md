# 万象 3.0.2 验收记录

## GitHub 发布验收

2026-12-10 发布 Windows x64 完整安装包，标签 `v3.0.2` 指向 `0347f68`。发布工作流完成 209 项后端回归，实测安装注册、开始菜单和桌面快捷方式、资源管理器「发送到」、启动、内置引擎和卸载。安装态逐工具实测 122 项通过、零失败，HEIC 导出因缺可选组件跳过。九组旧版升级与回滚全部通过，包含从 3.0.1 升级。常规 CI 通过。[正式发布](https://github.com/astra-xr/Omnora/releases/tag/v3.0.2) · [发布工作流](https://github.com/astra-xr/Omnora/actions/runs/48513325964) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/48513326145)

完整安装包的 SHA-256 为 `df5337c71d31acf71a33d3d5df069fffdaea896d94b02d74b670a47bc58dabf5`。公开安装包下载地址返回 HTTP 200，公开校验文件与 Release 的安装包摘要一致。Release 同时提供 FFmpeg 与 Tesseract 对应源码及 Whisper 模型。[安装包及校验文件](https://github.com/astra-xr/Omnora/releases/tag/v3.0.2)

初次运行期间发现升级脚本的版本白名单漏加 3.0.1。修正为校验版本号格式，并核对发布矩阵的九个版本后重新运行；最终发布来自修正后的提交。[初次运行](https://github.com/astra-xr/Omnora/actions/runs/48509165327)

GitHub Pages 独立部署通过。首次实测发现 GitHub 公开接口偶尔超过原等待时间。延长后使用 Chrome 在桌面 1440px 和手机 390px 复验首页、下载页和图片资源，两个宽度均从真实 API 识别到 v3.0.2 的完整安装包及 SHA-256 校验文件。官网仍提供指向最新 Release 的回退入口。[官网下载与安装](https://astra-xr.github.io/Omnora/download/) · [Pages 部署](https://github.com/astra-xr/Omnora/actions/runs/48510692503)

## Windows 本地验证

2026-12-08 的功能验证使用 Windows x64、MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。最终本地版本通过 `scripts/build-windows.ps1 -TestOnly` 的 209 项后端回归。用 CMake 构建 Release 并暂存，`--verify-install`、`--verify-runtime`、`--verify-ui`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins` 均返回 0。本地启动器的安装、运行和界面三项复验通过。CLI 返回 3.0.2。

2026-12-10 重新构建并启动发布候选。使用校验过的图像模型、语音模型和本机引擎，`python -m pytest -q -ra tests` 通过 209 项，`--verify-install`、`--verify-runtime` 和 `--verify-ui` 均返回 0。

## 资料库工作流预演

从资料库选择两种格式的中文名样本，打开已保存工作流并核对节点输入和分支。输入移走时拒绝提交，恢复并重新预演后成功生成 JPG 和 TXT，两份结果均可读回并按原产物身份入库。

## 载入所选资料库成员

从三个 PDF 中勾选两个并完成合并。核对勾选顺序、跨库切换、筛选变化、引用移动和产物内容改写。异常时保留当前工具输入。

## 资料库批量导入预演

核对同名文件、已有成员、批次重复及缺失文件。新成员在确认时写入，选中的产物在预演后失效时拒绝整批提交。恢复后再次导入可追溯原任务与输入。

## 资料库引用维护报告

对检查、预演和搬迁结果分别导出并读回 JSON。摘要省略路径、文件名与内部标识，详细模式保留中文路径及重名项的区别。

## 资料库整目录搬迁

实测带中文子目录的资料搬迁，核对相对路径、候选缺失、占用及内容不匹配。确认时复查产物，成功提交后跨库引用、标签与保存查询可继续使用。

## 资料库引用检查与修复

核对缺失文件、缺失目录、改写产物和重新关联，确认从资料库移出失效引用后原文件仍可用。访问拒绝分支尚需独立的 Windows ACL 样本。

## 任务结果归档与批量标签

批量选择实际生成的扫描 PDF，验证索引与报告不会混入。回读资料库的归档来源，扫描副本仍可跳到原 PDF 对应页。复验成员标签的批量增加和移除。

## 待现场验收

干净 Windows 上的普通用户安装升级、实机休眠与唤醒，以及约定的完整跨引擎「学习资料归档」流程仍待现场验收。[验收步骤](NEXT.md)
