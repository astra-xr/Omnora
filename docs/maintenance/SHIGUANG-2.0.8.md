# 万象 3.1.3 本机验收 · 拾光 2.0.8

2026-12-28，Windows 11 x64。仅修改本机工作目录 `D:\tool\FormaBox`。日常项目根目录没有 Git 元数据。独立发布副本 `.dev/direct/repo` 的 `local/direct-release` 仍为 `58ed87de57f9718e31e328e3e68932d047cb622a`，工作树干净。未提交、推送、创建标签、发布或部署。

## 模块和入口

- [使用说明](../NETWORK-MEDIA.md)。沿用一个 `network` 搜索命令及 `page.network` 帮助条目。Qt 工作台保留抖音搜索、原生队列和历史。点「打开拾光」通过工作窗口管理器无参启动 `OmnoraNetworkMedia.exe`，由独立窗口处理双平台采集。仅有浏览器完成本机认证后才显示连接成功。建议完成或暂停任务后点「退出」再重新打开。直接关闭浏览器可能需要等待本机服务超时退出。
- `engines/shiguang/` 保留附件的分 P、浏览器选择、下载、字幕、恢复、校验、补齐、历史、界面和测试。原有 IPC 及本地解析扩展并入 `douyin/`，同一 EXE 按调用方式分流。浏览器默认 Edge，偏好继续保存在原 BiliGlow 设置中。转码先找安装目录的 `engines/ffmpeg/ffmpeg.exe`，不改系统 PATH。飞渡、掠影和摘星仍是 0.9.0。
- `desktop/workspaces.*` 管理启动与状态，`desktop/qml/NetworkMediaPage.qml` 提供入口、主题和错误详情。`Main.qml`、`MediaHandoff.qml`、`desktop/mediahandoff.cpp` 与 `worker/formabox/shiguang_handoff.py` 只在用户选取或拖入清单时读取。先选目录、预览、确认，再次校验后一次追加。版本戳包括清单摘要和文件标识、大小、修改时间，不对所有视频逐字节比对。
- `CMakeLists.txt`、`engines/shiguang/build.cmake`、`scripts/package-windows.ps1`、`packaging/windows/THIRD-PARTY-NOTICES.txt` 纳入引擎、Qt 图标和许可。Windows 资源改动后可在 x64 开发者命令行执行 `python engines/shiguang/resources/build.py`，保留图标、清单和版本。重编后复核实际哈希，勿沿用上游独立文件的摘要。
- 清单使用现有随包运行环境。首轮暂存检查发现开发环境中的 XML 扩展库并未随程序提供，已改用标准库解析并拒绝 DTD。最终包重做了 XML 与第三方说明检查。

## 输入和验收命令

附件 ZIP 的 SHA-256 为 `580d630fffd17903c26658d8d43ffca42445f89b164c872b424d179055f396d5`。上游独立 EXE 摘要为 `b516b373449d7bb2c66dbeeea87665c2cef04bfa60ebc16696d89f07202722ac`，未直接部署。解压输入已改名为 `.dev/sg208/input/verified-input`。日志在 `.dev/sg208/`。下列命令省略环境变量初始化，`$w` 为该暂存目录，`$d` 为本机 `.dev/direct`，`$cfg.Qt` 为 Qt 6.8.3 MSVC x64。

| 检查 | 实际结果 |
| --- | --- |
| 附件的 `python -B verify.py`、`unittest discover -s bridge` 和 `bridge/check_roundtrip.py` | 241 个文件校验通过。4 项通过，1 项因符号链接权限跳过。真实 Go 导出至参考读取器通过。 |
| `scripts/build-windows.ps1 -TestOnly` | 2,126 通过，26 跳过，0 失败。包括 Windows 不适用的文件名与 FIFO、链接权限、机型样本、pillow-heif、ffprobe 和 ONNX 依赖限制。见 backend.log。 |
| `python -B -m pytest -q tests/test_shiguang_handoff.py` | 另跑 26 项通过，含 Windows 目录联接、越界、设备路径、伪装、嵌套、超限、缺失和检查后变更。见 handoff-final.log。 |
| 在引擎目录执行 `go test -v -mod=vendor -count=1 -buildvcs=false ./...` | 119 通过，公共元数据在线测试 1 项跳过。设置 TEST_BROWSER、TEST_MEDIA 和独立 HANDOFF_TEST_DIR。涵盖 Edge 样例、选择偏好、批次暂停、断点、重试、历史、校验补齐以及 FFmpeg。见 go-quit.log。 |
| `node --test --test-reporter=spec (Get-ChildItem tests/test_*.mjs).FullName` | 63 通过。首轮旧测试漏载新函数，补齐后全过。 |
| `ctest --test-dir $w/cmake -C Release --output-on-failure` | 30/30，见 ctest-delivery.log。 |
| 构建 tests/visual 后，QT_SCALE_FACTOR=1 和 1.5 运行 OmnoraVisualLabTests.exe | 100% 与 150% 各 407 通过，壁纸重启通过。首轮新测试在焦点就绪前发键，改为等待实际焦点。最终提示文字调整后两档又各跑网络媒体 8 项，含窄窗口、主题、键盘及异常状态。另跑交接对话框两档各 7 项，覆盖取消后迟到回调、普通 JSON 和二次核验拒绝。 |
| 实际 Windows 进程 | 空环境缺浏览器返回 12，已有实例标记返回 10，释放后回到 12。首次浏览器直接关窗后进程未及时退出，增加「退出」并等待本机确认。复测连续两轮认证、退出、重开及重复点击拦截。 |
| 交接及后续处理 | 真实 Go 导出本地生成的 MP4、MP3、WebP、Markdown、JSON。清单放在中文和空格路径。Qt 预览取消、确认追加、维持原输入顺序与重复去重通过。随包环境另验证 10 种类型。对交接的 MP4 手动用万象 CLI 运行 video.convert、audio.convert、video.compress，MKV、WAV 和 MP4 经内置 FFmpeg 完整解码。 |

```powershell
cmake -S . -B "$w/cmake" -G "Visual Studio 17 2022" -A x64 "-DCMAKE_PREFIX_PATH=$($cfg.Qt)" -DOMNORA_BUILD_TESTS:BOOL=ON -DOMNORA_LAUNCHER_DIR:STRING=build/Omnora-3.1.3-SG208
cmake --build "$w/cmake" --config Release --parallel 6
& "$($cfg.PowerShell)" -NoProfile -File scripts/package-windows.ps1 -BuildDirectory "$w/cmake" -Python "$d/venv/Scripts/python.exe" -LocalNative -QtPrefix "$($cfg.Qt)" -EngineBundleDirectory "$d/assets/engines" -OutputDirectory build/Omnora-3.1.3-SG208-Full
```

## 尚未验证和边界

未使用私人账号或平台素材，未验证两平台真实登录、在线搜索与下载、在线中断恢复、平台风控、各浏览器逐一实机采集。未手动拖放或操作系统文件夹选择器，清单验收经程序自检传入明确的样本路径。未模拟实际系统崩溃或覆盖注册安装升级。Windows 部分测试日志有剪贴板占用提示，未验证跨应用复制。隔离 Edge 配置目录在部分轮次未被 Qt 自动移除，位于本轮测试目录，不影响日常配置。本地测试完成后，项目维护者已确认四个模块可随万象按 MIT 许可公开源码和分发安装包。

## 安装、入口和回退

完整安装包采用 `--quiet --side-by-side --directory` 安装到独立目录，安装前后用户卸载登记一致。检查了用户和公共桌面、开始菜单、任务栏固定入口及常用安装目录，未发现另外的万象快捷方式或注册安装。保留用户的偏好、历史和工作文件，使用独立测试配置。正式桌面快捷方式未创建或改写。

安装后执行 `--verify-install`、`--verify-shiguang`、`--verify-workspaces`、`--verify-help`、`--verify-network-media`、`--verify-queue`、`--verify-review-workflow` 均返回 0。关于页标签为「万象 · Omnora 3.1.3」。飞渡、掠影、摘星各实际打开与退出两轮。帮助中心验证 184 篇工具说明、42 篇页面指南、366 个可见参数。安装版 CLI 的 `check-bundled-engines` 验证了 FFmpeg、中文 OCR、Word 转 PDF 和 Whisper 一秒静音推理，未评估语音识别准确率。

从根启动器复跑安装和拾光自检均返回 0。通过父进程和就绪标记核对了实际子进程及其哈希，万象主程序文件时间为 2026-12-28 21:37:30，拾光为 21:37:06。见 `.dev/sg208/verify.log`、`installed-install.err` 和 `installed-shiguang.err`。首轮超时记录保留，最终结果以 installed 和 daily 两组为准。

| 运行文件或产物 | SHA-256 |
| --- | --- |
| `Omnora.exe` | `7839127b2e517cd035d1de7bc77a14f1ecd78013a539f29954d658621aa0f1f4` |
| `build/Omnora-3.1.3-SG208/Omnora.exe` | `811544c9b21f2fc48fc501a944d102d7f3913a100c9be46bdfff9b7c9751898c` |
| `build/Omnora-3.1.3-SG208/OmnoraNetworkMedia.exe` | `ac611353b8d3d9e479829780dd4230c33f78601df6bd2f898e51934b4c932890` |
| `build/Omnora-3.1.3-SG208-Full/Omnora-3.1.3-Windows-x64-Full-Setup.exe` | `3262930c4e8ed9c6ede34b5e12bdb90a5691b2dcc380581c2a75efa4bbcb922c` |
| `build/Omnora-3.1.3-SG208/modules/Feidu.exe` | `6185aaf82f6320ba396d85b46ea665e493ffb07de3fb14fe97292bc8e5e3ca1b` |
| `build/Omnora-3.1.3-SG208/modules/Lueying.exe` | `92d54d32a84a0606292c1c87b405d10cefca19845d28c5a0b843f909cab87c21` |
| `build/Omnora-3.1.3-SG208/modules/Zhaixing.exe` | `8dc7e67f3f16f18031bc0fef37480c34e392a843ce2c0841428399ef121fc918` |

需回退时先在各窗口保存工作，正常退出，再直接启动 `build/Omnora-3.1.3-Modules/Omnora.exe`。该版本已通过安装自检。旧根启动器在 `.dev/sg208/before/Omnora.exe`，原 SHA-256 为 `bcf72a7773992199089454ee9d3a8eabe54fa03ec06e6e7d60c817d08de8eed6`。原拾光引擎源码在 `.dev/sg208/before/engines/shiguang/`。备份目录供逐项核对，不要整目录回写。
