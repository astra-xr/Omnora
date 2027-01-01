# 实际测试记录

## 2027-01-02 · 3.1.6 正式发布

[Windows 正式包验收](maintenance/RELEASE-3.1.6.md) 完成安装冒烟、20 组升级和回滚。本机运行发布脚本测试 42 项通过。修正启动器构建路径后，根目录程序执行 `--verify-install` 返回 0。

## 2027-01-01 · 3.1.6 本地专项

[交付记录与实际结果](maintenance/LOCAL-3.1.6.md) · [隔离矩阵](maintenance/ISOLATION-MATRIX-3.1.6.md)

Windows 运行目录使用独立暂存路径。先跑 Python 的阅读器、事务故障、更新信任、Office 结构和解析器边界测试，再执行 CTest、Go、Node 及完整 Python 回归。安装包测试使用合成输入，历史包模拟与正式历史升级矩阵分开记录。

最终 Python 全量 2472 通过、26 跳过，用时 1187.55 秒。前一轮 170 条书签 API 警告在修正调用后没有复现。CTest 30/30，Node 63/63，Go 普通测试 123 通过、3 跳过，另有 1 个 IPC 模糊测试。安装态冒烟、桌面首轮失败及复测分开记录在[本机记录](maintenance/LOCAL-3.1.6.md)。仅在测试目录中用 `tests/check_browser_lifecycle.py` 启动拾光验证任务，退出码 2 表示测试进程树需要额外回收。本轮修复后返回 0。

- 随包解释器运行 `tests/check_packaged_pdf_reader.py` 和 `tests/check_packaged_pdf_transform.py`。前者校对导出、书签、批注、页面顺序和源文件，后者核对合并、选页、拆分、分组、压缩与提取文本。
- `tests/test_local_hardening.py` 注入暂存、写入、刷新、核验、改名和归属变化。加解密同时核对认证失败时临时文件的内容。
- `scripts/runtime_sbom.py` 的 `--go` 与 `--source` 用于核对编译模块与源依赖。生成后使用相同参数及 `--check` 离线复读。原生旁装使用 `scripts/check_native_payload.py` 比较安装包、安装目录和 SBOM。
- 运行 `tests/measure_packaged_ocr.py` 比较不同字体、低对比、倾斜与混合语言。保留原图、候选结果、字符编辑距离和耗时。
- 运行 `tests/measure_packaged_merge.py` 分段计时。自行创建两份合成 PDF，通过已安装命令行依次发起预检和正式任务，核对产物文件头与原件。两阶段合计超过 20 秒时返回 2。再使用同版 `Omnora.exe --verify-runtime` 验收实际窗口和资料库交接。

最后旁装包的 185 项冒烟为 183 通过、2 项受阻、0 失败。合并计时为 15.378 秒，恢复和桌面综合回归均返回 0。4 项需专用测试桌面的剪贴板交互跳过。原始记录为 `.dev/p316/smoke4.json`、`serial4.log`、`serial4-recovery.stderr` 和 `serial4-runtime.stderr`。

## 2026-12-31 · 3.1.5 正式安装包

[首次 CI](https://github.com/astra-xr/Omnora/actions/runs/52943928002) 的桌面开发目录缺少隔离解析依赖的 Python 运行库。单独修正 CI 准备步骤并增加随包 PDF 阅读器对照后，[4 项检查全部通过](https://github.com/astra-xr/Omnora/actions/runs/52945683059)。该改动只涉及 CI，正式安装包仍来自提交 [cf9f4cd](https://github.com/astra-xr/Omnora/commit/cf9f4cd69fdc2eae53eef9ff2431496c236a2cbc)。

Windows 发布构建的后端回归 2353 通过、10 跳过、0 失败，CTest 30/30 通过。跳过项涉及 Windows 文件名、文件系统差异、符号链接权限、未配置的 iPhone HEIC 和富士样本，以及个别测试所需的 pillow-heif、FFmpeg/ffprobe 或 ONNX 环境。详见[构建日志](https://github.com/astra-xr/Omnora/actions/runs/52943927964/job/163916730279)。

[原工作流](https://github.com/astra-xr/Omnora/actions/runs/52943927964)的构建、全新安装、19 组升级回滚均通过。发布步骤因 HTTP 403 失败，手动为已验证的提交创建标签后重试又被已有标签保护拦截。[独立发布任务](https://github.com/astra-xr/Omnora/actions/runs/52954249665) 核对原始提交、标签、安装包哈希及验收结果后，把原附件上传到维护者创建的草稿，维护者账号核对 6 项附件后发布，随后复核了公开的校验文件。安装后工具检查 183 项通过、0 项失败、2 项受阻。HEIC 导出需要 pillow-heif 与 HEVC 编码器，ONNX 分轨需要兼容模型和运行时。[正式验收](maintenance/RELEASE-3.1.5.md)

## 2026-12-31 · 3.1.5 本地第二批 · PDF 阅读器

Windows x64，沿用[本机工具链与构建目录](maintenance/LOCAL-3.1.5.md)。未联网发布。不同批次和不同筛选的用例有重叠，数字不累加。

- 离线 `scripts/build-windows.ps1 -TestOnly` 先筛选 `pdfreader or pdf_reader or pdf_reading or pdf_preview_isolation`，61 通过、1 跳过、2267 未选。新隔离测试首次单跑 32 通过。扩大范围后 261 通过、2 跳过，补充重复编辑与预检返回页数不符测试后，最终 **263 通过、0 失败、2 跳过、2098 未选**。Windows 文件名限制与符号链接权限各跳过 1 项。见 `.dev/p315/reader-regression-final.log`。沿用的虚拟环境仍有旧的 pip 版本摘要。
- Qt 6.8.3、MSVC 2022 增量编译两次，后一次包含首屏合并、QML 和预览服务。主机 VMware 路径提示仍存在。CTest 30/30 通过，日志 `.dev/p315/ctest-reader.log`。4 个 Node 阅读器脚本分别通过，覆盖页码标签、恢复、请求身份和视图。
- 随包脚本用 5 页真实 PDF 对照 PDFium 直读，禁止外层调用 PDFium 打开文档。测试 4 种旋转、跨页顺序与重复页、中文及 emoji 便签、矩形框、目录、罗马页码、范围搜索坐标、文字、批注预检、笔记内容不传入解析器、切换源文件、旧版本拒绝、损坏与加密输入、启动后取消和临时目录回收。解析器权限探针通过，验证 AppContainer、无关文件拒读、运行文件只读及回环网络拒绝。强退模拟确认启动器和子进程退出，未验证断电或强退后的所有磁盘副本回收。
- 两次实际启动桌面 `--verify-pdf-reader`，合并首屏前后均退出 0。覆盖换页、参考页缓存淘汰、错误预览保留旧图、续读与源文件变化、页码标签、恢复、批注、搜索、笔记、选页和复习包导出以及关联项目。每轮跳过 4 项专用测试桌面剪贴板检查，`missing-preview.png` 为故意缺失的负面样本。合并版日志为 `.dev/p315/pdf-reader-merged.stderr`。最终两项预检校验和批注字符串长度防护在桌面阅读器专项后同步，由源码回归和随包脚本覆盖。本批未重跑整个 `--verify-runtime`。

- 合并首屏与分开请求各做两次同页对照，PNG 字节一致。合并为 3.89、4.10 秒，分开为 7.57、9.19 秒。未缓存的后续页仍需单独启动隔离进程。数字只对应本机合成样本的 worker 调用，未计入桌面首次启动。最后一轮随包脚本 13 组通过，日志 `.dev/p315/reader-final.log`。最终目录运行 `--verify-pdf-workbench` 和 `--verify-install` 均退出 0，覆盖扫描报告回跳、源文件变更保护及「关于」页版本。未运行安装器。

在仓库根目录使用下列筛选复测。随包测试前按下方「随包自检命令」清除外部 Python 和引擎路径，避免混用源码与开发目录。

```powershell
$app = (Resolve-Path build/Omnora-3.1.5-dev).Path
$env:PIP_NO_INDEX = '1'
$env:PIP_NO_BUILD_ISOLATION = 'false'
$env:PYTEST_ADDOPTS = '-k "pdf_reader or pdfreader or pdf_reading or pdf_preview_isolation or pdf_render_isolation or pdf_export_preflight or pdf_match_pages or pdf_review_bundle or pdf_search or pdf_page_text or pdf_split_spread or pdf_page_labels or document_viewer or test_studio or test_feature_tools" --tb=short'
./scripts/build-windows.ps1 -TestOnly
foreach ($test in Get-ChildItem tests -Filter 'test_pdf_reader*.mjs') { & node $test.FullName }
ctest --test-dir .dev/p315/release -C Release --output-on-failure --no-tests=error
./scripts/test-windows-ocr-sandbox.ps1 -Sandbox "$app/OmnoraOcrSandbox.exe" -Parser
& "$app/python/python.exe" -B -X utf8 tests/check_broker_owner.py "$app/OmnoraOcrSandbox.exe"
& "$app/python/python.exe" -B -X utf8 tests/check_packaged_pdf_reader.py
```

## 2026-12-31 · 3.1.5 本地开发版

环境与命令详见[本机记录](maintenance/LOCAL-3.1.5.md)。本节各轮用例有重叠，数字不累加。

- `scripts/build-windows.ps1 -TestOnly` 采用已有依赖和离线筛选。初始基线 71 通过。扩展回归首次 641 通过、3 跳过、1 失败，另一次定向测试复现同一失败。重复页模块提前绑定隔离启动函数，测试替换未生效。改为通过模块调用统一入口并复测，保留父进程不得打开 PDF 的断言。
- 最终筛选 **654 通过、0 失败、3 跳过、1670 未选**。跳过项为缺少 pillow-heif、Windows 不支持的文件名、当前系统的符号链接权限。日志 `.dev/p315/recheck.log`。既有 `.venv` 有多版包元数据，pip 的安装摘要仍显示 3.1.3。以实际导入的源码、随包 worker、可执行文件与四处版本定义核对版本。未清理原环境。
- Windows 随包预览首轮 9 组通过，补充两组后重跑 **11 组全部通过**，见 `.dev/p315/preview-final.log`。65 页缩略图跨两批逐像素一致，核对混排、透明图 EXIF 方向、剩余容量、拒绝多帧 TIFF、装订镜像、非默认纸张单位与裁切旋转、扫描质量分页、重复页跨批分组、方向估计的前 20 页渲染上限、启动后取消和回收。JPEG、PNG、WebP、BMP、TIFF、AVIF、ICO 各一份插页与原处理结果逐像素一致。
- 第 65 页遇到已有 `0064.png`，保留原文件并撤回前 64 页缩略图。65 页后追加损坏 PNG，撤回两批缩略图并核对原件。另加两项源码用例，在取消前移走缩略图，检查不会删除移出的文件或后来放入的同名文件。单跑预览隔离用例 26 通过，新增两项未计入前面的 654 项。
- PDF 转 PNG 随包脚本 7 组通过，含 65 张逐像素对照、长路径和混合批次。解析器探针确认 AppContainer、无关文件拒读、运行目录只读及回环网络拒绝。强退测试确认启动器和子进程退出，未保证强退时所有磁盘副本均回收。以上导出及探针在图片插页接入前执行。
- `ctest --test-dir .dev/p315/release -C Release --output-on-failure --no-tests=error` 通过 30/30，含 Go 引擎及 Qt 逻辑。初次构建因切换到并行编译而主动中止单线程 CL，记录 MSB6006。启用四路编译后重新构建。主机仍有 VMware 路径提示，未改系统配置。没有执行 GitHub Actions、正式打包或真实升级回滚。
- 增量重编 `previewservice.cpp` 与 `desktopselftest_ui.cpp`，执行 CMake install 到本地开发目录。桌面 EXE、CLI、隔离启动器的 Windows 资源与 `omnora-cli.exe --version` 均为 3.1.5。源码与开发目录的 150 个 worker 文件逐字节一致。离线校验四处版本定义、19 个升级基线、更新的维护文档相对链接和 `scripts/build_tool_docs.py --check`。根目录启动器未变。
- 开发版实际启动 `--verify-install` 和 `--verify-help` 均退出 0。「关于」页版本及历史初始化通过，帮助覆盖 185 项工具、369 个可见参数和 42 篇页面指南。此次未运行安装器。
- `--verify-ui` 使用软件渲染，缩放参数 1.5，实际设备比例 2.25，退出 0。覆盖分类、拖放、转换、历史、收藏、工作流和设置。Qt 记录剪贴板不可用警告。专用桌面条件未满足，界面自检跳过 1 项剪贴板验证，运行时自检跳过 4 项。未提供签名插件样本，跳过其生命周期检查。
- 首次 `--verify-runtime` 在工作流审批检查退出 3，扫描质量任务仍在运行。将该项自检等待从 8 秒改为 30 秒，保留报告和源文件校验。重编桌面程序后，新增的 `--verify-pdf-workbench` 和 `--verify-install` 均退出 0。复测含插页、旋转、导出、压缩预览、取消、样本清理、审批恢复、报告比较、页码回跳以及源文件变动后拒绝回跳。日志见 `.dev/p315/pdf-workbench.stderr`。

```powershell
# 根目录新建的测试终端，沿用本机可用的 FFmpeg、Tesseract 及 Python
$app = (Resolve-Path build/Omnora-3.1.5-dev).Path
$env:PYTHONPATH = (Resolve-Path worker).Path
$env:PATH = "$app/engines/ffmpeg;$app/engines/tesseract;$env:PATH"
$env:PIP_NO_INDEX = '1'
$env:PIP_NO_BUILD_ISOLATION = 'false'
$env:PYTEST_ADDOPTS = '-k "pdf or workbench or preflight or check_local_draft or local_release or windows_release or independent_batch or workflow_graph or office_isolation" --tb=short'
./scripts/build-windows.ps1 -TestOnly
Remove-Item Env:PYTEST_ADDOPTS
& ./.dev/direct/venv/Scripts/python.exe -B -m pytest tests/test_pdf_preview_isolation.py --tb=short -q -p no:cacheprovider
& "$app/python/python.exe" -B -X utf8 tests/check_packaged_pdf_preview.py
& "$app/python/python.exe" -B -X utf8 tests/check_packaged_pdf_render.py
./scripts/test-windows-ocr-sandbox.ps1 -Sandbox "$app/OmnoraOcrSandbox.exe" -Parser
& "$app/python/python.exe" -B -X utf8 tests/check_broker_owner.py "$app/OmnoraOcrSandbox.exe"
```

- 最终桌面程序重跑完整 `--verify-runtime`，退出 0。先前失败的任务比较、扫描页回跳及审批恢复均通过，任务历史、工作流编辑、文件夹触发与定时触发通过。剪贴板和签名插件跳过项同上。阅读器日志中的 `missing-preview.png` 来自刻意缺失的对照页，切换失败后保留原图的检查通过。首轮和最终日志分别为 `.dev/p315/runtime.stderr` 与 `.dev/p315/runtime-final.stderr`。

### 中文 OCR 对照

用随包 `image.ocr` 处理白底黑字的微软雅黑合成图片。16、32、64、96 像素各测单行中文、中英数字混排和双行中文。去掉空白后按字符编辑距离计错，保留大小写。脚本核对每份原图未变，输出差异供检查。退出 0 只代表测量完成。日志见 `.dev/p315/ocr-compare.log`。

| 处理方式 | 样本完全一致 | 编辑距离合计 / 原文字符数 |
| --- | --- | --- |
| 原图，`chi_sim+eng` | 11/12 | 11/132 |
| 原图，`chi_sim` | 11/12 | 1/132 |
| 只取 64 和 96 像素图片，等比缩至约 32 像素，`chi_sim+eng` | 5/6 | 1/66 |

64 像素「万象本地文字识别测试」在默认语言下两次均得到 `ARANFIRBMin`，纯中文语言把「象」识别为「稼」。缩图后这行正确，但混排的「扫描文件」变成「扫擅文件」。这批样本不代表真实扫描件，不据此统一缩图或切换语言。

### 随包自检命令

下列命令用于独立的本地测试终端。随包 Python 和桌面程序使用开发目录内的引擎。模型目录沿用本机已有测试数据。各项自检单独运行并留存退出码。

```powershell
$app = (Resolve-Path build/Omnora-3.1.5-dev).Path
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:FORMABOX_MODEL_DIR = "$PWD/.dev/p314/models"
$env:QT_FORCE_STDERR_LOGGING = '1'
$env:QT_QPA_PLATFORM = 'windows'
$env:QT_QUICK_BACKEND = 'software'
$env:PATH = "$app;$env:SystemRoot/system32;$env:SystemRoot"
foreach ($key in 'FORMABOX_FFMPEG','FORMABOX_TESSERACT','FORMABOX_WHISPER','FORMABOX_SOFFICE',
                 'PYTHONHOME','PYTHONPATH','FORMABOX_PYTHON','FORMABOX_WORKER_DIR','TESSDATA_PREFIX',
                 'QML2_IMPORT_PATH','QT_PLUGIN_PATH','QML_IMPORT_PATH') {
    [Environment]::SetEnvironmentVariable($key, $null, 'Process')
}
& "$app/python/python.exe" -B -X utf8 tests/measure_packaged_ocr.py
foreach ($name in 'install','help','ui','pdf-reader','pdf-workbench','runtime') {
    $env:QT_SCALE_FACTOR = if ($name -eq 'ui') { '1.5' } else { '1' }
    $p = Start-Process "$app/Omnora.exe" -ArgumentList "--verify-$name" -WorkingDirectory $app `
        -PassThru -WindowStyle Hidden -Wait -RedirectStandardError "$PWD/.dev/p315/$name-retest.stderr"
    Write-Output "$name exit $($p.ExitCode)"
}
```

## 2026-12-31 · 3.1.4 发布后本地 PDF 转 PNG

Windows x64。源码与 `build/Omnora-3.1.4-dev` 本地开发目录，沿用已编译的 Windows 隔离启动器和 Qt 桌面程序。仅改 worker、测试和说明，未重新编译 C++、制作安装器或变更 GitHub。各轮用例有重合，结果不相加。

- 初次随包启动缺 `pypdfium2_cfg`，修正运行文件清单后通过。小样本选页 `2,1,2`，交错测量单份 PDF 的隔离导出。逐文件暂存标准库两次为 4.17、4.12 秒，改成临时无压缩 ZIP 后为 3.37、3.34 秒。仅供本机比较，不包括额外的提交前预检。
- 离线 `scripts/build-windows.ps1 -TestOnly` 指定下列筛选，566 通过、17 跳过、0 失败，另有 1719 项未选择。该轮在新增单份 10000 张限制前启动。旧 `.venv` 同时保留多版安装元数据，pip 最后显示 3.1.3，已核对实际导入路径为当前源码、版本 3.1.4。首轮窄筛选退出时另有 pyreadline3 句柄警告。补齐 PATH 后，音视频和英文 OCR 的 14 项跳过用例全部通过。余下 pillow-heif、Windows 不允许的文件名、符号链接权限 3 项未验。
- 最终 Python 3.13.17 定向回归 **251 通过、0 失败、0 跳过**，含 22 项新测试。覆盖取整后的像素上限、重复页数上限、页序、断批、伪造回复、截断或多余字节、缺组件、取消和模拟空间不足。工具目录校验返回 0，已启动桌面 `--verify-help`，退出 0。
- Windows 随包 PDF 脚本 6 组通过。中文文件名、损坏、加密、页码越界、超大页面中止、真实启动后的取消与清理均已验证。跨两批 65 张 PNG 按顺序对照原渲染逐像素一致，含彩色、旋转、重复页。Office 脚本 5 组均通过。开发目录的独立测试副本另跑解析器权限探针及强退模拟，确认 AppContainer 身份、私有文件拒读、运行目录只读、回环网络拒绝及启动器与子进程退出。强退时磁盘清理、真实满盘、长文档、多机性能和新版安装态仍待验收。

- 另补 `check_long_path()`。首次 316 字符输入预检和混合导出成功，测试夹具清理时报 WinError 145。核对后清理了本次样本目录。夹具改用 Windows 扩展路径创建和回收，传给工具的仍是普通路径。单独复测 353 字符中文路径通过，首份损坏、第二份成功，核对彩色像素和两份原件，确认临时目录已回收。随包 PDF 脚本现有 7 组。
- 对开发目录执行 `scripts/runtime_sbom.py` 生成清单，再以 `--check` 重算，均返回 `3.1.4 23340 0c61a536029aa980305e6ecac9af9e54f737da5159b9f246968657d42d185f43`。对照前一份清单，只有 6 个 Python 文件和 1 个帮助文件变化。清单为 `build/Omnora-3.1.4-dev.cdx.json`，只适用于本地开发目录。

在项目根目录使用独立临时目录，命令如下。用例筛选仅用于本轮回归。

```powershell
$app = (Resolve-Path build/Omnora-3.1.4-dev).Path
$py = '.dev/direct/venv/Scripts/python.exe'
$env:PYTHONPATH = (Resolve-Path worker).Path
$env:FORMABOX_FFMPEG = "$app/engines/ffmpeg/ffmpeg.exe"
$env:FORMABOX_TESSERACT = "$app/engines/tesseract/tesseract.exe"
$env:PIP_NO_INDEX = '1'
$env:PIP_NO_BUILD_ISOLATION = 'false'
$env:PYTEST_ADDOPTS = '-k "pdf or preflight or office_isolation or workflow_graph or independent_batch" --tb=short'
./scripts/build-windows.ps1 -TestOnly
Remove-Item Env:PYTEST_ADDOPTS
& $py -B -m pytest -q -ra tests/test_pdf_render_isolation.py tests/test_tool_preflight.py tests/test_office_isolation.py tests/test_worker.py::test_pdf tests/test_workflow_graph.py --tb=short -p no:cacheprovider
$env:PATH = "$app/engines/ffmpeg;$app/engines/tesseract;$env:PATH"
& $py -B -m pytest -q -ra tests/test_independent_batch_formats.py tests/test_pdf_reader_ocr_copy.py -k 'video or audio or real_scan' --tb=short -p no:cacheprovider
& $py scripts/build_tool_docs.py --check
& "$app/python/python.exe" -B -X utf8 tests/check_packaged_pdf_render.py
& "$app/python/python.exe" -B -X utf8 tests/check_packaged_office.py
$qa = (Resolve-Path .dev/p314/pdf-dev).Path
./scripts/test-windows-ocr-sandbox.ps1 -Sandbox "$qa/OmnoraOcrSandbox.exe" -Parser
& "$qa/python/python.exe" -B -X utf8 tests/check_broker_owner.py "$qa/OmnoraOcrSandbox.exe"
```

## 3.1.4 正式安装包

- 发布前补测 Windows 标准账户的短路径。临时根目录和解释器改为核对文件身份，避免同一文件的两种路径写法被误判。
- GitHub Windows 安装态测试发现 Python 启动时的路径提示与解析器回复混流。分离标准输出和标准错误后，回归测试确认提示不影响真实检查结果。打包依赖检查也允许缺少可选的 ONNX 运行库。
- 正式候选的编译、全新安装、工具冒烟及 18 组历史升级与回滚均通过，附件与验收候选的 SHA-256 一致。工具冒烟 183 通过、0 失败，HEIC 导出和 ONNX 分轨因可选组件缺失受阻。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/52797167998) · [正式验收](maintenance/RELEASE-3.1.4.md)

## 2026-12-30 · 3.1.4 第四至六批

本机 Windows x64，沿用[本地构建环境](maintenance/LOCAL-3.1.4.md)。开发目录与 3.1.3 分开。随包测试只在子进程移除外置引擎路径，防止误用电脑上的其他 LibreOffice。源码回归和随包测试分别计数。

### 本批最终结果

- 源码测试按路径排序分四组，使用 123 个 `test_*.py`。各组通过／跳过分别为 443／4、490／8、837／7、484／7，合计 **2,254 通过、26 跳过、0 失败**。每组以 `.dev/direct/venv/Scripts/python.exe -m pytest -q -ra --tb=short -p no:cacheprovider` 加完整测试文件名运行，独立临时目录，日志与清单为 `.dev/p314/eight-*.log`、`suite8-*.txt`。跳过涉及 Windows 链接权限和不支持的文件名、POSIX FIFO、缺少外部样本、HEIC、ffprobe 和 ONNX 等。此前的 122 文件回归 2,248 通过、26 跳过，两轮不相加。
- 采用 `& "$app/python/python.exe" -u -X utf8 tests/smoke_tools.py --report .dev/p314/smoke7.json --scratch .dev/p314/temp` 实跑 **185 项，183 通过、2 受阻、0 失败**。退出码 2，HEIC 导出缺 pillow-heif 与可用的 HEVC 编码器，ONNX 分轨缺运行时及兼容模型。EPUB 转 PDF 和新增 Office 脱敏均通过。此轮在最终的启动器生命周期变更前运行，未把它算作该变更后的全量复验。
- 最终启动器重新编译后，四组权限探针通过。部署后强退回收、`tests/check_packaged_office.py` 五项、`omnora-cli.exe check-bundled-engines` 四项都通过，日志含 `pack8.log`、`engines8.log`。Whisper 只核对本地模型和 1 秒静音推理。没有验证识别率。
- 离线清单测试 6 项已计入全量。初次发布清单时本机受限环境拒绝硬链接，Windows 改用遇重名失败的同卷改名。执行 `python scripts/runtime_sbom.py build/Omnora-3.1.4-dev build/Omnora-3.1.4-dev.cdx.json`，再追加 `--check`，均返回 0。23 个 Python 包、23,315 个文件。两次 SHA-256 都为 `e898124b0ba605ce8b32bbbf889c4216bee7b453bf62a070fbd507789ed5e8e3`。核对相对路径及隔离启动器摘要。未安装 jsonschema，未按官方 Schema 另跑结构校验。

### 实现中的失败与修正

- 隔离运行 soffice.bin 超时。换用随包 LibreOfficeKit 后 DOCX、RTF 通过，XLSX 和 ODP 仍超时。改用 UNO 并将文档加载、另存、关闭放到应用事件线程。随包 Python 解析器最初无法访问临时目录的上级目录，改为父进程检查原件，隔离进程只校验固定的只读副本、链接与句柄。
- 用开发版 worker 路径运行下列 17 项，全部通过，耗时 190.35 秒。含中文及公式 XLSX ↔ ODS、中文 ODP ↔ PPTX、RTF、DOCX、隐私统计、修订、隐藏内容、备注、附件、路径穿越、非法 XML 和无效回复。另用生成的 PPTX 实测正文提取，保留一页中文。
- 首轮 185 工具样本中，EPUB 转 PDF 和新脱敏工具失败，181 通过、2 项受阻。第二轮 182 通过，EPUB 经内部 HTML 导出超时，2 项受阻。直接复测 Markdown 时 PDF 写出后进程在退出阶段阻塞，单独结束文档已成功关闭的 HTML 转换子进程后，独立解析器复核 PDF 和正文通过。旧测试强退后残留的进程也已清理。引入 worker 生命周期监测后，强退测试确认启动器和受限进程均退出。进程退出不保证强退时清除所有磁盘副本。
- 使用 `cmake --build .dev/p314/release --config Release --parallel 5` 和 `ctest --test-dir .dev/p314/release -C Release --output-on-failure --no-tests=error`，30/30 通过，含队列原有 1,364 个组合、内存与临时盘边界。最后更新启动器后独立重建 `--target OmnoraOcrSandbox`，用下列脚本验证。没有把早期 CTest 等同于最后的进程强退测试。
- 实际启动 `Omnora.exe --verify-queue`、`--verify-recovery`、`--verify-install`、`--verify-review-workflow` 和 `--verify-help`，全部退出 0。自检显示 3.1.4、185 项工具、369 个可见参数、42 篇页面指南。审阅自检有系统剪贴板不可用警告。安装自检仅检查本机开发目录。
- `scripts/build_tool_docs.py --check` 通过，部署 worker 和源码比对 146 个文件相同，核对维护文档相对链接无缺失。打包脚本仅做 PowerShell 语法和本机 UNO 必需文件检查，未实际制作安装器。

```powershell
$qa = '.dev/p314'
$app = (Resolve-Path 'build/Omnora-3.1.4-dev').Path
$py = '.dev/direct/venv/Scripts/python.exe'
$env:PYTHONPATH = "$app/worker"
$env:FORMABOX_SOFFICE = $null
& $py -m pytest -v -ra --tb=short -p no:cacheprovider `
  tests/test_office_staging.py::test_real_spreadsheet_roundtrip_keeps_unicode_and_formula `
  tests/test_office_staging.py::test_real_presentation_roundtrip_keeps_slide_text `
  tests/test_worker.py::test_office_rtf tests/test_worker.py::test_office_docx tests/test_office_copy.py
$env:PYTHONPATH = $null
$broker = "$app/OmnoraOcrSandbox.exe"
& scripts/test-windows-ocr-sandbox.ps1 -Sandbox $broker -Office
& scripts/test-windows-ocr-sandbox.ps1 -Sandbox $broker -Parser
& scripts/test-windows-ocr-sandbox.ps1 -Sandbox $broker -Media
& scripts/test-windows-ocr-sandbox.ps1 -Sandbox $broker
& "$app/python/python.exe" -X utf8 tests/check_packaged_office.py
& "$app/python/python.exe" -B -X utf8 tests/check_broker_owner.py $broker
& "$app/omnora-cli.exe" check-bundled-engines
```

上述随包样本使用项目内临时目录、离线音频和模型，具体参数见第一、二批。Office 独立脚本实测表格往返、正文提取、Markdown 转 PDF 后核对正文、拒绝损坏 PDF、启动转换后取消并回收目录和保留原件。四类探针均确认 AppContainer 令牌、拒读无关文件、运行目录只读、回环连接被拒。未在实体小容量磁盘上写满空间。

## 2026-12-30 · 3.1.4 本地第三批

在[同一 Windows 构建环境](maintenance/LOCAL-3.1.4.md)验证更新检查和交付恢复。未使用真实发布密钥或访问线上更新服务。

- 初次离线签名测试的模拟响应缺少 HTTP 多值头接口，修正测试响应后，更新与回执专项 162 通过、5 跳过。临时签名样本覆盖错误密钥、摘要或版本被改动、缺失清单、重复字段、缓存复用和传输时过期。测试用的密钥未写入应用。
- 按前一批的四组命令复跑全部 120 个 Python 测试文件，清单与日志在本机 `.dev/p314/suite3-*.txt`、`three-*.log`。分别通过 377、543、601、701 项，分别跳过 6、7、10、3 项。合计 **2,222 通过、26 跳过、0 失败**。之后增加的 3 项摘要预算边界测试均通过。
- 首次 CTest 30/30 通过，但实际应用 `--verify-queue` 和 `--verify-recovery` 分别退出 7 和 15。独立复跑仍失败。旧图回执有 SHA-256 而没有修改时间，桌面误判为无效。修正兼容逻辑，区分目录和文件摘要，新增旧回执及同大小改动用例。一次增量构建因测试局部变量重名失败，改名后编译通过。
- 修复后运行 `cmake --build .dev/p314/release --config Release --parallel 5` 和 `ctest --test-dir .dev/p314/release -C Release --output-on-failure --no-tests=error`，**30/30 通过**。用 `cmake --install` 暂存后同步开发目录。最终实机启动 `--verify-queue`、`--verify-recovery`、`--verify-install` 和 `--verify-review-workflow`，全部退出 0。旧审批重开、错误和重复凭据拒绝、同一任务重试及独占顺序均通过。本轮先前运行的 `--verify-ui` 退出 0，仍有剪贴板警告。
- 修复后另外执行下列回归，**208 通过、4 项链接权限跳过、0 失败**。此结果与全量测试有重叠，不累加。最终核对部署目录 worker 内容、三个 EXE 摘要及维护文档相对链接。184 工具完整样本结果来自第二批，第三批未重跑所有工具。

```powershell
& .dev/direct/venv/Scripts/python.exe -m pytest -q -ra --tb=short -p no:cacheprovider `
  tests/test_workflow_graph.py tests/test_workflow_preflight.py tests/test_stability.py `
  tests/test_independent_batch.py tests/test_update_check.py tests/test_update_signature.py `
  tests/test_update_download.py tests/test_worker.py::test_cli_output_commit_receipt_and_duplicate `
  tests/test_worker.py::test_output_receipt_does_not_publish_before_rename
```

## 2026-12-29 · 3.1.4 本地开发版第一、二批

[构建环境、真实样本、命令与限制](maintenance/LOCAL-3.1.4.md)。本机 Windows x64，未运行 GitHub Actions。工作区接手时在旧基线执行 `scripts/build-windows.ps1 -TestOnly`，2,117 通过、67 跳过、3 个 junction 用例失败。改为本机普通账户复测该 3 项通过。开发版使用本机已有依赖分批运行以下命令。

- CMake Release 编译、启动完成。运行 `ctest --test-dir .dev/p314/release -C Release --output-on-failure --no-tests=error`，30/30 通过。桌面 10 个自检入口退出 0，剪贴板断言和签名插件样本另有跳过，见分批记录。
- 初次 `python -m pytest -q -ra --tb=short tests`，2,153 通过、26 跳过，8 项因本地发行说明仍为旧版本而报错。对齐版本后专项 129 通过、1 跳过。后续全量 2,185 通过、26 跳过、1 失败。旧工作流用例要求保存自定义遮盖词，会把原词写入恢复计划。拆分为手动遮盖、禁止生成含词表的检查点、按号码规则人工批准与恢复，专项 56 项全部通过。
- 第二批按完整路径排序，将全部 119 个 `test_*.py` 按索引除以 4 的余数分组，每组独立临时目录。用 `.dev/direct/venv/Scripts/python.exe -m pytest -q -ra --tb=short -p no:cacheprovider` 加各组实际文件名运行。分别通过 342、584、698、581 项，跳过 7、6、10、3 项。合计 **2,205 通过、26 跳过、0 失败**。17 项缺链接权限，4 项为文件系统或平台差异，2 项缺指定外部样本，3 项缺 pillow-heif、ONNX 或 FFmpeg/ffprobe 组合。各组清单和日志在本机 `.dev/p314/tests-*.txt` 和 `batch-*.log`。
- 三轮 `tests/smoke_tools.py` 实跑均为 182 通过、2 阻塞、0 失败，退出码 2。HEIC 缺 pillow-heif 与可用 HEVC 编码器，ONNX 分轨需要额外运行库及可信模型。最终报告为 `.dev/p314/smoke-batch2.json`。未把阻塞算作实测成功。

## 2026-12-29 · 官网单指触摸动效

运行 `node --check site/liquid.js`、`git diff --check`。在 Windows 上用 Playwright 驱动独立 Chrome，使用 `Input.dispatchTouchEvent` 在 390 × 844 和 360 × 560 的移动视口复验。初次固定延时抽样遇到浏览器合并移动事件，改为按渲染帧读取并验证实际触点，滑动期间降低背景绘制频率。首页、下载页滚动和反向滑动正常，浏览器接管滚动后仍能跟随。弹窗内可独立滚动，菜单和模块可点按。双指缩放从 1 倍放大到 5 倍，光效让出多指手势。触摸中断、松手消退、暂停偏好、系统减少动态效果和桌面鼠标回归均通过。

在本机截获测试下载请求，确认从下载按钮纵向滑动不会激活链接，点按安装包和 SHA-256 链接各只发出一次对应请求。未做真机、其他浏览器或耗电测试。

## 2026-12-29 · 官网鼠标跟随

执行 `node --check site/liquid.js` 和 `git diff --check`。使用 Playwright 驱动独立 Chrome，检查指针与光效层中心对齐、快速移动、点击扩散、四种模块色、弹窗、页脚和下载页跟随。监测 Canvas 绘制时确认静止后停绘、暂停开关与系统减少动态效果生效，模拟触摸事件会清除拖尾。两页各 14 档宽度、八个模块入口、四组预览、校验值复制与手动选择、无脚本导航和下载链接均通过。未做触屏真机、其他浏览器和长时间耗电测试。

## 2026-12-29 · 官网液态动效

在 Windows 上执行 `node --check site/liquid.js`，用 Playwright 驱动独立无头 Chrome 访问本机 HTTP 预览。按 WebGL 实际绘制调用检查 1440 像素桌面及 390 像素移动布局，抽样每半秒绘制 15 至 16 次。验证指针输入和点击波纹、暂停与刷新记忆、跨页暂停、恢复、弹窗与离屏停止绘制、系统减少动态效果、模块倾斜和禁用 WebGL 后的备用画面。未发现脚本或资源加载错误。

两页各检查 14 档宽度，未出现横向溢出。桌面和手机布局共用的八个模块入口、工具切换、校验值复制与手动选择、无脚本导航和下载地址检查通过。复制测试采用替代接口。未实测手机硬件、其他浏览器和长期耗电。

## 2026-12-29 · 官网 3.1.3

本地用 Python 3.11 的 `ThreadingHTTPServer` 提供 `site/`，用 Playwright 驱动独立的无头 Chrome。首页和下载页在 320、360、375、390、430、540、720、768、820、941、1024、1280、1440、1920 像素下均无横向溢出。390 和 1366 像素下检查四个首屏入口和四张卡片、弹窗关闭、四组工具预览与安装包和校验文件地址。用替代的剪贴板接口分别检查写入值与拒绝写入后的手动选择，不写系统剪贴板。禁用脚本后导航、文档与下载链接仍可用。

检查 27 个不同链接的目标路径及站内锚点，并对照正式发行附件。所有本地浏览器检查通过。桌面预览初次断言比较了相对路径和绝对 URL，改用解析后的地址复测通过。Edge 自动化启动退出，未完成 Edge、Safari、Firefox 或手机真机测试。

## 2026-12-29 · 3.1.3 正式发布

[命令、日志链接和验证范围](maintenance/RELEASE-3.1.3.md)。Windows 正式包后端 2,161 通过、26 跳过，CTest 30 组通过。独立账户试装后工具冒烟 182 通过，HEIC 和 ONNX 人声处理跳过，无失败。[后端 CI](https://github.com/astra-xr/Omnora/actions/runs/52447493403) 和[本机包验证](https://github.com/astra-xr/Omnora/actions/runs/52451248518)均通过。

## 2026-12-28 · 本机拾光 2.0.8

[完整命令、产物及限制](maintenance/SHIGUANG-2.0.8.md)。Windows 11 上后端 2,126 通过、26 跳过。清单专项 26 项、JavaScript 63 项、CTest 30 组全部通过。拾光引擎 119 通过、1 项联网用例跳过。Qt 100% 和 150% 各通过 407 项，另跑清单界面与最终提示文字。真实本地样例验收与平台在线采集分开记录。

[发布验收索引](releases/README.md) · [当前验收摘要](maintenance/RELEASE-3.1.3.md) · [当前待办](maintenance/NEXT.md)

本文是逐轮追加的测试证据档案；历史候选段落中的未验收、跳过、失败和工具数量仅代表记录当时的情况。保留原有命令及结果，不将历史测试自动视为当前通过。

## 2026-12-28 · 三模块本地集成

万象 3.1.3 集成飞渡、掠影、摘星 0.9.0。后端全量复测 2,126 通过、26 跳过，CTest 30 通过，Qt Quick 100% 与 150% 各 406 通过。独立窗口由日常程序实测启动、退出和重开。工具链、命令、首次失败、业务检查、未验证项和哈希见[完整验收记录](maintenance/MODULES-3.1.3.md)。

## 2026-12-26 · 3.1.3 本地验收

- 基于本地提交 `9e59387`，Windows x64、Visual Studio 2022、Qt 6.8.3、Go 和 Python 3.13 打包环境。应用、命令行、启动器、卸载器和本地安装包均为 3.1.3，拾光协议仍为 1。
- 旧界面复现两项失败。导入有效 TXT 后再导入无效 TXT，仍能选择上一批作品，服务断开后仍保留空列表中的选中项。修复后 `tst_network_media.qml` 在 100% 和 150% 各 7 项通过（含初始化和清理）。完整 Qt Quick 测试两档各 402 项通过，0 失败、0 跳过。离屏 Fusion 测试有字体警告，未人工评估外观。`node --test` 运行前端 59 项通过。
- `go test -mod=vendor -buildvcs=false ./...` 复现达到 100 项后漏掉末页封面。修复后 30 项通过，`go vet` 通过。封面、分隔符和搜索隔离用例各重复 20 次通过。离线实测 9 组分享文本、中文路径 TXT、101 项拒绝及本机 Edge、Chrome 检测。未访问真实平台或下载作品。
- `scripts/build-windows.ps1 -TestOnly` 在配置本地引擎后通过 2,125 项，0 失败，26 跳过，包括 Windows 平台和符号链接限制、外部图像样本、可选 HEIC、ffprobe 与 ONNX。发布脚本离线测试 42 项通过。以上全量测试在最后一次 Office 等待时间调整前完成。
- Word 转 PDF 自检两次在 25 秒超时。单独放宽诊断时限后同一样本耗时 28.03 秒，页数和正文正确。Windows 探针改为 60 秒，调整界面总时限，保留实际正文检查。改后重跑 `test_subtitle_health_and_bundled.py`、`test_workspaces.py`、`test_office_result_boundary.py`，19 项通过，符号链接权限不足跳过 1 项。最终包 `omnora-cli.exe check-bundled-engines` 通过 FFmpeg 音频生成、Tesseract 字库和文字识别、LibreOffice 的 Word 转 PDF、Whisper 本地模型校验及一秒静音推理。未评估语音识别准确率。
- 增加“关于”页版本核对后，旧二进制首次启动检查失败。`cmake --build` 重编后通过，确认“关于”页显示 `万象 · Omnora 3.1.3`。首次 PowerShell 命令将版本目录截断，启动测试失败后恢复旧入口。用带引号的完整路径重编启动器，复核缓存与二进制。最终 `ctest -C Release --output-on-failure` 28 项通过。
- `scripts/package-windows.ps1 -LocalNative` 生成本机 Windows x64 完整包，SHA-256 为 `ee4cfad63bca188507de6dae154c7f75f9a16878e4d19e5ce1dc41672cf86d82`。使用 `--side-by-side --directory` 部署到独立项目目录，未改系统安装登记。从该目录启动 `Omnora.exe`，依次执行 `--verify-install`、`--verify-network-media`、`--verify-help`、`--verify-queue`、`--verify-review-workflow`，均返回 0。根目录启动器再跑安装检查和网络媒体检查，均返回 0，实际子进程路径为 `build/Omnora-3.1.3/Omnora.exe`。Qt 日志有 Windows 剪贴板访问警告。
- 未做正式 NSIS 打包、注册安装、历史版本升级及回滚矩阵、跨应用剪贴板和线上发布验证。本轮没有更改远程仓库、标签、Release 或 Pages。

## 2026-12-25 · 3.1.2 本地修复验收

- 原项目的 `OmnoraNetworkMedia.exe --session` 在 9 组离线输入中有 7 组结果不符。用英文逗号、分号、竖线、全角空格和不换行空格分隔时会漏读，超长或多段短链接会被截断。新程序 9 组均符合预期。带 BOM 的中文路径 TXT 保留首次出现顺序，101 项请求被拒绝，识别到 Edge、Chrome。
- `go test -count=1 -mod=vendor -buildvcs=false -v ./...` 在修复前复现了批量识别、短链接截断、重复结果挤占名额及广告卡片漏过滤。修复后 29 项通过，`go vet` 通过。搜索结果用离线响应样本，未使用真实账号或发起作品下载。
- Windows x64 下用 CMake 构建 `OmnoraMediaWorker`，`ctest -C Release -R ^network_media_engine$` 通过。项目内新引擎的 SHA-256 为 `43640b83973cbd9c6cec8849e0e326fe56c0cf4b4d2e957230ccedd40c6efbe1`。未改 Qt 主程序、启动器或已发布的安装包。
- 从项目根目录启动器运行 `--verify-network-media`、`--verify-install` 和 `--verify-help` 返回 0。离屏直接运行主程序的网络媒体、队列和复习自检通过。离屏运行 `--verify-runtime` 时原生边框检查未通过。改用 Windows 原生窗口复验，首次等待 200 秒超时，继续跟踪同一进程直至退出码 0。未验证四项跨应用剪贴板操作，未提供签名插件测试样本。
- `node --test --test-concurrency=3` 运行前端用例，59 项通过。新建 Qt Quick 测试宿主运行 `tst_network_media.qml`，100% 和 150% 各 5 项通过，含初始化和清理。离屏宿主报告字体或系统主题警告，未人工比对视觉效果。
- `scripts/build-windows.ps1 -TestOnly` 用日常开发环境运行，2,079 项通过，0 项失败，64 项跳过。启动测试时开发虚拟环境里的旧 worker 3.0.3 随构建脚本更新到当前 3.1.2。指定项目自带的引擎和 FSRCNN 样本，对依赖不足的测试函数做补测，含同一函数其他参数共 68 项通过，4 项跳过，两组数字不累加。补测仍缺 librav1e、pillow-heif、ffprobe 和 ONNX。初轮另有 Windows 链接权限、平台文件名、POSIX 管道及外部图像样本等跳过项。
- `omnora-cli.exe check-bundled-engines` 首次 Word 转 PDF 超时，语音探针也未找到按运行时名称存放的模型。单独复测时使用已有样本并核对摘要，将模型按 `ggml-tiny.bin` 放入隔离目录，Word 转 PDF、中英文 OCR、音频生成、1 秒静音推理全部通过。未评估语音识别准确率。
- 单独使用 Python 3.13 执行 `python -m pytest -q tests/test_windows_release.py tests/test_local_release.py`，42 项通过。使用模拟的 GitHub 回应覆盖附件延迟显示、列表反复缺项、重试及拒绝覆盖。用临时文件验证完整下载恢复、部分续传及损坏拦截。没有实际上传、发布或部署。

## 2026-12-23 · Windows 本地直发环境

使用 Windows 11 x64、Visual Studio 2022、Qt 6.8.3、Go 1.27.5、CMake 3.23.1、Python 3.13.17 x64、7-Zip 26.06 和 NSIS 3.13。从 3.1.2 源码及已核对的公开引擎演练，应用版本没有变化。

- `scripts/release-local.ps1 doctor -Offline` 及 `pip check` 通过。Windows PowerShell 可转交 PowerShell 7。GitHub CLI 通过 Windows 凭据存储登录，已确认写权限。`git push --dry-run` 通过，实际读取远端主分支、标签和发行数据，已发布的 v3.1.2 被重复发布保护拦截。
- `cmake --build build/release --config Release --parallel 6` 成功。初次 CTest 的任务交付用例使用了未准备好的 Python 环境。明确指定独立虚拟环境后运行 `ctest --test-dir build/release -C Release --output-on-failure --no-tests=error`，28 项通过。
- `scripts/build-windows.ps1 -TestOnly` 通过 2,114 项，跳过 26 项。跳过项包括平台文件名、文件链接权限、外部图像样本、可选编码器和模型。另跑 `python -m pytest -q tests/test_local_release.py tests/test_windows_release.py`，34 项通过。两份工作流通过 actionlint。
- 运行 `scripts/package-windows.ps1` 使用 NSIS 生成隔离演练包，共 433,452,436 字节，文件版本已核对，SHA-256 为 `4779d5da795bbb1925ded97795189d979d54e97f4cab1574d4fbb9cca306d899`。演练包没有上传，不可用它替换已发布的同版本安装包。
- 专用标准账户初次安装测试读取中文路径报告时 JSON 解析失败。改用显式 UTF-8 读取后，已公开的安装包通过注册、启动、引擎和卸载检查。通过 `scripts/run-release-test.ps1 -Setup <安装包> -Case smoke` 对本机新包完成注册安装、启动、发送到文件导入、快捷操作、内置工具和卸载验证。两个安装包各 182 项通过，0 项失败，HEIC 导出和 ONNX 人声分离因可选依赖不足受阻。卸载后专用账号无安装登记、任务库和收藏记录。匿名访问上一版正式包的下载入口返回 HTTP 200，公开摘要匹配。
- 本轮未上传新附件，未创建草稿、标签或发行版。没有用旧版验收记录代替新候选的升级矩阵，下一版需重新执行。

## 3.1.2 · Windows x64 正式发布验收 · 2026-12-23

[发布提交 b07094e](https://github.com/astra-xr/Omnora/commit/b07094e2f409ee7ca764916cf53336ec1f3ad278) · [持续集成](https://github.com/astra-xr/Omnora/actions/runs/51287192084) · [正式包与升级验证](https://github.com/astra-xr/Omnora/actions/runs/51287191998) · [下载与摘要](maintenance/RELEASE-3.1.2.md)

- Windows 本地使用 MSVC 2022、Qt 6.8.3、Ninja 和 Go 1.27.5。运行 `cmake --build` 和 `ctest --output-on-failure`，28 项通过。Node 测试 59 项通过。Qt Quick 初次使用默认样式时，两档各有一个滚动定位用例失败。按桌面程序的 Fusion 样式复验，100% 和 150% 缩放各 400 项通过。壁纸重启测试通过。
- 在独立环境运行 `./scripts/build-windows.ps1 -TestOnly -WithHeic`，2,113 项通过，23 项跳过，0 失败。初测误用空的 FFmpeg 测试文件，补测时又遇到本地缓存的 Pillow 版本冲突和旧 OpenCV 无法加载 NumPy 2。改用 3.1.2 随附的 FFmpeg、Pillow 12.3.0、pillow-heif 1.8.1、NumPy 2.2.6 和 OpenCV 4.12.0.88 后重跑。剩余跳过项涉及文件系统语义、链接权限、ffprobe 和 librav1e。
- 以 `scripts/package-windows.ps1 -LocalNative` 构建本地验证包，隔离解包后运行 `--verify-install`、`--verify-network-media`、`--verify-help`、`--verify-runtime`、`--verify-review-workflow` 和 `--verify-ui`。前五项通过，最后一项初次找不到离屏插件而超时，指定 Qt 插件路径后通过。根目录启动器实测启动 3.1.2，拾光 1.1.0 离线通信和本机 Edge、Chrome 检测通过。未在日常系统覆盖注册安装。
- [首轮发布](https://github.com/astra-xr/Omnora/actions/runs/51285056566/job/158421847508)在安装后端依赖时失败。Qt 安装步骤把默认 Python 切换到 3.15，无法安装锁定的 backports.zstd。调整为 Qt 安装后选用并检查 Python 3.13。运行 `python -m pytest -q tests/test_windows_release.py tests/test_local_release.py`，27 项通过。工作流通过 actionlint 检查。
- 最终提交的 4 个 CI 作业均通过。Windows 后端 2,080 项通过、56 项跳过，Ubuntu 后端 2,120 项通过、14 项跳过。正式包另用 Windows Server 2022 和 Python 3.13.17 运行 `scripts/test-release-worker.ps1`，2,126 项通过、10 项跳过。跳过项涉及平台、权限、外部图像样本、HEIC、ffprobe 和 ONNX。CTest 28 项通过，包含拾光引擎测试。
- 正式包经 `scripts/test-windows-installer.ps1` 和 16 组 `scripts/check-release-upgrade.ps1` 验证。184 个工具中 182 项通过，HEIC 导出和 ONNX 人声分离缺少可选组件，2 项受阻，0 项失败。真实平台联网与授权作品下载仍待人工复验。
- 从公开地址续传完整安装包，使用 PowerShell 的 `Get-FileHash` 和 Python 的 `hashlib.file_digest` 分别计算 SHA-256。两次均与校验文件和正式候选包摘要一致。

## 2026-12-23 · 本地直发入口

- Windows 上运行 `python -B -X utf8 -m pytest -q -ra -p no:cacheprovider tests/test_local_release.py tests/test_windows_release.py tests/test_update_check.py tests/test_update_download.py`，使用项目内短临时目录。170 通过、0 失败、5 项因链接权限跳过。退出时 pyreadline3 控制台句柄清理警告，进程返回 0。发布使用模拟响应，覆盖缺失或过期的验收记录、重试跳过成功项、远端提交变化、并发发布、标签确认和个人账号草稿。日常开发目录运行 `python scripts/local_release.py verify` 因缺少独立 Git 工作树被拦截。
- 两份工作流的 YAML 与 18 个命令块、4 份打包和测试 PowerShell 脚本通过语法解析。受限环境启动 NSIS 报系统 DLL 重定位，正常 Windows 环境 `makensis.exe /VERSION` 返回 v3.13。CMake 配置 VS 2022 x64、Qt 6.8.3，`cmake --build <临时构建目录> --config Release --target OmnoraInstallTransaction --parallel` 成功。用现有拾光版主程序与新编译的安装事务组件对正式模板执行 `makensis.exe /INPUTCHARSET UTF8 /WX`，最小测试包 2,746,053 字节，产品名「万象（Omnora）」、版本 3.1.1。未运行或安装该最小测试包。
- 未在 PATH 找到 GitHub CLI。未重建完整应用、未运行全量后端和 CTest、注册安装、16 组升级或真实上传。未推送、创建标签、发布或部署。已有本地并排安装包与公开 3.1.1 均未改动。

## 2026-12-23 · 本机同步预览与发布流程

[3.1.1 构建日志](https://github.com/astra-xr/Omnora/actions/runs/50983105552/job/157395663368)中，构建任务约 56 分 35 秒，含 OCR 构建及源码整理约 6 分 15 秒、安装冒烟约 13 分 13 秒。[发布任务](https://github.com/astra-xr/Omnora/actions/runs/50983105552/job/157438591376)最后创建和上传约 88 秒。自构建开始到发布任务结束约 86 分钟，未计入前两次失败。上述为旧流程观测值。

- 在本机源码根目录执行 `python -B -X utf8 scripts/preview_sync.py .dev/ef311-r13/pub311`，基线 `3bbb875`，识别 352 个纯换行差异、3 个本地缺失模板和 2 个官网文件。未改 Git 暂存区。
- 在 Windows 使用较短的临时目录 `.dev/release-checks`，运行 `python -B -X utf8 -m pytest -q -ra -p no:cacheprovider tests/test_windows_release.py tests/test_update_check.py tests/test_update_download.py`。160 通过、0 失败，5 项因无法创建链接跳过。默认的较长临时路径下首次运行有 4 项更新文件复用或区域标记测试失败。短路径复测通过。退出时本机 pyreadline3 报控制台句柄清理警告，进程返回 0。
- 发布用例使用本地样本与模拟响应，覆盖版本不一致、已有标签、重复或冲突草稿、摘要不符、部分上传、响应丢失和重试上限。用 YAML 和 PowerShell 解析器检查两份工作流及引擎脚本。用临时样本验证 OCR 缓存缺清单、内容变化或多出文件时拒绝复用，同时检查正常命中及复制目录结构。
- 未推送、未触发 Actions、未创建草稿或发布。未重新构建安装包或跑全量回归。实际并发、缓存命中、GitHub 附件补传和总耗时待下次获授权发布时确认。

## 2026-12-23 · 本地版本清理与启动复验

在 Windows 上用临时配置分别运行根目录 `Omnora.exe --verify-network-media` 和 `build/Omnora-3.1.1-local/Omnora.exe --verify-install`。清理前后各执行一次，四次均返回 0。用 `Get-FileHash` 复核根目录启动器、两个主程序及拾光引擎，摘要均未变化。3.1.1 拾光版完整安装包的 SHA-256 和随包文件一致。

本地两批清理共移除 785 个文件或目录，逐项复查已不存在。9 个 Git 工作树均保留。旧版 3.1.0 没有可正常关闭的主窗口，保留 `dist` 和占用中的旧启动器副本。清单及返回码见本机 `.dev/retention/`。本轮未重新编译、安装、运行全量回归或在线下载测试。

## 2026-12-22 · 根目录启动器

在 Windows 上用 MSVC x64 将根目录启动器重新编译为 3.1.1，目标为相对路径 `build/Omnora-3.1.1-Shiguang`。从不同工作目录运行根目录 `Omnora.exe --verify-network-media` 和 `Omnora.exe --verify-install`，通过父子进程关系核实两次都启动了目标程序，均退出 0。无参数实测启动了同一份 3.1.1，主窗口显示「万象 · Omnora」并响应，正常关闭后返回 0。记录在本地 `.dev/sg110/launcher/result.log`。此次只重建启动器，未改动完整包或已运行的旧版进程。

## 2026-12-22 · 3.1.1 本地网络媒体

本轮仅更新本机开发版，保留原发布记录。原始附件 `Shiguang-1.1.0-source.zip` 的 SHA-256 为 `e1a9a63dc033372862753f20634fc25a0e358dc73642d9705adb12ec37765a13`。以本地 3.1.1 源码快照为准，逐文件核对变更。日志放在本机 `.dev/sg110/`。见[操作说明](NETWORK-MEDIA.md)。

| 检查 | 命令与结果 |
| --- | --- |
| 后端 | 在隔离源码中运行 `scripts/build-windows.ps1 -TestOnly`，2,088 通过，21 跳过。平台文件名、FIFO、链接权限等逐项原因见 `testonly.log`。帮助文字调整后 `pytest -q tests/test_tool_help.py` 3 通过，退出时 pyreadline3 报控制台句柄警告。 |
| Go | Windows x64，Go 1.27.5。`go test -mod=vendor -buildvcs=false -count=1 -v ./...` 25 通过，`go vet -mod=vendor -buildvcs=false ./...` 退出 0。含短链重定向、文案去重、TXT 限制、来源与画质、错误媒体、搜索隔离、JPEG 和 WebP 缩略图、浏览器路径、取消、回执及防覆盖。WebP 依赖由 Go 校验后随源码提供。 |
| 桌面 | MSVC 2022、Qt 6.8.3、Ninja、Release。`cmake --build .dev/sg110/fresh` 和 `ctest --test-dir .dev/sg110/fresh -C Release --output-on-failure` 完成，28 项通过。更新检查首次失败，改用项目内的独立 TEMP 与 TMP 后通过。控制器头文件改动后增量构建的帮助和工作台自检一度异常退出，从空目录重编解决。 |
| 前端 | `node --test` 运行 tests 下的 33 个 mjs 文件，59 通过。Qt Quick Test 的既有用例在 1.0 和 1.5 缩放各 395 通过，单独运行 `tst_network_media.qml` 各 5 通过（含初始化、清理）。独立测试宿主有组织名、字体和主题绑定警告，正式主程序单独检查。 |
| 主程序 | `Omnora.exe --verify-network-media` 检查原生页面、打包子进程、链接去重、反选、TXT 导入及未入队。帮助自检覆盖 184 项工具、39 篇页面指南。离屏 100% 和 Windows D3D11 150% 的工作台测试见 `offline-summary.log`、`win-clean-status.log`。 |
| 对照样本 | 单独编译 QA 程序，用受控搜索与网络响应替代抖音服务。实际使用 Qt 工作台、队列、Go 传输代码和 FFmpeg 生成的带音轨 MP4，验证结果、封面、勾选、翻页、一个成功一个失败、只重试失败项、成功文件不变、取消及三个处理入口。浅色、684×510 深色和自定义壁纸均复测。隔离临时目录后调整测试标记位置并复跑通过。QA 子进程未打入安装包。 |
| 后续加工 | 对受控下载的 MP4 分别运行 `video.convert`、`audio.convert`、`video.target_size`，并由 FFmpeg 解码对应视频或音频流。输出 141653、112402、125198 字节，压缩结果符合 0.12 MiB 限制。 |
| 真实平台 | 本机自动检测到 Edge、Chrome。真实公开搜索打开平台验证页，未登录，结果数 0。单独的 Edge 管道启动探测曾失败，改为优先直接启动 Chrome，保留其他浏览器回退。最终测试离开页面后搜索停止，进程退出后临时配置残留为 0。未验证真实账号下的搜索结果、续页、封面、授权下载、网站画质可用性、仅装 Edge 或 Chromium 时的完整链路。 |

### 本地完整包与独立启动

使用 `scripts/package-windows.ps1 -LocalNative`，指定全新 Release 构建、Qt 6.8.3、Python 与已有 Windows x64 引擎包。前一份安装包生成期间更新了临时目录清理逻辑，文件比对拒绝了过期版本。重新构建的完整安装器共 517,373,901 字节，SHA-256 为 `65448afce27fd012b5f8f3df24672213eb27fb77dc20f1b6521431378ef53b71`。独立解出 17,225 个文件，核对主程序、网络媒体子进程、CLI、配套 worker 和相关许可证。用其中的 Python、FFmpeg 和 worker 重跑三项后续媒体加工，全部解码通过。

安装器执行 `--side-by-side --quiet --directory <项目>/build/Omnora-3.1.1-Shiguang`，返回 0。确认安装注册路径、版本和卸载命令未改变，实际落盘程序和引擎与测试构建一致。CLI 为 3.1.1，网络媒体引擎为 Shiguang 1.1.0 / Omnora IPC 1。未执行注册安装、覆盖升级或卸载。详见 `final-portable.log`、`setup-final.log`、`downstream-final.log`。

实际从 `build/Omnora-3.1.1-Shiguang/Omnora.exe` 运行 `--verify-install`、`--verify-network-media`、`--verify-help` 和 `--verify-review-workflow`，均返回 0。配套 `omnora-cli.exe check-bundled-engines` 通过音频生成、中英文 OCR 和 Word 转 PDF。空配置没有语音模型，首次未执行推理。测试进程用 `FORMABOX_MODEL_DIR` 指向项目已有模型后通过 1 秒静音推理，未评估识别准确率，未下载或打包可选模型。结果见 `installed-model.log` 及 `installed-model/summary.txt`。

平台改版、验证码、登录要求、作品权限和 CDN 返回格式都可能影响可用性。未经核实不得宣称所有作品都能下载或无可见水印。

[发布验收索引](releases/README.md) · [当前验收摘要](maintenance/RELEASE-3.1.1.md) · [当前待办](maintenance/NEXT.md)

本文是逐轮追加的测试证据档案；历史候选段落中的未验收、跳过、失败和工具数量仅代表记录当时的情况。保留原有命令及结果，不将历史测试自动视为当前通过。

## 3.1.1 · 正式发布验收 · 2026-12-22

[v3.1.1 正式版](https://github.com/astra-xr/Omnora/releases/tag/v3.1.1) 对应 [3b7b36d](https://github.com/astra-xr/Omnora/commit/3b7b36dc2df8dc29f59f424db97fdac6b3cb1c7f)。[持续集成](https://github.com/astra-xr/Omnora/actions/runs/50983105524) 四项通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/50983105552) 的构建、15 组升级和发布共 17 项全部通过。

- [持续集成](https://github.com/astra-xr/Omnora/actions/runs/50983105524) 的 Windows 后端 2053 通过、56 跳过，Ubuntu 后端 2093 通过、14 跳过。桌面构建、开发启动器、安装器模板和 OCR 隔离检查通过。仅指定 QA 分支执行的三步未在 main 运行。
- [Windows Server 2022 发布构建](https://github.com/astra-xr/Omnora/actions/runs/50983105552/job/157395663368) 使用 Qt 6.8.3 和 Python 3.13。内置引擎环境执行 `python -m pytest -q -ra tests`，2099 通过、0 失败、10 跳过。跳过涉及系统文件名、FIFO、链接、文件系统差异、外部样本、pillow-heif、ffprobe 和 ONNX。图片、PDF 两项 OCR 混合输入测试通过。`ctest --test-dir build/release -C Release --output-on-failure` 通过 27/27。
- `scripts/test-windows-installer.ps1` 验证安装登记、「发送到」导入、桌面启动、快捷操作、队列恢复、内置 worker 与卸载。安装态实跑 182 通过、0 失败，HEIC 和 ONNX 分轨因缺可选组件跳过，未提供签名插件样本，跳过对应生命周期检查。
- `scripts/test-windows-upgrade.ps1` 对 15 个旧版本逐一验证。包括[从 3.1.0 升级](https://github.com/astra-xr/Omnora/actions/runs/50983105552/job/157424561441)，已登记安装拒绝新目录，文件占用时回滚、解锁后原目录重试成功。收藏、历史样本及个人文件保留。

## 3.1.1 · 发布副本复验 · 2026-12-22

从 `f941e66` 合入已验收源码，保留双语文档和工具目录。`python scripts/build_tool_docs.py --check` 通过。执行 `python -X utf8 -m pytest -q -ra -p no:cacheprovider tests/test_product_version.py tests/test_r13_feedback.py tests/test_rename_review.py tests/test_tool_preflight.py tests/test_independent_batch.py tests/test_update_check.py`，沙箱中 327 通过，2 项因临时目录过长无法创建样本，2 项因缺 FFmpeg 跳过。Windows 短临时路径并指定现有 FFmpeg 后 331 通过、0 失败、0 跳过。

[首轮 Windows 后端](https://github.com/astra-xr/Omnora/actions/runs/50977633051/job/157377847770) 中三项测试用系统编码读取 UTF-8 记录或子进程输出，导致解码失败或中文错乱。显式指定 UTF-8 后，设置 `PYTHONUTF8=0` 并加 `-X utf8=0` 重跑上述 331 项全部通过。[首轮发布](https://github.com/astra-xr/Omnora/actions/runs/50977633068/job/157377847309) 下载 LibreOffice 时传输中断，curl 返回 56。为该下载补充限时重试，保留原始 SHA-256 检查。

[第二轮 CI](https://github.com/astra-xr/Omnora/actions/runs/50980424015) 四项通过。[第二轮发布](https://github.com/astra-xr/Omnora/actions/runs/50980423991/job/157386935634) 的内置引擎回归 2097 通过、2 失败、10 跳过。图片和 PDF OCR 测试直接运行 `tesseract --list-langs`，在含中文的引擎目录下退出 1。本机在含中文、空格和特殊字符的路径直接探测得到 0 个语言，按工作目录和相对路径探测找到 eng。改用应用的 `run_tesseract` 后，执行 `python -X utf8=0 -m pytest -q -ra -p no:cacheprovider tests/test_independent_batch_formats.py -vv`，47 通过、0 跳过，含图片和 PDF OCR 的实际输出检查。

## 3.1.1 · Windows x64 本地验收 · 2026-12-21

基线为 3.1.0 正式提交 `850390b51cb293ccd7df488459dc4e69f8d89d72` 和项目现有本地差异。错误反馈 R13 ZIP 的 SHA-256 为 `bed446b4f3d3e51d992a1d9784f77ea991f3642b814bd56d4a039c2c55ab41b5`。初次导入因行尾混合中止。只在临时副本把 `desktop/flowschedule.cpp` 第 509 行的 CRLF 改为 LF，与正式版原始字节一致。原版 `apply_local.py` 预检通过，`--apply` 一次合入并校验全部 148 个路径。随后调整本地版本、Windows 测试及文档。

| 本机运行 | 实测结果 |
| --- | --- |
| MSVC 2022、Qt 6.8.3，`cmake --build .dev/ef311-r13/build --parallel 6` | Release 构建、独立目录部署及桌面启动通过。应用、启动器、CLI、原生安装器及 worker 均为 3.1.1 |
| `ctest --test-dir .dev/ef311-r13/build -C Release --output-on-failure` | 初跑 25 通过、2 失败。精简 PATH 缺少 Python，指定 `FORMABOX_PYTHON` 后 27/27 |
| `node --test tests/*.mjs` | 59 通过、0 跳过 |
| `scripts/build-windows.ps1 -TestOnly`，用 `PYTEST_ADDOPTS` 选择预检、版本、PDF、批次和重命名 | 离线包缺少 setuptools，改用已有依赖。首次专项 349 通过、3 失败。为临时虚拟环境配置子进程所需依赖，并修正下述路径比较后 352 通过，1757 未选中 |
| Python 3.11，`python -m pytest -q -ra tests` | 初跑 2086 通过、2 失败、21 跳过。Windows 扩展路径前缀使重命名测试未触发预定的写入。测试用 `display_path` 比较同一文件，保留原有异常及无产物断言。全量重跑 2088 通过、0 失败、21 跳过，涉及链接权限、FIFO 和平台文件名差异 |
| `OmnoraVisualLabTests.exe`，100% 和 150% | 初次离屏分别 2、3 项失败。指定应用使用的 Fusion 样式、Windows 字体及 Qt 插件路径后，两档分别 395 通过、0 失败、0 跳过。另跑 `visual_wallpaper_restarts` 通过 |
| `Omnora.exe` 自检 | 离屏下 `--verify-install`、`--verify-help`、`--verify-ui`、`--verify-review-workflow`、`--verify-queue`、`--verify-recovery` 均通过。离屏缺少原生边框，`--verify-runtime` 退出 3。切回 Windows D3D11 后该项及 `--verify-visual-ui` 均通过 |
| `python tests/audit_error_feedback.py` | 184 项工具均拒绝未知参数，47 项声明可按文件独立处理。该审计不等同于逐工具界面实测 |

**工作台专项**。隔离的验收程序复用本次构建的生产 QML、控制器及真实 worker，仅另编译自动操作入口。首次启动未找到离屏插件，显式指定 SDK 插件路径后通过。在 Windows Qt 离屏模式检查 1180×790 浅色 100% 和 684×510 深色带壁纸 150%。大窗“关于万象”可见“万象 · Omnora 3.1.1”。两档均检查以下场景。

- 单页 PDF 选择第 2 页，页码输入框可定位，工作台显示超出范围、共 1 页、有效页码 1，任务和输出均为零。改为 1 后旧提示消失，单独编辑不提交，再执行产生一页。用 PDFium 独立读出 `SINGLE-R13-ALPHA`。
- 两页样本在前、单页样本在后，合并只生成一个三页文件。PDFium 逐页读出 `DOUBLE-R13-BETA-1`、`DOUBLE-R13-BETA-2`、`SINGLE-R13-ALPHA`，两份原件字节不变。
- 三份 JSON 的第 2 份语法有误，提示 2 成功、1 失败及行列。修复后点击“仅重试失败项”，新任务仅 1 个输入，沿用压缩设置，原任务及两份成功输出的内容和修改时间不变。小窗另验过期请求不会提交、全部失败时无产物。
- CLI 用合成中文图片读回“中文文字识别测试”。使用 Windows 扩展路径创建样本后，以 306 字符普通中文路径连续两次拆页，输出独立且首份字节及修改时间保持不变。

**打包和限制**。`scripts/package-windows.ps1 -LocalNative` 生成独立测试包，SHA-256 为 `f8dfbff57694db78e7c037dfcd77d9a2648d76ce14950e5fb0c7227063af8d26`。未执行安装器。解包核对主程序、辅助程序和 worker 与验收构建字节一致。首次内置 Office 探测超时，独立重试转换通过。FFmpeg、Tesseract 通过。Whisper 无模型时报告可用但未推理，指定已核验的现有本地模型后完成一秒静音推理。未测语音准确率、真实安装注册、升级、卸载、跨应用剪贴板、多显示器及原生输入法。原生运行时按设计跳过三个系统剪贴板子项，离屏测试仅覆盖 Qt 内部复制。本节只记录发布前的本机测试。

## 3.1.0 · 正式发布验收 · 2026-12-17

- 修复目录成员复查和 UTF-8 读取后，Windows 本机执行 `python -m pytest -q -ra tests`，1750 通过、0 失败、21 跳过。跳过项涉及链接权限、FIFO、文件名和文件系统差异。
- 修复版本机测试包安装、启动、帮助和复习工作流通过。两次交互式 `--verify-ui` 均退出 13，查看器复制时系统报告 `OpenClipboard 0x800401d0`。Qt 离屏环境下 `--verify-install`、`--verify-help`、`--verify-review-workflow`、`--verify-ui` 及卸载均退出 0。跨应用粘贴仍待复验。
- [正式构建与安装冒烟](https://github.com/astra-xr/Omnora/actions/runs/49995992808/job/154110656230) 使用 Windows Server 2022、Qt 6.8.3 和 Python 3.13。后端 1762 通过、9 跳过，CTest 21/21。安装态工具 182 通过、0 失败、2 跳过（HEIC 和 ONNX 分轨）。未提供签名插件样本，跳过对应生命周期检查。
- [发布工作流](https://github.com/astra-xr/Omnora/actions/runs/49995992808) 14 组 `scripts/test-windows-upgrade.ps1` 全部通过。[3.0.6 升级日志](https://github.com/astra-xr/Omnora/actions/runs/49995992808/job/154137083262) 和[发布验收](maintenance/RELEASE-3.1.0.md)记录了验证范围。

## 3.1.0 · 发布前复测

初次 [Windows 构建](https://github.com/astra-xr/Omnora/actions/runs/49993603398) 的后端回归出现 3 项失败。目录时间戳可能未及时变化，在提交交付物前重新枚举直接成员并比较名称，新增两项嵌套目录时间戳不变的回归。同步测试按 UTF-8 读取 JSON，避免依赖系统默认编码。Windows 本机运行 `python -m pytest -q -ra tests/test_sync_copy.py tests/test_batch_handoff.py tests/test_delivery_verify.py tests/test_file_snapshot.py tests/test_delivery_supplement.py`，92 通过，7 跳过，0 失败。Ubuntu CI 已补齐 LibreOffice Calc 与 Impress，重测通过。

## 3.1.0 · Windows 本机验收

- 64 位 Windows、MSVC、Qt 6.8.3、Python 3.11，独立目录配置 `-DOMNORA_BUILD_TESTS=ON -DCMAKE_BUILD_TYPE=Release`。执行 `cmake --build build/windows-r13-310 --parallel 6`、`cmake --install` 和 `ctest --test-dir build/windows-r13-310 -C Release --output-on-failure`，21 项全过。
- 使用已有依赖加载本轮 worker，`python -m pytest -q -ra tests` 通过 1748，失败 0，跳过 21。跳过涉及链接权限、POSIX FIFO、文件名和文件系统差异。`node --test tests/*.mjs` 通过 59。
- Qt Quick 在 100% 和 150% 缩放初测各失败 48 项。六组查看器测试的 Unix 路径在 Windows 上无效。为测试文件名和本地 URL 增加平台适配，不改变产品的路径规则。修复后运行 `OmnoraVisualLabTests.exe` 两档各 215/215，`ctest --test-dir build/windows-r13-310-qfix -C Release` 通过 2/2，含壁纸重启。
- 独立临时配置下运行 `Omnora.exe`，`--verify-ui`、`--verify-help`、`--verify-review-workflow`、`--verify-visual-ui`、`--verify-queue`、`--verify-recovery`、`--verify-study-archive`、`--verify-library-workflow` 和 `--verify-runtime` 均返回 0。帮助中心核对 184 个工具、38 篇指南和 366 个可见参数。
- `omnora-cli apply doc.split_markdown` 将含 UTF-8 BOM、混合换行、中文、表情和代码围栏的样本拆成 4 份。`doc.join_markdown --param reassemble=true` 拼回后字节一致，缺少第 2 份时退出 1，未生成 Markdown 成品。
- 本机使用 `scripts/package-windows.ps1 -LocalNative` 生成测试包。安装器实测、正式版与待验范围分列于[发布验收](maintenance/RELEASE-3.1.0.md)。

## 3.1.0 源码候选 R13 · 2026-12-17

- Linux x64、Qt 6.8.2 Release 离屏软件渲染，100% 浅色和 150% 深色窄窗。通过实际工作台任务拆分含 BOM、混合换行、嵌套标题与代码围栏的 Markdown，从选中结果进入查看器，键盘查目录、跨文档回跳，再排序、核对编号、按拆分编号合并。原件与拼回副本逐字节一致，中间缺号被拒绝；只核实已选文件，不识别缺少尾章。
- 独立复核真实交互：漏号、重号、定位与旧队列保护，文档等长改写拒绝回跳，同节标记回到原滚动位置，关闭标签后无空跳；中英扫描件 OCR、正文命中自测、仅重练漏题、退出后原状态和匿名摘要不变。修正资料库引用确认框尺寸循环，并核对取消不移出。
- Python 1,756 通过、11 跳过；CTest 21/21、Node 59/59，Qt Quick 主套件两档各 215。界面、复核工作流、复习归档、帮助、运行时、恢复、队列、资料库工作流及离线 wheel 验证通过。184 个工具冒烟 179 通过、5 缺可选组件受阻、0 失败；帮助实核 184 工具、38 页面指南、366 个可见参数。
- 单一 3.0.7 R13 → 3.1.0 R13 累计源码补丁。未提供签名插件样本，未在用户 Windows 实机验证安装、升级、签名或回滚，无发布。[使用和限制](maintenance/NOTEBOOK-REASSEMBLY.md)。

## 3.1.0 源码候选 R12 · 2026-12-17

- Linux x64、Qt 6.8.2 Release 离屏，100% 浅色与 150% 窄窗深色：真实队列排序、同名文件原序、合并与撤销、Markdown 按标题拆分后逐字节核对、从结果进查看器筛目录及键盘定位。英文与简体中文扫描件 OCR 入库、难点交集、打乱重练及隐私导出通过。
- Python 1,712 通过、11 跳过；CTest 21/21、Node 53/53、Qt Quick 主套件两档各 201。界面、帮助、运行时、恢复、队列、资料库工作流、离线 worker 包验证通过。工具冒烟 183 项中 178 通过、5 缺可选组件受阻、0 失败；帮助实核 183 工具、38 页面指南、365 个可见参数。
- 交付为单一 3.0.7 R13 → 3.1.0 R12 累计源码补丁。非 Windows 实机、安装、升级、签名或回滚验收，无发布。[操作与边界](maintenance/NOTEBOOK-AND-ORDER.md)。

## 3.1.0 源码候选 R11 · 2026-12-17

- Linux x64、Qt 6.8.2 Release 离屏：实际任务同相对路径配对阅读和返回、文本差异跳转、按节点筛预演、主动复制匿名计数及保留 BOM 的真实换行副本。实测源文件、队列及输入边界，无需用用户文档。
- Python 1,667 通过、11 跳过；CTest 21/21、Node 49/49、Qt Quick 两档各 189，新增实际验收入口、全套界面、帮助、运行时、恢复、队列和资料库工作流通过。182 项真实工具冒烟，177 通过、5 缺可选组件受阻、0 失败；离线 worker 包实际字节校验通过。
- 单一 3.0.7 R13 → 3.1.0 R11 累计源码补丁。未在用户 Windows 或实机安装、升级、签名及回滚验证，无发布。[使用和限制](maintenance/REVIEW-FLOWS-AND-NEWLINES.md)。

## 3.1.0 源码候选 R10 · 2026-12-16

- Linux x64、Qt 6.8.2 Release 离屏；独立浅色/窄窗深色真实入口通过。实际输出文档保留原顺序、回到同一结果筛选与勾选，隐藏/不兼容/变化拒绝；文档预览不改临时批次，文件或 PDF 离开后退回原窗口。两份现有文件的源文行级实际对比与独立参考一致，不改内容或提交任务。
- Python 1,598 通过、11 跳过；CTest 20/20、Node 46/46、Qt Quick 两档各 172。181 项工具实跑 176 通过、5 缺组件受阻、0 失败。通过离线 worker wheel 内实际文本比较；不安装或联网。
- 只交 3.0.7 R13 → 3.1.0 R10 的累计源码补丁，未作 Windows 实机或安装、原位升级、签名及回滚验收，不发版。[使用与限制](maintenance/WORKSPACE-RESULT-READING.md)。

## 3.1.0 源码候选 R9 · 2026-12-16

- Linux x64、Qt 6.8.2 Release，离屏、隔离测试配置及合成资料，两档真实桌面自检与独立验收。CSV 在三个工具的真实参数界面核对表头、选择顺序、Unicode、GB18030/TSV、空值、过期及真实任务结果；PDF 核对四种旋转与可见裁切、拖动/键盘、两种顺序和真实拆分页、PDF 改动拒绝与临时释放；均未动原件。
- Python 1,548 通过、11 跳过；CTest 19/19、Node 46/46、Qt Quick 两档各 156。处理工具 181 次冒烟：176 通过、5 缺可选引擎受阻、0 失败。新增辅助不增加处理工具，也不提交任务。
- 单一 3.0.7 R13 → 3.1.0 R9 累计源码补丁；不是 Windows 实机或安装、原位升级、签名及回滚验收，未接入用户电脑或发布。[使用方法与限制](maintenance/INPUT-PREVIEW-GUIDES.md)。

## 3.1.0 源码候选 R8 · 2026-12-16

- Linux x64、Qt 6.8.2 Release，临时资料与配置。100% / 150% 的真实 --verify-ui 与 --verify-help 成功；独立浅色、窄窗深色生产 Qt 复验通过。确认选择命中后的匿名摘要、预览等于复制/保存、过期及覆盖拒绝；PDF 双页拆分左右真实渲染与页码图，CSV 分类精确输出；样本原件不变。
- Python 1481 通过、11 跳过；CTest 19/19、Node 43/43、Qt Quick 两档各 133，运行时、恢复、队列、资料库工作流、真实摘要桥及离线 worker wheel 均通过。181 个工具冒烟 176 成功、5 缺可选引擎受阻、0 失败。
- 一个 3.0.7 R13 → 3.1.0 R8 累计源码补丁。没操作用户 Windows、本地安装或 GitHub，不发版；Windows 原生保存框/跨应用复制、实体打印、多显示器及原位升级和回滚仍需实机。[使用和边界](maintenance/SEARCH-SUMMARY-SPREAD-GROUP.md)。

## 3.1.0 源码候选 R7 · 2026-12-16

- Linux x64、Qt 6.8.2、Release，独立离线配置。实际 --verify-ui 和 --verify-help 在 100% / 150% 完整通过；独立浅色/窄窗深色生产程序实例覆盖跨文档查找（同名、B3、字节段、超限、跳转时变动）、真正的 PDFium 小册子原页渲染及工作台 CSV 宽转长，原件与目录清单不变。
- Python 1388 通过、11 跳过；CTest 18/18、Node 43/43、Qt Quick 两档各 126。179 个工具发布冒烟 174 通过、5 缺可选引擎受阻、0 失败。离线 wheel 安装包外展开校验、运行时/恢复/队列/资料库回归通过。可选引擎与 Linux 专属跳过不能计作所有平台通过。
- 仅提供 3.0.7 R13 → 3.1.0 R7 的单一累计源码补丁；未触碰用户电脑或远程仓库，未发版。Windows 原生交互、打印方向、安装与覆盖升级/回滚需实机。[用法和限制](maintenance/SEARCH-BOOKLET-UNPIVOT.md)。

## 3.1.0 源码候选 R6 · 2026-12-16

- Linux x64、Qt 6.8.2、Release，用独立测试配置和合成样本。最终二进制 `--verify-ui`、`--verify-help` 于 100% 和 150% 退出 0；独立验收以原版 Qt 对象/真实工作进程走两档浅色/窄窗深色，阅读标记与变更后拒绝、明确临时批次、恢复/留用、项目隔离、真实 CSV/TSV 输出和无结果负例通过。筛选未确认前不改变处理范围，确认后实际哈希缩小到本批，恢复后又用全量。
- 最终 Python 1288 通过、11 跳过；更新静态工具清单并与实际 CLI 核对。新增关联相关 CLI 专项通过；检查离线 worker wheel 含相同源码与帮助。CTest 18/18、Node 43/43，Qt Quick 两档各 119。177 工具真实冒烟 172 通过、5 缺可选组件受阻、0 失败。
- 仍只有一个 **3.0.7 R13 → 3.1.0 R6** 累计源码补丁。未操作用户 Windows、GitHub 或安装程序。Windows 实际 DPI、文件对话框、跨进程拖放、安装和原位升级/回滚待测试。功能与安全边界见 [R6 操作](maintenance/LOCAL-REVIEW-BATCHES.md)。

## 3.1.0 源码候选 R5 · 2026-12-16

- Linux x64、Qt 6.8.2 离屏 Release。独立 QA 与已构建应用均实际打开离线帮助、查看器、主清单。两档 `--verify-help` 检查 176 工具、38 页面与 331 个可见参数；查看器验证切换、重读、PDF 原页移交；筛选验证原顺序、定位与真实处理范围。两个缩放的 `--verify-ui` 在列表看见 0 项时仍写出 3 项 SHA-256 记录。独立界面测试另验证了 4 项样本任务，打开帮助不打断它。
- 完整 Python 1254 通过、11 跳过，帮助资源调整后专项 3/3；CTest 18/18、Node 37/37，Qt Quick 两档各 104 通过。最后的焦点修正又在两档分别跑帮助控件 6/6。已有 runtime、恢复、队列、资料库工作流及双语学习归档自检退出 0。冒烟 176 个工具中 171 通过、5 个缺可选组件受阻、0 失败。
- ZIP 只放从 **3.0.7 R13** 到 **3.1.0 R5** 的累计补丁；重放由真实 R13 文件构建，不叠加其他 3.1.0 补丁。Windows 桌面与安装、升级和回滚尚未复验，没有发布。

## 3.1.0 源码候选 R4 · 2026-12-16

2026-12-16。Linux x86-64 / Debian 13；Qt 6.8.2 Release，离屏软件渲染；独立临时 HOME 和合成资料。没有连接用户 Windows，也没有安装、推送、发版或启动 Work/Codex。主要测试进程禁止互联网套接字。

### 逐项检查

- 用真实工作进程工具目录与内置语言包比对，**176/176** 工具 ID 唯一，独立/分组页面 **38/38** 恰有一份指南，331 个可见参数键都有具体说明，24 个内部字段不发表。每项核对用途、步骤、场景、实际格式、注意事项与限制；密码值不进入说明。目录登记数与运行记录未变。
- 通过正式 Qt 构建和独立测试入口，**176/176** 内置工具的说明逐项实际打开、展开和收回。实际检查普通与独立面板；缺少引擎的工具仍能打开帮助。已有合成输入、参数、活动任务、输出路径不会因读指南而变动。真实哈希任务运行中打开说明，任务正常完成。对实际 DPI 参数用鼠标和键盘触发说明，文案与注册表一致，取值不变。
- 独立和分组入口实测：100% 浅色和 150% 窄窗深色各 38/38（37 个正常入口，以及在隔离空资料库直接打开复习清单组件）。查看器、PDF、图片、分组工作台、项目、资料库、学习、命令面板、设置、更新、插件和日志按实际模式核对，不把文件选择器或确认窗算为独立功能。
- 独立取 19 个合成案例与真实 worker 处理对照，包括 PDF 合并及选页、带正确密码的本机解密、真实 DPI 输出、原版式 DOCX 的图片页、批量重命名、ZIP 只核验不解压、TSV/CSV 编码、JSON 指针和字幕时间范围，核对测试源字节和时间。另在无网络、无安装模式展开轮子包，四份语言资源的文件与源码一致。上述不表示所有 Windows 引擎均已安装或可用。

### 整体回归

| 项目 | 实测 |
| --- | --- |
| Python | 1,254 通过，11 跳过，40 条依赖警告。跳过包括 8 项 Windows 专属及模型/HEIC/EXIF 夹具缺失。强化后的帮助目录校验再次通过 3/3。 |
| C++ / Node | Release 成功；CTest 17/17（新增语言包、格式、内部/密码字段的边界检查），Node 32/32。 |
| Qt Quick | 100% 与 150% 全套各 87 通过，另有壁纸会话重开与混合 DPI；帮助专项在 100%/150%/200% 各 5/5（含初始化与清理）验证懒展开、Esc、悬停、焦点、切换、文本显示。 |
| 桌面原版二进制 | `--verify-help` 和 `--verify-ui` 均在 100% 与 150% 退出 0；`--verify-runtime`、`--verify-recovery`、`--verify-queue`、`--verify-library-workflow`、中文与英文 `--verify-study-archive` 均退出 0。 |
| 处理工具冒烟 | 176 项，171 通过、5 受阻、0 失败（退出码 2）。缺少 OpenCV 三项，转写及人声分离缺对应运行时/验证模型。 |

旧 PDF 依赖弃用警告、资料库引用确认窗的旧隐式宽度绑定告警未在本轮改动；缺签名插件鉴权夹具故未实跑该生命周期。未验证 Windows 原生界面、资源管理器、实机 DPI、安装、签名、原位升级或回滚；帮助离线可用不代表更新和某些具体工具无需网络或依赖。留在本机源码候选阶段，不擅自发布。

## 3.1.0 源码候选 R3 · 2026-12-16

2026-12-16。Linux x86-64 / Debian 13、Qt 6.8.2 Release、离屏软件渲染，临时 HOME 和合成资料。核心验证在禁止互联网套接字的进程树中完成，未接触用户本机、安装环境或真实文档。不是 Windows 实机验收。

### 查看器专项

- **114 种后缀逐一实际打开**，另有 7 个确切文件名。每个格式使用对应内容样本，不用改名后的同一个 TXT，不把未知格式兜底计入。独立 CLI 共 121/121。独立测试入口重用构建后的生产 Qt 对象、QML 资源、控制器和 Python 工作进程，100% 亮色和 150% 窄窗深色各跑 121 种输入，均通过，见《查看器支持格式.md》末尾。在 QA 样本集合检查源 SHA-256 和修改时间。
- **显示与导航**：真正的两页 PDF 渲染和翻页；真实 Word/ODF 标题、段落及表格与原生结构控件；PPT/ODP 页切换、Excel/ODS 按工作表与查找到对应坐标；EPUB/FB2 内部目录和跨章查找，HTML/XHTML 安全结构阅读与原文切换。Ctrl+F、Enter/Shift+Enter、Ctrl+= 与 Ctrl+0、目录真实定位；显示属性分离，不把预览说成完整 Office 排版。
- **读取和安全边界**：已验不同编码和手动覆盖、UTF-8 跨页汉字及 UTF-16 代理对、双向查找与回绕、未知纯文本/十六进制、文件变动快照拒绝、缺失/错误格式/老办公格式提醒、约束外部引用；HTML 和 Office 不执行内容，文档在同一输入目录不产生新文件。非 PDF 流式取消后保留已打开视图，不新增处理任务。
- **上限与性能**：2 MiB 以上切原文分段，128 MiB 以内文字可做有界全文件查找；超过后仅查当前段，2 GiB 稀疏样本首尾读取通过，2 GiB+1 拒绝。Linux Python 模块、热缓存，128 MiB UTF-8 中文样本末端命中约 0.58 秒、完整未命中约 0.58 秒，峰值 RSS 约 15 MiB；不含子进程启动与桌面渲染，不代表 Windows 磁盘或实际端到端性能。另测六种编码各样本的 7,200 次窗口跨界查找/位置。
- **测试和分发**：查看器模块与请求接口合计 285 项专项通过。Qt Quick 控件专项在 100% / 150% / 200% 各 14 项（含设置/清理，使用测试服务）。独立离线 wheel 不安装，解包后实际跑 EPUB、RTF、MD、HTML、XLSX、PDF 路由、Swift、流式 TXT 和未知二进制共 9 项。

### 整套回归

| 项目 | 实测 |
| --- | --- |
| Python | 全套 1,250 通过、11 跳过、40 条依赖警告；最后追加的手动编码回归包含在最终 285 项专项中。跳过项为 8 项 Windows 专属与缺 FSRCNN / iPhone HEIC / Fujifilm EXIF 夹具。 |
| C++ / Node | CTest 16/16，Node 32/32；桌面编译成功。 |
| Qt Quick | 100% / 150% 全套各 82 项通过，另有壁纸重开和混合 DPI 两组通过。 |
| 离屏桌面 | `--verify-ui` 100%/150%，`--verify-runtime`、`--verify-recovery`、`--verify-queue`、`--verify-library-workflow`、中英两路 `--verify-study-archive`。均退出 0。 |
| 176 个文件处理工具 | 171 通过、5 受阻、0 失败，退出 2；3 项缺 OpenCV，转写与人声分离缺专用模型/运行时。 |

保留旧 PDF 依赖弃用警告和资料库引用确认窗隐式宽度绑定告警。签名插件验证缺少夹具。Windows 原生多选、资源管理器拖放、长路径、高 DPI/显卡、多屏及真实安装、签名、原位升级、回滚均待验。未发布、未推送、未动用户电脑。

## 3.1.0 源码候选 R2 · 2026-12-16

2026-12-16。Linux x86-64，Debian 13，Qt 6.8.2，Release，离屏软件渲染。用临时目录和合成文档测试，不接触实际用户文件；核心回归在禁用互联网套接字的测试进程树中运行。**不是 Windows 真机或安装包验收。**

### 文档查看器实测

- **应用原版入口**：新编译的桌面程序在 100% / 150% 各跑一次 `--verify-ui`，均退出 0。真实菜单路由与搜索回调打开中文路径 Markdown，切到原文；取消在读文件后打开保留高精度数字及重复键的 JSON；多选 TSV 查到 B3，旧 DOC 得到另存建议；把两页 PDF 移交原阅读器并检查渲染文件。处理队列、工作区输入、原件字节、目录文件列表均未变化。
- **独立 26 格式桌面复核**：另用测试入口重新链接同一套正式 Qt 对象及 QML 资源，驱动真实控制器和 Python CLI，而非模拟返回值。100% / 150% 两档各 26/26，无查看器 QML 警告。覆盖 DOCX/ODT 正文、多工作表 XLSX/ODS、幻灯片 PPTX/ODP、文本与数据格式。复核切换分节、单元格查找 D3、Markdown 及 JSON 两种视图、HTML 源码与公式按文本显示、取消切换、拒绝不支持的文件；PDF 两页实际渲染及翻页，截断与加密样本分别给中文提示。独立入口仅用于复核，不随补丁交付。
- **文件与上限**：49 份常规与异常样本（含实际生成的 Office 包、由 LibreOffice 转出的 ODF）经工作进程复核，全部源文件 SHA-256 和修改时间保持不变。另验 2 MiB 文本达显示上限时有提示、超过 64 MiB 的 Office 及超过 256 MiB 的 PDF 拒绝、101 张幻灯片仅显示前 100 张、超长正文截到 25 万字、400×100 工作表截到 3 万格；均有边界提示。
- **控件与工作进程**：新增 Python 专项 77 项（文本 38、Office 19、入口 20），已计入全套。Qt Quick 查看器控件专项在 100% / 150% / 200% 各 9 项通过（含初始化、清理；控件测试使用测试服务）。覆盖长行、跨段查找、代理对、3 万格、空表、快捷键及网络拖入过滤。另离线生成并在临时目录展开 Python wheel，独立验证格式清单及 MD、XLSX、PDF 路由可用。
- **范围**：仅 PDF 按原页显示。Office 系列是只读内容预览，不承诺原版式、完整隐藏样式或公式计算。JSONL/NDJSON 等为源文本。旧式 DOC/XLS/PPT、RTF、宏格式及加密 Office 暂不支持。详细清单见《查看器支持格式》或 `docs/maintenance/DOCUMENT-VIEWER.md`。

### 回归与待验

| 项目 | 结果 |
| --- | --- |
| Python 全套 | 1,043 通过，11 跳过，40 条警告。8 项 Windows 专属，另缺 FSRCNN 模型、iPhone HEIC 与 Fujifilm EXIF 样本。 |
| C++ / JS | Release 构建成功，CTest 16/16，Node 32/32。 |
| Qt Quick 整套 | 100% 与 150% 主套件各 77 项通过（含初始化与清理）；壁纸重开和模拟混合 DPI 两组也通过。 |
| 桌面离屏 | `--verify-runtime`、`--verify-recovery`、`--verify-queue`、`--verify-library-workflow`、中英两路 `--verify-study-archive` 均退出 0。签名插件生命周期因缺夹具未执行。 |
| 处理工具冒烟 | 176 项，171 通过、5 受阻、0 失败，退出码 2。3 项缺 OpenCV，转写缺语音运行时及验收资料，人声分离缺匹配模型/运行时。查看器不是处理任务，另测。 |

保留原有 PDF 依赖弃用警告、资料库引用确认对话框的隐式宽度绑定告警。未验证 Windows 原生选择器、资源管理器拖放、特殊权限、长路径、物理多屏、安装包、签名、原位升级或回滚。未安装、未提交远程、未打标签、未发布。

## 3.1.0 源码候选 R1 · 2026-12-16

对照 3.0.7 R13。Linux x86-64 / Debian 13，Qt 6.8.2、Release、离屏软件渲染，Python 3.12.16、SQLite 3.55.0。合成测试资料、临时库和独立应用目录。**未在用户电脑部署，未打包 Windows 安装程序，未创建公开版本。**

### 集成结果

| 项目 | 实测 |
| --- | --- |
| 版本与构建 | CMake + Ninja 桌面 Release、C++ 测试与 Qt Quick 测试构建成功，增量构建复查无待编译项。worker CLI 为 3.1.0。 |
| Python 全套 | 966 通过，11 跳过，40 条警告。跳过：8 项仅限 Windows（替换文件、共享模式、UNC、长路径、3 项 NTFS 来源流、引擎布局），另缺 FSRCNN、iPhone HEIC 和 Fujifilm EXIF 指定样本。 |
| C++ / JS | CTest 16/16，含任务草稿与内置更新桥；Node 32/32。 |
| Qt Quick | 100% 和 150% 缩放，主控件套件各 68 项通过（含初始化/清理），壁纸重开及模拟混合 DPI 两组也均通过。 |
| 真实桌面流程 | 100% 和 150% 的 `--verify-ui` 均通过。历史筛选、重用非默认参数、错误类型拦截、取消、选择原件子集、变动拒绝、稍后加文件、手动执行才有新产物，使用真实文本合并任务。 |
| 归档与复习 | `--verify-study-archive` 的英文扫描件 100%、简中扫描件 150% 均通过。真实 Tesseract OCR、选择入库、本批检索、两份来源、勾选与进度、默认匿名、离屏剪贴板与精确 TXT 回读、过期拒绝、返回原件第 2 页、重载和原件哈希检查。遮词、揭示、重遮与待复习筛选另由 Qt 控件测试。 |
| 其他综合自检 | `--verify-runtime`、`--verify-queue`、`--verify-recovery`、`--verify-library-workflow` 均退出 0。未提供正式签名插件夹具，运行时中对应生命周期子项跳过。 |
| 第二次独立核对 | 中文空格路径「发送到」两文件导入、快捷预设、真实 PDF 合并、转 WebP 和压缩为 JPG 均成功；PNG/PDF 混用于 PDF 快捷操作时按预期拒绝（退出 3），四个原始文件 SHA-256 未变。125% 视觉自检通过 294 个图标采样、深浅主题、壁纸、紧凑窗口及减少动态效果检查。 |
| 工具冒烟 | 注册 176 项，171 通过、5 受阻、0 失败，脚本因受阻项返回 2，**不等于发布门禁全绿**。OpenCV 缺失阻断主体抠图、超分、二维码读取；转写和人声分离缺规定的可选运行时、模型或验收音频。合成 ONNX 模型另行实际推理及关闭遥测检查通过，不代表真实模型音质。 |

### 速度与一致性

- 176 个实际工具，用 309 组输入 × 4 种普通/预设规则独立对比，共 217,536 次判定，状态、诊断和有序行号与 R13 一致。另对真实队列控件注入 2,048 条元数据，420×510 逻辑像素、100/125/150/200% 离屏鼠标操作可在第 1、513、1561、2048 行循环定位，重排或清空重置，无隐式删除。
- 合并树上用 176 项目录和 2,048 条同后缀图片元数据进行 Qt JS 对照，兼容性计算中位数 111.8 → 3.6 ms；测试先对齐完整结果，计时仅含摘要与目录判定，不含展开所有未查看的冲突行、磁盘、绘制或转码。共享主机调度存在噪声。
- 在独立性能分支（R13 + 批量优化和定位，非最终合并树）插桩测试 2,048 份实际 5×5 PNG。单核绑定，预热后 7 轮中位数：导入处理 382.4 → 166.3 ms，重排 329.3 → 103.1 ms，移除 428.2 → 109.5 ms。**8 项移除样本反而 79.4 → 94.8 ms**。只计同步处理入口，不含到界面完成呈现的时间；分支明细见 `docs/maintenance/WORKSPACE-PERFORMANCE.md`。
- 资料库：核对 Unicode 15.0 的 1,114,112 个码位和 18,000 组随机摘录，旧版偏移及命中一致。复用 R13 生成的索引，测试 20 份 UTF-8 / UTF-16 与字幕文件的 9 次查询，包括同尺寸同修改时间改写，结果与基线直接搜索一致。此项是**重新执行检索**的行为，不能推断仅靠界面快照就能发现同尺寸同时间改写。

每版、每个关键词测两批，每批 8 轮，合并 16 个样本取中位数。每批先由 R13 为 144 份 TXT（12,182,460 字节）建立临时 FTS5 缓存，两版交替调用真实 `search-project` 子进程。每次复用 144 条缓存；返回值、上限及所有输入哈希一致。时间含 worker 启动，单位 ms；共享机计时不能代表 Windows 实机。英文对照项没有提速。

| 关键词 | 返回条数（100 为截断） | R13 | 3.1.0 |
| --- | ---: | ---: | ---: |
| 积分 | 10 | 196.73 | 167.09 |
| 数 | 100 | 193.97 | 161.86 |
| 未有 | 0 | 183.90 | 167.81 |
| SCHOOL | 100 | 179.26 | 189.98 |

### 复测与边界

- 在已准备依赖的本地隔离目录运行：`python -m pytest -q -ra -p no:cacheprovider tests`、`node --test tests/*.mjs`、`ctest --test-dir <桌面构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <空目录> --report <报告路径>`。Qt Quick 由 `tests/visual` 单独构建，设置 `QT_SCALE_FACTOR=1` 或 `1.5` 后用 CTest 验证。中英文归档使用 `FORMABOX_VERIFY_STUDY_ZH=1` 或 `0`。含剪贴板的测试必须在隔离离屏环境或专用会话运行。
- 性能复现：`python tests/bench_study_search.py --baseline-worker <R13源码>/worker --rounds 8`，按上述方式重复两批。批量对照见 `tests/bench_workspace_catalog.py`，另存 R13 的 `AllToolsState.js` 及同一套工具清单后运行。
- 早期一次常规测试被环境保护中止，未据此报通过，也没有据此判断具体网络来源。最终全量 Python 及集成自检在额外限制试验进程和子进程仅可创建本地 Unix 套接字后运行；更新测试使用离线夹具，未访问正式发布服务、未下载或执行安装器。此限制属于测试环境，并非产品级系统隔离承诺。
- 已知警告：PDF 库部分旧参数将弃用；Qt SDK 配置时报告部分静态插件目标不可见、旧时间接口弃用，动态运行验证已过。运行时专门模拟缺页预览会打印图片缺失；R13 已存在的「移出资料库引用」确认窗 `implicitWidth` 绑定循环提示仍可见，原关联修复测试通过，后续需单独复验尺寸。未通过屏蔽日志掩盖警告。
- 待验：Windows 10/11 x64 实体环境、真实安装及原目录升级/回滚、来源标记、网络/长路径、原生另存与跨应用剪贴板、真实多屏/显卡、签名插件和可选模型均未在本轮验收。保留原发布门禁。

## 本机 R13 验收 · 2026-12-16

Windows x64，MSVC、Qt 6.8.3、CMake、Ninja、Python 3.11。根目录无 Git 元数据。从本地发布副本的 `3b871359` 导出隔离基线，对唯一累计补丁 `omnora-3.0.6-roadmap.patch` 执行 `git -c core.whitespace=cr-at-eol apply --check` 后应用。对本机的三份记录仅合并新增段落。备份、变更清单及日志保留于本机 `.dev/r13-307/`。

- `scripts/build-windows.ps1 -TestOnly` 的离线依赖准备缺少 setuptools>=68。改用本机已有测试环境，校验加载隔离源码 3.0.7 后执行 `python -m pytest -q -ra tests`。首轮 950 通过、3 失败、21 跳过。原生权限复验两项目录联接通过，另有 3 项可运行。Windows 不允许在读取句柄打开时替换原件，故同路径换件测试在路径快照后、打开前实际替换，并同时断言换件完成和读取被拒。原有非 Windows 时序保留。复跑涉及的 11 个测试文件，200 通过、0 失败、18 跳过。按用例合并为 956 通过、0 失败、18 跳过，涉及链接权限、文件名和文件系统语义。
- `cmake --build build/windows-r13-307 --parallel 6` 和隔离安装成功。首次 CTest 未配置 Python 且更新缓存复用失败。设置 FORMABOX_PYTHON，使用独立本机临时目录后，`ctest --test-dir build/windows-r13-307 -C Release --output-on-failure` 最终 15/15。更新测试使用离线传输样本。
- `node --test tests/*.mjs` 30/30。Windows 离屏软件渲染运行 `OmnoraVisualLabTests.exe`，100% 与 150% 各 53/53。
- Windows D3D11 隔离运行 `Omnora.exe` 的 `--verify-visual-ui`、`--verify-ui`、`--verify-recovery`、`--verify-queue`、`--verify-study-archive`、`--verify-library-workflow` 均通过。`--verify-runtime` 前两次在选区复制遇到 OLE 0x800401d0，仅分隔模拟点击后又遇到页面刷新使按钮暂不可用。Windows 自检现等 300 ms 且页面和按钮就绪后才进行下一次模拟点击，保留真实写入和读回断言，不改用户复制行为。最终复跑返回 0，整页和选区摘录、搜索与命中页码、工作流审批和脱敏导出通过。
- 未验正式安装、升级及回滚、真实联网更新、跨应用剪贴板粘贴。未推送、未发版。

## 3.0.6 后续 3.0.7 R13 云端复测

Worker CLI --version 实跑为 3.0.7。全量 Python：961 通过、11 跳过。CTest 15/15、Node 30/30，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存、独立复核及匿名回执均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

更新面板 Qt Quick 100% / 150% 为 8 / 8 项通过，日志面板为 12 / 12 项通过（均含初始化与清理）。测试用例覆盖同版本重验和离线复用、坏缓存不能冒充；日志专项 CTest 和运行时入口覆盖单任务隔离、选项/过期预览拒绝及 TXT/JSON 保存回读。

命令：`python -m pytest -q -ra`（更新模块及其余用例分两次运行）、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 3.0.7 R12 云端复测

Worker CLI --version 实跑为 3.0.7。全量 Python：936 通过、9 跳过。CTest 15/15、Node 30/30，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存、独立复核及匿名回执均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

更新面板 Qt Quick 100% / 150% 为 7 / 7 项通过，日志面板为 10 / 10 项通过（均含初始化与清理）。日志专项 CTest 和运行时入口回归覆盖不同范围、摘要、旧预览拒绝及保存回读。

命令：`python -m pytest -q -ra`（更新模块及其余用例分两次运行）、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 3.0.7 R11 云端复测

Worker CLI --version 实跑为 3.0.7。全量 Python：925 通过、9 跳过。CTest 15/15、Node 30/30，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存、独立复核及匿名回执均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

更新面板 Qt Quick 100% / 150% 各 6 项（含初始化与清理），含实点交互；历史预览两档各 9 项（含初始化与清理），含未开历史抽屉时首次调用与鼠标勾选。日志专项 CTest 和运行时入口断言覆盖了不同范围、摘要、拒绝过期预览及保存回读。

命令：`python -m pytest -q -ra tests`、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 3.0.7 R10 云端复测

Worker CLI --version 实跑为 3.0.7。全量 Python：925 通过、9 跳过。CTest 15/15、Node 30/30，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存、独立复核及匿名回执均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

命令：`python -m pytest -q -ra tests`、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 3.0.7 R9 云端复测

Worker CLI --version 实跑为 3.0.7。全量 Python：816 通过、8 跳过。CTest 14/14、Node 30/30，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存、独立复核及匿名回执均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

命令：`python -m pytest -q -ra tests`、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 3.0.7 云端复测

Worker CLI --version 实跑为 3.0.7。全量 Python：795 通过、8 跳过。CTest 14/14、Node 29/29，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存、独立复核及匿名回执均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

命令：`python -m pytest -q -ra tests`、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 R7 云端复测

全量 Python：771 通过、8 跳过。CTest 14/14、Node 29/29，Qt 工作台 100% / 150%、任务队列与恢复、运行时、资料库工作流、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成、备件另存及独立复核均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

命令：`python -m pytest -q -ra tests`、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 后续 R6 云端复测

全量 Python：761 通过、8 跳过。CTest 14/14、Node 28/28，Qt 工作台 100% / 150%、任务恢复、运行时、资料库工作流自检、中英文学习归档均退出 0。运行时自检未配置正式签名插件夹具，该子项跳过。

发布所用 worker 冒烟：176 项覆盖，171 通过、5 受阻、0 失败。原目录核验、补交单生成及独立复核均实际通过。受阻项为云端缺可选组件：image.subject_cutout、image.super_resolution、image.qr_scan、audio.transcribe、audio.vocal_onnx。

命令：`python -m pytest -q -ra tests`、`node --test tests/*.mjs`、`ctest --test-dir <二进制构建目录> --output-on-failure`、`python -X utf8 -B tests/smoke_tools.py --scratch <临时目录> --report <报告.json>`。学习归档使用 `FORMABOX_VERIFY_STUDY_ZH=0/1` 区分英中测试。Linux Qt 软件渲染；不代表 Windows 安装态或系统隔离已验。

## 3.0.6 线上安装与升级 · 2026-12-15

Windows 发布构建的 Worker 回归 632 项通过、6 项跳过，CTest 11 项通过。安装态通过运行时验证和 170 项工具实跑，0 失败。HEIC 导出和 ONNX 分轨因缺少可选组件跳过。0.9.0 至 3.0.5 的 13 组升级与回滚均通过。 [Windows 发布验证](https://github.com/astra-xr/Omnora/actions/runs/49329232819) · [校验值及本机记录](maintenance/RELEASE-3.0.6.md)

## 3.0.6 Windows · 2026-12-14

Windows x64，MSVC、Qt 6.8.3、Ninja Release。CTest 11 项，Qt Quick 两档缩放各 17 项，Node 24 项，均通过。D3D11 视觉与工作台自检通过。运行时自检在 PDF 摘录阶段因剪贴板不可用返回 3，换环境重试仍未通过。[命令和分项结果](maintenance/RELEASE-3.0.6.md)


## 3.0.5 工具目录滚动图标 · 2026-12-14

旧版在 11 个滚动位置中，浅色 9 个、深色 6 个位置的图标或星标 SVG 地址与起点不同，观察到加载中状态。修复后 Windows x64 Release 运行 .dev/buttons-305/build.cmd，CTest 11 通过。OmnoraVisualLabTests.exe 在 100% 和 150% 缩放各 17 通过，覆盖深浅主题下的隐私工具列表。D3D11 下 --verify-visual-ui 与 --verify-ui 均通过，图片分类上下滚动 9 帧，294 个可见图标样本均有笔画。最终 47 次通过，0 失败，0 跳过。未跑 worker 全量回归。dist 与验收程序 SHA-256 一致，备份位于 .dev/buttons-305/pre-icon。

## 3.0.5 分类悬停与工作台背景 · 2026-12-14

Windows x64 Release 运行 .dev/buttons-305/build.cmd，CTest 11 通过。Qt Quick 先复现旧版分类凸镜悬停不移动，修复后 OmnoraVisualLabTests.exe 在 100% 和 150% 缩放各 16 通过。D3D11 下 --verify-visual-ui 与 --verify-ui 均通过。用隔离设置与临时 PNG 比较右栏换图前后的像素，并检查深浅主题截图。共 45 次通过，0 失败，0 跳过。未重跑 worker 全量回归。项目 dist 与验收程序 SHA-256 相同。备份和截图分别位于 .dev/buttons-305/pre-tray 与 .dev/buttons-305/tray-captures。

## 3.0.5 工具目录折叠与凸镜回弹 · 2026-12-14

Windows x64 Release 运行 .dev/buttons-305/build.cmd，CTest 11 通过。Qt Quick 离屏测试先复现原版收起办公文档后的空白。修复后运行 OmnoraVisualLabTests.exe，100% 和 150% 缩放各 15 通过，覆盖连续两轮折叠、间距和内容高度、途中转向与减少动态效果。150% 初测跨帧取样误差已改为核对转向时的实际起点。D3D11 下 --verify-visual-ui 和 --verify-ui 均通过，增加分类凸镜停稳后位置和宽度偏差小于 1 逻辑像素的检查。最终 0 失败、0 跳过。未重跑 worker 全量回归。项目 dist 文件与验收程序哈希一致，备份位于 .dev/buttons-305/pre-fold。

## 3.0.5 凸镜悬停修正 · 2026-12-13

旧版 Qt Quick 测试复现设置行间隙回退，按钮中心单独停留未复现。Windows Release 构建运行 .dev/buttons-305/build.cmd，CTest 11 通过。隐藏窗口 QuickTest 首次无法显示，改为 Qt offscreen 运行 OmnoraVisualLabTests.exe，100% 和 150% 各 13 通过，覆盖横纵间隙、中心、文字、点击与移出。D3D11 下 --verify-visual-ui 和 --verify-ui 均通过。最终 0 失败、0 跳过。dist/Omnora.exe 与验收文件哈希相同。旧版本和原文件备份在 .dev/buttons-305/pre-hover。

## 3.0.5 本地玻璃按钮与窗口壁纸 · 2026-12-13

- Windows x64、Qt 6.8.3 MSVC、Ninja Release。运行 `.dev/buttons-305/build.cmd`，构建成功。`ctest --test-dir build/windows-buttons-305 -C Release --output-on-failure` 11 通过，0 失败，0 跳过。初次预构建缺少 Qt DLL 搜索路径，在临时脚本补齐 PATH 后重跑。
- `.dev/buttons-305/quick.cmd` 和 `.dev/buttons-305/quick.ps1 software` 以 offscreen 软件渲染在 100% 和 150% 缩放各 11 通过，0 失败，0 跳过。含凸镜坐标和对话框角色断言。离屏环境有 Windows 主题及字体目录警告。
- 在隔离设置下用 D3D11 运行 `Omnora.exe --verify-visual-ui` 和 `Omnora.exe --verify-ui`，2 通过，0 失败，0 跳过。中途一次继承 offscreen 环境变量导致两个程序未启动，独立 Windows 环境复跑正常。截图发现并修复宽窗口导入凸镜错位，复查深浅主题、窄窗口、导航、设置及壁纸。覆盖临时中文 PNG、无效路径保留原选择和恢复默认。未人工操作系统文件对话框或跨重启验证。
- 本地 dist/Omnora.exe 与验收文件 SHA-256 一致。项目启动器 `Omnora.exe --verify-visual-ui` 另返回 0，未输出日志，不重复计数。备份及日志在 `.dev/buttons-305`。本轮未改 worker，未跑后端全量回归、安装或发布。

## 3.0.5 安装包发布结果 · 2026-12-13

已把「发送到」实测与完整运行时自检拆为两个发布检查。本机用实际快捷方式启动，两个测试文件导入耗时 5.1 秒，缺一个文件时按预期退出 3。本机后续两次直接运行完整自检遇到 Windows 剪贴板不可用，失败在 PDF 摘录校验。GitHub Windows 安装态的完整自检和「发送到」验证均通过。

v3.0.5 指向 `5e46b0d`。发布构建 Worker 632 项通过、6 项跳过，CTest 11 项通过。安装态 170 个工具实跑通过，HEIC 和 ONNX 分轨因缺少可选组件跳过，0 项失败。从 0.9.0 到 3.0.4 的 12 组历史版本升级与回滚均通过。公开安装包的 SHA-256 为 `713a55806cd40ac7bea96108a9af9b200bde50e2af81710f7a0e68b04d141991`。[GitHub Release](https://github.com/astra-xr/Omnora/releases/tag/v3.0.5) · [Windows 发布验收](https://github.com/astra-xr/Omnora/actions/runs/49080004565) · [GitHub Pages](https://astra-xr.github.io/Omnora/download/)

## 3.0.5 本地替换与公开发布 · 2026-12-13

- 用 `.dev/publish-305/rollout.py prepare` 和 `apply` 备份并核对项目启动器与 dist，共 40 个替换或新增文件。通过更新后的启动器运行 `--verify-visual-ui`、`--verify-ui`、`--verify-runtime`，均退出 0。引擎目录和用户数据保留。
- 发布副本的 Node 测试首次发现一处 PDF 测试依赖 CRLF。统一换行后，`node --test` 24 项通过。
- GitHub Windows Python 3.12 首轮 Worker 13 项失败，路径与句柄的 `st_ctime_ns` 含义不同。统一 Windows 文件创建时间后，Windows 和 Linux 的 Worker CI 通过。本机运行文件快照、CSV、图片拼回、JSON、文本和哈希清单专项测试，132 项通过、1 项符号链接权限跳过。另用本机 Python 3.13.18 复现旧时间戳差异，确认修复后读取结果一致。源码与 dist 的 6 个 Worker 文件摘要均已核对。
- GitHub Pages 部署完成，线上首页、下载页与 3.0.5 新截图均返回 200。后端修正后的线上构建见 [Windows 安装包工作流](https://github.com/astra-xr/Omnora/actions/runs/49068818995)、[常规 CI](https://github.com/astra-xr/Omnora/actions/runs/49068819057)。
- 该轮线上安装包验证因旧冒烟脚本缺少 31 个新增工具而停止。补齐实际输入与输出断言后，用项目 dist 运行 `python -B tests/smoke_tools.py --scratch <临时目录> --report <报告>`，170 通过、0 失败、2 缺模型。使用本机已校验的 FSRCNN 模型补跑图片超分通过，去重后 171 通过，ONNX 分轨 1 项缺模型。补齐样本后的 [Windows 发布工作流](https://github.com/astra-xr/Omnora/actions/runs/49072921709)。

## 3.0.5 正式玻璃界面 · 2026-12-13

Windows x64，MSVC 19.44，Qt 6.8.3，Intel Iris Xe D3D11，Python 3.11。以下验收资料位于 `.dev/glass-305/`。当前目录 `git status -sb` 无 Git 元数据。已备份 385 个源码树文件到 `before.zip`，摘要见 `before.json`。交接包的 67 份最终摘要、当前包的 34 份校验和及 01 的 27 份 LF 基线均匹配。补丁 SHA-256 为 `25d82ec72c1b7892156786f86c38cd3e387df816b8f2b43dcc1cbb6835a611de`。在隔离副本及开发树依次执行 `git -c core.whitespace=cr-at-eol apply --check <01绝对路径>`、正式应用和反向预检。27 项修改、38 项新增，无冲突。除本节等维护记录外，开发树全部原有文件及补丁内容已逐项核对。

- Release 在隔离源码上运行 `cmake -S .dev/glass-305/source -B build/windows-glass-305 -G Ninja -DCMAKE_BUILD_TYPE=Release -DOMNORA_BUILD_TESTS=ON`，另指定本机 Qt、Ninja。执行 `cmake --build build/windows-glass-305 --parallel 6` 和 `cmake --install build/windows-glass-305 --config Release --prefix <stage绝对路径>`。Qt 部署初用相对路径失败，改绝对路径通过。`ctest --test-dir build/windows-glass-305 -C Release --output-on-failure` 11 项通过，`node --test` 传入 tests/test_*.mjs，24 项通过。未生成安装包。
- 独立暂存版分别运行 `--verify-visual-ui`（100% 和 150%）、`--verify-ui` 及 `--verify-runtime`。均通过。运行时自检在沙箱内创建 AppContainer 失败，沙箱外重跑退出 0，签名插件生命周期通过。截图在 `captures/` 及 `captures-100/`。首页、全部工具、图片分类及外观设置实拍可见纹理，未见实验室入口。独立 tests/visual QuickTest 隐藏窗口未能曝光，改用 Qt offscreen 软件渲染，100% 和 150% 各 9 项通过。
- 只在隔离副本增加临时指针与位置采样。初次固定等待 520 ms 未能覆盖完整动画，另一次缩放试验未捕获第二个悬停点。默认 D3D11 连续采样确认光斑随指针从 272.625 移至 690.65，帧差限定在分类条。凸镜横坐标自 0 越过目标到 171.03，最终回到 168.75。观察到 14 次位置变化，采样首帧 1023 ms，结束 1239 ms，尚不能据此判断常态流畅性。见 `new-d3d11-motion4/1--verify-visual-ui.log`。探针已移出暂存目录，标准源码已还原并重建。
- 后端离线建环境时先后遇到 LibreOffice 内置 Python、缺少构建依赖的问题，改用 Python 3.11 和本机已有依赖。全量 `python -m pytest -q -ra tests` 在沙箱内 626 通过、2 项目录联接创建失败、8 跳过。沙箱外 `scripts/build-windows.ps1 -TestOnly -Python <Python311> -Wheelhouse <本机离线目录>` 配合 `PYTEST_ADDOPTS` 选取新增模块和 junction 用例，67 通过、2 跳过、567 未选。另运行 `python -B -m pytest -q -ra -p no:cacheprovider tests/test_project_search.py tests/test_tree_inventory.py tests/test_batch_handoff.py -k "link or incremental"`，7 通过、3 跳过、9 未选，硬链接通过。按用例去重 629 通过、0 遗留失败、7 跳过（5 项符号链接权限，2 项 Windows 不支持的文件名）。参见 `pytest.log`、`native-selected.log` 和 `links.log`。

## 3.0.5 本地交接累计补丁 · 2026-12-13

Windows x64，MSVC 19.44、Qt 6.8.3、Python 3.11。开发目录缺少 Git 元数据。交接 ZIP 的 SHA-256 为 `09cf20803d97f90574bf566e44a11012c4a0e0eaae24ad653fb3ffe5d6c5c3e2`。核对 PDF 复习包代码、现有清单和 LF 指纹后，仅使用 `01-仅已装PDF稳定性批次.patch`。先在隔离副本执行 `git -c core.whitespace=cr-at-eol apply --check <补丁绝对路径>`，应用、反向检查和 67 个目标文件摘要校验通过，再检查并应用至开发树。原文件及维护文档备份在 `.dev/handoff-305/before/`，新增列表为 `added.txt`，两处 Windows 修正前的补丁文件在 `patch-original/`，最终补丁范围摘要在 `final.json`。

- 隔离副本执行 `scripts/build-windows.ps1 -TestOnly -Python <本机 Python> -Wheelhouse <离线依赖目录>`，首轮 562 通过、2 失败、5 跳过。CSV 异常引号测试因 Windows 文本模式重复写入回车，改用字节写入固定 CRLF。目录树清单在 Windows 读到缓存的设备号和文件标识均为 0，改用不跟随链接的 os.stat 获取真实子目录标识，保留扫描期间目录变更检查。
- 在同一环境运行 `python -B -m pytest -q -ra -p no:cacheprovider --tb=short tests/test_csv_compare.py tests/test_csv_compare_options.py tests/test_tree_inventory.py`，24 通过、0 失败、2 跳过。首轮两项失败均已通过。按用例去重汇总 564 通过、0 遗留失败、5 跳过，修复后只回归相关模块。3 项缺少符号链接权限，2 项使用 Windows 不支持的文件名字符。日志见 `.dev/handoff-305/testonly-final.log` 与 `retest.log`。
- `cmake -S .dev/handoff-305/source -B build/windows-handoff-305 -G Ninja -DCMAKE_BUILD_TYPE=Release -DOMNORA_BUILD_TESTS=ON` 另指定本机 Qt 和 Ninja。执行 `cmake --build build/windows-handoff-305 --config Release --parallel 6`、`ctest --test-dir build/windows-handoff-305 -C Release --output-on-failure`，10 通过。Node 传入全部 19 个 mjs 文件运行 `node --test`，19 通过。独立暂存版 `--verify-ui`、`--verify-runtime`、`--verify-install`、`--verify-recovery`、`--verify-queue`、`--verify-pdf-soak` 均退出 0。最终 `cmake --install` 暂存树检查 244 个文件，未发现项目测试文件或测试程序。本轮未生成安装包。
- 隔离 Qt 验收入口调用实际 QML 的 chooseTool、setParam 和 submitSelected，经预检、队列和 worker 提交四个作业。工具目录 167 项。137 × 91 RGBA 图切为两行三列，乱序拼回后 49868 字节一致。SRT 三段起点为 0、12.5 和 70.125 秒，ffprobe 读到首句时间 250、12750、70375 毫秒，各持续 1500 毫秒。混合纸型 PDF 原第 1、2 页后插入空白页，PDFium 确认新第 2、4 页全白，尺寸、裁切框和 0°、90° 方向与各自前页一致。五份原件 SHA-256 全部一致。详见 `.dev/handoff-305/new-software-tasks/1--verify-ui.log`、`task-validation.log` 和 `cases/output/`。验收入口只用于独立副本，标准构建已还原。

## 3.0.5 · 本机 PDF 复习包与导出权限回归

2026-12-12，Windows 11 x64，MSVC 19.44、Qt 6.8.3、Python 3.11。根目录没有 Git 元数据。核对累计补丁 41 项合入摘要后使用独立源码目录 `.dev/pdf-review-305/source` 及 Release 构建目录 `build/windows-pdf-review-305`。日志均在 `.dev/pdf-review-305/`。

- 执行 `cmake -S .dev/pdf-review-305/source -B build/windows-pdf-review-305 -G Ninja -DCMAKE_BUILD_TYPE=Release -DOMNORA_BUILD_TESTS=ON`，另指定本机 Qt、Ninja 路径。执行 `cmake --build build/windows-pdf-review-305 --config Release --parallel 6` 和 `ctest --test-dir build/windows-pdf-review-305 -C Release --output-on-failure`，10 通过、0 失败、0 跳过。首次部署时 Qt 拒绝相对前缀，改用 `cmake --install build/windows-pdf-review-305 --config Release --prefix <stage 绝对路径>` 后成功。用 `node --test` 传入全部 19 份 mjs 测试，19 通过。
- 从隔离源目录执行 `scripts/build-windows.ps1 -TestOnly -Python <Python 3.11> -Wheelhouse <离线依赖目录>`，初次 348 通过、0 失败、3 跳过。修复拒写后用 `python -B -m pytest -q -p no:cacheprovider tests/test_pdf_review_bundle.py tests/test_pdf_match_pages_export.py tests/test_pdf_reading_notes.py` 复验 34 项全部通过。再跑完整 TestOnly，351 通过、0 失败、3 跳过。两项缺符号链接创建权限，另一项要求 Windows 禁用的文件名字符。专项已包含在全量统计中。
- 独立暂存程序软件模式执行 `--verify-install`、`--verify-recovery`、`--verify-queue`、`--verify-ui`、`--verify-runtime`、`--verify-pdf-soak`、`--verify-native-plugins`、`--verify-library-workflow`、`--verify-image-privacy` 和 `--verify-tray`，10 项退出 0。覆盖旧响应拒收、同名文件续读隔离、固定页缩放和交换、搜索范围、按键、摘录、批注撤销重做、预检、书签去重、选页和复习 ZIP。双渲染对照和内存序列见[性能记录](maintenance/PDF-READER-BASELINE.md)。
- `reading.py` 用本机 Tesseract 识别三页中文合成扫描件，关键词「复习」命中第 1、3 页，标题附近有误识别字符。系统 LongPathsEnabled 为 0，最初测试夹具创建长目录失败，改用项目 extended_path 创建夹具后，将未加前缀的 341 字符中文、空格及 emoji 路径交给阅读器。打开、搜索、批注另存、重新打开、导出复习包和核对源文件摘要通过。搜索和预检后替换测试副本，旧签名的渲染、PDF 导出和复习包导出均被拒绝。
- 独立 Qt 验收副本仅修改自检入口，使用相同阅读器与后端。执行 `probe.ps1`，保存草稿后进程以 77 异常退出，第二进程重开时先提示，手动恢复后书签内容正确。六次渲染中关闭并切换同名异文档通过。另执行 `probe.ps1 -Modes ocr`，从阅读器确认 OCR、重开副本、搜索、按两条书签导出。重新解包核实 PDF 两页均含关键词，Markdown 保留便签和两条书签，CSV 将原 1、3 页映射为 1、2 页。导出后草稿仍标为未保存。日志目录为 `profile-2713c8` 和 `profile-d12ac5`。
- `probe.ps1 -Modes output` 证明桌面写入被 Windows ACL 拒绝时显示错误，改用可写目录产生一个新结果，原有同名文件完整。直接调用后端时，沙盒内首次权限夹具未阻止写入，实机复测发现 Python 临时文件逻辑在拒写后持续重试，结束该测试子进程。修复为随机名称独占创建并直接返回权限错误。重新运行 `output.ps1`，拒写目录和文件锁均返回 Windows 错误 5，清理临时文件，重试后 ZIP 校验通过。仅在新建的测试目录设置 ACL，完成后已恢复。

- 按 SHA-256 更新项目根启动器和 `dist` 共 7 个文件。`final/manifest.json` 包含原始及部署后摘要，`final/before/` 保存备份。使用项目启动器运行 `--verify-install`、`--verify-ui`、`--verify-runtime`、`--verify-recovery`、`--verify-queue`、`--verify-pdf-soak`，6 通过、0 失败、0 跳过。`dist/omnora-cli.exe --version` 输出 3.0.5。
- 最终后端的 D3D11 复测中，界面和 PDF 压力测试均通过。一次 `--verify-runtime` 在图片隐私混合批次队列检查处返回 3，当时安装测试也在运行。独立 `--verify-image-privacy` 与完整 `--verify-runtime` 复跑均退出 0，详见 `new-d3d11-final/` 和 `new-d3d11-retest/`。首次失败原因未确定。
- 用 `scripts/package-windows.ps1 -LocalNative`、现有 Qt、MSVC 运行库和 `dist/engines` 生成本机 x64 完整测试包。最终文件在 `final/native-installers/`，大小 511548406 字节，SHA-256 为 `304c2625c64e3dc386dcb387357d6b63e4fa26607fa534f330f0defeb287386c`。校验包内桌面程序、CLI、PDF 后端和 worker 版本文件与项目运行目录逐字节一致。执行 `scripts/test-windows-native-setup.ps1 -Setup <最终包> -PreviousSetup <3.0.4 Native 基线>`，在未注册的独立目录完成旧版安装、锁定文件回滚、解锁重试、CLI 版本核对及卸载，夹具个人文件保留。结果见 `final/native-migration.log`。

## 3.0.5 后续候选 · 云端 PDF 稳定性与复习

- 页面请求身份、旧回调拒收、撤销、草稿、复习包和实际扫描件英文 OCR 在 Linux 验证；Windows 实体交互、长路径与本机崩溃恢复待验。

## 3.0.5 后续候选 · 云端 PDF 阅读与选页增强

- 用实际 PDF 测搜索本地预览与剪贴板、整页适配切换和阅读键、手工重叠范围与书签另存，核对原 PDF 及未保存状态不变。Windows 实机待验。

## 3.0.5 后续候选 · 云端 PDF 命中页另存

- 实际生成 PDF 测范围页码复制、确认前不保存、新 PDF 保存、过期结果拒绝；后端验证非连续页复制、正文、裁切和旋转保留，原文件及已有副本不被覆盖。Windows 实机待验。

## 3.0.5 后续候选 · 云端 PDF 复习书签

- 在多页真实生成 PDF 中覆盖书签重命名、搜索命中批量书签、去重，以及 Markdown 导出时文件名的单次明确选择。Windows 实机待验。

## 3.0.5 后续候选 · 云端 PDF 搜索范围与导航

- 多页真实生成 PDF 实测包含式范围、起始大于结束拒绝、整词搜索、恢复全文及结果范围校验。独立 JS 覆盖历史上限、会话续读边界和源版本失效；Windows 实机待验。

## 3.0.5 后续候选 · 云端 PDF 阅读笔记

- 使用实际生成 PDF 验证中文和注释类型筛选、书签大小写不敏感、本页／整份文档 Markdown 导出、路径与原文件名未混入。不清除原 PDF 的未保存状态。Windows 实机待验。

## 3.0.5 后续候选 · 云端 PDF 批注整理与导出预检

- 真实生成 PDF 覆盖跨页批注、预检计数、正式导出与原件保留。Windows 实机待验。

## 3.0.5 后续候选 · 云端 PDF 搜索与摘录

- 32 页合成 PDF 由桌面打开，实际读取本页、复制选区／整页附来源，空白页禁用复制；后台测试覆盖 Unicode、长度边界、空页和页码。Windows 键盘、输入法和剪贴板交互待验。

## 3.0.5 后续候选 · 云端 PDF 会话内续读

- 两份 32 页 PDF 走桌面工作台普通打开、关闭和重开，分别保持第 14、22 页；指定第 1 页优先，文件变动后回到第 1 页；跳转记录和固定页不恢复。原件保持不变。Windows 实机待验。

## 3.0.5 后续候选 · 云端对读换页

- 使用 32 页合成 PDF 强制淘汰已固定页的预览文件。覆盖候选预览解码失败后保留原参考与主阅读位置，成功交换后按需重渲染，以及主阅读区前进／后退与原件不变。Windows 实体输入待验。

## 3.0.5 后续候选 · 云端固定页缩放

- 32 页合成 PDF 实际渲染验收固定侧适合／150%／200%，水平窗格位置可独立移动，主阅读区页码和宽度不变；预览淘汰后保留缩放，替换固定页恢复适合窗口。Windows 实体输入待验。

## 3.0.5 后续候选 · 云端 PDF 固定对读

- Linux Qt 6.8 Release ：使用 32 页 PDF 验证固定第 3 页、逐段跳到第 32 页并使第 3 页缓存文件移除、左侧对照仍已加载、替换及取消对照、源文件保持一致。Windows 键鼠验收待做。

## 3.0.5 后续候选 · 云端 PDF 阅读跳转历史

- Linux Qt 6.8 Release 构建通过；CTest 10 通过，Node 8 通过（含跳转历史和原 PDF 恢复回归），Python 后端 260 通过、7 跳过。
- `--verify-ui` 和 `--verify-runtime` 返回 0；真实 PDF 第 1→3→1→3 页均取得有效预览文件，按钮触发回退与前进；批注导出副本且原件不变。Windows 实体快捷键与交互仍待验。

## 3.0.5 · 本地 PDF 阅读恢复与签名插件复验

Windows x64，MSVC 19.44、Qt 6.8.3、Ninja、Python 3.11。项目根目录缺少 Git 元数据，使用 `.dev/local-305/source` 隔离构建。构建后逐文件核对主目录与副本的 219 份源码和测试文件。随后在主目录新增 `tests/test_pdf_reader_recovery.mjs`。本轮日志、修改前备份与部署文件摘要见 `.dev/local-305/`。

- 在隔离副本运行 `scripts/build-windows.ps1 -TestOnly -Python <本机 Python 3.11> -Wheelhouse <本地依赖目录>`。首次调用因离线依赖目录指向旧路径而中止。修正后安装 3.0.5 worker，后端 267 通过、0 失败、2 跳过。`tests/test_batch_handoff.py:97` 两项均因 Windows 账户缺创建符号链接权限跳过。
- 执行 `cmake -S .dev/local-305/source -B build/windows-local-305 -G Ninja -DCMAKE_BUILD_TYPE=Release -DOMNORA_BUILD_TESTS=ON`，另指定本地 Qt 与 Ninja 路径。`cmake --build build/windows-local-305 --config Release --parallel 6` 成功，`ctest --test-dir build/windows-local-305 -C Release --output-on-failure` 10 通过、0 失败、0 跳过。`node --test` 传入 `tests/test_*.mjs` 的七个实际文件，7 通过、0 失败、0 跳过。另用 Node 调用 QML 源函数验证滚动防抖、未缓存跳页和缓存命中。
- `cmake --install build/windows-local-305 --config Release --prefix .dev/local-305/stage` 完成。独立暂存版 `Omnora.exe` 的 `--verify-pdf-soak`、`--verify-native-plugins`、`--verify-runtime`、`--verify-recovery`、`--verify-queue`、`--verify-ui`、`--verify-install`、`--bench-pdf-pages` 共 8 项全部退出 0。运行态和插件专项均提供本地签名夹具，实际验证审核更新、回退、撤权、重新授权、旧重试拒绝与失败输出清理。恢复专项覆盖旧历史、运行中取消、子进程清理和同编号重试，运行态另验证 PDF 搜索、批注、副本导出和源页跳转。
- 软件渲染及 `QSG_RHI_BACKEND=d3d11`（Intel Iris Xe）各执行一次 `--verify-pdf-soak`，均完成 240 页 PDF 的 20 轮打开、渲染、关闭。首轮在临时预览目录用同名子目录阻挡第 62 页图片写入。第 61 页批次执行中跳到第 121 页可正常显示，半成品已清除，首页缓存仍在。重访第 61 页能单页恢复，第 62 页恢复可写后通过「重试本页」的回调重新显示。Node 另验证单页失败后连续 10 次调度均未自动重试。软件模式 12 组测量首次打开 1015.25 ms，跳页中位数 599.66 ms，相邻页中位数 0.33 ms。
- `manifest.json` 记录项目启动器与 `dist` 共 7 个变更文件，部署前后及备份 SHA-256 均已核对。`dist/omnora-cli.exe --version` 返回 3.0.5。从项目根目录 `Omnora.exe` 复跑 `--verify-install`、`--verify-ui`、`--verify-recovery`、`--verify-queue`、`--verify-pdf-soak`，5 通过、0 失败、0 跳过，退出码见 `.dev/local-305/project/desktop-summary.log`。物理滚轮、触控板、实机休眠和干净 Windows 注册式安装未验。

## 3.0.4 · GitHub 正式发布验收

正式标签 `v3.0.4` 指向 `4ea8055`。GitHub Windows 发布后端 265 通过、0 失败、4 跳过，CTest 10 通过、0 失败。正式安装包逐工具实跑 139 通过、0 失败，HEIC 和 ONNX 分轨缺少可选组件。11 组公开旧版的升级和回滚全部通过，包含 3.0.3。常规 CI 四项全部通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/48828854475) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/48828854554)

正式 Windows x64 完整安装包的 SHA-256 为 `c28927e5c456b346982117273ba091d554bbc8264684c3b8d51daa606fb481e4`。官网已部署 3.0.4 下载说明，Release 提供正式安装包、校验文件、对应引擎源码和 Whisper 小模型。[公开 Release](https://github.com/astra-xr/Omnora/releases/tag/v3.0.4) · [Pages 部署](https://github.com/astra-xr/Omnora/actions/runs/48822309671)

## 3.0.4 · 生命周期与性能优化 Windows 回归

仅使用「Omnora-3.0.3-生命周期与性能优化-累计源码补丁.zip」（SHA-256 `f69d9686319dcd3007f546fd843ab11159b8ef2776832483af64627a78ee61b6`）。源目录无 Git 元数据。主补丁基线为 `cb2b538`，直接 `git apply --check` 因 `docs/TESTING.md` 与 `docs/maintenance/STATUS.md` 的本地记录而失败。隔离副本对照补丁的逐文件基线哈希，经排除三份维护记录、CI 和已有安装验收脚本后，累计补丁应用及反向检查均成功。备份、校验清单和逐项日志在 `.dev/stability-304/`。原有安装验证脚本和 CI 保留，未使用条件增量。

- Windows x64、MSVC 19.44、Qt 6.8.3、Ninja Release。先以 `cmake -S .dev/stability-304/source -B build/windows-stability-qa -G Ninja -DCMAKE_BUILD_TYPE=Release -DOMNORA_BUILD_TESTS=ON` 配置（同时指定已有 Qt 和 Ninja），执行 `cmake --build build/windows-stability-qa --config Release --parallel 6` 和 `ctest --test-dir build/windows-stability-qa -C Release --output-on-failure`。首次编译发现 Windows 休眠恢复过滤器没有随自检移出，复用同一头文件后 Release 构建通过。CTest 10 通过、0 失败、0 跳过。
- 使用已安装的引擎和本地固定样本，在隔离目录执行 `python -m pytest -q -ra -p no:cacheprovider tests`。沙盒首轮 264 通过、2 失败、3 跳过，失败来自 NTFS 联接夹具无法创建，另有硬链接权限跳过。移出沙盒在同一 Windows 机器复验为 267 通过、0 失败、2 跳过，剩余均缺符号链接创建权限。Node 运行 `node --test` 和 6 份 `tests/test_*.mjs`，6 通过。
- 从独立暂存目录运行 `Omnora.exe --verify-recovery`、`--verify-queue`、`--verify-runtime`、`--verify-ui`、`--verify-pdf-soak` 和 `--bench-pdf-pages`，六项均退出 0。恢复覆盖旧设置与 SQLite v1/v2、已提交或异常回执、审批重开、运行态取消后无正式半成品、同一任务编号重试成功、取消和销毁后的 Windows 子进程退出、队列顺序。运行态复验原件第 2 页跳转、PDF 正文搜索、高亮、删除已有批注、另存且原件字节不变。
- PDF 软件渲染模式 240 页、20 轮打开和释放通过。独立 Node 滚动回归读取实际 QML 函数，验证滚动更新页码并保留防抖、主动跳转未缓存页立即请求以及缓存命中。同一轮 12 组跳页及相邻页测量，首次打开为 693.95 ms、未缓存跳页中位数 482.05 ms、相邻页中位数 0.33 ms。未用旧版同配置做时延对照。

使用候选源码的独立虚拟环境和现有离线依赖执行 `scripts/build-windows.ps1 -TestOnly -Python <Python 3.11> -Wheelhouse <本地 wheel 目录>`，267 通过、0 失败、2 跳过。可选的 `-WithHeic` 安装预检因现有 `pillow-heif 1.9.0` 声明 `Pillow>=13` 与项目 `Pillow<13` 冲突。常规测试可在已有固定 HEIC 样本与运行时下通过。本轮保留项目依赖约束。

另用实际 Intel Iris Xe 的 D3D11 后端执行 `Omnora.exe --verify-pdf-soak`，同一 240 页样本完成 20 轮渲染和释放，退出码 0。

从同一 Release 构建生成离线验收用 Native 完整安装包，SHA-256 为 `8358dd7d098ab0bcc43daf1a577031588169f78f5e0e3e966ce94e8f004c5b6c`。执行 `scripts/test-windows-native-setup.ps1 -Setup <独立 3.0.4 测试包> -PreviousSetup <已核验的 3.0.2 Native 夹具>`，隔离新装、锁定文件回滚、解锁重试、CLI 版本、卸载及个人文件保留通过。

随后用 `.dev/stability-304/run-upgrade.ps1` 在独立的中文路径中，从 3.0.2 安装态实际运行哈希任务并用 TaskStore 建立历史夹具。锁定升级按预期退出 1，回滚保留旧程序、任务、原件和产物；解锁后升级、安装态 `--verify-install`、`--verify-recovery` 和卸载均退出 0。同一任务编号、两条历史事件、哈希报告及个人文件在回滚、升级和卸载后均可读取，重跑哈希得到同一报告摘要。

合入主目录后另用 `cmake -S . -B build/windows-stability-final` 配置 Release，编译时将生成的 Qt 扫描参数限定到实际 QML 源目录，跳过历史构建和夹具。再次执行 `cmake --build build/windows-stability-final --config Release --parallel 6` 与 `ctest --test-dir build/windows-stability-final -C Release --output-on-failure`，构建通过、CTest 10 通过、0 失败、0 跳过。主目录 Python 后端复测 267 通过、0 失败、2 跳过，6 项 Node 回归和 PDF 滚动函数专项再次通过。

项目启动器与 `dist` 已另外就地更新至 3.0.4。部署仅替换 28 个校验值不同的文件，保留 `dist/engines` 和其余本地文件。实际项目启动器的 `--verify-install`、`--verify-recovery`、`--verify-queue`、`--verify-runtime`、`--verify-ui` 均退出 0。仅使用系统 PATH 复跑启动自检通过，`dist/omnora-cli.exe --version` 返回 3.0.4。备份和运行日志见 `.dev/project-runtime-304/`。现用注册安装和用户配置未参与部署。

## 3.0.3 · GitHub 发布验收

正式发布提交为 `00aee9f`。Windows 发布后端 264 通过、0 失败、4 跳过，安装态逐工具验证 139 通过、0 失败、2 项缺可选组件，10 组公开版本的升级回滚通过。发布前本机 Windows 后端在锁定依赖下通过 266 项，符号链接权限跳过 2 项。使用现有 OSD 数据在含中文与空格的路径中验证了 PDF 倒置检测和 PGS 字幕识别。[验收记录](maintenance/RELEASE-3.0.3.md)

发布分支预检修正了 Windows 非 UTF-8 地区的 JSON 测试解码，以及目录复制计划的文件元数据取样。正式打包首轮检测到 Tesseract 裸命令无法读取中文路径，随后让测试使用程序的 Unicode 安全入口，并把已固定摘要的 OSD 数据加入内置引擎。逐工具验证补齐 18 个新增工具。本机 140 通过、0 失败、1 项因缺外部 ONNX 分轨模型和运行时跳过，正式安装态另外跳过可选 HEIC 组件。[最终发布工作流](https://github.com/astra-xr/Omnora/actions/runs/48750437192)

## 3.0.3 · 本机升级与历史保留

2026-12-11 本机日志。执行 `.dev/verify-303-upgrade-history/run-upgrade.ps1`。使用本机构建的 3.0.2 基线安装器和当前 3.0.3 完整安装器，在带中文及空格的独立目录以 `--side-by-side` 安装。3.0.2 与 3.0.3 安装器的 SHA-256 分别为 `b530fd0cd831721956080be58dc1695dc8f6e9e4baeff0835a5fde27784fbf5a` 和 `3299f6c88d71e7e35ac1e2918d1bb526fd26e55972927cb2ce7fc792b419949f`。

3.0.2 的随包 CLI 实际对中文名文本运行 `file.hash`，以产出的 `hashes.json` 为产物，用产品 `TaskStore` 写入隔离历史夹具。锁住旧 worker 文件时，3.0.3 安装器按预期返回 1。失败后重新读取旧程序及历史，核对程序、清单、任务数据库、测试原件、哈希报告和额外个人文件的摘要。解锁后升级返回 0，3.0.3 桌面 `--verify-install` 和 CLI 均成功，重跑哈希产生相同的报告。卸载返回 0，程序和安装清单已移除。之后用 `TaskStore` 仍可读取同一任务编号、「等待」与「完成」两个阶段事件和原报告，个人文件摘要一致。

中途一次复跑在卸载辅助进程移除 `Uninstall.exe` 后提前检查安装清单。随后核实清单已清理。修正脚本同时等待程序、卸载器、清单与独立安装标记移除后，全流程重新通过。最终记录在 `.dev/verify-303-upgrade-history/acceptance-final.log`，用例目录含升级前四份数据文件的 SHA-256 清单。

本轮历史验证走 `TaskStore` 读取；干净 Windows 上的注册式升级及通过桌面历史列表点击原产物仍待现场验收。

## 3.0.3 · 旧资料库与原生选择器续验

2026-12-11 本机日志。Windows x64、MSVC、Qt 6.8.3。运行 `build/windows-3.0.3-pdf-qa/catalog_qa.exe`，**275 个断言通过**，覆盖 v1–v7 目录、收藏命名和重新定位。v5 只保存路径且原文件可读取时，可以核验内容后重新定位，原件已缺失时保持原有收藏。运行 `node .dev/merge-303-cumulative/qa/qml_rules.mjs D:/tool/FormaBox`，**67 个回调断言通过**，使用桩控制器覆盖选择器绑定原资料库、候选拒绝和防止隐式运行。两组日志在 `.dev/verify-303-native-picker/`。

运行 `build-picker.ps1` 和 `run-picker.ps1`，在隔离源码副本编译并启动带原生选择器验收入口的 3.0.3 Qt 程序。`LibraryWorkbench.qml` 摘要与当前源码一致。测试使用临时资料库、中文文件名及 704 × 540 逻辑像素窗口。首次等待操作超时，测试返回 14。重试把测试程序停在文件选择器，Windows 电脑操作工具返回黑屏且报 `failed to activate captured window`，已结束隔离进程。系统对话框取消、确认选择和窄窗可见布局均未完成验收。

通过微软评估中心两个 Windows 11 Enterprise x64 官方入口执行 `curl.exe --location --range 0-262143 --connect-timeout 7 --max-time 15`，两次在连接阶段超时，收到 0 字节。旧的 Windows 11 镜像断点仍为 704512 字节，干净来宾安装待完整系统镜像。[微软评估中心](https://www.microsoft.com/en-us/evalcenter/download-windows-11-enterprise)

## 3.0.3 · Windows PDF 阅读压力与桌面续验

2026-12-11 本机日志。运行 `.dev/verify-303-desktop-closeout/verify-installation.ps1`，以 SHA-256 `3299f6c88d71e7e35ac1e2918d1bb526fd26e55972927cb2ce7fc792b419949f` 的 3.0.3 完整安装器进行 `--side-by-side` 新装。临时用户数据独立，启动器与 CLI 均报告 3.0.3。桌面 **5 通过、0 失败、0 跳过**，安装和卸载均返回 0，卸载后已确认独立目录中的程序移除。原始日志及结果 JSON 位于 `.dev/verify-303-desktop-closeout/`。

- 分别在 Intel Iris Xe 的 D3D11 默认模式和 `QT_QUICK_BACKEND=software` 下运行 `--verify-pdf-soak`。每种模式用 240 页合成文档执行 20 轮打开、渲染和关闭，轮换验证第 1、120、240 页，每轮都确认预览文件已清理。比较第 5–9 轮与最后 5 轮的进程私有内存峰值，D3D11 从 305.04 MiB 到 305.64 MiB，软件模式从 146.20 MiB 到 146.06 MiB，均低于现有 64 MiB 增长阈值。
- `--verify-library-workflow` 通过中文收藏名编辑与还原、按名称和文件名在命令面板定位、跨库隔离、中文路径重新定位、勾选变化、显式运行及产物入库。重新定位使用产品 QML 回调，系统文件选择器和窄窗显示仍待验。`--verify-queue` 与 `--verify-tray` 返回 0，托盘验证实际关闭到托盘再还原窗口。

运行 `.dev/verify-303-desktop-closeout/build-qa-media.ps1` 生成 `Omnora-3.0.3-QA-PDF.iso`。从盘内逐个读取当前完整安装器、Explorer 夹具、两份摘要及说明，五个文件的 SHA-256 均与源文件一致。光盘 SHA-256 为 `3815421e5771a716599108e02176e6d20992db5bb171b28fa1b7c6893c241fcc`。运行 `verify-qa-optical-drive.ps1` 启动独立断网 VMware 探针并从 VMware 日志确认该 ISO 连接成功，探针已停止。备份后的断网验收来宾配置已切换到此光盘。Windows 11 系统 ISO 仍只有 704512 字节的下载断点，干净系统内的 Explorer 和安装流程仍待实测。

## 3.0.3 · PDF 实际纸型与扫描续验

2026-12-10 在本机 Windows x64 复现 `/UserUnit` 页面纸型和毫米装订宽度错误。pypdfium2 载入了裁切和旋转，返回的原始页面尺寸仍需按 `/UserUnit` 换算。修复后保留原来的预览像素上限，用换算后的实际尺寸识别纸型、生成尺寸报告及计算装订带。新增回归覆盖 2 倍和间接引用的 1.25 倍单位、裁切与旋转、12 毫米边界内外标记、原件保留。修复前该回归有 1 项失败，三个 A4 页都被识别为自定义纸型。修复后运行 `python -m pytest -q -ra -p no:cacheprovider tests/test_pdf_print_batch.py` 得到 **5 通过、0 失败、0 跳过**，其中实际运行 Tesseract OSD 英文倒置测试。

用四页合成栅格 PDF 在 Windows 实跑 `pdf.binding_check` 和 `pdf.scan_quality`。页面为 1500 × 2000 pt，含中英文、低对比度文字、倒置英文字页和白页。四页装订边均无误报，白页命中曝光提示，原件 SHA-256 前后一致。低对比度页的细节分数较低，当前规则未标记低细节。Tesseract 对正常中英混排和倒置英文分别给出 11.73 和 13.89 的方向置信度，低于产品阈值 15，两页均保留 `unknown`。这些记录来自合成样本，实物打印和足量真实低对比度扫描件仍待复核。样本、逐页结果和引擎输出位于 `.dev/verify-303-pdf/scan-sample/`、`scan-probe.log` 和 `osd-confidence.log`。

在本机锁定依赖与现有实际引擎下，运行 `.dev/verify-303-pdf/run-backend.ps1 -All`（`python -m pytest -q -ra -p no:cacheprovider tests`），得到 **264 通过、0 失败、2 跳过（147.34 秒）**。两项跳过均因 Windows 令牌缺少符号链接创建权限。用 MSVC、Qt 6.8.3 和 Ninja 对当前源码从头配置并运行 `cmake --build build/windows-3.0.3-pdf --config Release --parallel 4`，135 步完成。日志位于 `.dev/verify-303-pdf/`。

原网络预检目录只构建了提交前检查，尝试运行全组时另外三项没有可执行文件。重新建立完整 Qt 测试目标后运行 `ctest --test-dir build/windows-3.0.3-pdf-qa -C Release --output-on-failure`，资料库、规则暂停、提交前预检和任务对照共 **4 通过、0 失败、0 跳过**。日志见 `.dev/verify-303-pdf/qa-ctest.log`。

运行 `scripts/package-windows.ps1 -LocalNative` 生成 `build/installers-3.0.3-pdf/Omnora-3.0.3-Windows-x64-Full-Setup.exe`，SHA-256 为 `3299f6c88d71e7e35ac1e2918d1bb526fd26e55972927cb2ce7fc792b419949f`。用 `--side-by-side` 在独立目录新装，`--verify-install`、`--verify-ui` 和带签名夹具的 `--verify-runtime` 均返回 0。实际复验 PDF 原件第 2 页跳转、动态集合、样本等待审批、清空历史时清除样本和两项所选任务最小诊断。随包 worker 与源码摘要一致，用安装态 `python -m formabox apply` 再测纸型、扫描尺寸与 12 毫米装订范围。四个内置引擎均完成短样本，23 个依赖版本与锁定清单一致，卸载返回 0 并移除程序。原有启动器和上一轮安装包摘要核对一致。日志见 `.dev/verify-303-pdf/installed-smoke.log`。

## 3.0.3 · Windows 来宾准备与网络预检

2026-12-10 在本机 VMware Workstation 17.5.1 运行独立探针。UEFI 安全启动探针正常启动和停止。另建 72 GB 稀疏磁盘、4 GB 内存与双核断网验收来宾，存储探针确认 VMware 打开了该虚拟磁盘，并把 `Omnora-3.0.3-QA.iso` 连接为光盘。验收光盘中只含既有的 3.0.3 锁定依赖安装器、Explorer 夹具及其摘要，两份文件按 ISO 内部数据重新计算 SHA-256 均一致。两个探针已经停止。路径和日志见 `.dev/verify-303-clean-win/`。主机安装和系统设置保持原样。

尝试通过微软官方链接获得 Windows 11 IoT Enterprise LTSC 2024 Evaluation x64。完整传输停在 704512 字节，已停止并保留断点。微软 CDN 的 256 KiB 分段请求返回 HTTP 206，实际速度约 16 KiB/s，两个官方 Enterprise LTSC 备用链接重定向后在 TLS 握手失败。尚未得到可校验的完整镜像，Windows 安装、干净来宾和真实 Explorer 菜单场景没有执行。此来宾需先挂载完整的授权 Windows 11 镜像，再进入正式验收。[微软评估镜像](https://www.microsoft.com/en-us/evalcenter/download-windows-11-iot-enterprise-ltsc-eval)

用 MSVC 与 Qt 6.8.3 构建 `verify_job_preflight`，运行 `ctest --test-dir build/windows-3.0.3-network-preflight-qa -C Release --output-on-failure -R '^verify_job_preflight$'`，**1 通过，0 失败**。本地路径的预检不创建新目录。普通、原生分隔符与扩展 UNC 输出直接返回未探测状态，未知网络输入没有整批输入字节数，仍能读取本地输出卷容量。回归夹具使用保留的 `.invalid` 域名。

在 Windows 上重新构建 3.0.3 测试版，运行 `--verify-runtime` 与 `--verify-study-archive`，均返回 0。新增运行断言确认清空历史时自动删除样本副本和样本产物，保留原始输入和正式结果。独立归档测试通过并正常退出后，核对其临时目录中没有残留 `Omnora-workflow-sample-*` 目录。桌面日志在 `.dev/verify-303-local/sample-lifecycle-verify-runtime.log` 与 `sample-lifecycle-verify-study-archive.log`，退出后的磁盘检查在 `.dev/verify-303-clean-win/sample-normal-exit.log`。本轮只改测试与维护记录，现有锁定依赖安装包 SHA-256 仍一致。

## 3.0.3 · 目录联接与 Explorer 来宾夹具

2026-12-10 在 Windows x64 非提升会话，将同名冲突测试与符号链接测试拆开。用真正的 NTFS 目录联接指向选择范围外的夹具，保留目录结构复制与 ZIP 交付都拒绝该链接，未提交部分产物，外部文件内容保持一致。专项 `pytest -q -ra -p no:cacheprovider tests/test_batch_handoff.py` 为 **6 通过、0 失败、2 跳过**。用锁定依赖、固定样本和独立 FFmpeg 完整构建运行 `pytest -q -ra -p no:cacheprovider tests`，**263 通过、0 失败、2 跳过（152.25 秒）**。两项符号链接用例因本机非提升令牌缺少创建权限而独立跳过。日志见 `.dev/verify-303-edge-cases/handoff.log` 与 `backend.log`。

Explorer 同时检查数量和选中项的 `SFGAO_FILESYSTEM`。`cmake --build build/windows-3.0.3-explorer-selection --config Release` 成功，`ctest --test-dir build/windows-3.0.3-explorer-selection -C Release --output-on-failure` 通过 1 项。额外通过真实 Shell 项数组核对有文件与虚拟项混选时隐藏菜单，虚拟项和 101 项选择不启动应用，中文文件与目录混选仍原样送入 `--send-to`。日志见 `.dev/verify-303-edge-cases/explorer-com/execution.log`。

Windows SDK 为同一测试身份构建并签署 `3.0.3.0` 和 `3.0.3.1` 两个稀疏 MSIX，核对各自的嵌入签名和清单版本。第二个版本号仅用于 AppX 更新验收，桌面仍为 3.0.3。来宾夹具 `build/explorer-3.0.3-lab/Omnora-3.0.3-Explorer-Lab.zip` 和摘要已生成。夹具脚本用锁定依赖完整安装器独立安装，合入测试身份后 `--verify-install` 返回 0，随后成功清理测试应用。主机没有导入证书或注册菜单。日志见 `.dev/verify-303-edge-cases/sparse-update-package.log` 与 `guest-preparation-smoke.log`。本机 VMware 可用，现有清单和安装介质未发现干净的 Windows 11 来宾，一级菜单实际显示、激活、更新和移除待在来宾验证。锁定依赖版安装器与原安装的 SHA-256 均保持一致。

## 3.0.3 · 安装注册与 Explorer 续验

2026-12-10，在本机 Windows x64 的非提升会话运行按用户注册安装。使用独立目录与用户资料，先核对旧注册和同名快捷方式不存在。3.0.3 新装后核对卸载登记和八个快捷方式，实际从开始菜单和桌面 `.lnk` 启动，并通过「发送到」快捷方式将中文文件名 PNG 转为 WebP。首次新装验收在异步卸载助手交接时提前检查，独立复验改为等待注册及快捷方式清理。之后用本机 3.0.2 基线完成注册式升级，锁定 worker 文件时正常拒绝并恢复 3.0.2，解锁后升级为 3.0.3。卸载移除验收的注册项、程序与快捷方式，个人夹具和原有万象偏好保持一致。记录在 `.dev/verify-303-closeout/registered-install.log` 与 `registered-upgrade.log`。本机已有开发工具，干净 Windows 安装仍待复验。

Windows 实际载入 `OmnoraExplorerCommand.dll` 并通过 COM 工厂创建 `IExplorerCommand`。测试使用真正的 Shell 项数组，混合中文文件与目录，校验独立接收进程收到精确的 `--send-to` 参数，并验证停止虚拟项和 101 项选择。用 Windows SDK `mt.exe` 合并隔离应用副本的身份，`makeappx.exe pack /nv` 与 `signtool.exe sign` 成功，核对嵌入身份和 PKCS#7 签名。测试证书仅用于签名，临时私钥已清理。一级菜单显示及更新和移除仍待用隔离 Windows 测试环境的真实 Explorer 验证。日志见 `.dev/verify-303-closeout/explorer-com/execution.log` 与 `sparse-package.log`。

七个版本差异的 wheel 均已按官方 PyPI SHA-256 核验，在独立 Python 环境复核全部 23 个运行时版本。加载两个固定 SHA-256 的上游图片样本和含 librav1e 的独立 FFmpeg 测试构建，在本机执行 `python -m pytest -q -ra -p no:cacheprovider tests`，得到 **259 通过、0 失败、2 跳过（155.60 秒）**。新增通过真实 iPhone HEIC、真实 Fujifilm MakerNote、librav1e 编码的 AVIF 和合成模型的 ONNX 实际推理。两项符号链接测试仍因 Windows 权限跳过。真实训练模型的分离质量仍待参考样本。日志见 `.dev/verify-303-closeout/locked-backend.log`、`pin-version-check.log` 与 `pin-wheel-final.log`。额外测试依赖、样本和 FFmpeg 构建仅用于验收。

用 `scripts/package-windows.ps1 -LocalNative` 生成 `build/installers-3.0.3-locked/Omnora-3.0.3-Windows-x64-Full-Setup.exe`，SHA-256 为 `d840f780bd5c093431b6b0e77ecc0a48eac835e8c2e03007bdd36ba0f63d4497`。核对归档中的 23 项包元数据、桌面程序哈希和 worker 版本。用安装器在独立目录完成实际启动、界面、四项引擎短样本和卸载。通过临时测试程序触发安装态「设置 → 处理引擎 → 离线自检内置引擎」，核对界面四项均返回 `exercised` 并使用该安装目录下的引擎。直接运行随包 Python 复核 23 项依赖版本，以及 worker 版本为 3.0.3。日志见 `.dev/verify-303-closeout/locked-package.log` 与 `locked-installed-smoke.log`。此构建替代先前依赖未全部对齐的本地包作为 3.0.3 当前验收产物。

## 3.0.3 · 本机归档与安装续验

2026-12-10 使用本机 Windows x64、独立用户数据目录及本地已有依赖。签名插件自检和带签名夹具的运行自检均返回 0。复跑在可以创建 Windows AppContainer 的本地环境进行，覆盖真实签名插件任务、取消、撤销、回退、失败回收及离线签名目录。原先 `0x80070057` 由受限运行条件触发，复验未修改产品隔离实现。日志见 `.dev/merge-303-cumulative/local-appcontainer-desktop-summary.log` 及同名前缀的 stderr 日志。

同环境执行 `scripts/build-windows.ps1 -TestOnly`，**255 通过、0 失败、6 跳过（139.21 秒）**。上轮硬链接用例通过。仍跳过两个符号链接用例、固定 HEIC 样本、固定 Fujifilm 元数据样本、librav1e 编码器和 ONNX 推理依赖各一项。日志见 `.dev/merge-303-cumulative/local-unrestricted-testonly.log`。

独立测试构建追加本机验收入口 `--verify-study-archive`，退出码 0。以两页无文字层的中文栅格 PDF 为同一链路输入，实际调用 Tesseract，确认 OCR 副本入库并保留原件来源。动态集合按产物类别、标签、PDF 扩展名与近 7 天范围筛出该副本。正文搜到第二页中文，实际打开原 PDF 的第 2 页。同一副本完成样本试跑和正式工作流，各自等待审批并生成可核对的 SHA-256 文件。三条所选任务的诊断导出经过路径、文件名和审批令牌检查，原件 SHA-256 保持一致。测试入口和日志在 `.dev/verify-303-local/`，独立测试代码未打入交付安装器。

执行 `scripts/package-windows.ps1 -LocalNative`，使用本机 Qt/MSVC、当前源码与已有完整引擎目录，生成 `build/installers-3.0.3-local/Omnora-3.0.3-Windows-x64-Full-Setup.exe` 及 SHA-256 文件。本机 `Get-FileHash` 与随包摘要一致。3.0.2 升级基线由原有本机 3.0.2 编译结果独立封装。安装验收使用应用提供的 `--side-by-side`，安装目录与用户数据目录均设在工作区。

本地安装包沿用本机已安装的依赖。`et-xmlfile`、`psutil`、`PyYAML`、`regex`、`charset-normalizer`、`numpy` 和 `opencv-python-headless` 的实际版本与公开打包清单的锁定值不同。实际版本见 `.dev/verify-303-local/package.log`。

运行 `scripts/test-windows-native-setup.ps1` 验证 3.0.3 新装，以及从本机构建的 3.0.2 基线升级至 3.0.3。两轮均完成锁定 worker 文件后回滚、解除锁定后重试、CLI 版本核对和卸载，个人测试文件 SHA-256 保持一致。安装器使用全局的同会话互斥锁，安装和卸载助手重叠时拒绝启动，串行复验通过。日志见 `.dev/verify-303-local/install-fresh.log` 和 `install-upgrade-retry.log`。正式注册、开始菜单与桌面快捷方式的安装卸载，以及一级菜单的 Explorer 注册和显示仍待独立 Windows 环境。

独立安装态使用随包 Qt、Python 和引擎实际运行 `--verify-install`、`--verify-ui`、`--verify-send-to --send-to`，三个命令均返回 0。发送参数用真实中文名 TXT 和扫描 PDF 验证应用导入。`check-bundled-engines` 确认 LibreOffice、FFmpeg、Tesseract 和 Whisper 路径均来自验收安装目录，四项实际短样本通过，Whisper 读取本机固定模型。该测试卸载返回 0，程序文件已移除。日志见 `.dev/verify-303-local/installed-smoke-final.log`。

## 3.0.3 · Windows 累计补丁集成

2026-12-10 在本机 Windows x64（10.0.26300）、Python 3.11.3、MSVC 19.44.35230、Windows SDK 10.0.26100 与 Qt 6.8.3 验收。`git apply --check` 发现两份文档的历史段落重叠，在隔离副本按段合并，源文件差异中另核对了换行和工具清单内容。备份、合并清单、原始日志和脚本均在 `.dev/merge-303-cumulative/`。

- `scripts/build-windows.ps1 -TestOnly` 合并前 207 通过、2 跳过。合并后首轮在隔离源码运行 pytest 得到 253 通过、1 失败、7 跳过。Windows 扩展路径前缀导致误判复制包输出目录，统一比较已校验的路径表示后，复制计划三项专项通过。最终在开发树离线运行 `scripts/build-windows.ps1 -TestOnly` 得到 **254 通过、0 失败、7 跳过（88.31 秒）**。跳过对应符号链接权限两项、硬链接权限、固定 HEIC 样本、固定 Fujifilm 元数据样本、librav1e 编码器和缺少 Python `onnx`。
- `cmake -S .dev/merge-303-cumulative/src -B build/windows-3.0.3-cumulative -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_TRY_COMPILE_CONFIGURATION=Release` 使用本机 Qt、Ninja 和 MSVC。初次用 CMake 默认的调试探测遇到 PDB 管理器 `C1902`，改用 Release 探测后配置成功。`cmake --build build/windows-3.0.3-cumulative --config Release --parallel 4` 完成 135 步。`cmake --install build/windows-3.0.3-cumulative --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.3-cumulative` 最终返回 0，暂存版 EXE 实际启动，EXE、CLI 和 worker 版本均为 3.0.3。一次重暂存遇到运行中的 Qt DLL 锁定，进程退出后重试成功。
- 暂存版使用独立用户数据目录。`--verify-install`、`--verify-ui`、`--verify-library-workflow`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 均返回 0。带签名插件夹具的 `--verify-runtime` 和 `--verify-native-plugins` 分别返回 3 和 11，AppContainer profile 创建错误为 `0x80070057`。原有 3.0.2 暂存版运行 `--verify-native-plugins` 也返回 11 和同一错误。省略该夹具后复跑 `--verify-runtime` 返回 0，签名插件子场景明确跳过。复跑确认样本实际等待人工审批、产物进入会话目录、所选两项诊断没有私密字段且拒绝覆盖、报告打开原 PDF 第 2 页且拒绝已修改原件、动态集合按当前成员与日期范围更新且跨库隔离。
- `ctest --test-dir build/windows-3.0.3-cumulative-qa -C Release --output-on-failure` 通过四项，覆盖资料库目录、规则暂停、提交前检查和历史对比。提交前检查也通过 Qt UI 用例，覆盖输出位置是文件、只读磁盘检查及输入大小。四组项目自带 Node 测试脚本通过，ZIP 附带 QA 回调检查另有 67 个断言通过。
- `ctest --test-dir build/windows-3.0.3-explorer-command -C Release --output-on-failure` 与 `ctest --test-dir build/windows-3.0.3-plugin-sdk -C Release --output-on-failure` 各过一项。将 COM 导出改用 SDK 匹配的签名及模块定义文件，修复初次 MSVC 构建的 `C2375`，`dumpbin /exports` 确认两个导出名。未注册 Explorer。
- 在暂存目录放入本机现有随包引擎，运行暂存 worker 的 `python -m formabox check-bundled-engines`。四项均完成短样本，覆盖 LibreOffice 转 PDF、FFmpeg 生成音频、Tesseract 中英文字库与识别、Whisper 固定模型静音推理。Whisper 短样本成功，版本字段为空。正式安装升级、卸载、真实休眠、实体打印以及完整跨引擎归档保留为待验。

## 3.0.2 后续开发 · 12 项效率与自检（未发布）

2026-12-10，云端 Linux x64、GCC 14.2 / Qt 6.8.2。实际桌面 `--verify-runtime`、`--verify-library-workflow`、`--verify-ui` 和 `--verify-queue` 均返回 0。界面自检先等离屏收藏窗口布局稳定，再实测拖放、使用统计和保存排序。验证工作流样本实际提交且同样等待人工审批，产物不进正式输出、原样本不改；验收两份指定任务的脱敏导出与拒绝重名；PDF 报告打开真实第 2 页并拒绝已改写的原件；动态集合走实际保存查询、近期范围及库间隔离。离线自检入口区分四个缺失随包引擎，没有回退到系统可执行文件。

`PYTHONPATH=worker python -m pytest -q -p no:cacheprovider tests`：254 通过、7 跳过。通过实际 pypdfium2 渲染和 Tesseract OSD 识别英文倒置测试页；验证 TIFF 多帧页序、字幕重叠和空字幕、实际 FFmpeg 和 Tesseract 短样本。不把系统引擎检测用例视作 Windows 安装态通过；未测试有真实模型的 Whisper 随包安装和实体打印。两个独立 Qt Core 测试和 Node 工作流结构／预设回调通过，旧签名插件生命周期继续因缺专用包跳过。

## 3.0.2 后续开发 · 16 项文件工作流与资料库体验（未发布）

2026-12-10，云端 Linux x64 GCC 14.2 / Qt 6.8.2，桌面构建通过。实际 Qt `--verify-runtime`、`--verify-library-workflow`、`--verify-ui`、`--verify-queue` 返回 0；用真实 PNG 重跑了选择超标原图、产出新副本且不修改上次结果，用两个真实临时库复验引用交集与只读差异。原有签名插件生命周期无测试包跳过。

在项目约束依赖和可用可选模块（含经校验的两份相机样本）下，`PYTHONPATH=worker python -m pytest -q -p no:cacheprovider tests` 246 通过、7 跳过。覆盖校验 ZIP、目录增量竞争回滚、真实 PDF 双版本及分卷建议、批注和 CSV 报告、双语字幕、FFmpeg 章节验证、PDF 精确页面与裁切线。实体打印和 Windows 实机未验。

`tests/library-comparison` 的实际 Qt CTest 通过配置差异、交集及明确来源链接；`tests/verify_rule_activity.cpp` 通过持久化活动、暂停恢复、新鲜稳定检查和任务 ID 不变。新功能保持只读预览／明确提交间隔。上一批次的 Windows 11 一级菜单和真实训练模型质量仍未验收。

## 3.0.2 后续开发 · 14 项体验、格式与平台批次（未发布）

2026-12-10，云端 Linux x64、GCC 14.2 / Qt 6.8.2。桌面 `--verify-runtime`、`--verify-library-workflow`、`--verify-ui`、`--verify-queue` 均返回 0。另在隔离云端用 `OMNORA_VERIFY_TEST_CLIPBOARD=1 ... --verify-ui` 验证真实 Qt 剪贴板中的 UTF-8 文本和 PNG 原样生成临时输入，不创建任务（会更改测试环境剪贴板，不要在日常桌面开启）。签名插件生命周期缺专用测试包跳过，原有引用检查布局警告仍存在。

`PYTHONPATH=worker python -m pytest -q -p no:cacheprovider tests` 在按项目约束装好核心依赖、另提供 OpenCV 以外的实际 HEIC 和 ONNX 测试运行依赖以及已核对摘要的两份相机样本的环境中，224 项通过、7 项跳过。分离以生成模型验证 ONNX/FFmpeg CPU 推理链，未验证训练模型的分离质量。PGS 使用合成但真实封装的 MKV / PGS，由 FFmpeg 和 Tesseract 解码识别并验证 SRT 时间。XLSX 脱敏、逐行改名、文件夹批处理暂停续跑、分享副本 Node 回归、Qt 自动规则暂停跨重启及原任务 ID 保留均有专项验证。

[HEIC、可编辑 Word 与资料库基准](../tests/HEIC_PDF_LIBRARY_VALIDATION.md)：同一条件下 10k/50k 快照打开中位数约 35.7→20.7 ms / 407.8→136.0 ms，仅代表 Qt 目录读取，不是整套桌面启动。元数据搜索继续保留扫描上限。未附第三方照片。

[声明式插件 SDK](../examples/plugin-sdk/README.md) 本机验证通过，真实 worker 执行两步示例并核对统计。Windows 11 一级菜单原型通过 Linux 转义测试，MinGW-w64 交叉编译 x64 DLL 并检查 COM 导出；未做 MSVC/Windows SDK 正式构建、MSIX 签名、Explorer 激活或新版安装器集成。既定考后 Windows 实机与完整跨引擎验收未提前执行。

## 3.0.2 后续开发 · 收藏命令、预演摘要和图片隐私样本（未发布）

2026-12-10 在云端 Linux x64、GCC 14.2、Qt 6.8.2 下编译。桌面程序离屏复跑 `--verify-library-workflow`、`--verify-ui` 和 `--verify-runtime`，均返回 0。收藏专项搜索中文别名及文件名，命中正确资料库且不预演、不创建任务；预演摘要验证随勾选从两份输入变为一份，只有显式执行才创建真实输出并入库。签名插件生命周期因未提供测试包而跳过。原有引用检查对话框仍出现布局警告，没有阻断运行。

云端之前误装 `pypdf 7.3.1`，到删除原批注并导出时触发已移除的 `remove_identicals` 参数；项目在 `worker/pyproject.toml` 已声明 `pypdf>=5.9,<7`。按声明恢复整个云端 Python 环境（pypdf 6.21.4）后原失败点及全套桌面运行检查通过。没有改变 PDF 生产逻辑。

`node tests/test_workflow_favorite_commands.mjs` 通过。按声明安装的 worker 环境上，对 `test_workflow_graph.py`、`test_library_file_search.py`、`test_library_origins.py`、`test_image_privacy.py` 和 `test_image_privacy_encoder_samples.py` 执行 pytest：51 项通过、3 项跳过。新增的双 AV1 编码器、真实 Fujifilm MakerNote、BigTIFF/Group 4 正确拒绝共五项均通过；[样本与复跑步骤](../tests/IMAGE_PRIVACY_SAMPLES.md)。HEIC/HEIF 和 Windows 实机验收未执行。

## 3.0.2 后续开发 · 自定义工作流收藏名（未发布）

2026-12-10 在云端 Linux x64 使用 GCC 14.2、Qt 6.8.2 构建。真实桌面程序离屏运行 `Omnora --verify-library-workflow` 返回 0；打开收藏改名界面、保存失效收藏的显示名、重新定位保留名称、恢复默认文件名后继续预演和确认执行。改名不改原文件、不触发任务。通用 `--verify-ui` 通过。

独立 Qt/C++ 275 个断言、QML 回调 67 个断言、相关 Python 22 项通过。全量 `--verify-runtime` 在上一版与本次代码均停在相同的图像工作台/PDF 阅读与导出用例，日志一致；不作全量通过结论。未测试 Windows 原生选择器与安装包。

## 3.0.2 后续开发 · 重新定位常用工作流（未发布）

2026-12-10 在云端 Linux x64 使用 GCC 14.2、Qt 6.8.2 构建。实际桌面程序离屏运行 `Omnora --verify-library-workflow` 返回 0：失效收藏选错了另一份有效工作流时不修改记录；选中搬走的原工作流后仅更新本库收藏，不预演、不创建任务或产物；明确重开、预演并确认后执行，验证真实 JPG 和文本产物入库。

独立 Qt/C++ 回归通过 217 个断言（v1–v6、同名异内容、候选被改写、重复路径、跨库及重启），用桩控制器的 QML 回调检查通过 44 个断言，相关 Python 回归 22 项通过。未验证 Windows 原生文件选择器或安装包。

## 3.0.2 后续开发 · 资料库工作流收藏（未发布）

2026-12-10 基于 `69f1bb8` 在 Linux x64 用 GCC 14.2、Qt 6.8.2 构建并实际启动桌面程序。离屏运行 `Omnora --verify-library-workflow` 返回 0：从资料库预演和收藏，重新打开按当前勾选项预演；验证收藏只出现在本库、文件改动需要重新预演、工作流或输入移走时拒绝提交。明确点击运行后验证真实 JPG 和文本产物，再确认入库并检查来源记录。

独立 Qt/C++ 兼容回归通过 150 个断言（包括旧 v1–4 目录、重启、库间隔离和失效路径）；有桩控制器的 QML 回调检查通过 34 个断言。用 `PYTHONPATH=worker python -m pytest -q -p no:cacheprovider tests/test_workflow_graph.py tests/test_library_file_search.py tests/test_library_origins.py` 测得 22 项通过。未运行 Windows 原生界面、打包或安装升级验收。

## 3.0.2 · 发布前本机复验

2026-12-10 在 Windows x64 复跑 `python -m pytest -q -ra tests`。首次在受限执行环境运行，207 项通过，FSRCNN 模型目录未指向固定版本，另有一项测试因硬链接访问被拒绝而跳过。改用现有校验模型和允许创建测试硬链接的环境后，209 项通过、零失败、零跳过。

以现有 MSVC、Windows SDK 和 Qt 6.8.3 工具链运行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3`，并执行 `cmake --install` 到独立的发布复验目录。暂存版的 `--verify-install` 返回 0。首次运行自检在真实语音转写样本缺少对应 Whisper 模型时失败，改用固定语音模型后 `--verify-runtime`、`--verify-ui` 均返回 0。构建及运行日志存于 `.dev/sync-302-build-temp/`。[公开验收摘要](maintenance/RELEASE-3.0.2.md)

## 3.0.2 · 资料库工作流预演

2026-12-08 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。使用本机引擎、中文 OCR 语言包和模型离线执行 `scripts/build-windows.ps1 -TestOnly`。**209 项通过，零失败、零跳过**。执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3` 构建，并用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-workflow-local` 暂存。日志见 `.dev/verify-302-library-workflow/`。

首轮自检在预演后的运行步骤未通过，点击目标改为资料库预演弹窗自己的运行控件后复跑。使用确实保存到磁盘的工作流 JSON，勾选中文路径下的 PNG 和 TXT，核对各节点的来源路径与分支范围，以及预演阶段的任务数和输出目录。移走 PNG 后拒绝提交，恢复并重新预演后实际运行。读回生成的 JPG 和去重 TXT，通过任务结果选择两份产物确认入库，复核任务编号与产物身份。首轮输出见 `first-staged-runtime.log`。

暂存版在独立用户数据目录执行 `--verify-runtime`、`--verify-ui`、`--verify-install`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins`，均返回 0。

执行 `pwsh -NoProfile -File .dev/verify-302-library-workflow/deploy-local.ps1` 备份并覆盖 `dist/Omnora.exe` 与 `dist/worker/formabox/flow_preview.py`。两份文件的 SHA-256 与暂存版一致。通过根目录启动器复跑 `--verify-install`、`--verify-runtime` 和 `--verify-ui`，退出码均为 0。CLI 返回 `3.0.2`。备份在 `deploy-backup-20261208-202847/`，校验与退出码见同目录的 `deployment.txt`。干净 Windows 安装升级、实机休眠和约定的完整跨引擎工作流留待现场验收。

## 3.0.2 · 载入所选资料库成员

2026-12-08 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。使用本机引擎、中文 OCR 语言包和模型离线执行 `scripts/build-windows.ps1 -TestOnly`。**209 项通过，零失败、零跳过**。用 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3` 构建，并用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-selected-inputs-local` 暂存。日志见 `.dev/verify-302-library-selected-inputs/`。

首轮和第二轮自检中，PDF 合并引擎拒绝了界面提交的路径值。将所选路径转成文本数组后，复跑从三个中文名 PDF 中勾选两份，核对实际工具输入及其顺序，再执行合并并读取生成的 PDF。复验了共享资产跨库切换、筛选切换、文件移走、引用改到新路径和任务产物被改写。异常时显示对应路径，当前工具保留原输入。初次与第二次的输出见 `first-staged-runtime.log`、`second-staged-runtime.log`。

暂存版在独立用户数据目录执行 `--verify-runtime`、`--verify-ui`、`--verify-install`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins`，均返回 0。

执行 `pwsh -NoProfile -File .dev/verify-302-library-selected-inputs/deploy-local.ps1` 备份并覆盖 `dist/Omnora.exe`。本机版和暂存版的 SHA-256 一致。通过根目录启动器复跑 `--verify-install`、`--verify-runtime` 和 `--verify-ui`，退出码均为 0。CLI 返回 `3.0.2`。备份为 `Omnora-before-selected-inputs-20261208-135337.exe`，校验和退出码见同目录的 `deployment.txt`。干净 Windows 安装升级、实机休眠和完整跨引擎工作流留待现场验收。

## 3.0.2 · 资料库批量导入预演

2026-12-08 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。使用本机引擎、中文 OCR 语言包和模型离线执行 `scripts/build-windows.ps1 -TestOnly`。**209 项通过，零失败、零跳过**。执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3` 构建，并用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-intake-preview-local` 暂存。日志见 `.dev/verify-302-library-intake-preview/`。

桌面运行自检用中文路径构造同名文件、已有成员、批次重复和缺失文件，核对预演只读、每条记录的状态，以及确认仅加入勾选项。原有标签和保存查询复验通过。从真实扫描任务选择产物，在预演后移走其中一项，确认整批被拒绝。重新预演标出缺失项，恢复后两项均成功加入，并保留任务及原件来源。重复预演不会新增同一批产物。

暂存版在独立用户数据目录执行 `--verify-runtime`、`--verify-ui`、`--verify-install`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins`，均返回 0。

执行 `pwsh -NoProfile -File .dev/verify-302-library-intake-preview/deploy-local.ps1` 备份并覆盖 `dist/Omnora.exe`，核对覆盖版与暂存版的 SHA-256 一致。通过根目录启动器复跑 `--verify-install`、`--verify-runtime` 和 `--verify-ui`，均返回 0。CLI 返回 `3.0.2`。备份为 `Omnora-before-intake-preview-20261208-104858.exe`，校验结果与退出码见同目录的 `deployment.txt`。干净 Windows 安装升级、实机休眠和完整跨引擎工作流留待现场验收。

## 3.0.2 · 资料库引用维护报告

2026-12-08 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。使用本机引擎、中文 OCR 语言包和模型离线执行 `scripts/build-windows.ps1 -TestOnly`。**209 项通过，零失败、零跳过**。执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3` 构建，并用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-reports-local` 暂存。日志见 `.dev/verify-302-library-reports/`。

桌面自检从检查、预演和成功搬迁三个入口导出并重新解析实际 JSON 文件。验证摘要省略路径、文件名和内部标识，手动勾选路径后保留中文并区分不同目录下的同名文件。确认时发现候选改写会拒绝整批关联，预演报告的已应用数为 0，复跑提交后的报告显示实际应用两项与阻塞三项。尝试用详细报告覆盖已有摘要时，原摘要逐字节保留。

暂存版在独立用户数据目录执行 `--verify-runtime`、`--verify-ui`、`--verify-install`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins`，均返回 0。运行自检同时复跑了共用保存逻辑的脱敏任务诊断。

执行 `pwsh -NoProfile -File .dev/verify-302-library-reports/deploy-local.ps1` 备份并覆盖 `dist/Omnora.exe`，校验覆盖版与暂存版的 SHA-256 一致。通过根目录启动器复跑 `--verify-install`、`--verify-runtime` 和 `--verify-ui`，均返回 0。CLI 返回 `3.0.2`。备份为 `Omnora-before-reports-20261208-013606.exe`，摘要与退出码见同目录的 `deployment.txt`。此前约定的干净 Windows 安装升级、实机休眠和完整跨引擎工作流留待现场验收。

## 3.0.2 · 资料库整目录搬迁

2026-12-07 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。使用本机引擎、中文 OCR 语言包和模型离线执行 `scripts/build-windows.ps1 -TestOnly`。**209 项通过，零失败、零跳过**。用 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3` 构建，并用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-relocation-local` 暂存。日志见 `.dev/verify-302-library-relocation/`。

桌面自检实际搬迁含中文子目录的样本。通过对话框预演，核对相对路径、遗漏文件、已占用位置和改写过的任务产物。预演后改写一项可关联的候选，确认时整批被拒绝。重新预演后提交两个选中项，跨库引用、标签和保存查询均复验通过。样本里的其他文件保留。

暂存版在独立用户数据目录通过七项桌面自检，`--verify-runtime`、`--verify-ui`、`--verify-install`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins` 均返回 0。

执行 `pwsh -NoProfile -File .dev/verify-302-library-relocation/deploy-local.ps1` 备份并覆盖 `dist/Omnora.exe`。覆盖版与暂存版的 SHA-256 一致。通过根目录启动器复跑 `--verify-install`、`--verify-runtime` 和 `--verify-ui`，退出码均为 0。CLI 返回 `3.0.2`。备份为 `Omnora-before-relocation-20261207-222339.exe`，校验和退出码见同目录的 `deployment.txt`。此前约定的现场安装升级、实机休眠和完整跨引擎工作流验收按原安排暂缓。

## 3.0.2 · 资料库引用检查与修复

2026-12-07 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。使用本机引擎、中文 OCR 语言包和模型，离线运行 `scripts/build-windows.ps1 -TestOnly`。**209 项通过，零失败、零跳过**。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3`，用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-references-local` 暂存。在 Qt 桌面自检中打开「检查引用」，用中文路径区分缺失的文件和目录、被改写的任务产物。验证拒绝不匹配的产物替换、确认后同步两个库的共享项目输入并保留标签与保存查询、整批拒绝已恢复的引用、移出异常引用后磁盘上的文件仍可用。访问拒绝分支未用独立 ACL 样本复测。日志存于 `.dev/verify-302-library-references/`。

暂存版在隔离用户数据目录中启动，`--verify-runtime`、`--verify-ui`、`--verify-install`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy` 和 `--verify-native-plugins` 均返回 0。

执行 `pwsh -NoProfile -File .dev/verify-302-library-references/deploy-local.ps1`，备份并覆盖 `dist/Omnora.exe`。覆盖版的 SHA-256 与暂存版一致。通过根目录启动器执行 `--verify-install`、`--verify-runtime` 和 `--verify-ui`，均返回 0，CLI 返回 `3.0.2`。旧二进制保存在 `Omnora-before-references-20261207-215352.exe`，详见同目录的 `deployment.txt`。干净 Windows 安装升级、实机休眠和完整「学习资料归档」按原安排暂缓。

## 3.0.2 · 任务结果归档与批量标签

2026-12-07 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。执行 `scripts/build-windows.ps1 -TestOnly`。首轮禁用包索引时无法创建隔离构建环境。使用本机已安装的构建依赖、FFmpeg、LibreOffice、Tesseract 中文语言包和 FSRCNN 模型重跑，确认 worker 版本为 3.0.2，**209 项通过、零失败、零跳过**。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3` 和 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.2-library-flow-local`，在独立目录暂存。首轮桌面运行自检在从任务结果打开资料库时失败。将资料库窗口移到主窗口层后重新编译。复跑扫描专项使用带中文名称的两页 PDF，验证快选避开索引和扫描报告、错选外部文件被拒绝、文件移走时整批不写入、恢复后重试和重复引用、批量标签原子增删。校验来自项目和独立任务的扫描副本仍能找到原 PDF 的第 2 页。

暂存版使用本地引擎和独立用户数据目录启动，`--verify-install`、`--verify-runtime`、`--verify-queue`、`--verify-tray`、`--verify-image-privacy`、`--verify-ui` 和 `--verify-native-plugins` 均返回 0。详细输出见 `.dev/verify-302-library-flow/staged-verify-*.log`，首轮桌面结果见 `first-staged-runtime.log`。

执行 `pwsh -NoProfile -File .dev/verify-302-library-flow/deploy-local.ps1` 备份并覆盖本地启动器、五个 `dist` 可执行文件和 worker 版本文件。七个文件的 SHA-256 与构建产物一致。覆盖后通过根目录启动器复跑七项自检，全部返回 0，CLI 返回 `3.0.2`。摘要及退出码见 `.dev/verify-302-library-flow/deployment.txt`，旧文件备份在同目录下的 `deploy-backup-20261207-173453`。本次验收为开发机本地运行。干净 Windows 安装升级、实机休眠和完整「学习资料归档」均留待现场验收。

## 中文产品官网

2026-12-06 用 Chrome 在 `/Omnora/` 子路径渲染 1440 × 960 和 390 × 844 两种视口。首轮检查后拉近主下载按钮与说明，抬高桌面截图并重新裁剪手机图。末轮确认首屏显示下载入口、链接触摸高度至少 44 像素、图片解码正常且页面没有横向滚动。用已核对的 GitHub 最新正式 Release 数据验证实际安装资产直链，并覆盖限流、多个匹配、异常主机、预览版和禁用 JavaScript 时的回退。工作台文档、工作流说明和 MIT 许可链接均在 GitHub 核对。

Chrome 再用 GitHub 的真实公开响应复核两个宽度的下载目标，均指向当时最新正式版的完整安装包。公开提交 `5e699ab` 仅包含官网静态源和专用 Pages 工作流。首次工作流在 `configure-pages` 返回 404。启用 GitHub Actions 发布源后重跑，第 2 次部署通过。公开首页、CSS、下载脚本与六张图片均返回 HTTP 200。使用 `OMNORA_LIVE_URL=https://astra-xr.github.io/Omnora/` 和 `OMNORA_REAL_API=1` 执行本地 Chrome 验收脚本，桌面 1440 × 960 和手机 390 × 844 均读取公开站点并识别到 v3.0.1 完整安装包。公开预览保存在 `.dev/omnora-site-preview/live-desktop-full.png` 和 `.dev/omnora-site-preview/live-mobile-full.png`。[部署记录](https://github.com/astra-xr/Omnora/actions/runs/47660374856/attempts/2)

## 3.0.1 · GitHub Windows 发布验收

2026-12-06 从 `08705df` 发布 Windows x64 完整安装包。Windows 运行器以 Python 3.13 完成 209 项后端回归。正式安装器的注册、快捷方式、桌面、内置引擎与卸载均通过。安装态逐工具实跑 122 项通过、零失败，HEIC 导出因可选组件缺失跳过。八组公开版升级和锁定回滚均通过，升级来源包含 2.2.2 及 3.0.0。常规 CI 的 Windows 和 Ubuntu worker、Windows 桌面和 OCR 隔离任务均通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/47546521796) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/47546521789)

首轮发布检查的「发送到」完整桌面自检超过脚本原有的 55 秒等待上限。同一条快捷方式启动路径在本机用时 62.64 秒，结果返回 0。将验收脚本的等待上限调整至 180 秒后，发布运行器用时 88.3 秒并通过原有检查。[首轮日志](https://github.com/astra-xr/Omnora/actions/runs/47543140251)

公开安装包 SHA-256 为 `71018bf6becc107b8faa5b7d610af84c0b5182fa3f4c61fcc13129acc43ff146`。随附 FFmpeg、Tesseract 对应源码和 Whisper 模型。干净 Windows 普通用户操作、实机休眠唤醒和完整「学习资料归档」仍待现场验证。[安装包及校验文件](https://github.com/astra-xr/Omnora/releases/tag/v3.0.1)

## 3.0.1 · AVIF 无损清理与本地安装预检

2026-12-05 在 Windows x64 使用 MSVC 19.44、Qt 6.8.3 和 Python 3.11。在禁用包索引、使用现有构建依赖的环境运行 `scripts/build-windows.ps1 -TestOnly`。将项目内 FFmpeg、Tesseract 及 LibreOffice 加入测试进程 PATH，提供中文语言包和已核验的 FSRCNN 模型。最终 **209 项通过，零失败、零跳过**。首轮环境缺少部分引擎，后续补齐并全量复跑。见 `.dev/verify-301-release-preflight/test-only-engines.log`。

AVIF 样本包含 EXIF、GPS、MakerNote、XMP、方向、ICC、Alpha 和非零未引用空间。原件保持不变，重新读取输出确认选中字段移除，两项 AV1 位流与原件逐字节一致。验证仅定位模式保留作者，以及动画与未知 UUID 容器还能检查、清理时拒绝输出。当前运行时缺少 `pillow-heif`，HEIC / HEIF 专项待测试。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora OmnoraCli OmnoraNativeSetup OmnoraInstallTransaction --parallel 3`，部署至 `build/Omnora-3.0.1-release-preflight-local`。暂存版的安装、图片隐私、UI 和签名插件自检均返回 0。备份并覆盖项目内 `dist/Omnora.exe` 和两个图片隐私模块，根目录启动器的安装、签名插件、UI、图片隐私、运行、队列和托盘七项自检均返回 0，CLI 显示 3.0.1。最终 AVIF 品牌区上限补丁部署后，使用 CLI 与图片隐私桌面专项复跑。详见 `deployment.txt`、`deployment-final.txt` 和对应日志。

编译仓库的 `examples/extensions/native-uppercase.cpp`，用独立的临时验收密钥签名插件包和社区目录。将交接文件复制到另一目录，以隔离用户数据验证预期签名、错误指纹拒绝、默认禁用安装、明确启用、隔离运行、原件保留与卸载。输出目录为 `build/Omnora-3.0.1-community-candidate`，验收日志为 `community-author.log`。正式维护者、公钥和渠道待确认。

使用 `scripts/package-windows.ps1 -LocalNative` 和项目内的引擎目录生成 `build/installers-3.0.1-local/Omnora-3.0.1-Windows-x64-Full-Setup.exe`。最终 SHA-256 为 `da149cdf98b917009801a0c71c643b3654a5989a5cde2c5887d7d9e8e7b31a7a`。安装态验收使用隔离目录并清除开发机的 Qt、Python 和引擎路径覆盖。实际安装文件的主程序、CLI 和图片隐私模块摘要与最终暂存版一致，六项桌面自检返回 0。FFmpeg 音频生成、LibreOffice Word 转 PDF、Tesseract 中英文识别及 whisper.cpp 启动均从随包路径通过。使用随包 CLI 复跑 AVIF 清理并重新核对压缩数据与像素，也重新验证了签名社区目录和隔离执行。见 `installer-installed.log`。

安装器用会话互斥锁保护事务。首轮并行启动的两项安装调用被互斥锁拒绝，改为串行预检。确认上述 3.0.1 新装卸载后，执行 `scripts/test-windows-native-setup.ps1 -Setup <3.0.1 完整包> -PreviousSetup <2.2.2 完整包>`。实测锁定旧 worker 时升级失败且已跟踪文件摘要保持一致。解锁后升级成功，CLI 和卸载器均为 3.0.1，最终卸载保留个人文件。见 `installer-upgrade-serial.log`。此处使用无注册的独立目录，系统快捷方式、系统卸载入口和历史任务留待干净 Windows 普通用户验收。

首轮逐工具实跑发现 `tests/smoke_tools.py` 缺少图片隐私清理条目。补上通过 worker 协议验证的 PNG 用例，用同一安装包重新安装并用随包 Python 复跑。确认作者字段从副本移除，原件字段及解码像素保留，报告复验通过。最终 **122 项通过、1 项因可选 HEIC 导出组件和 HEVC 编码器缺失而阻塞、零失败**。音频转写使用本机验收音频和模型。复跑后确认安装版应用和文件清单均已卸载。见 `installer-tools-final.log` 以及 `installed-19da2588/smoke.json`。

## 3.0.1 · 离线社区目录签发

2026-12-05 在 Windows x64 使用本机处理引擎和模型离线执行 `scripts/build-windows.ps1 -TestOnly`，得到 `207 passed in 99.05s`，零失败、零跳过。执行 `python -X utf8 -m pytest -q -ra tests/test_native_extension.py`，44 项通过。签发专项覆盖加密 PEM、错误密码、维护者指纹不匹配、包摘要或发行方不一致、已有输出保护和逐字节复现。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora OmnoraCli --parallel 3`，用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-catalog-author-local` 暂存。原生 CLI 通过 stdin 读取测试私钥密码，使用真实签名包生成目录、签名和维护者公钥。第二次签发结果逐字节相同。确认已有目录仍保留且签发结果仅含三个公开文件。

用独立接收方路径与 Windows 用户数据目录复验复制后的目录和签名，分别核对维护者、发行方，再手动安装、启用并隔离运行，核对实际产物。暂存 Qt 版 `--verify-native-plugins` 使用本轮签发的公开文件复跑离线浏览与手动安装，返回 0。日志位于 `.dev/verify-301-catalog-author/`。正式维护者、公钥交接和公开发布渠道待确认。

沿用既有桌面与 CLI 程序，备份并覆盖三个 worker 文件。三份 SHA-256 与暂存版一致，旧文件位于 `.dev/verify-301-catalog-author/deploy-backup-20261205-135519/`。覆盖后 CLI 再次跑通真实签发、逐字节复现、接收方安装及隔离执行。根目录启动器的安装、签名插件、UI、图片隐私、运行、队列和托盘七项自检均返回 0，CLI 返回 3.0.1。校验和退出码见 `deployment.txt`。

## 3.0.1 · 签名插件离线社区目录

2026-12-05 在 Windows x64 用本机引擎及模型离线执行 `scripts/build-windows.ps1 -TestOnly`，得到 `201 passed in 125.38s`，零失败、零跳过。新增 10 项社区目录用例，覆盖维护者与发行方分别确认、已签名目录替换、包改写、坏签名、重复版本、同编号不同发行方、无效来源和大小限制。

使用 MSVC 19.44、Qt 6.8.3 构建 `Omnora` 目标，81 个步骤完成。执行 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-native-catalog-local` 暂存。用独立测试维护者签名目录，并引用已编译的真实签名插件。暂存桌面 `--verify-native-plugins` 验证错误维护者指纹无法浏览、目录阅读不会增加安装记录、正确发行方指纹才可手动安装且默认禁用。

暂存版 CLI 依次执行 `native-plugin catalog-list`、`catalog-check`、`catalog-install`，再手动启用并隔离运行样本，核对真实输出及临时目录清理。目录读取阶段确认独立测试用户目录尚未建立注册库。未接入公开目录或分发渠道。验收和原始日志在 `.dev/verify-301-native-catalog/`。

备份并覆盖本地桌面程序和四个 worker 文件，五项 SHA-256 与暂存版一致。旧文件位于 `.dev/verify-301-native-catalog/deploy-backup-20261205-132424/`。覆盖版 CLI 复跑离线浏览、分别确认指纹、手动安装和隔离执行。根目录启动器的安装、签名插件、UI、图片隐私、运行、队列和托盘七项自检全部返回 0，CLI 返回 3.0.1。校验和退出码见 `deployment.txt`。

## 3.0.1 · 签名插件权限撤销

2026-12-05 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3 和 Python 3.11。以本机处理引擎和模型离线执行 `scripts/build-windows.ps1 -TestOnly`，最终得到 `191 passed in 50.53s`，零失败、零跳过。执行 `python -X utf8 -m pytest -q -ra tests/test_native_extension.py`，28 项通过。验证旧注册库兼容、撤销与提交的事务互斥、快照保留、旧授权阻止运行及重新授权后仍默认禁用。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora --parallel 3`，完成 79 步。使用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-native-revocation-local` 暂存。暂存版 `--verify-native-plugins` 返回 0。实际启动一个隔离任务并排队另一个，确认撤销后两项报告权限拒绝、没有提交产物且隔离目录已回收。复验重新授权需要核对指纹与手动启用，旧任务重试依旧被拒绝。

暂存及覆盖后 CLI 使用独立 Windows 用户数据目录，运行原有签名样本，并由第二个进程撤销授权。均验证运行进程停止、临时工作区清理、已提交产物保留、撤销期间拒绝更新和回退、重新授权后新任务可运行。覆盖版同时复跑原签名更新验收，更新中已开始的旧任务仍按原快照完成。独立执行 `dist/OmnoraExtensionIsolation.exe --verify`，10 项 LPAC 探针通过。日志位于 `.dev/verify-301-native-revocation/`。

已备份并覆盖本地桌面程序和三个 worker 文件。四个部署文件的 SHA-256 与暂存版一致。备份位于 `.dev/verify-301-native-revocation/deploy-backup-20261205-010019/`。根目录启动器的 `--verify-install`、`--verify-native-plugins`、`--verify-ui`、`--verify-image-privacy`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0。CLI 返回 3.0.1。摘要及退出码见同目录的 `deployment.txt`。

## 3.0.1 · 签名插件同发行方更新与回退

### 后端回归

2026-12-04 在 Windows x64 使用本机处理引擎与模型离线运行 `scripts/build-windows.ps1 -TestOnly`，得到 `188 passed in 99.43s`，零失败、零跳过。使用 `python -X utf8 -m pytest -q -ra tests/test_native_extension.py` 运行 25 项专项。首次复跑有 1 项断言的错误文字与实际提示不一致，修正后 25 项通过。专项覆盖旧库兼容、版本数值比较、启用状态保留、不同发行方或编号、替换候选文件、过期审核、篡改回退快照、并发只允许一个提交及写入失败的事务回滚。见 `.dev/verify-301-native-updates/windows-testonly.log` 与 `focused-final.log`。

### Windows 构建与隔离运行

使用 MSVC 19.44、Qt 6.8.3 和 Windows SDK 10.0.26100.0，完成 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora --parallel 3`，用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-native-updates-local` 暂存。以实际编译的大小写转换程序制作七个签名样本，测试签名私钥只在签名进程内存中生成和使用。

暂存版的 CLI 通过 `native-plugin preview-update`、`update` 和 `rollback` 验证实际隔离执行。观察到旧版隔离工作区且旧进程仍在运行时提交更新，旧进程仍产出大写，新版产出小写，回退后重新产出大写。拒绝其它发行方、其它插件编号、审核后改写的候选与被篡改的回退快照。回退后拒绝同版或更低版本，接受更高版本。核对卸载后的快照清理及已提交产物与原件保留。见 `.dev/verify-301-native-updates/staged-cli.log`。

暂存版 `Omnora.exe --verify-native-plugins` 验证桌面审核、确认更新和确认回退。用长任务占用处理槽，让旧版请求实际进入队列。更新后恢复该请求，确认旧摘要导致明确失败且没有新产物。回退恢复原摘要后，在任务中心沿用原任务重试成功并复核实际字节。独立运行 `dist/OmnoraExtensionIsolation.exe --verify`，10 项 LPAC 探针全部通过。详见 `staged-verify-native-plugins.log` 与 `isolation-stdout.log`。

### 本地覆盖

暂存版的 `--verify-native-plugins` 和 `--verify-runtime` 均返回 0。备份并覆盖本地桌面程序和三个 worker 文件，四个 SHA-256 与暂存版一致。原文件备份在 `.dev/verify-301-native-updates/deploy-backup-20261204-213922/`。覆盖版 CLI 复跑同一组真实签名包用例，结果一致。根目录启动器的 `--verify-install`、`--verify-native-plugins`、`--verify-ui`、`--verify-image-privacy`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0，CLI 显示 3.0.1。见 `deployment.txt` 与 `deployed-cli.log`。

## 3.0.1 · 桌面工作台重构

### 后端回归

2026-12-04 在 Windows x64 上以实际 FFmpeg、LibreOffice、Tesseract（含简体中文语言包）及本地超分模型离线执行 `scripts/build-windows.ps1 -TestOnly`。结果为 `182 passed in 95.08s`，零失败、零跳过。见 `.dev/verify-301-ui/windows-testonly.log`。

### 构建与界面实测

使用 MSVC 19.44、Qt 6.8.3 和 Windows SDK 10.0.26100.0，执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora --parallel 3`，最后一轮完成 11 步。执行 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-ui-local`。首轮专项用 Qt 复读 WebP 时发现本机 Qt 暂存目录未带 WebP 读取插件。桌面专项改用 JPEG 并独立读回复验，WebP 仍由后端实际转换和解码回归覆盖。修复了首次自动化拖动测试揭示的收藏拖动问题，并修正一次字体属性重复设置导致的 QML 编译失败。

`Omnora.exe --verify-ui` 在实际 Qt 窗口中发出本地文件拖放和鼠标事件。确认 123 个注册条目可从各自类别访问，中文需求、英文关键词、拼写误差和方向键选择生效。拖入两张 PNG，预览输入后转换，读回两张 JPEG，核对尺寸，并从历史结果取一张作为下次输入。还检查了收藏拖动保存、工作流模板画布、自动触发规则、设置生效以及 688 × 525 窗口中的执行区。

分别在实际设备像素比 1.25、1.5、2.0 和 Qt 软件渲染下执行 `--verify-ui`，四次退出码均为 0。阅读并检查首页、分类、工具、工作流及小窗口截图，修正了中文默认字形和首页重复状态。每轮生成 12 张由合成文件构造的截图。日志与截图见 `.dev/verify-301-ui/staged-ui-*.log` 和 `staged-screens-*/`。资源管理器跨进程拖放、系统文件选择器和多显示器切换留待现场复验。

### 本地覆盖

暂存版的安装探测、运行回归、图片隐私专项、队列和托盘自检全部返回 0。备份原 `dist/Omnora.exe` 到 `.dev/verify-301-ui/deploy-backup-20261204-203649/Omnora.exe` 后原子替换。验证本地 EXE 与暂存版 SHA-256 一致。根目录启动器执行 `--verify-install`、`--verify-ui`、`--verify-runtime`、`--verify-image-privacy`、`--verify-queue`、`--verify-tray`，六项返回 0。使用普通的 Python 和引擎搜索路径再次执行 `--verify-ui`，返回 0。CLI 报告版本 `3.0.1`。见 `.dev/verify-301-ui/deployment.txt` 和 `default-launcher.log`。

## 3.0.1 · 图片隐私清理

### 功能测试

2026-12-04 在 Windows x64 使用 Python 3.11.3、Pillow 12.3.0 和本机解码器。运行 `python -X utf8 -m pytest -q -ra tests/test_image_privacy.py`，24 项通过。样本覆盖 EXIF GPS、IPTC、XMP、MakerNote、实际内嵌 JPEG 缩略图、ICC、EXIF 方向、透明图、APNG、GIF、动态 WebP、多页 TIFF、BMP 非像素数据和空元数据。检查清理前后解码像素、必要显示信息和压缩数据，并验证 256 张中文和特殊字符命名文件批处理、257 张时拒绝、中途取消后清理暂存并重试、自定义选择、同名策略、匿名化、重置时间和工作流产物传递。

### 回归测试

使用 `scripts/build-windows.ps1 -TestOnly` 离线运行。首轮 180 项通过。补充缩略图和大批量用例后，第一次复跑 177 项通过、5 项因 PATH 和模型目录配置跳过，涉及 FFmpeg、Tesseract 和超分。补齐现有本地引擎和固定模型路径后，最终得到 `182 passed in 94.43s`，0 失败、0 跳过。见 `.dev/verify-301-image-privacy/windows-testonly-complete.log`。

### 安全检查

在暂存和本地 CLI 对同一批次执行 `omnora-cli.exe apply image.privacy_clean`。实际读入含 DTD 的不透明 PNG XMP、CRC 损坏的 PNG 和超过 64 MiB 的文件。前者成功移除相关块，后两者分别失败，三份原件保留，报告未写入测试用敏感值。Windows 自动化还验证了网络共享在访问前拒绝、锁定原件时覆盖失败且保持原字节、强压缩文本的读取限制和失败暂存清理。见 `.dev/verify-301-image-privacy/staged-safety.log` 和 `deployed-safety.log`。

### Windows 实际运行

使用 MSVC 19.44、Qt 6.8.3 和 Windows SDK 10.0.26100.0 执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora --parallel 3`。用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-image-privacy-local` 暂存。首次覆盖把新工具放在隐私分类首位，导致既有工作台默认项的回归检查失败，脚本回滚。保留原分类默认项并接通新工具的专用工作台后，重新构建完成 13 个步骤。暂存版 `--verify-image-privacy` 和 `--verify-runtime` 均返回 0。专项从隐私分类打开工作台，检测实际 PNG 的作者信息，提交含一张损坏图片的批次，打开已持久化的报告，核对副本像素，最后复验确认覆盖和备份恢复。

备份并覆盖了本地桌面程序及六个 worker 文件，七个部署文件的 SHA-256 与暂存版一致。原文件备份在 `.dev/verify-301-image-privacy/deploy-backup-20261204-184544/`。根目录启动器的 `--verify-install`、`--verify-image-privacy`、`--verify-runtime`、`--verify-queue`、`--verify-tray` 全部返回 0，原生 CLI 返回 `3.0.1`。校验和及退出码见 `.dev/verify-301-image-privacy/deployment.txt`。只指定独立临时目录、不覆盖 Python 和引擎路径，再从根目录启动器执行 `--verify-image-privacy`，同样返回 0。

AVIF 已实测检查，当前仅提供元数据检查。Windows 开发机缺少 Pillow 的 HEIC / HEIF 解码扩展，清理未开放。多页 TIFF 需显式允许无损重写，部分结构会被拒绝。[支持范围](IMAGE_PRIVACY.md#格式支持)

干净 Windows 普通用户安装与升级、实机休眠唤醒及「学习资料归档」完整工作流按原安排暂缓。

## 3.0.1 · 桌面签名插件与任务管理

2026-12-04 在 Windows x64 用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11 验收。离线运行 `scripts/build-windows.ps1 -TestOnly`，得到 `158 passed in 86.25s`，0 失败、0 跳过。新增回归用例确认同公钥签署的替换包无法沿用旧审核摘要。原始输出见 `.dev/verify-301-native-desktop/windows-testonly.log`。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target Omnora OmnoraExtensionIsolation --parallel 3`，再用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-native-desktop-local` 暂存。首次暂存版通过四项桌面自检，最终暂存版补跑 `--verify-native-plugins`，退出码为 0。真实签名的三个夹具分别转换文件、长时间运行和主动失败。桌面验收打开签名插件页、拒绝错误指纹、安装后默认禁用、启用生成产物、读取持久化执行记录、禁用和卸载。慢任务在隔离工作区已存在时取消，保留「已取消」状态并回收工作区。失败任务记录错误且没有新提交目录，已有产物和原件保留。

暂存版 `OmnoraExtensionIsolation.exe --verify` 的 10 项隔离专项全部通过。最终暂存版同时复跑 `omnora-cli.exe native-plugin` 的完整安装和隔离执行流程。桌面、隔离及命令行输出均在 `.dev/verify-301-native-desktop/`。

覆盖本地桌面程序、隔离宿主和三个 worker 文件，五个 SHA-256 与暂存版一致。旧文件备份在 `.dev/verify-301-native-desktop/deploy-backup-20261204-132000/`。覆盖后命令行流程与 10 项隔离专项通过。从根目录启动器执行 `--verify-install`、`--verify-native-plugins`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray`，均返回 0。CLI 返回 `3.0.1`。校验和与退出码见 `deployment.txt`。此前约定的三项环境和完整工作流验收继续暂缓。

## 3.0.1 · Windows 签名插件安装与隔离运行

2026-12-04 在 Windows x64 用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11 验收。离线执行 `scripts/build-windows.ps1 -TestOnly`，基线 153 项通过，改动后 `157 passed in 86.42s`，0 失败、0 跳过。`python -X utf8 -m pytest -q -ra tests/test_native_extension.py` 的 18 项专项全部通过。

执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target OmnoraExtensionIsolation --parallel 3`，以 x64 MSVC 单独编译 `examples/extensions/native-uppercase.cpp`。`cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-native-lifecycle-local` 暂存。直接查询 LPAC 令牌类别的尝试在本机未通过。改用挂起进程的令牌分别核对单独授权和所有应用包授权的读取结果，暂存版 `OmnoraExtensionIsolation.exe --verify` 的 10 项全部通过。首次失败和最终结果见 `final-staged-protocol.log` 与 `acl-staged-protocol.log`。[Windows 访问检查文档](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-accesscheck)

使用独立编译和签名的 ASCII 大写转换插件，以暂存版 `omnora-cli.exe native-plugin` 在独立用户目录验收。17 项顺序命令用例和两次并发提交均符合预期。验证指纹确认、默认禁用、启用、真实产物字节、1 MiB 边界、原件保留、同名产物保护、包快照篡改拒绝、禁用和卸载。安装后移走初始包和公钥文件仍能使用已保存快照。临时工作区清理完毕。原始日志在 `.dev/verify-301-native-lifecycle/`。

覆盖本地隔离宿主和三个 worker 文件，四个 SHA-256 与暂存版一致。旧文件备份到 `.dev/verify-301-native-lifecycle/deploy-backup-20261204-122448/`。覆盖后复跑完整签名样本流程、10 项隔离专项及根目录启动器的 `--verify-install`、`--verify-runtime`、`--verify-queue`、`--verify-tray`，均返回 0。CLI 返回 `3.0.1`。校验和与退出码见 `deployment.txt`。签名包桌面入口和此前约定暂缓的三项验收仍待进行。

## 3.0.1 · Windows 第三方签名包准入

2026-12-04 在 Windows x64 用本机 Python 3.11、离线引擎和模型运行 `scripts/build-windows.ps1 -TestOnly`。改动前 139 项通过。改动后得到 `153 passed in 79.91s`，0 失败、0 跳过。另用 `python -X utf8 -m pytest -q -ra tests/test_native_extension.py` 执行 14 个专项用例，全部通过，覆盖签名与公钥、改写、协议、ZIP 结构、大小限制和程序架构。日志在 `.dev/verify-301-native-signing/`。

使用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-native-signing-local` 暂存。实际运行 `omnora-cli.exe verify-native-plugin <包> --trusted-key <公钥>`，使用已编译的 Windows x64 随包探针作为可执行文件。匹配公钥的包返回 0，生成三个核对用摘要。不匹配的公钥、缺签、改写清单、改写程序及签名有效但协议不兼容的五个包均返回 1。试验公钥和包带中文文件名，私钥仅在生成夹具的进程内存中存在。输出见 `staged-cli.log`。

本地 `dist/worker/formabox` 的两项文件与暂存版 SHA-256 一致。原 `__main__.py` 备份在 `.dev/verify-301-native-signing/deploy-backup-20261204-120403/`。从本地 CLI 复跑 6 个签名包用例，全部符合预期。复跑 Windows LPAC 10 项专项以及根目录启动器的 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray`，全部返回 0。CLI 版本为 `3.0.1`，摘要和退出码见 `deployment.txt`。原生插件安装与运行待开发，三项现场及工作流验收按原安排暂缓。

## 3.0.1 · Windows 原生插件请求与产物协议

2026-12-04 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。以本机引擎和模型离线执行 `scripts/build-windows.ps1 -TestOnly`，得到 `139 passed in 102.29s`，0 失败、0 跳过。运行 `cmake --build build/windows-3.0.1-scan-retry --config Release --target OmnoraExtensionIsolation --parallel 3`，完成宿主和探针的 4 个编译及链接步骤。使用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-extension-protocol-local` 暂存。

暂存版执行 `OmnoraExtensionIsolation.exe --verify`，10 个用例全部通过，退出码为 0。正向用例重验请求只读、管道只写、文件访问拒绝、回环拒绝和子进程拒绝，并读取已提交的实际产物。负向用例覆盖不兼容版本、声明配额超限、实际写入超限、截断、多余字节、内容不符、完整响应后子进程退出 19、收到部分响应后超时，以及目标已存在时保留旧文件并移除暂存文件。每个用例核对临时目录清理。原始日志在 `.dev/verify-301-extension-protocol/`。

备份并覆盖 `dist/OmnoraExtensionIsolation.exe` 和 `dist/OmnoraExtensionProbe.exe`，文件版本均为 3.0.1，SHA-256 与暂存版相同。部署后并行执行两次 `OmnoraExtensionIsolation.exe --verify`，两次均通过 10 个用例，共用的临时目录清理完毕。直接在容器外运行探针返回预期的 10。根目录启动器的 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0，CLI 返回 `3.0.1`。备份位于 `.dev/verify-301-extension-protocol/deploy-backup-20261204-104538/`，校验和退出码见 `deployment.txt`。签名包准入待开发，三项现场及工作流验收按原安排暂缓。

## 3.0.1 · 扫描入库重试来源校验

2026-12-04 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。首次执行 `scripts/build-windows.ps1 -TestOnly` 时离线构建隔离找不到 setuptools。改用本机已安装的构建依赖后，沙箱基线为 131 项通过、6 项跳过，跳过项涉及硬链接、模型和引擎路径。补齐本机引擎和模型路径后离线复跑 `scripts/build-windows.ps1 -TestOnly`，得到 `139 passed in 88.69s`，0 失败、0 跳过。日志在 `.dev/verify-301-scan-retry/`。

以 `python -X utf8 -m pytest -q -ra tests/test_scan_library.py` 运行专项，6 项通过。用实际 PDF 验证原件不变、已移动、改写后大小和修改时间仍相同、报告相同大小替换及旧报告兼容。确认原件不可核对时副本及索引仍可搜索，报告摘要不符时没有提交新结果。中文扫描样本调用本机 Tesseract，命中第 2 页。

使用 Ninja 配置 `build/windows-3.0.1-scan-retry`，执行 `cmake --build build/windows-3.0.1-scan-retry --config Release --parallel 3`，首次完整构建完成 117 步。初次编译器探测遇到 MSVC C1902，改用 Release 探测并在本机重跑。Qt 暂存用 `cmake --install build/windows-3.0.1-scan-retry --config Release --prefix D:/tool/FormaBox/build/Omnora-3.0.1-scan-retry-local`，使用绝对路径生成 `qt.conf`。首轮桌面运行自检返回 3，重新编译包含资料库成员范围修正的自检后，扫描专项成功从任务结果拒绝替换报告，并在恢复原报告后从两份副本定位各自原件的第 2 页。首轮及复跑输出见 `first-runtime.log` 和 `staged-verify-runtime.log`。

暂存版和覆盖后的根目录启动器分别执行 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray`，退出码均为 0。暂存运行自检同时复跑了真实 OCR 和语音转写的原件定位。备份并覆盖 `dist/Omnora.exe` 和 `dist/worker/formabox/scan_library.py`，两份文件的 SHA-256 与暂存版相同。备份位于 `.dev/verify-301-scan-retry/deploy-backup-20261204-011239/`，摘要和退出码见 `deployment.txt`。本地 CLI 返回 `3.0.1`。干净 Windows 普通用户安装升级、实机休眠和完整「学习资料归档」依原安排暂缓。

## 3.0.1 · 本地资料库保存与复跑查询

2026-12-04 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。运行 `scripts/build-windows.ps1 -TestOnly`，沙箱基线 136 项通过，1 项因 NTFS 硬链接权限跳过。随后离线复跑，确认安装 `formabox-worker-3.0.1`，得到 `137 passed in 82.38s`，0 失败、0 跳过。原始输出见 `.dev/verify-301-saved-queries/baseline.log` 与 `windows-testonly.log`。

使用 Ninja 重新配置 `build/windows-3.0.1-saved-queries`。执行 `cmake --build build/windows-3.0.1-saved-queries --config Release --parallel 3`，再用 `cmake --install build/windows-3.0.1-saved-queries --config Release --prefix build/Omnora-3.0.1-saved-queries-local` 暂存。暂存版的 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0。启动器、桌面程序、CLI 和隔离程序的 Windows 文件版本均为 3.0.1。

桌面运行自检从「查找文件」保存查询，关闭并重新打开，在不同标签和来源范围下复跑。核对了名称、扩展名、大小和本地修改日期，验证恢复的范围读取最新标签，原件重新定位后命中新路径，成员移出后返回空范围。同库查询可删除，其他库无法按编号删除该查询。两份目录实例验证独立写入、重复名称和非法范围拒绝、「全部标签」与「未标记」的区分，以及目录格式从 2、3、4 再回到 3 和 2。实际 OCR 与 Whisper 来源定位回归也通过。专项输出见 `.dev/verify-301-saved-queries/staged-verify-runtime.log`。

使用 `OmnoraExtensionIsolation.exe --verify` 和 `scripts/test-windows-ocr-sandbox.ps1 -Sandbox <暂存 OCR 探针>` 复核 Windows 隔离。两项退出码均为 0。分别见 `extension-isolation.log` 与 `ocr-isolation.log`。

覆盖本地启动器、桌面程序、CLI、三个隔离组件和 worker 版本模块。七个文件的 SHA-256 与暂存版一致，桌面程序摘要为 `FC3E48DBAD74EE49DA32D5E054971B986F509945E3E676B12DA43AACF2A68C03`。旧文件备份至 `.dev/verify-301-saved-queries/deploy-backup-20261204-003403/`。根目录 `Omnora.exe` 的 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0，`dist/omnora-cli.exe --version` 返回 `3.0.1`。干净 Windows 安装升级、实机休眠唤醒和完整「学习资料归档」按用户安排暂缓。

## 3.0.0 · GitHub Windows 发布验收

2026-12-03 从 `cd57052` 发布 Windows x64 完整安装包。发布工作流的 Python 3.13 后端回归通过 137 项，验证了安装注册、快捷方式、随包引擎、OCR AppContainer、插件 LPAC 探针和卸载。安装态工具实跑 121 项通过、0 项失败。HEIC 缺可选组件，跳过 1 项。七组既有版本升级回滚全部通过，包含从 2.2.2 升级。常规 CI 的 Windows、Ubuntu worker、桌面和 OCR 隔离任务通过。安装包 SHA-256 与发布校验文件相符后公开。此前三项现场及完整工作流验收仍按原安排暂缓。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/47113617820) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/47113618147) · [安装包及校验文件](https://github.com/astra-xr/Omnora/releases/tag/v3.0.0)

## 3.0.0 · 资料库定位 OCR 与转写原件

2026-12-03 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。离线执行 `scripts/build-windows.ps1 -TestOnly`。沙箱基线 134 项通过、1 项因 NTFS 硬链接权限跳过。本机复跑新增用例后的测试，得到 `137 passed in 81.43s`，0 失败、0 跳过。新增用例覆盖复用原有 FTS 缓存后返回多段字幕起止时间、中文短词、隔离搜索范围、失效原件和无效字幕的普通文本回退。

用纯图像的两页扫描 PDF 和已有 JFK 测试音频运行 `python -m formabox run --request -`，处理引擎分别为 Tesseract 和本机 Whisper。OCR 产物命中第 2 页，转写 SRT 命中提供起止时间。后者生成的字幕结束端超出该短录音的实际长度，原音预览按 FFmpeg 读出的媒体时长收窄。原始输出见 `.dev/verify-300-library-origins/ocr-origin.jsonl`、`ocr-hits.json`、`speech-origin.jsonl` 和 `speech-hits.json`。

另以真实 Tesseract 运行 `image.ocr` 和 `pdf.scan_library`，核对输出里记录的来源类型、路径及大小。结果分别见同目录的 `image.ocr.jsonl`、`pdf.scan_library.jsonl`。

沿用 592 份混合基准文件，并加入同一批测试生成的 OCR PDF 和转写 SRT，共 594 份。三轮首次索引、重复搜索、OCR 搜索及转写搜索的中位耗时分别为 2809.1、934.3、873.3 和 927.9 毫秒，暖索引复用 594 份。缩小至 296 个成员后，恢复完整范围时复用 296 份。完整范围索引大小为 8,085,504 字节，原始结果见 `.dev/verify-300-library-origins/origin-benchmark.json`。

运行 `cmake --build build/windows-3.0.0-library-index-extensions --config Release --parallel 3`，再用 `cmake --install build/windows-3.0.0-library-index-extensions --config Release --prefix build/Omnora-3.0.0-library-origins-local` 暂存。桌面验收使用 `FORMABOX_VERIFY_ORIGIN_SCAN`、`FORMABOX_VERIFY_ORIGIN_AUDIO` 选择实际扫描和录音样本，并用已有离线模型运行转写。首轮 `--verify-runtime` 返回 3。录音预览请求携带多余的界面字段，worker 按参数规则拒绝预览。修正为界面内部状态后重新构建。首轮输出保存在 `first-runtime.log`。

修正后，暂存版的 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0。桌面测试将真正的扫描 OCR PDF 和转写 SRT 从任务产物加入同一个资料库。实际验证了阅读器打开原件第 2 页、原件重新定位、改写后的来源拒绝及产物预览，并在原始音频工作台核对起止时间。专项输出见 `staged-verify-runtime.log`。

覆盖本地桌面程序及七个 worker 模块，八个文件的 SHA-256 与暂存版一致。桌面 EXE 摘要为 `61A889905F9CB777E3669BC202130BA6CDFABB25D5D1E2C8FDB3DBC6AC1E9AF5`。旧文件备份至 `.dev/verify-300-library-origins/deploy-backup-20261203-204712/`。从根目录启动器以相同样本复跑四项桌面自检，退出码均为 0，CLI 返回版本 `3.0.0`。干净 Windows 安装升级、实机休眠唤醒及完整「学习资料归档」仍按用户安排留待考试结束后验收。

## 3.0.0 · 文件检索范围与 Windows 插件权限隔离

2026-12-03 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。执行 `scripts/build-windows.ps1 -TestOnly`。沙箱基线为 133 项通过、1 项因 NTFS 硬链接权限跳过。在本机离线运行新增范围用例后的同一命令，得到 `135 passed in 81.27s`，0 失败、0 跳过。原始输出见 `.dev/verify-300-search-isolation/baseline.log` 和 `windows-testonly.log`。

范围用例验证零字节、一侧留空、上下界相等、反向范围、超出 64 位上限的数字和非法日期。Windows 本地跨午夜样本验证结束日最后的亚秒时间与次日零点进入各自日期。桌面自检从「查找文件」填写范围，按标签、来源和扩展名组合搜索，再打开命中的同名文件。输出包含 `Library metadata ranges passed`。

生成两组共 592 份测试文件，其中 480 份 TXT、64 份 DOCX、48 份两页 PDF。每轮使用新的 SQLite 文件，连续执行直接搜索、首次建立索引、重复搜索、缩小到 296 份后搜索、恢复完整范围后搜索。三轮均核对了 32 个完整范围命中、PDF 页码和缩小范围后的 16 个命中。下表是三轮中位数，计时从 worker 搜索入口开始，系统磁盘缓存未清空。单库缓存约 7.71 MiB，原始结果见 `.dev/verify-300-search-isolation/index-benchmark.json`。复跑时把 `OMNORA_RANGE_BENCH_ROOT` 指向新建空目录，从项目虚拟环境运行同目录的 `benchmark-library-index.py`。

| 搜索场景 | 中位耗时 | 复用份数 |
| --- | ---: | ---: |
| 直接读取 | 3,580.2 ms | 0 / 592 |
| 首次建索引 | 3,117.2 ms | 0 / 592 |
| 重复搜索 | 928.4 ms | 592 / 592 |
| 缩小范围 | 537.4 ms | 296 / 296 |
| 恢复完整范围 | 1,943.9 ms | 296 / 592 |

隔离探针命令为 `OmnoraExtensionIsolation.exe --verify`。沙箱内的控制进程无法建立回环基线，返回 WSAEACCES。在本机运行时，复用启动器作为子进程的初版能创建 LPAC，但初始化失败并返回 `0xC0000142`。拆分为最小 Win32 子程序后，零能力令牌可完成文件和子进程检查，Winsock 初始化仍返回 `10107`。仅授予 `registryRead` 后，探针能实际尝试连接已验证可用的回环监听并被拒绝。正式原型在启动前核对令牌只包含该项能力和预期容器 SID。暂存探针验证了只读输入句柄、只追加输出句柄、未授权文件拒绝、子进程拒绝和回环拒绝。原始输出见 `.dev/verify-300-search-isolation/staged-isolation.log`。

使用 `cmake --build build/windows-3.0.0-library-index-extensions --config Release --parallel 3` 构建，再用 `cmake --install build/windows-3.0.0-library-index-extensions --config Release --prefix build/Omnora-3.0.0-search-isolation-local` 暂存。桌面自检 `--verify-install`、`--verify-runtime`、`--verify-queue`、`--verify-tray` 均返回 0。最后重编探针并复核桌面 EXE 的 SHA-256 未变化。最终暂存隔离检查返回 0，直接启动探针子程序返回 10，导入表只有 KERNEL32。最终隔离日志见 `final-staged-isolation.log`。

覆盖本地桌面程序、`local_index.py` 和两份隔离 EXE。四个文件的 SHA-256 与暂存版一致，桌面 EXE 的 SHA-256 为 `1BB10B252DD9A219E2D8CFC59C3BA1CD1BE7ECF6B8C7B18FADAE5DBB69C6BFA5`。覆盖前的文件已备份至 `.dev/verify-300-search-isolation/deploy-backup-20261203-200109/`。覆盖后的根目录启动器四项自检及 `dist/OmnoraExtensionIsolation.exe --verify` 均返回 0，命令行版本为 `3.0.0`。干净 Windows 安装升级、实机休眠唤醒及完整「学习资料归档」待用户考试结束后验收。

## 3.0.0 · 资料库 FTS5 索引和声明式插件

2026-12-03 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。运行 `scripts/build-windows.ps1 -TestOnly`。沙箱基线为 132 项通过、1 项因 NTFS 硬链接权限跳过。包含资料库 FTS5 新用例的本机离线复测为 `134 passed in 81.56s`，0 失败、0 跳过。原始输出位于 `.dev/verify-300-library-index-extensions/baseline.log` 和 `windows-testonly.log`。

新增后端测试对照首次提取、命中缓存及直接搜索，核对中文短词、带引号的字面查询、Unicode 大小写折叠及文件修改后的重提取。还直接查询 SQLite FTS5 表，验证范围缩小和空范围时清理过期词条。可单独运行 `python -m pytest -q tests/test_library_index.py`。

使用 Ninja Release 全量配置 `build/windows-3.0.0-library-index-extensions`，执行 `cmake --build build/windows-3.0.0-library-index-extensions --config Release --parallel 3`，再用 `cmake --install build/windows-3.0.0-library-index-extensions --config Release --prefix build/Omnora-3.0.0-library-index-extensions-local` 暂存。

首轮暂存运行自检返回 3。插件工作流已完成，自检按普通任务的根路径找统计报告而失败。改为从任务产物记录取已提交的报告路径，并校验任务标题中的插件版本，再重新编译和验收。首轮日志保存在 `.dev/verify-300-library-index-extensions/first-runtime.log`。

单独使用示例清单和 `python -m formabox run --request -` 运行两步工作流。统计报告显示清理结果有 2 行，原件字节一致。原始 worker 事件位于 `.dev/verify-300-library-index-extensions/sample-plugin/worker-events.jsonl`。

修正后在暂存版运行 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray`，退出码均为 0。资料库桌面验收验证开启索引、首次提取、二次复用、按来源和标签限定后的 PDF 第 2 页命中、重建和关闭。插件桌面验收用独立清单验证 API 不兼容、额外权限、非法参数及未开放工具均被拒绝。正常清单默认禁用，启用并重新进入后可运行。实际成果为清理后的统计，任务历史显示插件名称、版本和产物。禁用和卸载后无法重新提交，原件及已有产物仍可读取。专项输出见 `.dev/verify-300-library-index-extensions/staged-verify-runtime.log`。

覆盖本地桌面程序及四个 worker 模块。五个文件的 SHA-256 与暂存版一致，桌面 EXE 的 SHA-256 为 `2B651C4239A113F3848CB4B0A5E216ED622474A4B23F49D847D67E8EF86CBC75`。旧文件备份于 `.dev/verify-300-library-index-extensions/deploy-backup-20261203-192527/`。从根目录启动器复跑四项自检均返回 0，`dist/omnora-cli.exe --version` 返回 `3.0.0`。干净 Windows 普通用户安装升级、实机休眠唤醒和完整「学习资料归档」仍待环境具备后验收。

## 3.0.0 · 资料库文件名、路径和扩展名检索

2026-12-03 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。基线执行 `scripts/build-windows.ps1 -TestOnly`，沙箱内 129 项通过，1 项因 NTFS 拒绝创建硬链接而跳过。新增用例后在本机离线执行同一命令，得到 `133 passed in 110.62s`，0 失败、0 跳过。两次输出见 `.dev/verify-300-library-metadata/baseline.log` 和 `windows-testonly.log`。

新增的 3 项后端用例覆盖了同名文件、重叠目录引用、中文路径、两种路径分隔符、大小写混合的扩展名、无扩展名、无匹配和非法输入。测试在检索期间拦截打开文件内容的调用，并核对结果里的大小及修改时间。还验证了失效引用、100 项命中上限和遍历上限。可单独运行 `python -m pytest -q tests/test_library_file_search.py`。

运行 `cmake --build build/windows-3.0.0-library-search --config Release --parallel 3`，再用 `cmake --install build/windows-3.0.0-library-search --config Release --prefix build/Omnora-3.0.0-library-metadata-local` 暂存编译产物和 worker。暂存 EXE 的 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0。

桌面自检从「查找文件」入口运行真实检索。在甲库用两个目录下的同名讲义验证路径筛选，逐项核对无扩展名和查无结果，并确认预览打开乙目录的原件。结合标签及「项目输入」筛选后只返回该来源的成员。项目原件重新定位后，旧路径不再命中，新路径可查询。移出成员后旧结果无法预览。切到乙库只返回该库登记的同名文件。输入为空时搜索按钮禁用。原有正文搜索与 PDF 跳页自检也通过。日志见 `.dev/verify-300-library-metadata/staged-verify-runtime.log`。

将 `dist/Omnora.exe` 和随包 worker 的 `formabox/__main__.py`、`formabox/local_index.py` 一起覆盖到本地，三个文件的 SHA-256 均与暂存版一致。桌面 EXE 的 SHA-256 为 `EA8A8590169669460D8F5E010FEFE4A96A1FABEB2CD0A6EDD5F267BB0823361D`。旧文件备份于 `.dev/verify-300-library-metadata/deploy-backup-20261203-163713/`。通过根目录启动器复跑四项自检，均返回 0。`dist/omnora-cli.exe --version` 返回 `3.0.0`。干净 Windows 普通用户安装升级、实机休眠唤醒和完整「学习资料归档」工作流仍待环境具备后验收。

## 3.0.0 · 资料库正文搜索与 PDF 跳页

2026-12-03 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。离线执行 `scripts/build-windows.ps1 -TestOnly`。沙箱内 129 项通过，1 项因 NTFS 拒绝创建硬链接而跳过。在本机 Windows 环境复跑得到 `130 passed in 113.04s`，0 失败、0 跳过。两次原始输出分别在 `.dev/verify-300-library-search/testonly.log` 和 `windows-testonly.log`。

在独立的 Ninja Release 目录运行 `cmake --build build/windows-3.0.0-library-search --config Release --parallel 3`，再执行 `cmake --install build/windows-3.0.0-library-search --config Release --prefix build/Omnora-3.0.0-library-search-local`。本轮构建和桌面自检的日志集中在 `.dev/verify-300-library-search/`。

使用暂存版运行 `--verify-install`、`--verify-runtime`、`--verify-queue`、`--verify-tray`，四项退出码均为 0。桌面自检在甲库添加文本和两页 PDF，在乙库加入含 Markdown 的目录，三份原件包含同一关键词。甲库搜到两项，同标签叠加「项目输入」后只剩 PDF，点击命中后核对了阅读器的源路径和当前页（第 2 页）。乙库只搜到自己的 Markdown，预览指向该文件。

移动 PDF 后仍能搜索其余成员，并能看到失效引用。重新定位后在新路径命中。改写文本后，旧命中无法打开，新关键词能找到新正文。分别在搜索途中、结果返回后移出成员，验证旧结果被丢弃或阻止打开。无匹配成员时搜索入口禁用。另用真实哈希任务生成报告，修改该产物后再次检索，结果列出被跳过的报告及两个有效原件。切换筛选后，旧命中列表和搜索框均已清空。专项输出见 `staged-verify-runtime.log`。

覆盖本地 `dist/Omnora.exe` 后，从根目录 `Omnora.exe` 再次运行相同四项自检，退出码依次为 0、0、0、0。`dist/omnora-cli.exe --version` 返回 `3.0.0`。暂存版与部署版桌面程序的 SHA-256 同为 `F80E203B288707617DD1767D8FFDEB5B3E6F3D9CAB9E4A0B62653FFBF01FCFE0`。旧程序保存在 `.dev/verify-300-library-search/deploy-backup-20261203-111748/`。干净 Windows 普通用户安装升级、实机休眠唤醒和完整「学习资料归档」工作流仍待环境具备后验收。

## 3.0.0 · 资料库成员标签与来源筛选

2026-12-03 在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。离线运行 `scripts/build-windows.ps1 -TestOnly`，沙箱内 129 项通过，1 项因创建 NTFS 硬链接时返回 WinError 5 而跳过。随后在本机 Windows 环境复跑，同一套后端测试 **130 项通过，0 项失败，0 项跳过**，耗时 80.03 秒。

首次在旧的增量构建目录链接时，`main.cpp.obj` 仍引用两参数的旧函数符号，MSVC 报 LNK2019。改在独立目录用 Ninja、Release 和 `-DCMAKE_TRY_COMPILE_CONFIGURATION=Release` 重新配置。执行 `cmake --build build/windows-3.0.0-tags --config Release --parallel 3` 全量构建，再用 `cmake --install build/windows-3.0.0-tags --config Release --prefix build/Omnora-3.0.0-tags-local` 暂存。暂存版安装、运行、队列和托盘四项自检均返回 0。

桌面运行自检先在甲库给普通文件打标签，再将同一文件以项目输入身份加入乙库。编号合并后甲库仍保留自己的标签，乙库可以另加「待复习」。用一次真实 `file.hash` 生成报告，再用第二次任务处理该报告，确认「任务产物」筛选命中的资产编号与下游任务记录的输入编号、生成任务一致。通过标签编辑框验证了首尾空格处理、重复添加去重，并通过目录接口验证了拒绝多行标签。

使用两个下拉框验证了三种来源、单标签、「未标记」、组合无匹配，以及只将命中的报告载入工作台。模拟另一处更改标签后再次载入，界面保留打开状态并刷新结果。重新定位原件、移除项目、关闭并重新打开资料库后，原件仍能按标签和来源找到。在甲库移出并重新加入原件，甲库的旧标签已清除，乙库的标签保留。另用两个独立目录实例逐项增删同一成员的标签，验证重新打开保留两次写入，目录格式随标签从 2 升到 3，清空后回到 2。专项输出见 `.dev/verify-300-tags/staged-verify-runtime.log`。

覆盖本地 `dist/Omnora.exe`，SHA-256 与暂存版一致。旧程序备份于 `.dev/verify-300-tags/deploy-backup-20261203-101437`。通过根目录 `Omnora.exe` 运行 `--verify-install`、`--verify-runtime`、`--verify-queue`、`--verify-tray`，四项均返回 0。已部署的 `dist/omnora-cli.exe --version` 返回 `3.0.0`。干净 Windows 普通用户安装升级、实际休眠唤醒及完整「学习资料归档」工作流仍按原计划暂缓。

## 3.0.0 · 多资料库共享引用

2026-12-02，在本机 Windows x64 上使用 Qt 6.8.3、MSVC 19.44、Windows SDK 10.0.26100.0 和 Python 3.11。离线运行 `scripts/build-windows.ps1 -TestOnly`，沙箱内 129 项通过，NTFS 硬链接夹具因 WinError 5 跳过 1 项。在本机 Windows 环境复跑同一命令，**130 项通过，0 项失败，0 项跳过**，耗时 81.91 秒。

使用 `cmake --build build/windows-3.0.0 --config Release --parallel 3` 构建，再用 `cmake --install build/windows-3.0.0 --config Release --prefix build/Omnora-3.0.0-libraries-local` 暂存。桌面专项使用独立临时目录、两份文本和 `file.hash` 实际生成的 JSON。甲库直接选入原件，乙库从项目加入同一原件、额外的一份文本和哈希报告。核对原件及产物编号与任务来源记录一致，重复加入同一原件仍只计一项。包含缺失路径的一批文件添加失败，甲库的原有成员保留。

移动原件后，在项目中重新定位，再移除源项目、关闭并重新打开资料库。两库保留了原路径和新位置。移出甲库成员并移除甲库后，从乙库成功预览移动后的原件，并将三项实际路径载入工作台。改写哈希报告后载入整库会报错，仍可单独读取原件。移除最后一库后，原件内容及产物文件均保留。

用旧格式项目和两个独立的 `ProjectCatalog` 实例复核磁盘记录。创建首库后原任务和来源编号可读取，重新定位后另一个实例可解析新位置。移除最后一库时，共享资产表已清理，磁盘目录恢复格式 1。暂存版运行 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray` 均返回 0。日志见 `.dev/verify-300-libraries/delivery-staged-verify-runtime.log`。

本轮覆盖 `dist/Omnora.exe`，与暂存版 SHA-256 一致，旧程序备份于 `.dev/verify-300-libraries/deploy-backup-20261202-233020`。从根目录 `Omnora.exe` 复跑上述四项自检，退出码均为 0，`dist/omnora-cli.exe --version` 返回 `3.0.0`。干净 Windows 普通用户安装升级、实机休眠唤醒和整条「学习资料归档」工作流验收继续暂缓。

## 3.0.0 · 项目正文增量索引

2026-12-02，在 Windows x64 上使用 MSVC 19.44、Qt 6.8.3、Windows SDK 10.0.26100.0 和 Python 3.11。开始前运行 `scripts/build-windows.ps1 -TestOnly`，125 项原有测试通过。新增回归覆盖跨连接复用、目录新增和删除、同大小同修改时间的改写、文件夹迁移、清空引用、PDF 页码、读取失败、字符预算以及中断时的事务回滚。

首次包含硬链接用例的全量回归为 128 项通过、1 项失败，沙箱在创建 NTFS 硬链接夹具时返回 WinError 5。把硬链接和残留日志检查拆成独立用例后，沙箱内专项 6 项通过，1 项因夹具权限跳过。最终在沙箱外的本机 Windows 环境离线运行同一 `-TestOnly` 命令，**130 项通过，0 项失败，0 项跳过**，耗时 78.71 秒。实际建立的硬链接被 worker 拒绝用作索引，原件内容完好。

执行 `cmake --build build/windows-3.0.0 --config Release --parallel 3` 和 `cmake --install build/windows-3.0.0 --config Release --prefix build/Omnora-3.0.0-index-local`。在暂存 EXE 上运行 `--verify-install`、`--verify-runtime`、`--verify-queue` 和 `--verify-tray`，退出码均为 0。桌面项目页先直接搜索，再开启索引，首次提取 2 份、第二次复用 2 份。移动并重新定位 PDF 后复用 1 份、重新提取 1 份，命中仍跳到第 2 页。关闭后恢复直接搜索，再次开启时重新建库。另一窗口持有项目索引锁期间移除失败，释放锁后移除成功，原件仍可读取。

本机样本包含 12 份各 32 页的文字层 PDF 和 12 份各含 401 段文字的 DOCX。用暂存 worker 运行 `.venv/Scripts/python.exe .dev/verify-300-index/benchmark.py`，每次搜索启动独立进程并核对所有结果。直接搜索三次为 873、643、593 毫秒，中位数 643 毫秒。首次建库 624 毫秒，复用后三次为 238、235、228 毫秒，中位数 235 毫秒。三种方式的 24 个命中、片段和页码一致，索引占 212,992 字节。索引仍需从磁盘读取源文件核对摘要。日志和复测脚本在 `.dev/verify-300-index`。

对已部署的 worker 运行 `.venv/Scripts/python.exe -B .dev/verify-300-index/interrupt.py`。两份 250 万字符级文本建库后同时改写，在第一份索引已写入、整次事务尚未提交时让子进程以 73 退出。磁盘存在回滚日志，重新打开数据库时两份正文均恢复至上次完整版本，再搜索命中两份新正文。

备份位置为 `.dev/verify-300-index/deploy-backup-20261202-182301`。本地部署更新 `dist/Omnora.exe` 和 worker 的三个文件，并与暂存版逐个核对 SHA-256。通过根目录 `Omnora.exe` 复跑安装自检、运行、队列和托盘四项，均返回 0，`dist/omnora-cli.exe --version` 返回 `3.0.0`。干净 Windows 普通用户安装升级、实机休眠唤醒和整条「学习资料归档」工作流验收继续暂缓。

## 3.0.0 · 项目任务来源追溯

2026-12-02 在 Windows x64 上复用 MSVC 19.44、Windows SDK 10.0.26100.0、Qt 6.8.3 和 Python 3.11。通过现有虚拟环境和本地引擎运行 `scripts/build-windows.ps1 -TestOnly`，**125 项通过、0 项失败、0 项跳过**，用时 38.88 秒。Python 退出时仍有既有的 pyreadline3 句柄清理警告。

用 `cmake --build build/windows-3.0.0 --config Release --parallel 3` 构建，再通过 `cmake --install build/windows-3.0.0 --config Release --prefix build/Omnora-3.0.0-sources-local` 暂存。首次 `--verify-runtime` 在新增的工作台导出测试停下，夹具绕过工作台入口并缺少必须的图像预览参数。复查用例改为通过实际工作台打开图片并导出。

暂存版的 `--verify-install`、`--verify-queue`、`--verify-runtime` 和 `--verify-tray` 均返回 0。来源专项验证旧项目读取、重新打开目录后资产编号稳定、原件移动后同时显示使用时和当前路径、移除引用后历史仍可查看、下游任务关联生成任务，以及修改后的产物改为直接输入。测试从图片工作台导出真实文件，并用加密任务验证项目目录未记录密码夹具及其输入来源。项目移除后原件和结果文件仍在。日志位于 `.dev/verify-300-sources`。

备份旧的 `dist/Omnora.exe` 到 `.dev/verify-300-sources/deploy-backup-20261202-152209` 后，覆盖并核对 SHA-256。通过项目根目录启动器再跑四项自检，退出码均为 0，已部署 CLI 返回 `3.0.0`。干净 Windows 普通用户安装升级、真实休眠唤醒和「学习资料归档」整条综合验收仍暂缓。

## 3.0.0 · 项目正文搜索、文件重新定位与脱敏诊断

2026-12-02 在 Windows x64（构建 26200）使用 MSVC 19.44、Windows SDK 10.0.26100.0、Qt 6.8.3 和 Python 3.11。复用虚拟环境内的 setuptools 和已有 FFmpeg、Tesseract 中英文语言包、LibreOffice、whisper.cpp 与 FSRCNN 模型，离线运行 `scripts/build-windows.ps1 -TestOnly`。最终结果为 **125 项通过，0 项失败，0 项跳过**，用时 39.85 秒。初次运行的 PDF 测试夹具把内容流直接嵌入页面，PDFium 没有读到文字层。改为间接流后，第二页命中用例通过。新增样本覆盖 UTF-16 中文长文本、DOCX、带文字层的 PDF、项目范围外文件、重复引用以及缺失文件。

使用 `cmake --build build/windows-3.0.0 --config Release --parallel 3` 和 `cmake --install build/windows-3.0.0 --config Release --prefix build/Omnora-3.0.0-local` 构建、部署暂存版。`--verify-runtime` 的项目专项用两个包含同一关键词的项目验证搜索范围，并验证已完成任务的 JSON 文件产物参与搜索。PDF 结果打开正确页；移动原件后旧结果失效，重复目标被拒绝。重新定位后保存的引用更新，任务和产物记录保持一致，文件内容保持一致。

桌面专项通过一项缺少输入文件的视频转换任务验证脱敏诊断。原失败文本带有文件名，预览和导出的 JSON 仅包含结构化字段。核对应用版本、FFmpeg 可用状态、排队至失败的执行阶段及错误码，向已存在的诊断目标再次保存时返回错误，原诊断内容保持一致。搜索每次读取当前文件，单文件最多 64 MiB，PDF 最多 300 页。项目目录搜索有文件和正文预算，最多返回 100 条，触及预算时提示部分结果。

暂存版和项目根目录启动器的 `--verify-install`、`--verify-queue`、`--verify-runtime`、`--verify-tray` 均返回 0。覆盖前在 `.dev/verify-300/deploy-backup-20261202-141106` 备份旧文件，覆盖 7 个文件并逐项核对 SHA-256。根目录启动器、桌面 EXE 和 `dist/omnora-cli.exe --version` 确认为 `3.0.0`。干净 Windows 普通用户安装升级、真实休眠唤醒和「学习资料归档」整条综合验收暂缓。

## 2.2.2 · Windows 本地覆盖与安装验收准备

2026-12-02 在 Windows x64（系统构建 26200）使用 MSVC 19.44、Windows SDK 10.0.26100.0、Qt 6.8.3 和 Python 3.11。初次 CMake 编译探测的 Debug 配置返回 C1902，指定 `-DCMAKE_TRY_COMPILE_CONFIGURATION=Release` 后通过。运行 `cmake --build build/windows-2.2.2 --config Release --parallel 3` 与 `cmake --install build/windows-2.2.2 --config Release --prefix build/Omnora-2.2.2-local` 完成构建和暂存。

首次离线运行 `scripts/build-windows.ps1 -TestOnly` 时，pip 无法在隔离构建环境取得 setuptools。复用虚拟环境中的 setuptools 后，首轮 119 项通过，4 项因测试通过 PATH 查找 FFmpeg 和 Tesseract 而跳过。将这两项随包引擎加入 PATH，并配置 LibreOffice、whisper.cpp、Tesseract 中英文语言包和既有 FSRCNN 模型后重跑，**123 项通过、0 项失败、0 项跳过**，用时 39.26 秒。覆盖了简体中文位图扫描样本识别和 Windows Unicode 长路径等既有回归。Python 退出时 pyreadline3 仍报告 `0xc0000008` 句柄清理警告，退出码为 0。项目所在 D 盘检查时可用空间约 152 GiB。

暂存版的 `--verify-install`、`--verify-queue`、`--verify-runtime`、`--verify-tray`、`--verify-pdf-soak` 均返回 0。最后一项用软件渲染完成 240 页样本的 20 轮打开、渲染和关闭。备份变更文件后覆盖项目根启动器与 `dist`，逐项核对 SHA-256。通过根启动器复跑前四项和默认渲染的 `--verify-pdf-soak` 均返回 0，`dist/omnora-cli.exe --version` 返回 `2.2.2`。

在本机用 Windows Shell COM 对八项快捷方式做独立目录测试，核对目标、参数、重复安装时复用有效链接、拒绝同名无关文件，以及卸载时清理匹配链接并保留无关文件。日志在 `.dev/verify-222`。完整的普通用户注册安装和升级需要干净系统验证。

本机 `makensis.exe /VERSION` 仍报无效的系统 DLL 重定位。运行以下命令生成本地完整安装器。校验文件与实际 SHA-256 一致，安装包随带本机暂存的 Python 3.11、NumPy 1.26.4 与 OpenCV 4.10.0.84。

```powershell
./scripts/package-windows.ps1 -LocalNative -BuildDirectory build/windows-2.2.2 `
    -Python (Resolve-Path '.venv/Scripts/python.exe').Path `
    -QtPrefix 'D:/Assembler/Qt/6.8.3/msvc2022_64' `
    -CompilerRuntime 'D:/Assembler/VS/VC/Redist/MSVC/14.44.35112/x64/Microsoft.VC143.CRT' `
    -EngineBundleDirectory dist/engines -OutputDirectory build/installers-2.2.2
```

用系统 PATH 和两个实际安装包运行以下命令。2.2.2 首次安装后回装 2.2.2，以及 2.2.1 首次安装后覆盖到 2.2.2，两组均通过。测试比较回滚后原桌面 EXE、工作进程模块、卸载器及个人文件的 SHA-256，确认解锁重试后应用与卸载器版本正确，已安装 CLI 返回 `2.2.2`。卸载后个人文件摘要保持一致。两组均在当前开发机的未注册中文目录执行，日志为 `.dev/verify-222/installer-fresh.log` 和 `.dev/verify-222/installer-upgrade.log`。

```powershell
$setup = 'build/installers-2.2.2/Omnora-2.2.2-Windows-x64-Full-Setup.exe'
$previous = 'build/installers-2.2.1/Omnora-2.2.1-Windows-x64-Full-Setup.exe'
./scripts/test-windows-native-setup.ps1 -Setup $setup
./scripts/test-windows-native-setup.ps1 -Setup $setup -PreviousSetup $previous
```

清空引擎路径覆盖并将 PATH 限定为系统目录后，用安装暂存目录内的 `python.exe -B -X utf8 -m formabox check-engines` 诊断。随包 LibreOffice 的 Word 转 PDF、FFmpeg 的音频生成和 whisper.cpp 启动通过。随包 Tesseract 创建 AppContainer profile 返回 `0x80070057`，需要在受支持的干净 Windows 复测。

`--verify-runtime` 中 Windows 恢复消息回归通过。`powercfg /a` 显示本机支持 S0 低功耗待机和休眠，`powercfg /waketimers` 要求提升权限。当前远程会话无可靠的唤醒及重连验证条件，真实休眠未执行。OCR 隔离专项的宿主回环连接在建立对照组时被环境拒绝，AppContainer 专项未跑完。实机步骤见[下一步](maintenance/NEXT.md)。

GitHub 发布准备时，解析 Windows 发布工作流 YAML 与升级脚本 PowerShell 语法，核对发布任务依赖构建和升级两个验收任务。升级矩阵增加上一公开版本 2.1.1，输入安装包的 SHA-256 已与 GitHub Release 附件摘要核对。工具清单为 122 项，并核对了项目许可证及随包第三方声明。

GitHub Actions 在 Windows Server 2022 构建 NSIS 完整安装包。后端回归 123 项通过，安装态实跑 121 项通过、0 项失败，HEIC 因缺少可选组件跳过。验证了应用注册、已安装程序启动、「发送到」快捷方式和快捷操作、随包引擎、OCR AppContainer 隔离及卸载。实机验收按对应环境单独记录。[Windows 安装包验证](https://github.com/astra-xr/Omnora/actions/runs/46808669474/job/143213030093) · [常规 CI](https://github.com/astra-xr/Omnora/actions/runs/46808669544)

从 0.9.0、0.9.3、0.9.4、1.0.0、1.1.0 和 2.1.1 升级到 2.2.2 的六组 CI 测试均通过，验证了锁定文件回滚、旧版恢复启动、解锁重试、保留历史库和设置夹具，以及卸载保留用户文件。[发布流水线](https://github.com/astra-xr/Omnora/actions/runs/46808669474) · [2.1.1 升级日志](https://github.com/astra-xr/Omnora/actions/runs/46808669474/job/143227203110)

发布任务校验安装包 SHA-256 后完成上传。GitHub 确认 `v2.2.2` 为最新公开正式版，标签对应提交 `45a1e59`。正式安装包附件摘要为 `4d479fe713fef2401283ee8804a3facc5fd21d771189e0f460169dc2f9dd6836`。[v2.2.2 Release](https://github.com/astra-xr/Omnora/releases/tag/v2.2.2)

## 2.2.1 · PDF 阅读器内存复核

2026-12-02 在 Windows x64 和 Qt 6.8.3 上复测 240 页 PDF。每轮打开并轮流跳到第 1、120、240 页，确认图像加载完成后关闭阅读器，并等待后台空闲和预览文件删除。

只生成预览而不打开阅读器时，20 轮私有内存为 112.3 → 112.4 MiB。完整桌面运行中的增长来自被旧自检回调延迟销毁的页面对象。只在轮次间派发 Qt 延迟销毁事件就恢复到 123.5 → 117.8 MiB，确认了触发条件。正式自检改用独立的定时器回调执行每一轮，关闭后让事件循环处理清理再采样。

新自检在软件渲染下为 121.7 → 124.4 MiB，默认渲染的第 5–20 轮为 294.5–298.3 MiB。两个模式均通过。自检比较第 5–9 轮和最后 5 轮的内存峰值，后者高出 64 MiB 以上时返回失败。测试程序使用本地 Qt 和 MSVC 编译链接，日常使用的桌面程序和完整安装包仍为 2.2.1。

同一测试程序的 `--verify-install`、`--verify-queue`、`--verify-runtime` 和 `--verify-tray` 均返回 0。后端回归在项目目录内使用独立临时目录和 Python UTF-8 模式，配合本地引擎与 FSRCNN 模型运行，123 项通过。

## 2.2.1 · 人工确认与本地安装

2026-12-01 使用 Windows x64、MSVC 19.44、Qt 6.8.3 和本机 Windows SDK。直接调用已安装的编译工具完成 Release 构建。后端执行 python -B -m pytest -q -ra -p no:cacheprovider tests，共 123 项通过。实际 DOCX 样本验证正文遮盖、批准前暂停、错误凭据被拒绝、批准后复用副本以及原件保持一致。篡改暂存产物后，重新生成的副本要求新的确认。取消和续跑测试覆盖工作进程版本更新。

Windows 运行 --verify-install、--verify-queue、--verify-runtime 和 --verify-tray 均返回 0。桌面任务先进入待人工确认，错误凭据被拒绝，正确凭据续跑同一编号并生成报告。命令行通过独立进程验证暂停退出码 4、查询待审节点和批准后提交。托盘自检验证关窗隐藏并恢复主窗口。工作流通过 Windows 恢复消息回归，实机休眠唤醒仍待验证。

使用 scripts/package-windows.ps1 -LocalNative 生成完整 x64 Setup.exe 与 SHA-256。运行 scripts/test-windows-native-setup.ps1 -Setup 在未注册的测试目录验证首次安装、锁定工作进程文件后的回滚、解锁重试和卸载。用户文件夹中的测试资料在回滚和卸载后保留。交付包另在独立中文目录完成实际安装，已安装桌面 EXE 的 SHA-256 与本地通过验收的构建一致，随包 CLI 能启动并返回 2.2.1。旧的本地启动器和工作进程覆盖前已备份。

旧版 --verify-pdf-soak 在 Qt 软件渲染下测得进程私有内存由 123.1 MiB 增至 300.6 MiB。此结果由自检回调延迟清理引起，后续复测见上文。

本地 Pillow 运行时缺少 pillow-heif。创建新的 Windows AppContainer profile 两次返回 0x80070057，派生 SID 后启动受限进程的试验返回 0x57。交付包安装后，LibreOffice 的 Word 转 PDF 和 FFmpeg 的音频生成样本通过，whisper.cpp 可启动。内置 Tesseract 创建 AppContainer profile 再次返回 0x80070057，其他引擎的系统隔离与完整安装态仍待验收。

## 2.2.0 · 本地文件自动化

2026-12-01 使用 Windows x64、MSVC 19.44 和 Qt 6.8.3 构建。执行 CMake 构建和安装到 build/Omnora-local-pre3。Windows 界面环境中，用项目内临时目录运行候选应用的 --verify-install、--verify-queue 和 --verify-runtime，均返回 0。后者通过任务历史、工作流画布、监听与间隔触发、Windows 恢复消息、PDF 阅读器和任务子进程清理自检。

真实学习资料样例输入扫描 PDF、破损 PDF、RTF 和 PNG。LibreOffice 产物保留原 RTF 正文，压缩结果可用 Pillow 解码，扫描 PDF 的 SQLite 索引能定位到第 1 页。破损文档留下失败记录，其他分支产物可用，四份原件与运行前一致。并行专项用两个独立节点的同步点验证重叠执行，同时检查检查点上的输入摘要、工具版本、产物编号。可编辑 Word 专项验证了三行两列原生 Word 表格。视频专项模拟硬件编码运行期出错，再用真实 FFmpeg 软件编码和解码验证产物。

后端完整回归执行 python -B -m pytest -q -ra -p no:cacheprovider tests，共 121 项通过。原生 omnora-cli.exe 通过 --version、workflow-template、apply-workflow、status 和 cancel。另用 100 份实际文件验证 CLI 执行期间取消、退出码 2、状态查询，以及相同编号续跑。最终提交 100 份产物，复用取消前完成的 13 份产物。部署前备份了原有文件，复制更新后逐项核对 SHA-256。根目录启动器复测 --verify-install 返回 0，部署 CLI 返回 2.2.0。

对 240 页合成扫描 PDF 执行了 25 轮阅读后端打开和渲染，每轮渲染首、中、末共三页并重新解码，未留下轮次暂存目录。进程关闭每轮文档后的私有内存从 40.6 MiB 到 41.4 MiB，末六轮保持 41.4 MiB。桌面长驻缓存需单独观察。

完整包的安装暂存目录生成成功。直接启动其中的应用通过启动检查。内置 LibreOffice 通过 Word 转 PDF，内置 FFmpeg 通过音频生成，whisper.cpp 通过可执行程序诊断。内置 Tesseract 的 AppContainer 初始化返回 0x80070057，本地开发版的实际 OCR 样本通过。两份 makensis.exe 运行 /VERSION 均报系统 DLL 重定位错误。真实 Windows 休眠、干净机器安装和 HEIC 专项仍待验收。

## 2.1.3 · 扫描 PDF 一键入库

2026-11-30 使用 Windows x64、MSVC 19.44、Qt 6.8.3 和本地 Tesseract。专项回归覆盖同批文档独立处理、全批失败时保留重试记录、便携索引的路径约束、选择一个失败项后合并已有副本，以及中文扫描件保留空白页后的页码。

运行 `.venv/Scripts/python.exe -B -X utf8 .dev/verify-213/batch-e2e.py`。两份中文位图 PDF 和一份故意破损的 PDF 首轮成功两份，分别命中第 2 页和第 1 页。修复破损样本后只重试该文件，新的索引包含三份文档，已有的两份副本字节与原先一致，原件摘要保持一致。使用任务结果中的搜索入口可直接跳到生成副本的对应页。

诊断短行中文样本时，中英混合自动分区会将部分中文误读成英文。新入口以简体中文、连续正文为默认值，也支持英文和自动分区。文档版面和扫描质量会影响识别准确率。

`scripts/build-windows.ps1 -TestOnly` **117 项通过**。用 `python -B -X utf8 tests/smoke_tools.py` 实跑 122 项工具，121 项通过，HEIC 缺少可选编码器。用 `cmake --build build/windows-2.1.3-release --parallel 3` 与 `cmake --install build/windows-2.1.3-release --config Release --prefix build/Omnora-2.1.3-dev` 构建并暂存。Windows 桌面自检执行了批次提交、打开任务结果搜索、定位第 2 页和修复后从结果弹窗重试。最终复测没有再出现异步预览占用临时文件导致的清理警告。

覆盖前备份了变更文件。根目录启动器的 `--verify-install`、`--verify-queue`、`--verify-runtime` 均返回 0，部署文件摘要与暂存构建一致。根目录和 `dist` 的 EXE 文件属性、部署 worker 的版本都为 2.1.3。

## 2.1.2 · 本地性能与稳定性

2026-11-30 使用 Windows x64、MSVC 19.44、Windows SDK 10.0.26100.0、Qt 6.8.3 和 Python 3.11。使用 `cmake --build build/windows-2.1.2-release --parallel 3` 构建，使用 `cmake --install build/windows-2.1.2-release --config Release --prefix build/Omnora-2.1.2-dev` 部署到暂存目录。暂存版通过安装、队列和桌面自检。桌面自检验证拖入重复路径时保留首次出现的顺序，以及阅读器首批仅向工作进程请求当前页，之后可搜索、批注、导出和关闭。

### 同机对照

运行 `.venv/Scripts/python.exe -B -X utf8 .dev/verify-212/paired.py`，两版本交替各运行四次。使用同一份 240 页位图 PDF、引擎环境和 Qt 软件渲染设置。耗时包含工作进程启动及写入预览。桌面启动以 `--verify-install` 返回为终点。

| 场景 | 2.1.1 中位数 | 2.1.2 中位数 |
| --- | ---: | ---: |
| 读取 240 页的尺寸和目录 | 1,222 毫秒 | 456 毫秒 |
| 渲染一页并写入预览 | 1,130 毫秒 | 777 毫秒 |
| 渲染四页并写入预览 | 1,643 毫秒 | 1,179 毫秒 |
| 桌面启动到工具可用 | 3,047 毫秒 | 2,689 毫秒 |

桌面启动的另一轮结果为 2,777 和 2,890 毫秒，尚无稳定的启动改善。对比五张预览的解码像素和源文件 SHA-256，一致。试验的快速 PNG 设置让此样本每页缓存从约 2.53 MB 增到 3.78 MB，最终沿用原压缩设置，缓存文件大小与基线一致。

用 `.dev/verify-212/hash-only.py` 对 512 份文件的哈希任务分别运行四批，每批四个任务。2.1.2 单路为 4.54–5.18 秒，进程树峰值约 51 MiB。双路为 2.51–2.52 秒，峰值约 100–101 MiB。保留两路轻任务和一路重任务的调度。桌面每个工作进程以 50 毫秒间隔合并进度刷新，继续处理全部协议消息，取消和完成即刻更新。

### 回归

`scripts/build-windows.ps1 -TestOnly` 后端 **113 项通过**。实跑 **121 项工具，120 项通过、0 项失败**，HEIC 缺少可选编码器。用 `.dev/verify-212/media-benchmark.py` 运行实际 FFmpeg 转码，2.1.2 两次收到取消请求后约 41 和 126 毫秒退出，FFmpeg 子进程消失，输出目录为空，原视频哈希未变。三页扫描样本 OCR 生成了可搜索文字层，耗时与 2.1.1 接近。

覆盖前备份了变更文件。根目录启动器的 `--verify-install`、`--verify-queue`、`--verify-runtime` 均返回 0，两个 EXE 的文件版本和部署 worker 的版本均为 2.1.2，部署文件的 SHA-256 与暂存构建一致。使用 `dist/worker` 重跑 `python -B -X utf8 -m pytest -q -ra tests`，113 项全部通过。

## 2.1.1 · 文件工作台扩展

2026-11-30 使用 Windows x64、MSVC 19.44、Windows SDK 10.0.26100.0 和 Qt 6.8.3。运行 `cmake --build build/windows-2.1.1-check --parallel 3` 和 `cmake --install build/windows-2.1.1-check --config Release --prefix build/Omnora-2.1.1-dev`，均返回 0。暂存版六项的启动和专项检查均返回 0，覆盖安装、桌面运行、任务队列、转 WebP、选择预设和合并 PDF。快捷操作使用了带空格的中文路径。队列同时启动哈希和格式识别，验证第三个任务暂停后仍在等待、恢复后实际完成。

本机启用 FFmpeg、Tesseract、LibreOffice、whisper.cpp 及 OpenCV，`scripts/build-windows.ps1 -TestOnly` **113 项通过**。修复阶段确认 SQLite 结构校验、Windows 普通路径与扩展路径转换、FSRCNN 模型加载的回归。Python 退出阶段有一条 pyreadline3 句柄关闭警告，测试返回 0。

使用 `python -B -X utf8 tests/smoke_tools.py` 实跑 **121 项，120 项通过、1 项缺少依赖、0 项失败**。缺少依赖的工具为 HEIC。实测包含 GrabCut 透明度、FSRCNN 真实模型推理、字幕 OCR、目录版本对照和整理副本恢复。

使用 LibreOffice 重开原版式 Word 导出并转回 PDF，验证三页横竖混排尺寸和页面图像。此回归覆盖 Word 包关系命名空间和内容类型的兼容问题。

首轮完整安装包验收发现 OpenCV 4.12 将 FSRCNN 的 Python 字节参数解析为文件名。已改用明确的 NumPy 字节缓冲区，使用真实模型补测。发布流程在压缩安装包前使用随包锁定版本运行此回归。[首轮发布验收](https://github.com/astra-xr/Omnora/actions/runs/46367889951)

覆盖前备份变更文件。覆盖后核对暂存与部署文件的 SHA-256 和两个 EXE 的版本属性。根目录启动器的 `--verify-install`、`--verify-runtime`、`--verify-queue` 均返回 0，部署 worker 返回 2.1.1，并实跑通过 120 项。部署 worker 单独验证了灰阶阴影样本的处理前后对照、导出 PDF 的可搜索文字层及原件 SHA-256。

Windows 发布流程使用正式打包依赖，后端 113 项全通过。安装态实跑 120 项通过、1 项缺少 HEIC 可选组件，验证了安装注册的快捷方式、队列并发、OpenCV 4.12 超分及卸载。从 0.9.0、0.9.3、0.9.4、1.0.0 和 1.1.0 的覆盖升级与回滚五组均通过。[发布验收](https://github.com/astra-xr/Omnora/actions/runs/46371927917)

## 2.1.0 · 专业工具扩展

2026-11-30 在 Windows x64 使用 MSVC 19.44、Windows SDK 10.0.26100.0 和 Qt 6.8.3 构建。`cmake --build build/windows-2.1.0-check --parallel 3` 与 `cmake --install build/windows-2.1.0-check --config Release --prefix build/Omnora-2.1.0-dev` 均通过。暂存程序和项目根目录启动器的 `--verify-install`、`--verify-runtime` 均返回 0。桌面自检从 PDF 原有批注列表标记移除，导出新副本并检查输入保留，也覆盖原有启动、主题、工作流和恢复回归。覆盖前备份变更文件，覆盖后逐项核对部署摘要，实际 worker 报告 2.1.0 与 114 项工具。

启用本地 FFmpeg、Tesseract、LibreOffice 和 whisper.cpp，运行 `python -B -X utf8 -m pytest -q -ra tests`，**107 项通过，0 项失败，0 项跳过**。新增回归核对动画时长、TIFF 不同尺寸和透明通道、降噪后 Alpha、旧 PDF 批注编辑及移除、CLI 密码参数和音频采样率、声道。Python 退出时 pyreadline3 有一条句柄关闭警告，退出码为 0。

运行 `python -B -X utf8 tests/smoke_tools.py` 实跑 **114 项工具，113 项通过、1 项缺少依赖、0 项失败**。使用本地 OpenCV 读取真实二维码，使用现有语音模型验证转写。HEIC 需要 pillow-heif 与 HEVC 编码器，本机缺少该 Python 组件，下载未取得 Windows wheel。实跑确认缺依赖时返回错误且不提交输出。

使用 LibreOffice 重开原生 Word 表格并导出 PDF，确认选定工作表的两格正文存在。用 FFmpeg 对 MP3、FLAC 和 M4A 的封面解码，核对更新标题后可继续编辑专辑并保留封面。验证 CLI 从保存的图工作流执行实际文件哈希，保留原件。发布与真实休眠的待验收项见[下一步](maintenance/NEXT.md)。

## 2.0.2 · Windows 恢复与自动触发

2026-11-30 使用 Windows x64、MSVC 19.44 和 Qt 6.8.3，运行 `cmake --build build/windows-2.0.2-check --parallel 3` 与 `cmake --install build/windows-2.0.2-check --config Release --prefix build/Omnora-2.0.2-dev`，均返回 0。结合本地 FFmpeg、Tesseract、LibreOffice 和 whisper.cpp，在离线依赖配置下运行 `scripts/build-windows.ps1 -TestOnly`，可编辑包升级到 2.0.2，**101 项通过，0 项失败，0 项跳过**。Python 退出阶段仍出现一条 pyreadline3 句柄关闭警告，进程返回 0。

暂存版与项目根目录启动器均通过 `--verify-install` 和 `--verify-runtime`。自检向 Qt 原生窗口发送 `WM_POWERBROADCAST / PBT_APMRESUMEAUTOMATIC`，验证恢复间隔短于 30 秒时重新等待完整稳定期，挂起批次使用原编号提交一次。既有的 1001 份文件分批、重启去重和失败恢复回归通过。覆盖时备份了变更文件，并核对桌面、启动器及 worker。真实 Windows 电源状态切换待验收。

使用 `.venv/Scripts/python.exe -B -X utf8 .dev/mixed-202-20261130/mixed.py` 和 `dist/worker` 实跑四轮，每轮六个相同的混合工作流。每个工作流含六张图片、一份四页 PDF、一段 720p 视频、一份 RTF 和 50 份文本。检查了图片和视频重新解码、Office PDF 正文、哈希内容、原件 SHA-256 和暂存清理，**24 个任务、312 份产物全部通过**。

| 并发 worker | 六任务用时（两轮） | 进程树采样峰值内存 | 采样峰值进程数 |
| --- | --- | --- | --- |
| 1 | 43.88 秒、45.27 秒 | 513.23–513.78 MiB | 5 |
| 2 | 22.62 秒、23.92 秒 | 1025.21–1026.04 MiB | 10 |

按单、双、双、单顺序执行。每 50 毫秒递归采样 worker 及其子进程的常驻内存，记录到 FFmpeg 和 LibreOffice 子进程。常驻内存之和可能重复计入共享页，数值用于同机比较。长视频、大目录和长时间运行仍需专门验收。

运行 `scripts/package-windows.ps1 -PrepareOnly -BuildDirectory build/windows-2.0.2-check -EngineBundleDirectory dist/engines`，为 2.0.2 生成安装暂存目录。移除引擎路径覆盖后，随包 Python 版本核对通过，两项桌面自检均返回 0。随包 FFmpeg、LibreOffice 和 whisper.cpp 通过引擎诊断，OCR 仍报 `create AppContainer profile (0x80070057)`。重试 `makensis.exe /VERSION`，进程仍因系统 DLL 重定位错误无法启动。

解析发布流程 YAML，并对新加入的 1.1.0 升级步骤执行 PowerShell 语法及模拟数据测试。摘要与文件匹配时通过，下载内容变化、摘要缺失或附件名称不符时拒绝。已定位 1.1.0 的已验收安装构建，当前命令环境无法下载对应文件。因此本轮未实际运行 1.1.0 安装和升级。

## 2.0.1 · 规则管理与工作流编辑

### 2026-11-30 Windows 构建与本地覆盖

Windows x64 使用 MSVC 19.44、Windows SDK 10.0.26100.0 和 Qt 6.8.3。直接配置本地工具链路径和编译环境，`cmake -S . -B build/windows-2.0.1-check -G Ninja`（Release 配置）、`cmake --build build/windows-2.0.1-check --parallel 2`、`cmake --install build/windows-2.0.1-check --config Release --prefix build/Omnora-2.0.1-dev` 均返回 0。

`scripts/build-windows.ps1 -TestOnly` 首次在隔离安装阶段缺少离线 setuptools wheel。随后配置本地 FFmpeg、Tesseract、LibreOffice 和 whisper.cpp，直接运行 `python -B -X utf8 -m pytest -q -ra tests` 通过 101 项。设置 `PIP_NO_INDEX=1` 和 `PIP_NO_BUILD_ISOLATION=0`，使用虚拟环境已有的 setuptools 重跑 `-TestOnly`，可编辑包升级至 2.0.1，**101 项通过，0 项失败，0 项跳过**。Python 退出时 pyreadline3 有一条句柄关闭警告，测试退出码为 0。

暂存版和项目根目录启动器的 `--verify-install`、`--verify-runtime` 均返回 0。原生窗口测试使用 150% 缩放。规则测试覆盖旧规则迁移、64 MiB 文件仍打开写入、模拟长轮询间隔后的稳定等待、重启去重与挂起提交重检。1001 份样本分成 1000 和 1 两批，确认各路径只提交一次。部署前备份了本轮替换的文件，部署后核对了 2.0.1 worker 版本及桌面文件 SHA-256。

通过部署后的 worker JSONL 接口实跑批量哈希工作流。单 worker 和两个独立 worker 各执行 12 批，每批 1000 份文件，核对全部哈希、提交清理和源文件保留。两轮分别耗时 70.55 秒和 26.31 秒，同一输入目录按上述顺序复用。该批只包含哈希任务，耗时受文件缓存影响。采样未覆盖虚拟环境启动器的子进程，资源预算待用整棵进程树重测。

`scripts/package-windows.ps1 -PrepareOnly` 生成含内置引擎和 Python 的安装暂存目录。暂存版的两个桌面自检均返回 0。使用随包 Python 执行 `python -B -X utf8 tests/smoke_tools.py`，**94 项通过，5 项失败，0 项阻塞**，失败项为 `image.ocr`、`pdf.ocr`、`image.region_ocr`、`pdf.clean_scan` 和 `pdf.ocr_layout`。当前测试进程处于 AppContainer，应用启动 OCR 隔离程序时返回 `create AppContainer profile (0x80070057)`。随包 Tesseract 单独用 `chi_sim` 读出「中文识别测试」。内置 FFmpeg、LibreOffice、whisper.cpp 引擎诊断通过。暂存版使用本机现有 Python 依赖，其中 et-xmlfile、psutil、PyYAML、regex 和 charset-normalizer 的版本与正式打包锁定值有差异。

安装事务助手使用已验证的 1.1.0 桌面文件和独立夹具。锁定 worker 文件后，`apply` 在部分替换时返回 32，`recover` 返回 0，四个旧文件的 SHA-256 均与原文件一致。解除锁定后，`apply` 和 `accept` 均返回 0，桌面和 worker 与 2.0.1 构建一致，中文路径中的用户文件保留。覆盖升级脚本现接受 `-PreviousVersion 1.1.0`。本机 `makensis.exe /VERSION` 报系统 DLL 重定位错误，无法生成安装 EXE，正式安装和升级测试待独立 Windows 环境。真实休眠唤醒待实机测试。

### 2026-11-29 源码验证

Windows 本地执行 `python -B -X utf8 -m pytest -q -ra tests/test_workflow_graph.py tests/test_stability.py tests/test_data_files_privacy.py`，21 项通过。工作流用例覆盖带文字层和无文字层的 PDF、文件名及大小组合筛选、预演格式不兼容、预演无写入、扫描件与图片任务跨进程恢复、故障重试、损坏缓存与重复内容的路径校验。

Qt 6.8.3 的 `qmlformat` 成功解析四个变更的 QML 文件。用本地 `qmltestrunner` 和 Fusion 样式实测鼠标拖线、阻止环路、节点分组和条件编辑，以及规则面板与测试控制器的保存、执行交互，两个用例均通过。使用本机 MinGW 的 `g++ -std=c++20 -fsyntax-only` 检查更改的 `flowschedule.cpp`、`controller.cpp` 和 `main.cpp`，退出码为 0。

当日的全量测试和 CMake 构建因 Visual Studio 遥测请求被自动审查中止，相关桌面用例留待下一次 Windows 构建执行。

## 2.0.0 · 文件自动化开发版

Windows x64 以 MSVC 14.44 和 Qt 6.8.3 构建，开发版部署在 `build/Omnora-2.0.0-dev`。从该目录启动 `Omnora.exe --verify-install` 和 `Omnora.exe --verify-runtime`，退出码均为 0。桌面自检覆盖既有流程、工作流示例与真实文件哈希任务、目录监听的稳定等待和防重复提交、间隔到期触发。

运行 `python -m pytest -q -ra tests` 共通过 95 项。该次的 3 个 LibreOffice 用例随后启用本地引擎单独重跑，全部通过。新增的 7 项自动化用例覆盖取消恢复、不同分支分别执行、输入变化、同一任务互斥、无环及参数校验。其中一个用例生成真实扫描 PDF 和 PNG，在 Tesseract 识别完成、图片压缩前使 worker 直接退出。新进程读取同一任务，复用 OCR 文件并生成 WebP，检查结果包含对应文字层、复用文件的修改时间一致且原件仍在。

本轮交付开发版程序。大目录、系统睡眠唤醒、跨启动的桌面目录监听以及安装器升级回滚仍待专项验收。

窗口边缘回归在 150% 缩放捕获到 Windows 客户区为 1882×1286 像素，Qt 绘制区域为 1860×1230 像素。修复后在本机 150% 和 Qt 折算的 100% 下检查客户区尺寸、调整大小、标题栏双击、最大化工作区、还原和最小化。两次开发版完整桌面自检均返回 0。根目录启动器与 `dist` 程序已更新至带边框修复的 2.0.0 开发版。

## 1.1.0 · 桌面工作台重构

Windows x64 验收使用 MSVC 2022 与 Qt 6.8.3。独立 Windows 验收通过窗口拖动、最大化和缩放、分类和搜索、深浅主题、命令面板方向键与 Enter、图像和 PDF 工作台、项目保存及重载，以及任务记录与导出回归。Windows 常规 worker 测试通过 80 项、跳过 11 项引擎相关用例。Linux 通过 89 项、跳过 2 项 Windows 专项。[桌面与后端验收](https://github.com/astra-xr/Omnora/actions/runs/46235812251)

从上述 Windows 流水线取得桌面程序，验证归档 SHA-256 后覆盖项目启动器和处理组件。本地 `Omnora.exe --verify-install` 返回 0，已核对实际程序、已部署 worker 及 Python 包版本均为 1.1.0，本地清单为 99 项。本机的完整桌面复测受到 Visual Studio 遥测连接自动审查中断，Windows 流水线的同构建自检通过。

第一轮发布使用内置引擎跑通 91 项后端测试。安装实跑发现安装包漏装 PyYAML、regex 和 charset-normalizer。Python 打包现在从同一份依赖清单复制运行时库，并在压缩安装包前用随包 Python 检查。修复后使用独立的暂存版 Python 实测通过 YAML 转换、表格筛选、CRLF 文本正则替换和 BOM 检测。[第一轮发布验收](https://github.com/astra-xr/Omnora/actions/runs/46236193683)

最终发布流水线通过 91 项后端测试、全新安装、内置引擎检测和 99 项安装态工具实跑，0 项失败、0 项阻塞。从 0.9.0、0.9.3、0.9.4、1.0.0 覆盖升级均通过文件锁回滚、旧版启动、解除锁定后重试、数据保留和卸载。安装目录及 Release 附件清单均不含长期开发 Word。[发布验收](https://github.com/astra-xr/Omnora/actions/runs/46240500000) · [v1.1.0 Release](https://github.com/astra-xr/Omnora/releases/tag/v1.1.0)

## 1.0.3 · 本地数据、文件归档、隐私与项目管理

Windows x64 使用 MSVC 2022 和 Qt 6.8.3 构建。暂存版执行 `Omnora.exe --verify-install` 和 `Omnora.exe --verify-runtime`，退出码均为 0。桌面回归核对工作台入口、项目新建与重载、实际哈希任务产物归档，以及移除项目记录后保留文件。项目列表保存在任务数据目录的 `projects.json`，包含输入和产物路径。

使用四套本地引擎实跑 99 个工具，98 项通过，1 项发现 Windows CRLF 文本的行尾正则匹配失败。修复后导出统一使用 LF，已用部署后的 worker 重测，并确认源文件保持原字节。随后离线 pytest 通过 84 项，因复测范围未启用全部外部引擎而跳过 7 项。新增用例涵盖 YAML 和 XML 拒绝不安全输入、正则超时、去重选择和过期预览、ZIP 实际 CRC 失败、清理后的 Office 正文可重开，以及识别手机号后按确认区域遮盖。使用本地 OpenCV 实测了人脸候选。

项目根目录启动器与处理组件已覆盖为 1.0.3。已核对本地桌面程序与暂存验收版 SHA-256 一致，worker 源码与部署文件一致，版本和 99 项工具清单一致。覆盖后的完整桌面复测被环境的 Visual Studio 遥测网络审查中断。

## 1.0.2 · 本地 PDF、音视频与文档工作台

Windows x64 使用 MSVC 2022 和 Qt 6.8.3 编译。运行 `python -m pytest -q -ra tests`，85 项通过。使用本地四套引擎执行 `tests/smoke_tools.py`，90 项通过，0 项失败、0 项阻塞。验证了扫描 PDF 转 DOCX 后用 LibreOffice 打开、双音轨独立波形、精确选段时长、字幕轨写入和提取以及 Markdown 和 EPUB 内容导出。

专项样本包含中文和数字的扫描页、Markdown 转 PDF 正文以及 XLSX→ODS→XLSX 内容往返。真实视频在 25 fps 测试源上生成定位帧，软件编码和本机 Intel Quick Sync 分别产出可解码的 H.264/AAC MP4。进度读取 FFmpeg 的已编码时间。

覆盖本地启动器和处理组件后，从项目根目录执行 `Omnora.exe --verify-install` 和 `Omnora.exe --verify-runtime`，退出码均为 0。桌面回归核对了四个工作台入口，以及新建 Markdown、预览和导出。

PDF 转 Word 按文字流重新分页，保留所选源页之间的分页边界。版面 OCR 输出坐标和置信度，识别效果与扫描质量、渲染 DPI 和布局有关。内嵌字幕支持文字轨。EPUB 输出章节文字，Office 批量互转限同类文档，Markdown 使用本地基础语法预览。

## 1.0.1 · 本地图片工作台与 PDF 阅读批注

Windows x64 使用 MSVC 2022 和 Qt 6.8.3 构建。运行 `python -m pytest -q -ra tests`，81 项通过。使用本地 FFmpeg、Tesseract、LibreOffice 和 whisper.cpp 运行 `tests/smoke_tools.py`，79 项通过，0 项失败、0 项阻塞。语音验证使用测试音频和已有本地模型。覆盖项目启动程序和处理组件后，从项目根目录分别执行 `Omnora.exe --verify-install` 与 `Omnora.exe --verify-runtime`，退出码均为 0。

图片用例检查透明通道、sRGB ICC、框选后旋转、图片及文字水印、多帧 GIF 选帧和目标体积。PDF 用例覆盖带裁切和旋转的页面、匹配定位、现有目录和附件保留、兼容的高亮及便签、导出后读回中文便签，以及源文件变化时拒绝继续使用旧预览。桌面回归通过顶栏工作台入口导出实际预览字节，并验证了 PDF 搜索、添加高亮、导出和原文件保留。

当前为本地开发版本。多帧图片支持选帧导出，HEIC 需可选解码依赖，本次环境未安装。PDF 搜索读取现有文字层。原有批注可读，本次新增的便签可修改内容，新增的各类批注均可移除。维护文档中的公开下载仍指向 v1.0.0。

## 1.0.0 · Windows 构建和发布验收

0.9.4 基线使用现有本地依赖运行 73 项 pytest，全部通过。`build-windows.ps1 -TestOnly` 的离线依赖安装缺少 setuptools wheel，随后使用项目已有虚拟环境直接运行 pytest。

1.0.0 使用 Windows x64、MSVC 2022 和 Qt 6.8.3 编译。项目目录的 `Omnora.exe --verify-install` 和 `Omnora.exe --verify-runtime` 均返回 0。使用 `package-windows.ps1 -PrepareOnly` 准备完整打包目录，清除引擎路径覆盖并使用随包 Python 后，两项桌面自检也均返回 0。

`python -m pytest -q -ra tests` 通过 78 项，覆盖超限请求、模拟 ENOSPC 后清理和重试、实际子进程超时回收以及超过 260 字符的中文两步工作流。修复了 LibreOffice 退出后暂存配置仍被短暂占用导致两项转换用例失败的问题。启用 OCR 隔离前，完整打包目录内的 Python 和四种引擎实跑 79 项工具，0 项失败，0 项阻塞。桌面自检覆盖两个 SQLite 连接并发迁移同一个旧库，以及长路径产物的记录和重新打开。

在独立目录调用 Windows 安装事务程序，验证首个事务标记写入中断、拒绝清理不归属万象的目录、文件锁导致部分替换、回滚、重试和用户文件保留。读取本机已存在的系统重解析点，确认 worker 拒绝该路径。当前执行环境禁止创建新的 junction，未运行自建 junction 的专项验收。

本机 `makensis.exe /VERSION` 返回 Windows「无效的系统 DLL 重定位」错误，本地终端自身也在 AppContainer 内。正式验收由独立 Windows 运行器执行。安装测试检查 OCR 的令牌、文件权限和本地网络阻断、重解析点拒绝、79 项实际工具运行以及不包含维护 Word 文档。发布以安装、卸载和三个旧版本的升级回滚全部通过为条件。

[1.0.0 发布验收](https://github.com/astra-xr/Omnora/actions/runs/46162621765)在 Windows 上通过 78 项 pytest、隔离探测、中文路径安装、快捷操作、内置引擎诊断、已安装环境实跑 79 项工具和卸载。79 项均通过，失败和阻塞均为 0。0.9.0、0.9.3 和 0.9.4 三个实际安装包分别通过锁文件回滚、旧版启动、解除锁定后重试、文件和历史保留以及卸载。安装目录经检查不含维护 Word 文档。

## 0.9.4 · 进程回收与覆盖升级

本机 Windows x64 使用 Qt 6.8.3 和 MSVC 2022 编译。覆盖项目目录启动入口后，`Omnora.exe --verify-install` 和 `Omnora.exe --verify-runtime` 均返回 0。桌面回归包含真实 Python 子进程的强制终止、自然退出、析构回收和多进程组隔离测试。73 项 pytest 通过。安装事务在含中文和空格的样本目录模拟文件锁，确认部分替换失败后恢复原文件，解除锁定后可重试，并保留用户文件。

[发布流水线](https://github.com/astra-xr/Omnora/actions/runs/46137967497)通过 73 项 pytest，完整安装包启动后实跑 79 项工具，0 项阻塞，0 项失败。用发布的 0.9.0 和 0.9.3 安装包分别验证文件锁回滚、旧版启动、解除锁定后重试、用户数据保留和卸载。安装包与 SHA-256 校验文件已发布到 [v0.9.4](https://github.com/astra-xr/Omnora/releases/tag/v0.9.4)。

## 0.9.3 Windows 完整预览版

本机 Windows x64 使用 Qt 6.8.3 与 MSVC 2022 编译 Release。覆盖项目根目录启动器及 `dist/Omnora.exe` 后，`Omnora.exe --verify-runtime` 退出 0。用现有虚拟环境和引擎运行 `python -m pytest -q -ra tests`，73 项通过。对已部署的 worker 实跑 `python -X utf8 -B tests/smoke_tools.py`，79 项通过，0 项失败，0 项阻塞。

[发布流水线](https://github.com/astra-xr/Omnora/actions/runs/46129440414)在 Windows 上通过 73 项 pytest，生成完整安装包并在含中文与空格的路径中测试安装、应用启动、资源管理器「发送到」、已安装环境的 79 项工具实跑和卸载。已发布为 [v0.9.3 Windows 完整预览版](https://github.com/astra-xr/Omnora/releases/tag/v0.9.3)。后续工作见[维护进度](maintenance/STATUS.md)与[下一步](maintenance/NEXT.md)。

## 0.9.3 开发中 · 文件提交恢复

Windows 桌面回归覆盖了三种中断结果。文件已提交时，重启会恢复完成状态和产物记录。文件仍在暂存目录时，任务保持中断，待结果实际提交后，下次启动才恢复。文件大小与回执不符时，任务保持中断。常规任务成功入库后会清理内部回执。本机 6 项定向 worker 用例还覆盖了提交前改名失败、重试时保留已有结果，以及旧 CLI 请求兼容。

[Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46121697518) 通过桌面回归和 NSIS 模板编译。内置引擎下 73 项 pytest 和 79 项工具实跑全部通过，工具实跑失败和阻塞均为 0。校验并同步 Windows 构建后，从本机项目根目录运行 `Omnora.exe --verify-runtime`，退出码为 0。

## 0.9.2 开发中 · 任务产物记录

`Omnora.exe --verify-runtime` 在隔离目录升级旧 SQLite v2，验证已移走的旧结果仍显示在历史里。实际转换任务先因缺文件失败，再成功重试。重新打开后，产物关联第二次执行，结果文件大小变化时会提示。清除历史级联清除产物记录，源文件和输出文件保留。

[Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46101707290) 通过桌面回归和 NSIS 模板编译。内置引擎下 71 项 pytest 与 79 项工具实跑通过，失败和阻塞均为 0。校验并同步 Windows 构建后，本机 `Omnora.exe --verify-runtime` 退出 0，5 项本机定向 worker 用例通过。

## 0.9.2 开发中 · 任务执行记录

`Omnora.exe --verify-runtime` 在隔离目录验证 SQLite v1 升级和旧 QSettings 导入。对同一任务写入排队与运行状态，重开后记录中断并触发实际缺文件失败的重试，核对两次尝试的编号、原任务 ID、错误码与时间。还验证了重复状态不追加事件、旧记录没有虚构时间、密码未写入数据库、清除历史会一并删除事件，以及任务中心可打开执行记录。

[Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46100423861) 通过桌面回归和 NSIS 模板编译。内置引擎下 71 项 pytest 和 79 项工具实跑全部通过，工具失败与阻塞均为 0。校验构建产物后同步本机 `dist/Omnora.exe`，本机启动器的 `--verify-runtime` 退出 0。

## 0.9.2 开发中 · SQLite 任务存储

在隔离的 Windows 测试目录运行 `Omnora.exe --verify-runtime`，验证旧 QSettings 历史与批处理记录只迁移一次、并行实例的任务不会误判中断、重开后能手动重试普通任务并保留 ID。含密码的工作流只恢复状态，数据库文件中没有测试密码。清除历史后再次开启不会重新迁移。验证使用样本历史。

首次 Windows 构建发现 Qt 6.8 的 `QJsonObject` 迭代器兼容问题，改用 `constBegin` 和 `constEnd` 后，[Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46099227049) 通过桌面启动、SQLite 驱动部署和 NSIS 模板编译。内置引擎下 71 项 pytest 和 79 项工具实跑均通过，工具失败和阻塞均为 0。

校验 Windows 产物后同步本机 `dist/Omnora.exe`、`Qt6Sql.dll` 和 `plugins/sqldrivers/qsqlite.dll`。本机启动器的 `--verify-runtime` 和中文文件名的 `--verify-quick --quick-photo --send-to` 均退出 0，4 项本机定向 worker 兼容测试通过。

## 0.9.1 开发中 · Worker 协议 v1

本机 Windows 的 6 项定向 pytest 通过，验证无版本号请求、显式 v1 请求、无效 JSON、未知版本、缺文件、缺引擎、无效参数和取消。用项目启动器运行同步后的 `Omnora.exe --verify-runtime`，退出码为 0。桌面回归验证缺文件时记录 `file_not_found`，保留重试状态，并且未建立输出目录。

[GitHub Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46097470211) 通过桌面验收和 NSIS 模板编译。内置引擎环境执行 `python -m pytest -q -ra tests` 通过 71 项。在暂存目录用已校验的内置引擎执行 `python -X utf8 -B tests/smoke_tools.py`，79 项通过，失败和阻塞均为 0。

## 0.9.1 开发中 · 预览服务

本机 Windows 的 7 项定向测试通过，覆盖工具清单、批量改名、PDF 缩略图与压缩、证件照及归档预览。下载并校验 Windows CI 产物后更新 `dist/Omnora.exe`，使用项目启动器运行 `Omnora.exe --verify-runtime`，退出码为 0。

[GitHub Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46095619723) 通过桌面回归。PDF 分两批导入时保留第一批缩略图，生成期间清除预览会在进程退出后删除临时目录，保存的 PDF 与压缩预览逐字节一致。内置引擎环境运行 `python -m pytest -q -ra tests` 通过 67 项。使用已校验的引擎在暂存目录运行 `python -X utf8 -B tests/smoke_tools.py`，79 项通过，失败与阻塞均为 0。安装相关检查覆盖 NSIS 模板编译。

## 0.9.1 开发中 · 引擎注册表

本机 Windows x64 的工具清单、命令行和引擎路径回归共 4 项通过。用显式不存在的路径运行 `python -B -X utf8 -m formabox check-engines`，四套引擎均正确报告不可用。校验 Windows CI 产物后同步本机桌面和 worker，根目录 `Omnora.exe --verify-runtime` 退出码为 0。

[GitHub Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46094521437) 编译并验证开发版的路径选择、保存前的诊断路径核对和重置。内置引擎环境中 `python -m pytest -q -ra tests` 通过 67 项。`check-engines` 验证四个引擎实际选中预期路径，Word 转 PDF、OCR、音频生成与 whisper.cpp 启动均通过。给桌面进程注入失效的引擎路径和 OCR 字库环境变量后，验证了内置程序优先和设置入口隐藏。

使用从 0.9.0 完整包提取并校验的引擎，在桌面暂存目录运行 `python -X utf8 -B tests/smoke_tools.py`。79 个工具全部通过，失败、阻塞均为 0，含真实的语音转写。此轮的安装验证覆盖 NSIS 模板编译，完整包安装和卸载的实际记录见上一轮。

## 0.9.1 开发中 · 工具目录拆分

在本机 Windows x64 上，改动前用 `Omnora.exe --verify-runtime` 验证项目现有启动器，退出码为 0。用项目虚拟环境运行 `python -B -m pytest -q -ra -p no:cacheprovider --basetemp .dev/registry-091/pytest-before tests`，61 项通过，6 项跳过。跳过的用例需要 PATH 中的 FFmpeg（3 项）、Tesseract（1 项）或可运行的 LibreOffice（2 项）。本轮基线有意关闭 LibreOffice。

运行 `python -m formabox list` 后与 `docs/tools-manifest.json` 比对，79 项工具的 ID、顺序和规格一致。拆分后重跑 `test_manifest`、`test_cli` 和 `test_workflow_progress_across_steps`，3 项通过。Qt 6.8.3 的 `moc` 成功生成 `ToolRegistry` 和 `Controller` 的元对象，保留了原有的 `tools` 属性和通知信号。

本机编译和全工具实跑因 Visual Studio 诊断连接被自动拦截，后续使用 [GitHub Windows CI](https://github.com/astra-xr/Omnora/actions/runs/46045286553) 验收。Windows x64、Qt 6.8.3 和 MSVC 2022 成功编译并运行 `Omnora.exe --verify-runtime`。新增回归验证连续三次刷新合并为两次加载，工具规格和顺序一致。校验 CI 产物 SHA-256 后更新本机 `dist/Omnora.exe`，通过项目启动器再次运行桌面回归，退出码为 0。

临时分支 `qa/omnora-091-tool-registry` 使用从已发布的 0.9.0 安装包提取且经校验的引擎运行 `python -m pytest -q -ra tests`，67 项通过，无跳过。重新构建完整 NSIS 安装包后运行 `scripts/test-windows-installer.ps1 -ExpectBundledEngines`，验证中文安装路径、桌面启动、发送到和快捷动作、卸载保留用户文件。安装环境中 79 个工具全部实跑通过，失败和阻塞均为 0。安装包用于临时分支验收。

## 0.9.0 文件工作台扩展

本机 Windows x64 执行 `python -m pytest -q -ra tests` 通过 65 项，`python tests/smoke_tools.py` 实跑 79 个工具，失败和阻塞均为 0。用真实媒体验证两遍压缩的目标体积、视频剪切拼接、静音编辑、本机语音转写，以及 TXT/SRT 输出。用真实归档验证 7z、TAR、TAR.GZ 和 GZ 的创建、预览和指定文件提取。

PDF 用例核对了预览表格和 Excel 字符串结果、遮盖后的黑色像素、附件和源文字移除。文件夹任务在第一份成功后取消，用同一编号再次启动时保留旧文件并只处理剩余项。桌面测试验证了自定义常用工具、报名照预览及生成后的尺寸，并实际启动了两个右键快捷动作。

GitHub Windows x64 完整安装包在带中文和空格的路径安装，验收启动、两个资源管理器「发送到」快捷动作、79 个工具实跑和卸载保留用户文件。语音测试使用单独下载的固定模型，在已安装环境中实际产出 TXT 和 SRT。[发布验收记录](https://github.com/astra-xr/FormaBox/actions/runs/46002098582)

## 0.8.1 沉浸式 Windows 边框

在 Windows x64、Qt 6.8.3 和 150% 缩放下运行 `FormaBox.exe --verify-runtime`。通过 Win32 命中测试核对顶栏拖动区域、按钮点击区域、右边和两个角的缩放区域，验证顶栏双击最大化和还原、按钮最大化和还原、最小化。浅色和深色界面均检查了渲染效果。

本机 `python -m pytest -q -ra tests` 通过 59 项，`python tests/smoke_tools.py` 实跑 66 个工具，失败和阻塞均为 0。

GitHub 发布流程另从完整安装包安装到带中文和空格的目录。通过桌面边框、快捷方式、三个内置引擎、66 个工具实跑以及卸载保留用户文件的检查。[发布验收记录](https://github.com/astra-xr/FormaBox/actions/runs/45982142198)

## 0.8.0 界面与工具导航

Windows x64 使用 MSVC 2022 和 Qt 6.8.3 编译并运行 `FormaBox.exe --verify-runtime`。检查首页 12 个互不重复的常用工具、文档与数据和文件与隐私分组、跨分类搜索、全部工具入口，以及任务中心和工作流的初始折叠状态。切换浅色和深色后，按钮跟随主题。向窗口发送两个鼠标移动事件，确认按钮反光位置随指针改变。

本机 `python -m pytest -q -ra tests` 通过 59 项，`python tests/smoke_tools.py` 实跑 66 个工具，失败和阻塞均为 0。桌面回归同时覆盖 PDF 页面工作台、结果、重命名预览、预设、多步工作流和字幕。

发布流程在 Windows 上用 0.8.0 完整安装包安装到带中文和空格的路径。通过明暗主题、常用工具、分类和搜索、按钮反光、资源管理器「发送到」、三个内置引擎、66 项实跑，以及卸载保留用户文件的验收。[发布验收记录](https://github.com/astra-xr/FormaBox/actions/runs/45973825707)

## 0.7.0 视频批量抽帧与 Windows 完整安装包

Windows x64 的 `python -m pytest -q -ra tests` 通过 59 项。新增用例使用带中文、空格和百分号的文件名，在真实视频中依序提取不同的 PNG 帧，核对尺寸、张数上限和原文件字节。

本机 `python tests/smoke_tools.py` 实跑 66 个工具，通过 66 项、失败 0 项、阻塞 0 项。完整引擎目录的桌面回归和项目根目录的 `FormaBox.exe --verify-runtime` 均返回 0。

发布流程在 Windows Server 2022 安装到含中文和空格的路径，用随包提供的 FFmpeg、Tesseract 和 LibreOffice 分别验证音频生成、中英文 OCR 语言包与识别、Word 转 PDF。清除外部配置后，已安装的 66 个工具全部通过实跑。另验证了资源管理器「发送到」导入两个中文路径、桌面启动，以及卸载保留用户创建的文件。[发布验收记录](https://github.com/astra-xr/FormaBox/actions/runs/45960414096)

## 内置引擎开发验收

在 Windows x64 用 MSVC 2022 和 Qt 6.8.3 构建。暂存目录包含 Qt、独立 Python、工作进程及三个引擎。仅保留 Windows 系统 PATH，并清除外部引擎与语言包环境变量后，`python -m formabox check-engines` 通过 FFmpeg 音频生成、Tesseract 识别和 LibreOffice Word 转 PDF。结果路径均位于该暂存目录下的 `engines`。

- `python -m pytest -q -ra tests` 通过 58 项，0 失败、0 跳过。新增用例覆盖内置路径及用户指定路径优先级。
- `python tests/smoke_tools.py` 使用暂存目录自带的 Python 实跑 65 项工具，0 失败、0 阻塞。另用中文图片识别出「万象文件处理」。
- 暂存程序及项目根目录的 `FormaBox.exe --verify-runtime` 都返回 0。内置引擎约占 1 GB 安装空间。打包脚本已验证暂存文件、完整包名称与卸载清单。完整安装向导的 NSIS 编译与实机安装仍待完成。
- Windows 桌面回归验证了两种引擎配置。完整构建在注入无效外部路径和语言包路径后仍通过三项内置引擎试跑，且引擎设置按钮不可见、对话框未加载。常规构建的引擎设置面板可正常打开和关闭。
- 使用 `scripts/package-windows.ps1 -PrepareOnly` 生成完整包的编译脚本。待打包目录的卸载清单、桌面回归和三个内置引擎试跑均通过。用户在本机 PowerShell 用 NSIS 编译出 `FormaBox-0.6.0-Windows-x64-Full-Setup.exe`，大小为 316,177,979 字节。通过文件长度与 NSIS CRC 校验，并生成 SHA-256 校验文件。自动化会话无法读取现有安装的注册表项，安装和卸载验收因此停在前置检查。

## 0.6.0 外挂字幕

在 Windows x64 上用 MSVC 2022 与 Qt 6.8.3 构建。运行 `FormaBox.exe --verify-send-to --send-to` 并传入两个带空格的中文路径，桌面验收返回 0。新增回归通过拖入推荐运行「平移 -600 毫秒 → 转 WebVTT → 导出带时间的讲稿」，核对原件字节和最终的 TXT。

- `python -m pytest -q -ra tests` 通过 57 项，无失败或跳过。新增用例检查中文与 UTF-16 输入、互转后多行正文、WebVTT 样式和行内时间码、负偏移过零、跨小时进位、混合格式批量和错误回滚。
- `python tests/smoke_tools.py` 在关闭可选引擎时通过 51 项内置工具，无失败。FFmpeg、Tesseract 与 LibreOffice 对应的 14 项逐工具实跑按缺引擎跳过。
- 字幕输入为独立 SRT 或 WebVTT 文件。视频内嵌字幕的抽取和封装保留在路线图。跨格式转换省略布局设置和扩展样式。

## 0.5.0 PDF 页码、文字水印与裁白边

在 Windows x64 上用 MSVC 2022 与 Qt 6.8.3 构建。用 `FormaBox.exe --verify-send-to --send-to` 传入两个带空格的中文路径，桌面回归返回 0。回归从 PDF 拖入推荐选择三项新工具，执行先裁边、再加页码、最后加文字水印的三步工作流，并检查任务结果。

- `python -m pytest -q -ra tests` 运行 53 项测试，0 失败、0 跳过。
- 用已部署的 worker 实跑 48 项内置工具，0 失败。仅此轮实跑关闭了外部引擎，涉及 FFmpeg、Tesseract 和 LibreOffice 的 14 项实跑跳过。
- 新用例验证每份文档独立计数、旋转页左下角定位、页码可复制、水印透明度在渲染图上的实际效果、四种旋转角度的裁边、原文保留，以及无效边距触发整批回滚。
- 在本机对带空格的中文路径输入实际渲染「内部资料」水印。PDF 裁边只修改可见范围，原有内容仍可从文件中提取。

## 0.4.0 结果面板、发送到、批量改名和多步工作流

在 Windows x64 上用 MSVC 2022 和 Qt 6.8.3 构建，并运行 `FormaBox.exe --verify-runtime --send-to`，传入两个含空格的中文文件路径。退出码为 0。

- `python -m pytest -q -ra tests` 为 46 项通过、0 失败、0 跳过。回归包含目标压缩的原始大小、批量改名的预览一致性、大小写重名、失效预览拒绝、EXIF 日期，以及原文件保留。
- `python tests/smoke_tools.py` 为 59 项通过、0 失败、0 阻塞。
- Windows 桌面回归检查启动参数导入、压缩结果统计与选中复用、三步预设保存和执行、中文路径的改名预览和副本输出。


## 0.3.0 PDF 限大小导出、扫描 OCR 与常用预设

在 Windows x64 上用 MSVC 2022 和 Qt 6.8.3 构建。暂存构建及项目根目录 `FormaBox.exe --verify-runtime` 均返回 0。桌面回归覆盖压缩前后预览、保存后的大小与预览一致、内置报名照预设执行、自定义预设保存和移除、同名校验及密码工具拒绝保存。

- `python -m pytest -q -ra tests` 通过 44 项，0 失败，0 跳过。包含目标大小、未达标、原件不变、原有文字保留和 OCR 旋转裁剪页的像素一致性。系统 Python 的 `pyreadline3` 仍在退出时打印控制台句柄清理警告，退出码为 0。
- `python tests/smoke_tools.py` 通过 59 项，0 失败，0 阻塞。含扫描 PDF OCR、PDF 按大小压缩及 Word 转 PDF。
- 申请 160 KiB 时，含扫描图和数字文字的样本由 1,281,563 字节降至 57,472 字节，文字仍可提取。申请 1 KiB 时，对照预览显示未达标，并保留 6,334 字节的候选结果供用户选择。
- 本机 Tesseract 使用中英语言包生成可搜索 PDF。PDFium 能在双语样本中搜到「文档」，也提取出了英文行。该样本把「扫描」误识别为「扫拍」，另一份中文样本误识别更多，识别准确度取决于字库、扫描质量和版面。

记录针对本机开发版。压缩和扫描 OCR 支持未加密 PDF，每份最多 300 页、256 MiB。

## 0.2.0 PDF 页面工作台、引擎设置与拖入推荐

在 Windows x64 上用 MSVC 2022 和 Qt 6.8.3 编译。通过项目根目录运行 `FormaBox.exe --verify-runtime`，退出码为 0。桌面回归用中文及空格路径的 PDF 与 PNG 验证混合输入推荐、生成三张缩略图、调页、旋转、移除及通过任务队列写出 PDF。引擎设置面板在桌面回归里实际打开。

- `python -m pytest -q -ra tests` 通过 42 项，0 失败，0 跳过。覆盖原 PDF 字节保留、重复插入页面、不同旋转角度、页数上限和错误清理。系统 Python 的 `pyreadline3` 仍在退出时打印控制台句柄清理警告，退出码为 0。
- `python tests/smoke_tools.py` 通过 57 项，0 失败，0 阻塞。
- `python -m formabox check-engines` 在本机真实运行 LibreOffice、FFmpeg 和 Tesseract。校验了 DOCX 转 PDF 的正文、FFmpeg 输出的音频采样及 Tesseract 的文字识别。

页面工作台支持未加密 PDF 和单帧图片，每次最多 32 个来源、300 页。当前为本机开发构建。

## 0.1.6 ZIP、工作流和任务取消回归

在 Windows x64 上复现了空目录压缩后丢失、工作流切换步骤时进度倒退、无效取消标记遗留临时目录三个问题。新增的三个回归用例在修复前均失败，修复后均通过。

- `python -m pytest -q -ra tests` 通过 39 项，0 失败，0 跳过。测试结束时，系统 Python 的 `pyreadline3` 打印了控制台句柄清理警告，退出码为 0。
- `python tests/smoke_tools.py` 通过 56 项，0 失败，0 阻塞。使用本机 FFmpeg、Tesseract 和 LibreOffice 验证外部引擎，包括 DOCX 转 PDF。
- 用 MSVC 2022 和 Qt 6.8.3 构建，再运行 `FormaBox.exe --verify-runtime` 检查更新后的项目启动入口，退出码为 0。随程序部署的 worker 报告版本 0.1.6。

## 0.1.5 指针跟随光效与 Windows 图标

在 Windows x64、Qt 6.8.3 和 MSVC 2022 上编译。使用 Windows 平台插件和 Qt 软件渲染测试实际绘制。鼠标在同一按钮内从左侧移至右侧时，两处采样亮度按光斑所在位置切换。移出后光斑渐隐，点击“重载引擎”仍按原逻辑工作。项目根目录的启动器及主程序使用多分辨率 ICO，Windows 安装包同时为安装与卸载程序提供应用图标。

本机编译使用 `./.dev/build-msvc-release.cmd`，根目录 `FormaBox.exe --verify-runtime` 返回 0，已部署的工作进程报告版本 0.1.5。原版本文件保存在 `D:\tool\FormaBox\.dev\pointer-v015-cb890838`。

## 本机按钮光感与 EXE 图标（2026-11-25）

普通按钮、侧栏和工具卡使用三段渐变及更亮的顶部反光。悬停、选中和键盘聚焦有外圈光晕。增大深色模式输入提示和选中文字的对比度。蓝紫色「万」字图标同时用于界面、窗口及两份 Windows EXE。

用 `./.dev/build-msvc-release.cmd` 在 Windows 编译并部署。用 Windows 平台插件抓取浅色和深色界面，确认按钮和文字可辨。校验启动器及主程序的 PE 图标资源和源 ICO 一致，含 16 到 256 像素的 10 档尺寸。项目根目录 `FormaBox.exe --verify-runtime` 启动回归返回 0。替换前的二进制位于 `D:\tool\FormaBox\.dev\glass-icon-668d9174\before`。

## 0.1.4 本机 Windows 更新（2026-11-25）

将发布标签 v0.1.4 的源码同步到本机，保留本地测试记录。使用 MSVC 2022、Qt 6.8.3 和 Ninja 编译，先部署到独立目录并验证启动，再更新项目根目录的启动器及 dist 中的应用。通过 Windows 平台插件和 Qt 软件渲染执行启动回归，验证工具清单加载、重复选择保留参数和工作流输入数量检查。

```powershell
.\.dev\build-msvc-release.cmd
cmake --install build/windows-msvc-release --config Release --prefix 'D:\tool\FormaBox\.dev\local-v014-3a543314\dist'
.\FormaBox.exe --verify-runtime
```

两次启动检查均返回 0。通过 dist/engines 中的 FFmpeg 和 Tesseract 以及用户配置的 LibreOffice，完整 pytest 为 **36 通过、0 跳过**，逐项工具试跑为 **56 通过、0 跳过、0 失败**。旧源码和替换前的程序文件已保存在同一独立目录中。

## Windows 项目启动入口（2026-11-25）

在 Windows x64 使用 MSVC 2022 编译项目根目录的 `FormaBox.exe`，由它启动同一项目下的 `dist/FormaBox.exe`。运行 `cmake --build build/windows-msvc-release --parallel 2` 并重新部署 `dist` 后，从不同的工作目录调用根目录启动器 `--verify-runtime`。桌面和 worker 正常加载，启动器返回 0。

安装器脚本在保留开始菜单快捷方式的同时增加了桌面「万象」快捷方式，并在卸载时移除。安装器测试脚本已加入对应检查并通过 PowerShell 语法检查。新安装包的安装和卸载待下次构建验证。

## 0.1.3 Windows Office 转 PDF 回归验收（2026-11-25）

测试复用 worker 的 LibreOffice 查找逻辑，覆盖默认位置、PATH 和 `FORMABOX_SOFFICE` 指定程序。在用户的 Windows x64 环境使用 `D:\Assembler\LibreOffice\program\soffice.com`（26.8.3.1），实测 DOCX 和 RTF 转 PDF。DOCX 通过桌面使用的 JSONL worker 入口转换，验证了中文和空格路径、PDF 页数与可提取正文、原文件保留。随 0.1.3 桌面程序部署的 Python worker 也独立完成 DOCX 转 PDF，`build/windows-release-check/FormaBox.exe --verify-runtime` 启动检查返回 0。

```powershell
$env:FORMABOX_SOFFICE = [Environment]::GetEnvironmentVariable('FORMABOX_SOFFICE', 'User')
$env:PYTHONPATH = (Resolve-Path worker).Path
$env:PYTHONUTF8 = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$engines = (Resolve-Path dist/engines).Path
$env:Path = "$engines;$env:Path"
$env:TESSDATA_PREFIX = Join-Path $engines 'tessdata'
$scratch = New-Item -ItemType Directory -Path (Join-Path (Resolve-Path .dev).Path ('office-regression-' + [guid]::NewGuid().ToString('N')))
$env:TEMP = $scratch.FullName
$env:TMP = $scratch.FullName
.\.venv\Scripts\python.exe -m formabox doctor
.\.venv\Scripts\python.exe -m pytest -q -ra tests --basetemp (Join-Path $scratch.FullName 'pytest')
.\.venv\Scripts\python.exe tests/smoke_tools.py --scratch $scratch.FullName --report (Join-Path $scratch.FullName 'smoke.json')
```

pytest **36 通过、0 跳过**。逐项工具试跑 **56 通过、0 跳过、0 失败**。系统 Python 的 pyreadline3 在 pytest 退出时报告句柄关闭异常，pytest 退出码为 0。Excel、PowerPoint 和复杂 Word 排版待专项验收。

## 0.1.3 Windows x64 桌面与运行时

于 Windows x64 上使用 MSVC 2022 和 Qt 6.8.3 完成 Release 编译。通过 CMake 部署至独立测试目录，用应用目录旁的 Qt、CPython 和 worker 启动「万象」，程序确认 QML 窗口实例和工具清单加载成功。以仅包含 Windows 系统目录的 PATH 启动桌面程序，并独立运行打包后的 worker，使用真实文件验证 43 项内置操作，0 项失败。13 项音视频、OCR 和 Office 转 PDF 操作因测试环境未提供可选外部引擎而跳过。

安装包流程会在 Windows 上安装到包含中文和空格的路径，检查程序启动、开始菜单快捷方式、卸载注册和用户文件保留。发布仅在安装与卸载的检查通过后执行。

## 0.1.2 Windows 桌面构建验收（2026-11-25）

在用户的 Windows x64 机器上使用 Qt 6.8.3、Visual Studio Build Tools 2022 的 MSVC 19.44、Windows SDK 10.0.26100.0 与 CMake 3.23.1。使用 Windows SDK 的 C++20 探测程序已编译、链接并运行。CMake 的默认调试探测曾遇到 MSVC C1902，单独创建 Ninja Release 构建目录并将编译器探测配置设为 Release 后完成编译。

```powershell
cmake -S . -B build/windows-msvc-release -G Ninja `
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_TRY_COMPILE_CONFIGURATION=Release `
  '-DCMAKE_PREFIX_PATH=D:/Assembler/Qt/6.8.3/msvc2022_64' `
  '-DCMAKE_MAKE_PROGRAM:FILEPATH=D:/C++/CLion 2023.3.6/bin/ninja/win/x64/ninja.exe'
cmake --build build/windows-msvc-release --parallel 2
cmake --install build/windows-msvc-release --config Release --prefix dist
.\dist\FormaBox.exe
```

首次部署启动返回 `0xC0000135`。EXE 安装在 `dist` 根目录，Qt DLL 被部署到 `dist/bin`。将 Windows 的 `CMAKE_INSTALL_BINDIR` 对齐 EXE 位置后，干净部署包含根目录下的 Qt DLL 和 `qt.conf`，重新启动观察到真实 Windows 窗口。

Windows Qt 自动化检查使用实际的 `Main.qml`、控制器及已部署 Python worker。覆盖 56 个工具的参数默认值、8 个分类、搜索、浅色及深色主题、中文与空格路径、输入去重、JPEG 转换、两步缩放转码工作流、JSON 文本导入导出操作、无效图片报错、取消、关闭保护与终态历史。验证图像大小、原始图片保留和历史文件。当前工具会话的默认临时目录出现清理警告且未观察到任务取消，改用可写项目临时目录后验收通过。窗口通过真实 Windows 平台启动，自动化检查使用 Qt 的 offscreen 平台。自动化尚未验证系统文件对话框和鼠标拖放。

本机开发目录 `dist/engines` 已配置 FFmpeg、Tesseract 和中英文数据，Tesseract 从同目录读取 `chi_sim`、`eng` 和 `osd`。pytest 结果为 **34 通过、1 跳过**，逐工具试跑为 **55 通过、1 缺少依赖、0 失败**。LibreOffice 转 PDF、干净机器部署、依赖授权清单与正式安装包待验收。

## 0.1.2 Windows 引擎依赖验收（2026-11-25）

项目虚拟环境已通过 pip 安装 setuptools 84.2.1、pypdfium2 5.15.2、cryptography 47.0.0、pytest 9.2.0 和可编辑的 FormaBox worker。简体中文模型从 Tesseract 上游取得并核对 Git blob 哈希，安装在 `.dev/tessdata`，同目录保留英文字库和方向检测数据。

```powershell
$env:PYTHONUTF8 = '1'
$ffmpeg = (Resolve-Path '.dev/ffmpeg-9.1-essentials_build/bin').Path
$env:PATH = "$ffmpeg;D:\tool\ocr;" + $env:PATH
$env:TESSDATA_PREFIX = (Resolve-Path '.dev/tessdata').Path
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
tesseract --list-langs
.\.venv\Scripts\python.exe -m pytest -q -ra tests
.\.venv\Scripts\python.exe tests\smoke_tools.py --scratch .dev --report .dev\smoke-tools-local-ocr.json
```

pytest **34 通过、1 跳过**。逐工具试跑 **55 通过、1 缺少依赖、0 失败**。两套测试中只有 LibreOffice 转 PDF 待验证。另用带「中文识别测试」的图片经 FormaBox CLI 验证了 `chi_sim` 的文字输出。

微软 Build Tools 2022 和 Qt 官方安装器均已下载并通过 Windows 代码签名核验。微软安装流程返回 1602，系统中尚未检测到已安装的 MSVC 工具链。Qt SDK 尚未检测到，LibreOffice MSI 下载尚未完成。桌面构建与 EXE 启动待齐备工具链后验证。

## 0.1.2 Windows 依赖复验（2026-11-25）

Windows 虚拟环境可从项目内的 `.dev/test-dependency-source` 加载 pytest 8.3.5、pluggy 1.5.0、iniconfig 2.0.0。其上游发布标签的 87 个源文件均已核对 Git blob 哈希。通过虚拟环境中的 `formabox_offline_tests.pth` 加载，版本元数据根据已校验的标签生成。

```powershell
$env:PYTHONPATH = (Resolve-Path worker).Path
$ffmpeg = (Resolve-Path '.dev/ffmpeg-9.1-essentials_build/bin').Path
$env:PATH = "$ffmpeg;D:\tool\ocr;" + $env:PATH
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
.\.venv\Scripts\python.exe -m pytest -q -ra tests
```

完整 pytest 收集并运行 35 项，得到 **33 通过、1 失败、1 跳过**。失败项是缺少 pypdfium2 的 PDF 渲染测试，LibreOffice 转 PDF 跳过。音频拼接与分段回归测试通过。测试结束后，系统 Python 的 pyreadline3 输出了一条 Windows 句柄关闭异常。

`build-windows.ps1 -TestOnly -Wheelhouse 'C:\path\to\wheelhouse'` 仍停在 `setuptools>=68`，项目要求的 `cryptography>=44` 也待安装。Tesseract 仍只列出 `eng` 和 `osd`。CMake 已用现有 MinGW 13.1 配置到 Qt 查找阶段，缺少 `Qt6Config.cmake`，Qt 6 MSVC 工具链、桌面程序编译与启动待验证。当前会话无法把外部二进制依赖下载到工作目录，后续可从可联网的环境准备 Windows x64 wheel、Qt SDK/MSVC Build Tools、LibreOffice 安装包与 `chi_sim.traineddata` 后补装。

## 0.1.2 Windows 音频验收（2026-11-25）

新增 `audio.concat` 和 `audio.split`，两项工具共用现有 CLI 及桌面工具清单。拼接按输入顺序取首条音轨，支持不同格式和采样率。定长分段使用 1–600 秒的整数间隔，保留末段实际时长。输出为 48 kHz、16 位双声道 WAV，每次最多处理 4 小时音频，分段最多 256 个。

```powershell
$env:PYTHONPATH = (Resolve-Path worker).Path
$ffmpeg = (Resolve-Path '.dev/ffmpeg-9.1-essentials_build/bin').Path
$env:PATH = "$ffmpeg;D:\tool\ocr;" + $env:PATH
.\.venv\Scripts\python.exe -m formabox doctor
.\.venv\Scripts\python.exe tests\smoke_tools.py --scratch .dev --report .dev\smoke-tools-0.1.2.json
```

逐工具测试为 **54 通过、2 缺少依赖、0 失败**。WAV 和 FLAC 拼接后按样本验证输入顺序与总时长，分段验证 1 秒、0.25 秒和 0.5 秒输出。另用 Windows 上的 Python 3.11 和 FFmpeg 9.1 验证超过 260 字符的中文输入和含百分号的输出路径、整数边界、空音轨拒绝、段数与总时长限制、取消和暂存清理。工具清单与运行时注册一致。

```powershell
.\scripts\build-windows.ps1 -TestOnly -Wheelhouse 'C:\path\to\wheelhouse'
.\.venv\Scripts\python.exe -m pytest -q -ra tests
cmake -S . -B build/windows-mingw -G Ninja '-DCMAKE_CXX_COMPILER=g++.exe' '-DCMAKE_BUILD_TYPE=Release'
tesseract --list-langs
```

离线 wheel 目录缺少 `setuptools>=68`，在线下载也未取得所需依赖。当前环境缺少 pytest，完整 pytest 套件待运行。PDF 渲染缺少 pypdfium2，Office 转 PDF 缺少 LibreOffice，Tesseract 仅安装 `eng` 和 `osd`。CMake 配置停在 `Qt6Config.cmake` 查找，Windows GUI、EXE 启动和打包待验收。下一步优先补齐 Qt 6 MSVC 工具链和上述依赖，完成桌面构建、全套 pytest 与中文 OCR 验证。其他开发目标见 `ROADMAP.md`。

## 0.1.1 Windows 开发验收（2026-11-25）

在 `D:\tool\FormaBox` 运行真实文件用例。环境使用 Python 3.11.3、Pillow 12.3.0、pypdf 5.9.0、cryptography 43.0.1、FFmpeg 9.1 essentials、Tesseract 5.4.0 和 CMake 3.23.1。此次使用现有环境中的 cryptography 43.0.1 实测，项目声明的 `>=44` 安装组合仍待验证。

```powershell
$env:PYTHONPATH = (Resolve-Path worker).Path
$ffmpeg = (Resolve-Path '.dev/ffmpeg-9.1-essentials_build/bin').Path
$env:PATH = "$ffmpeg;D:\tool\ocr;" + $env:PATH
.\.venv\Scripts\python.exe -m formabox doctor
.\.venv\Scripts\python.exe tests\smoke_tools.py --scratch .dev --report .dev\smoke-tools.json
```

逐项结果为 **52 通过、2 依赖阻塞、0 失败**。原有 50 项中 48 项验证了实际输出，新增的 4 项通过。`pdf.render` 缺少 pypdfium2，`doc.pdf` 缺少 LibreOffice。两项均实测返回错误，工具级测试的退出码为 2。英文 OCR 输出已验证，中文语言包 `chi_sim` 待安装。

回归检查覆盖空工作流拒绝、错误参数、源文件保留、取消清理、篡改密文拒绝、禁止把结果写进输入目录、Windows 保留名称、格式转换实际解码。长路径测试完成了 337 字符输入、371 字符输出的文件哈希任务。目录递归测试从短路径根目录发现并读取了 341 字符路径。当前权限拒绝创建测试 junction，重解析点的实机夹具验证待完成。

格式专项检查通过 20 个独立输出组合。图片为 JPG、JPEG、PNG、WebP、AVIF、BMP、TIFF、ICO，视频为 MP4、MKV、WebM、MOV、AVI，音频为 MP3、WAV、FLAC、AAC、OGG、Opus、M4A。每项均重新解码产物。超出音频长度的剪切会返回错误，缺少 `chi_sim` 时默认 OCR 会明确提示缺少语言包。

```powershell
.\scripts\build-windows.ps1 -TestOnly -Wheelhouse 'C:\path\to\wheelhouse'
cmake -S . -B build/windows-mingw -G Ninja '-DCMAKE_CXX_COMPILER=g++.exe' '-DCMAKE_BUILD_TYPE=Release'
```

初始脚本调用 `py` 时找不到 Python。改用实际安装的 `python.exe` 后，本地 wheel 目录缺少 `setuptools>=68`，原有 pytest 套件未运行。CMake 识别了现有 MinGW 13.1 编译器，配置阶段缺少 `Qt6Config.cmake`。桌面编译、启动、交互检查、便携包和干净系统验证待完成。浏览器依赖下载中途停止，当前终端无法联网补齐缺件。

当前仍待完成的产品功能在 `ROADMAP.md` 保留。桌面 SDK 到位后的验收项包括拖放、动态表单、引擎状态提示、取消、重试、工作流文件、系统主题、历史和关闭行为。后续仍需 OS 级进程与网络隔离、资源配额和依赖分发审查。

## 0.1.0 Linux 交接测试

本次交接包在 Linux 容器内执行：

```
PYTHONPATH=worker pytest -q -ra tests
..................................                                       [100%]
34 passed in 4.38s
```

覆盖真实图片编码、目标大小、尺寸调整、拼接、遮盖；PDF 合并、拆分、重排、压缩、渲染、加解密；AES-GCM 往返、错误密码和篡改拒绝；文件分片哈希、目录比较、ZIP 恶意路径/大小限制、文件复制、文本与 JSON/CSV；工作流、取消、参数验证、CLI；FFmpeg 视频/音频处理、Tesseract 英文 OCR、LibreOffice RTF 转 PDF。

已注册 50 项工具，34 个 pytest 用例（部分用例覆盖多项功能）。测试不等于覆盖所有文件格式和边界，尤其未逐一验证 HEIC、AVIF、ICO、每种音视频编码器、所有 Office 格式、中文 OCR 质量、大文件极限、损坏文件与 Windows 行为。

本次 Linux 环境依赖：Pillow 12.3.0、pypdf 5.9.0、cryptography 46.0.4、FFmpeg 7.1.5、Tesseract 与 LibreOffice 已可执行、pypdfium2 已导入。具体依赖版本以用户实际环境为准。

Qt 配置检查 `cmake -S . -B /tmp/formabox-cmake-check` 在 find_package(Qt6) 失败：环境没有 Qt6Config.cmake。因此 C++ 编译、QML 加载、Windows UI 实际运行、打包均未验证；未生成 EXE。GitHub CI 配置也未执行。

Windows 下一轮验收：在实际机器运行脚本和 GUI；测试文件/文件夹拖拽、中文路径、工具表单、输出目录、队列、任务取消、工作流、历史、深色主题、缺依赖错误、启动与关闭、权限、重解析点、大文件和磁盘不足。对 GUI 与底层引擎都要检查真实输出，不接受假成功。发布前做干净虚拟机测试、第三方许可和安全审查。
