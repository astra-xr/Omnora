# 万象（Omnora）

万象是一个免费、开源的 Windows 文件工具箱。可以在一个界面里做图片转换与压缩、PDF 合并与拆分、文本整理、批量文件处理，也可以把操作串成工作流。文件在本机处理，无需注册账号。

**万象 1.0.0 · Windows x64 完整版**。支持 64 位 Windows 10（1809 及以上）和 Windows 11。

1.0.0 保留 79 项工具，改进任务数据库迁移、长路径工作流、磁盘空间不足提示与安装事务恢复。Windows 完整包内置 OCR 使用独立的 AppContainer，提升图片文字识别和扫描 PDF OCR 的隔离。覆盖升级时沿用原安装目录，替换失败时恢复旧程序文件。

## 下载安装

1. 在 [v1.0.0 Release](https://github.com/astra-xr/Omnora/releases/tag/v1.0.0) 下载 [Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v1.0.0/Omnora-1.0.0-Windows-x64-Full-Setup.exe)。
2. 关闭正在运行的万象，再运行中文安装向导。升级时沿用当前安装目录，设置、预设和任务历史继续保存在原位置。安装日志位于 `%LOCALAPPDATA%\Omnora\installer.log`。
3. 安装完成后，从桌面或开始菜单打开「万象」。卸载入口在 Windows「设置 → 应用」。

**完整包内置 Qt、Python、FFmpeg 8.1.2、Tesseract 5.5.4（英文和简体中文语言包）、LibreOffice 26.8.3.1 和 whisper.cpp。** 装一次万象即可使用音视频转换、图片和扫描 PDF OCR、Word / Excel / PPT 转 PDF，无需单独安装或手动配置引擎。

安装包暂未签名，Windows SmartScreen 可能显示未知发布者。可使用 Release 的 `.sha256` 文件核对下载。对应源码附件供开发者查阅，日常使用下载完整安装包即可。

## 使用万象

首页默认显示 12 个常用工具。点「编辑常用」可以替换、排序或恢复默认。左栏按图片、PDF、视频、音频、文档与数据、文件与隐私分类。「全部工具」可浏览完整列表，搜索框始终查找所有工具。

拖入文件后，万象会推荐适用的操作和预设。任务中心和工作流可以收起，开始新任务或添加工作流步骤时会自动展开。

Windows 顶栏把万象标题、工具入口和窗口按钮放在一起。右上角可切换浅色、深色或跟随系统，顶栏和细边框会一起变色。拖动顶栏空白处可移动窗口，双击可最大化或还原，拖动窗口边缘或四角可缩放。主界面和弹窗按钮保留随鼠标移动的柔和反光。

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
