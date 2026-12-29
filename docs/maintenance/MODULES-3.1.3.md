# 万象 3.1.3 三模块集成验收

2026-12-28 · 本机 Windows 11 x64 · 已完成本地打包和启动核验，未发布。

## 入口与回退

- 日常启动器为 `D:\tool\FormaBox\Omnora.exe`。通过启动器运行安装自检和工作窗口自检，实际子进程为 `D:\tool\FormaBox\build\Omnora-3.1.3-Modules\Omnora.exe`。文件修改时间为 2026-12-28 16:56:26。进程文件、CMake Release 产物和下表的主程序 SHA-256 一致。
- 当前用户和公共桌面、开始菜单按快捷方式名称与目标检查，未发现万象快捷方式。未发现对应的系统安装登记。采用项目内并行安装，未创建快捷方式，也未更改系统安装。
- 如需回退，请先在独立窗口保存文件、停止分享或录制后退出，再关闭万象，直接打开 `build/Omnora-3.1.3/Omnora.exe`。已通过旧程序的安装自检。集成前的根启动器和修改前的源文件备份位于 `.dev/kit313/before/`。
- 3.1.2 旧目录与安装包仍在。自动审批拒绝了一次清理命令，因命令中有重复片段，无法可靠核对范围。它们未参与本次启动。
- 日常源码根目录没有 Git 元数据。独立发布仓库 `.dev/direct/repo` 的基线为 `58ed87de57f9718e31e328e3e68932d047cb622a`，分支为 `local/direct-release`，保持干净。未提交、推送、打标签、触发远端构建或更新 Release、Pages。

## 文件摘要

输入 ZIP 为 `Omnora-3.1.3-Integration-Kit.zip`。SHA-256 为 `aaa409009d2a0f9f5f2c30121e154f8acff2ca240025e207808d67c53a26cc78`。ZIP 完整性检查和包内 `verify.py` 均通过，共校验 218 个文件。运行程序由集成后的源码重编，因此与附件中独立版 EXE 的哈希不同。下表路径相对于项目根目录。

| 文件 | SHA-256 |
| --- | --- |
| `Omnora.exe` | `bcf72a7773992199089454ee9d3a8eabe54fa03ec06e6e7d60c817d08de8eed6` |
| `build/Omnora-3.1.3-Modules/Omnora.exe` | `f453c9b5288034ca8ad17b0e4479eb9dd12132ad0b71a594d7090e221822341e` |
| `build/Omnora-3.1.3-Modules/omnora-cli.exe` | `2317d1c693a282fcf18895a12ab4a250ee0a7cea4b475985c525aa4fdc0c82c3` |
| `build/Omnora-3.1.3-Modules/OmnoraNetworkMedia.exe` | `0bfa09f2f5c2fa9b67d45996f455d96c3ab9ba749cb347762cd3be4f3b9df1af` |
| `build/Omnora-3.1.3-Modules/modules/Feidu.exe` | `6185aaf82f6320ba396d85b46ea665e493ffb07de3fb14fe97292bc8e5e3ca1b` |
| `build/Omnora-3.1.3-Modules/modules/Lueying.exe` | `92d54d32a84a0606292c1c87b405d10cefca19845d28c5a0b843f909cab87c21` |
| `build/Omnora-3.1.3-Modules/modules/Zhaixing.exe` | `8dc7e67f3f16f18031bc0fef37480c34e392a843ce2c0841428399ef121fc918` |
| `build/Omnora-3.1.3-Modules-Setup/Omnora-3.1.3-Windows-x64-Full-Setup.exe` | `1aba73892f733306f452b7d04cf4160b4835474e30d4199b1496b945e6034442` |

## 主要修改

- `engines/workspaces/` 包含三个项目的 Go 源码和内嵌界面、测试、图标、版本资源以及离线依赖。共同的 `host` 管理回环服务、浏览器启动、经过校验的就绪事件、单实例和关闭。原始配对、录制、网页访问与项目文件边界仍由各模块控制。
- `desktop/workspaces.{h,cpp}` 注册入口、名称和关键词。使用安装目录下的固定文件，拒绝路径跳转。启动后只跟踪本次创建的进程，退出万象不强制结束独立窗口。工作台只显示连接状态，不写入虚假的成功任务。
- `desktop/qml/Main.qml`、`WorkWindowPage.qml`、`desktop/toolhelpsearch.cpp`、`worker/formabox/help/zh-CN/application.json` 接入导航、命令面板、玻璃界面、帮助说明及失败重试。窗口启动时继承明暗模式，自定义壁纸留在万象内。切换主题后需重新打开独立窗口才能采用新主题。
- `CMakeLists.txt`、`engines/workspaces/build.cmake`、`scripts/package-windows.ps1` 负责离线构建、安装并核验模块版本、哈希和许可。运行时只携带可执行程序及所需资源与声明。原有 NSIS 与本地安装路径共用暂存步骤。
- `desktop/main.cpp`、`desktop/desktopselftest_help.cpp`、`tests/` 增加实际窗口启动与重开、帮助覆盖、路径、异常退出、搜索、布局及浏览器测试。修正两处原有鼠标测试在布局完成前点击的问题，保留真实点击和原断言。

## 构建命令

在项目根目录运行。使用本机 Qt 6.8.3、Visual Studio 2022、Go 1.27.5、Node 24 和现有 Python 环境。开发工具与已缓存的依赖沿用本机配置。以下为实际命令的主要参数，安装和打包目标必须是未占用的独立目录。

```powershell
$w = (Resolve-Path .dev/kit313).Path
$d = (Resolve-Path .dev/direct).Path
$cfg = Get-Content "$d/paths.json" -Raw | ConvertFrom-Json
$env:PATH = "$($cfg.Go)/bin;$($cfg.Qt)/bin;$($cfg.CMake);$env:PATH"
$env:FORMABOX_PYTHON = (Resolve-Path .venv/Scripts/python.exe).Path
$env:FORMABOX_WORKER_DIR = (Resolve-Path worker).Path
cmake -S . -B "$w/cmake" -G "Visual Studio 17 2022" -A x64 "-DCMAKE_PREFIX_PATH=$($cfg.Qt)" "-DOMNORA_BUILD_TESTS:BOOL=ON" "-DOMNORA_LAUNCHER_DIR:STRING=build/Omnora-3.1.3-Modules"
cmake --build "$w/cmake" --config Release --parallel 6
cmake --build "$w/cmake" --config Release --target OmnoraFeidu OmnoraLueying OmnoraZhaixing --parallel 4
ctest --test-dir "$w/cmake" -C Release --output-on-failure
& "$($cfg.PowerShell)" -NoProfile -File scripts/package-windows.ps1 -BuildDirectory "$w/cmake" -Python "$d/venv/Scripts/python.exe" -LocalNative -QtPrefix "$($cfg.Qt)" -EngineBundleDirectory "$d/assets/engines" -OutputDirectory 'build/Omnora-3.1.3-Modules-Setup'
```

## 实测证据

以下日志均在 `.dev/kit313/`。验收先校验安装包，再用 `--quiet --side-by-side --directory` 部署至新目录。原附件解压路径已改名，运行时未使用附件目录。三个模块的 Windows 版本均为 0.9.0.0，宿主、命令行、启动器、卸载器和安装包保持 3.1.3。

| 检查 | 结果 |
| --- | --- |
| `scripts/build-windows.ps1 -TestOnly` | 首轮 2,125 通过、1 失败、26 跳过。更新原帮助路由测试的预期清单后全量 2,126 通过、0 失败、26 跳过。见 `backend-retest.log`。 |
| CTest | 首轮任务恢复用例未使用项目 Python。指定项目环境后 30/30 通过，包含中文空格路径、缺件、重复启动、异常退出、拾光和新引擎。见 `ctest-final.log`。 |
| Qt Quick | 原排序撤销和查看器单元格测试分别出现时序失败。等待布局完成后，100% 和 150% 缩放各 406 项通过，壁纸重启通过。见 `checked-1.log`、`checked-1.5.log`、`wallpaper.log`。 |
| 应用与帮助 | 安装、工作窗口、帮助、拾光、队列、复习工作流 6 项通过。帮助中心识别 184 篇工具说明、42 篇页面指南和 366 个可见参数。见 `verify.log`、`installed-help.err`。 |
| Go 和 Node | 引擎目录的 `go test -mod=vendor -buildvcs=false -count=1 -v ./...` 21 项通过，`go vet` 通过。模块 Node 测试分别为 7、13、16 项通过。万象 `node --test tests/*.mjs` 62 项通过。 |
| 工作窗口 | 开发版、安装后的程序和日常启动器分别执行 `--verify-workspaces`。三个模块均经万象入口打开、浏览器页面加载并完成本地认证、拒绝重复打开、退出、重开两轮。测试使用独立浏览器配置。 |
| 浏览器 | `python tests/workspace_browser_smoke.py build/Omnora-3.1.3-Modules/modules` 19 项检查通过。受控 Chrome、150% 缩放，合成数据，无真实屏幕或音频。只在该类独立测试中启用 LOCAL_TEST。见 `browser.log`。 |
| 既有引擎 | `omnora-cli.exe check-bundled-engines` 完成 FFmpeg 音频生成、Tesseract 中英文字库与文字识别、LibreOffice 转 PDF、Whisper 模型校验和一秒静音推理。见 `engines.json`。 |

### 分模块结果及未验证范围

- 飞渡通过回环双端配对、上传下载、拒绝未配对操作、传输偏移与续传、取消、只读与仅接收规则、内容去重、中文多级目录 ZIP 和 SHA-256 核对。未用真实手机扫码，未测跨设备网络、防火墙和大文件长时间续传。
- 掠影通过生成画面的截图、标注、长图顺序、批量遮挡像素核对、录制 WebM、选段、GIF 和批量帧导出。实际制造 Ctrl+Alt+S 冲突，确认返回 205 并释放测试按键。未采集真实桌面、麦克风或系统音频，未验收 Windows 系统 OCR、贴图和多显示器。
- 摘星通过本地 HTML、CSS 字段、RSS、离线 ZIP、跨页搜索、整理方案、项目恢复、CSV 和 Excel 导出。真实请求 example.org 时，系统将域名解析到 198.18.0.0/15 保留地址，模块按设计拒绝。公网正常直连尚未验证。
- 跳过项涉及 Windows 文件名与链接权限、POSIX、受许可样本、可选 HEIC、ffprobe 和 ONNX。Qt 报过剪贴板访问警告，没有验证跨应用复制。未验证语音识别准确率、逐项人工视觉效果、系统注册安装、NSIS 正式构建或跨版本升级。未改用户历史格式和更新源。
