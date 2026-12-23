# 开发指南

[架构与协议](../ARCHITECTURE.md) · [插件 API](../EXTENSIONS.md) · [依赖与分发](../DEPENDENCIES.md) · [贡献规则](../../CONTRIBUTING.md) · [AGENTS.md](../../AGENTS.md)

## 项目结构

| 路径 | 说明 |
| --- | --- |
| `desktop/` | C++20 控制器与 Qt/QML 界面 |
| `worker/formabox/` | 独立 Python 文件处理进程与工具注册表 |
| `worker/pyproject.toml` | Python 依赖及 CLI |
| `tests/` | 真实样本、自动化和安全回归 |
| `scripts/` | 开发构建、打包与验证 |
| `.github/workflows/` | CI、官网及 Windows 发布 |
| `docs/` | 使用手册、技术文档及维护证据 |

## Windows 源码构建

需要 Visual Studio 2022 C++ 工具链、CMake 3.21+、Qt 6.5+（同架构 MSVC 2022，含 Qt Quick 与 Quick Controls）、Python 3.11+、Go 1.26+（构建拾光引擎）。正式包使用 Python 3.13。在具备 CMake/MSVC 环境的 PowerShell：

```powershell
.\scripts\build-windows.ps1 -TestOnly
.\scripts\build-windows.ps1 -QtPrefix $env:QT_ROOT_DIR
.\Omnora.exe
```

FFmpeg、Tesseract（eng/chi_sim）可通过 PATH 探测。LibreOffice 可自动查找默认目录或使用 FORMABOX_SOFFICE 指定可执行文件绝对路径。FORMABOX_PYTHON 可指定 Python，构建脚本也支持 -Python、-Wheelhouse 和 -WithHeic。原 Python 模块名和环境变量保留以兼容既有脚本。

## 后端开发与测试

```bash
python -m pip install -e './worker[test]'
python -m formabox list
python -m formabox doctor
python -m formabox run --request request.json
python -m pytest -q -ra tests
python tests/smoke_tools.py
```

示例请求：

```json
{"tool":"image.compress","inputs":["C:/OmnoraExample/demo.png"],"output":"C:/OmnoraExample/Output","params":{"format":"jpg","quality":"85","target_kib":"100"}}
```

敏感参数通过 UTF-8 stdin（run --request -）传递，不要将密码写入请求文件或提交 Git。

旧 Python worker 的 steps 请求是线性传递前一步的全部输出，不支持桌面图工作流的分支和监听。桌面自动化及原生 CLI 的图工作流另见 [工作流说明](../WORKFLOWS.md)。

## 验收及维护

[当前版本证据](../maintenance/RELEASE-3.1.2.md) · [测试记录](../TESTING.md) · [当前进度](../maintenance/STATUS.md) · [下一步](../maintenance/NEXT.md) · [维护交接](../maintenance/HANDOFF.md)

Windows 实机验收与源码测试应分开记录。旧版完整构建说明可从[历史 README](https://github.com/astra-xr/Omnora/blob/b6d5601e6b4577eb185444ed0cba7b223dd082b9/README.md)追溯。

[本机打包与直接发布](../maintenance/LOCAL-RELEASE.md) · [拾光网络边界](../SECURITY.md)
