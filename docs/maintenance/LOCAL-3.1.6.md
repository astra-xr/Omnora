# 万象 Omnora 3.1.6 本地交付记录

后续已[正式发布](RELEASE-3.1.6.md)。下文保留发布前的本机验收记录。

2027-01-01，Windows x64 本机验收。未推送 GitHub，未创建远程版本、上传安装包或修改公开下载页。公开基线仍为 [3.1.5 正式版](RELEASE-3.1.5.md)，发布源码提交为 `cf9f4cd69fdc2eae53eef9ff2431496c236a2cbc`。

本次工作区缺少 Git 元数据，不能证明本地每个文件与发布提交相同。以接手时的本机源码为起点。保存 1277 个文件到 `.dev/p316/base`，基线摘要在 `.dev/p316/base.json`。保留原有开发目录与日常启动器。可按[修改文件清单](FILES-3.1.6.md)和基线逐项恢复源码。不要回滚用户资料或整盘覆盖。

本轮交付检查点为 `.dev/p316/final-source`，逐文件摘要在 `.dev/p316/final-source.json`，与基线的差异摘要见 `.dev/p316/delta.json`。产品源码和维护记录单独保存，快照不含 build、.dev、根启动器、解释器环境和缓存。

## 交付与运行

| 项目 | 核验结果 |
|---|---|
| 本地程序 | `build/Omnora-3.1.6-local-x64\Omnora.exe` |
| EXE | `c830eea17ad1d8aa36317f4cf7c5601d4f3aac56843d82c11bfcb2ef7bea1a68`。文件时间 2027-01-01 19:43:38 UTC+8。与 MSVC Release 构建逐字节一致 |
| 完整安装包 | `build/Omnora-3.1.6-delivery/Omnora-3.1.6-Windows-x64-Full-Setup.exe`，731305574 字节，同目录附有 .sha256 |
| 安装包 SHA-256 | `35c6c7ca1c2b262c517e50a300c24aacf07f2c329002ba0ed8abcf829a232587` |
| SBOM | `build/Omnora-3.1.6-delivery/Omnora-3.1.6-local.cdx.json`，SHA-256 为 `31586fd8c6c9bf1c1848d354539cb5b4d8b54d52c369d7cce80faa9d6c18e16d` |
| 安装包和 SBOM | 清单生成和离线复读结果一致。22651 份 ZIP 成员、卸载器和两个原生旁装文件共 22654 个文件通过全量比对。另计 4 份嵌入资源、23 个 Python 包、7 个 Go 组件，共 22688 个组件和 1030 条依赖关系 |
| 构建核对 | 同目录 `Omnora-3.1.6-local.provenance.json`。153 份 worker 文件与源码逐件相同，9 个自有 EXE 与 Release 构建逐件相同，均匹配清单。用于本地复核，无签名和可信时间戳，不能证明跨机可复现性 |
| 启动 | 实际启动已安装 EXE，自检回读“关于”页 3.1.6。核对进程路径、版本资源及哈希，见 `.dev/p316/live4.log` 和 `verified4-install.stderr`。启动自检使用临时验证配置 |
| 桌面入口 | 新增并回读 `桌面/万象 Omnora 3.1.6 本地版.lnk`，无命令行参数，目标为上表程序 |

旧日常启动器和 3.1.3-SG208 进程正在使用，未找到可安全接管的正式安装登记。没有强退旧程序，也没有执行原地覆盖。日常入口回退可直接使用保留的旧启动器或 `build/Omnora-3.1.5-dev/Omnora.exe`。如需移除新版，先退出该版本并备份个人资料，再使用同目录原生卸载程序，仅处理此旁装目录。不要以手工删除整个目录的方式卸载。

最终交付使用本机原生旁装方式。早期目录 `Omnora-3.1.6-dev` 和 `Omnora-3.1.6` 用于发现问题，不作为交付依据。前者在增量构建中复用了旧目标文件，后者的摘星仍使用旧 Go 依赖，已被清单源码比对拒绝。

## 修复与风险台账

| 编号与等级 | 位置与原有影响 | 本轮措施及证据 |
|---|---|---|
| P0-01 高 | pdfreader.py、pdf_reader_sandbox.py，导出时普通 worker 再开原件 | 新容器生成，另一容器只接收候选 PDF。重复核对摘要、页数、布局、旋转与选页批注约束。复习包由外层组装。见 check_packaged_pdf_reader.py |
| P0-01 高 | core.invoke、pdf_transform.py、preflight_media.py，多个 PDF 输入在普通进程解析 | 正式执行迁移合并、拆分、分组、选页、流压缩及提取文本。预检集合除密码解密外使用隔离计数。合并容器只见同一次请求选中的文件。见 check_packaged_pdf_transform.py 和 test_pdf_transform_isolation.py |
| P0-01 中 | previewservice.cpp、pdf_sandbox.py，重复选页导出冲突，超时清理可能遇到 DLL 占用 | 导出目录按次独立，切换时重置长度。暂存清理按目录身份有限重试。已通过连续不同选页、书签复习包及强制终止测试 |
| P0-02 高 | 更新身份丢失、同版本替换及下载交付后变化 | [更新信任、签名与验收](UPDATES-3.1.6.md)。未创建生产信任根，正式 Authenticode 仍待接入 |
| P0-03 高 | core.execute、copy_file，输入复制期间变化、暂存目录和产物替换 | 有界读、短写拒绝、提交前再核对目录与产物身份。身份变化时拒绝交付并保留可疑目录。旧回执不会覆盖新输出 |
| P0-04 高 | office_extract.py、office_redaction.py，隐藏内容、修订和跨段文本 | 检查继承样式、嵌套修订、隐藏格式和跨段匹配。简单单节 DOCX 仅重建支持的属性和脱敏文本。表格等复杂结构拒绝版式模式。见 test_office_copy.py 和 check_packaged_office_layout.py |
| P0-05 高 | privacyops.py，认证前暂存明文 | 保持 FBXENC v1、现有库、参数和文件头。先验证不可变密文快照，再进行第二次解密与认证。增加一次顺序读取。独立第三方密码学审查尚未完成 |
| 输入防护 高 | studio_files.py、fileops.py、imageops.py、advanced_images.py | 归档增加 Unicode 别名、目录与文件冲突、重解析点和扫描预算检查。图片增加边长、元数据和多帧预算。见 test_format_guards.py。多数仍在普通 worker 内 |
| 模块与 IPC 高 | 本地请求边界、配对、录制分块、下载和外部目标 | [四模块实现及回归](MODULES-3.1.6.md)。独立回环接口测试覆盖错误令牌、错误来源、正常退出和端口回收 |
| 供应链 高 | Python 三个运行库、摘星的 Go 模块、工作流浮动版本 | [依赖、漏洞扫描与构建核验](SUPPLY-3.1.6.md)。Pillow 仍有一项公告，未认定为误报 |
| P1 中 | queuepolicy.cpp 与 AppearanceSettings.qml | 扩展 PDF 临时空间准入。隐私与安全页显示程序版本、引擎情况、拾光检索会话、插件能力和更新结果，复用离线自检、插件管理与脱敏诊断。程序签名和漏洞库未在该页实时检测 |

[185 项工具和其他解析入口矩阵](ISOLATION-MATRIX-3.1.6.md)区分 Windows 随包、外置引擎和源码环境。工具数量没有增加。不将普通子进程、Job Object 或应用层限制视作完整系统沙箱。解析器复验只能检查约定属性，不能证明文档不含活动内容。

按执行列，10 项列入 PDF 隔离，38 项仅有部分引擎或正文提取进入隔离，136 项列为普通 worker，另 1 项由子工具决定。普通 worker 一栏也包含不需要解析文件的工具。不同入口可能处于不同边界，以上计数不能用作安全评分。

## 当前交付目录的验收记录

本轮发现上一包在资料库合并时累计等待过长、学习归档重建测试时缺少三个必填属性，以及拾光自检退出后浏览器进程未全部回收。修改后重新编译并旁装到本文开头的目录。上一包 `build/Omnora-3.1.6-Windows-x64` 与 `build/Omnora-3.1.6-final` 只用作对照，未覆盖用户原有入口。

| 复核项 | 本轮结果 |
|---|---|
| 构建与专项 | MSVC Release 重编。CTest 30/30，55.46 秒。预检、解析器暂存、转换和阅读器专项 292 项通过。Go 普通测试累计 123 项通过、3 跳过，另有 1 个模糊测试目标。见 `compile4.log`、`ctest4.log`、`fast-parser4.log` |
| 隔离和兼容 | 四组 AppContainer 探针、强退进程回收、简单 DOCX 版式脱敏、三个本地接口鉴权与端口回收、FBXENC v1 已知答案与随机边界、64 MiB 加 8 字节跨版本双向测试通过。见 `guards4.log`、`owner4.log`、`layout4.log`、`r4-ipc.log`、`fbx4.log`、`crypto4.log` |
| PDF 处理 | 随包阅读器导出和六个 PDF 转换入口通过。相同测试文档合并首屏 3.44 秒、分开请求 5.62 秒，两次未缓存页面 3.62、2.73 秒。上一包分别为 6.25、10.67、6.05、5.93 秒。两次并发负载不同，不能直接归因于单一修改 |
| 合并提速 | 在构建期预编译隔离 Python 档案。转换和复验路径只载入 pypdf。原来逐次启动的两份文档预检按资源余量成对调度，仍逐文档隔离，错误顺序固定。独立测试目录中使用两份合成文件，预检 6.176 秒、执行 4.037 秒、合计 10.213 秒，未延后检查。见 `bench-merge-par.log` |
| 拾光 | 修复后在实际 Edge 自检两轮。主程序和外层检查均返回 0。进程总数 50，宽限期后剩余 0，临时目录已移除。未登录平台，未将自检回收能力扩大解释到正常会话。见 `browser4.log` |
| 来源核对 | 扫描 22651 个 ZIP 成员，6 个匹配与上次完全相同，逐文件摘要复核。534 个标准库模块与 60 个 pypdf 模块逐一对照源码摘要、头部和重新编译的代码对象。仅 csv.pyc 二进制序列化不一致，不能宣称可复现构建。见 `privacy4.log`、`recheck-parser4.log`、`zip-code4.log` |
| 安装与插件 | `history4.log` 记录 3.1.5 本地开发基线到本次安装包的静默旁装、锁文件回滚、重试、CLI 版本及卸载通过。签名插件实测授权、撤销、重试、取消和失败清理。没有在用户当前安装上做覆盖试验 |
| 归档和预览 | 学习归档重新创建资料库界面、检索、定位变更、重试和篡改报告拒绝已通过。`verify4.log` 中 6 组随包检查全部返回 0，覆盖 353 字符路径、跨批输出、七种图片预览、Office 取消及损坏输入拒绝 |
| 全量回归 | `release4-full.log` 记录 2472 通过、0 失败、26 跳过，用时 1187.55 秒。上轮书签 API 的 170 条警告未再出现。跳过涉及主机链接权限、跨平台文件名、可选组件和测试夹具。Node 复跑 63 通过，见 `node4.log` |
| 桌面分项 | `desktop4.log` 的 14 个入口均返回 0。包括启动、拾光、归档、离线交接、帮助、插件、三个工作窗口、队列、UI、PDF 工作台、资料库工作流、图片隐私、复习和文件夹导入。UI 实测设备缩放 2.25，帮助检查 185 篇工具文章、42 篇页面指引、370 个可见参数。未启用真实剪贴板交互 |
| 安装态全表 | `smoke4.json` 记录 185 项工具的实际状态。183 项通过，0 项失败，HEIC 导出和 ONNX 分轨因默认安装包不含所需可选组件而阻塞。退出码 2，未用可选环境补测覆盖默认安装结果 |
| 恢复 | `serial4-recovery.stderr` 中 10 组全部通过。覆盖旧配置、密码保护、SQLite 迁移、回执错配、审批、取消重试、账本不可用、进程树和队列。没有改动恢复测试的断言和超时 |
| 安装版合并计时 | `merge-stages4.log` 记录预检 8.563 秒、零项延后、执行和独立复验 6.815 秒，合计 15.378 秒。相同命令上次为 27.187 秒。两次均生成产物并核对原件，本次低于 20 秒门槛 |
| 桌面综合回归 | 最终旁装版 `--verify-runtime` 返回 0。复习包导出、资料库选中文件合并、重定位、索引、历史、脱敏诊断、签名插件、工作流审批和自动化触发均通过。保留原 20 秒合并断言。4 项剪贴板交互仅适用于专用桌面，明确跳过。恢复事件为模拟输入，未执行物理睡眠。见 `serial4.log` 和 `serial4-runtime.stderr` |

相对接手快照，新增 39 个文件、修改 107 个文件、删除 0 个。按 pytest 文件的 test_ 函数及 Go 的 Test 函数计，新增 54 个、修改 7 个。另有 1 个 Go 模糊测试目标。参数化展开、C++ 验收步骤、JS 和独立自检脚本不重复计入此数。

## 上一份 3.1.6 旁装包的验收记录

| 分组 | 实测情况 |
|---|---|
| Python 全量 | `release3-full.log` 记录 2462 通过、0 失败、26 跳过、170 条警告，用时 1344.09 秒。跳过涉及文件系统链接与命名差异、POSIX 专用样本、缺少 ffprobe、可选运行库及固定样本 |
| 185 项安装态 | `smoke3.json` 记录 183 通过、0 失败、2 阻塞，脚本退出码 2。HEIC 缺随包编码器，ONNX 缺分轨模型和随包运行库。全表覆盖全部登记项，未将补测计入默认包通过数 |
| 补充运行 | 固定 iPhone HEIC、损坏输入与正常输入混合处理、富士 MakerNote 移除三项独立通过。ONNX 见下文。补测数不与全量相加。将测试数据中 20 处书签调用改为具名参数，十份相关测试文件用 `-W error::DeprecationWarning` 复测 192 通过，38.67 秒。未改断言或安装载荷 |
| 后端隔离 | 阅读器、六项 PDF 处理、PDF 渲染、文件预览、Office 与 OCR 六组均返回 0。覆盖 65 张跨批渲染、353 字符长路径、取消、损坏、原件核对和独立隔离再验证。日志为 `verify3.log` 和 `final-check_packaged_*.log` |
| 阅读器计时 | 同一版本同一文件合并首屏 6.25 秒，分开请求 10.67 秒。两次未缓存页面请求分别 6.05 和 5.93 秒。测量包含暂存与进程启动。对照不代表比 3.1.5 快，未实现常驻解析进程 |
| 加密兼容 | 随包库的 AES-256-GCM 已知答案和 8 组随机边界往返通过。3.1.5 加密给 3.1.6 解密及反向各用 64 MiB 加 8 字节，核对密码错误、截断和原件不变。日志为 `fbx3.log` 和 `crypto3.log` |
| 桌面 | 安装、拾光离线 IPC、帮助、队列、签名插件、三个工作窗口、PDF 工作台和 UI 均返回 0。验证 185 篇工具说明、42 篇页面指南、设备缩放 2.25。剪贴板测试仅限专用测试环境，未启用 |
| 负载相关失败 | 桌面自检并行运行时，恢复检查返回 15，先后停在 SQLite v2、旧设置和取消重试等不同阶段。综合检查返回 3，停在复习包导出。独立阅读器专项通过，不能由此认定前面的错误均属超时。见 `desktop3.log`、`last-runtime.stderr`、`mon-clock.log` 和 `mon-recovery.stderr` |
| 恢复单独复测 | 安装态冒烟结束后，原程序原断言串行复跑 `--verify-recovery` 返回 0，10 组均通过。包括旧配置与密码、SQLite v1/v2、回执、审批、取消重试、不可用账本、Windows 进程树和队列。见 `serial-recovery.stderr` |
| **桌面综合回归未通过** | 使用项目临时目录、Windows 默认临时目录各串行运行一次 `--verify-runtime`。均通过 PDF 复习包、命中页和批注预检、项目索引、资料库成员校验，均在资料库选中两份 PDF 执行合并时返回 3。失败时任务仍忙。见 `serial-runtime.stderr` 和 `normal-runtime.stderr` |
| 耗时复现 | 测量两份合成 PDF 的独立执行，项目盘 16.12 秒、系统临时目录 16.19 秒。进一步用随包 CLI 顺序复现桌面两个请求，预检 10.770 秒、未延后任何文件，任务执行与独立产物复验 16.416 秒，合计 27.187 秒。文件生成且原件不变。超过 desktopselftest_library.cpp 的 20 秒门槛，`tests/measure_packaged_merge.py` 返回 2。未调整门槛，未取消隔离。仅说明该机器本次测量超过目标，未证明桌面超时后一定可以正常完成 |
| 浏览器 | 拾光首次返回 23，单独重跑返回 0。额外用 Job Object 复测两轮启动与退出，主程序成功，等待 12 秒后仍有 9 个关联进程。专用测试启动器回收且核对进程数为零，移除本次临时目录后按设计返回 2。产品自动回收未通过。见[模块日志说明](MODULES-3.1.6.md) |
| 旁装升级 | 上一包与本地 3.1.5 基线的安装、锁文件回滚、再次升级、版本及卸载通过。日志为 `history3.log`。测试不改用户安装登记 |
| 包扫描 | 原始敏感模式扫描返回 1，6 个命中中 5 个为上游自测文件、1 个为字体数据，未静默忽略。依赖扫描、公告及限制见[供应链记录](SUPPLY-3.1.6.md) |

上一包的补充自检中，资料库工作流、图片隐私、复习工作流和目录导入通过。学习归档重建 LibraryWorkbench 时缺少 workspaceInputs、workspaceRevision、temporaryBatch，返回 18。见 `add3.log`。

## 测试方法与中间结果

以下路径均相对项目根。日志集中在 `.dev/p316`，真实系统盘未做填满、断电或休眠测试。构建环境为 Qt 6.8.3 MSVC x64、Python 3.13、Go 1.27.5。使用隔离依赖目录 `.dev/p316/upgrade` 和随包引擎目录 `build/Omnora-3.1.5-dev/engines`。没有写入正式发布密钥或使用真实登录资料。

| 步骤 | 实际结果 |
|---|---|
| scripts/build-windows.ps1 -TestOnly | 起始筛选 87 通过，2276 未选。非全量结果 |
| 初次及修复后 Python 全量 | 首轮 2412 通过、26 跳过、工具清单 1 失败。按注册表重建 185 项后 2420 通过、26 跳过 |
| 升级运行库 | 早期出现两个 pypdf 接口错误，修复后 91 项专项通过。随后 2454 通过、26 跳过、8 项发版草稿测试准备错误。恢复安装说明的机器可读版本行后，相关 28 项通过 |
| 故障注入 | test_local_hardening.py、test_pdf_transform_isolation.py、test_native_payload.py 合计 55 通过。模拟 ENOSPC、改名失败、撤销、文件替换和创建失败。真实终止两个受控 worker，验证提交前旧暂存不被误认，提交后回执可见且重试不覆盖。提交前强退仍会留下待核对目录 |
| 进程回收 | check_broker_owner.py 终止测试 worker 后观察到启动器与受限子进程退出。OCR、解析、Office、媒体四类探针验证 AppContainer 令牌、私有文件不可读、运行库只读和回环拒绝 |
| Go 与桌面 | 此前 Go 120 通过、3 跳过。更新 vendor 后四个工作窗口包再次通过。上一包 CTest 30/30，耗时 91.05 秒。Node 前端第一次发现旧断言漏掉 Office 脱敏入口，补充单文件和多文件断言后 63/63 |
| 阅读器 | 第一次并行编译期间首屏 33.34 秒，之后翻页超时。普通负载下第一版安装目录的同一合成文档合并首屏 5.03 秒、分开打开再翻页 9.35 秒。此对照复测已有设计，跨负载结果不能作为版本提速证据 |
| 插件与恢复 | 首次插件入口缺签名夹具，提供已有本地测试夹具后通过授权、撤销、旧重试拒绝、取消和失败清理。恢复自检通过回执错配、重开审批、取消重试和进程树回收。剪贴板专用交互未在用户桌面启用 |
| 历史安装 | 用 3.1.5 本地开发目录和同版安装存根制作独立测试基线，验证静默旁装、锁定文件回滚、重试、版本及卸载保留合成个人文件。并行安装请求被安装器互斥锁拒绝，后续串行安装。未使用正式 3.1.5 NSIS 包替代本地测试基线 |

### 复验命令

构建与测试使用以下命令。下列变量中 `$p` 为项目根下的 `.dev/p316`，`$py` 为 `.dev/direct/venv/Scripts/python.exe`，`$app` 为旁装目录，`$setup` 为本地安装包，`$bom` 为其配套清单。Python 源码测试和打包时优先加载 `.dev/p316/upgrade` 及项目 worker。安装态测试清除源码和外部引擎覆盖项，使用安装目录的解释器。所有回归都使用临时测试目录。

```powershell
cmake --build "$p/release" --config Release --parallel 4
ctest --test-dir "$p/release" -C Release --output-on-failure --no-tests=error
& $py -B -u -m pytest -q -ra --durations=12 --tb=short tests
node --test --test-concurrency=2 (Get-ChildItem tests -Filter '*.mjs').FullName
& $py -B scripts/build_isolation_matrix.py --check
& ./scripts/package-windows.ps1 -BuildDirectory "$p/release" -Python $py -LocalNative -QtPrefix 'D:/Assembler/Qt/6.8.3/msvc2022_64' -OutputDirectory build/Omnora-3.1.6-delivery -EngineBundleDirectory build/Omnora-3.1.5-dev/engines
& $py -B scripts/runtime_sbom.py $app $bom --go .dev/sg110/go/bin/go.exe --source . --check
& $py -B scripts/check_native_payload.py $setup $app $bom
& $py -B "$p/verify_delivery.py" --check
& "$app/python/python.exe" -B -X utf8 tests/smoke_tools.py --scratch "$p/temp" --report "$p/smoke4.json"
& "$app/python/python.exe" -B -X utf8 tests/check_packaged_fbxenc.py
& "$app/python/python.exe" -B -X utf8 tests/measure_packaged_merge.py
& $py -B tests/check_encryption_compatibility.py build/Omnora-3.1.5-dev $app --mib 64
& $py -B tests/check_local_modules.py $app
& $py -B -I tests/check_browser_lifecycle.py $app
& "$app/Omnora.exe" --verify-study-archive
& "$app/Omnora.exe" --verify-recovery
& "$app/Omnora.exe" --verify-runtime
& ./scripts/test-windows-native-setup.ps1 -Setup $setup -PreviousSetup "$p/previous-dev-315.exe"
```

## 可选组件与 OCR

- 默认安装包不含 HEVC 编码器。用单独目录的 pillow-heif 1.9.0、Pillow 13.0.0 和项目内固定摘要 iPhone 样本真实导出，1 项通过，检查了方向、尺寸、像素误差与原件。上游[二进制分发说明](https://raw.githubusercontent.com/bigcat88/pillow_heif/master/LICENSES_bundled.txt)列出 GPLv2 及所含库，未将试装轮子加入分发。
- 独立可选环境 ONNX 1.24.0、ONNX Runtime CPU 1.32.0 共 5 项通过。合成算子只检查运行库和输出协议。缺少来源、许可、摘要及输入输出约定都已核验的训练模型，未验收真实分轨。
- 沿用四档字号和两种语言，新增三种字体、倾斜、低对比及中英混排。首版安装目录实跑 66 次。九个变体原图的字符错误率为中文 4/96、中英 3/96，候选均为 0/96。原图平均耗时分别为 2322.5 和 2712.3 毫秒，候选为 2883.5 和 2422.9 毫秒。保留 64 像素中文单行误识样本，生产预处理默认值未变。
- 上一包再跑 66 次，错误计数相同。中文原图与候选分别为 2531.7 和 2263.4 毫秒，中英原图与候选分别为 2975.6 和 2982.0 毫秒。64 像素中文单行仍误识 1 个字，中英设置仍会输出不相关字母。实际样本与逐项数据在 `final-measure_packaged_ocr.log`。
- 本轮新包复测见 `r4-measure_packaged_ocr.log`。九个变体原图中文 4/96，中英 3/96，候选均为 0/96。中文原图与候选平均耗时分别为 1581.4、1518.0 毫秒，中英为 1674.5、1696.2 毫秒。未据此调整生产默认参数。

## 未结项

当前仅供本地验证。CLI 合并计时、串行恢复、桌面综合回归及拾光临时会话回收已通过。仍须关注不同磁盘、并发资源不足及普通浏览器长期使用时的表现。

1. **P0**。其他未隔离入口见矩阵。继续补齐 PDF 合成、压缩预览、OCR、加解密、元数据、图片、归档和查看器。高负载下的隔离暂存和翻页仍有延迟。
2. **P0**。正式信任根、时间戳、吊销上线、系统时间异常、签名证书实测和独立密码学审查仍待外部条件。普通账户、限额虚拟磁盘、异常关机和休眠未验证。
3. **P0**。跨进程历史与提交一致性、强退孤儿目录归属、旧正文工具、加密索引、存量记录预览清理和缓存保留周期仍不完整。未迁移或清除用户原有的任何历史和索引。不能保证 SSD 安全擦除。
4. **P1**。完整资源队列、显存和输出盘预算、185 项能力声明、断点恢复、所有模块的服务状态和异常汇总仍未完成。未声称具有引擎不支持的暂停能力。未完成全项目原生消毒器、长期模糊测试或全部依赖许可证结论。
5. 未登录真实平台，未接触手机、录制私人内容或验证真实音画同步。旧配置、历史、资料库、工作流和插件的测试均为受控样本。20 组升级配置含原 19 版及 3.1.5，未在本机执行所有正式安装包的覆盖回归。3.1.5 公开验收结果单独保留。
