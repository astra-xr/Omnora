# 四个独立模块与本地通信核验

本地 3.1.6 开发记录，未公开发布。覆盖 Go 服务、部分前端调用约定和测试夹具。未连接真实平台、手机或麦克风，未录制屏幕。以下结论不代表其余接口均已核验。

## 已确认与修复

| 位置 | 影响与处理 | 复验 |
| --- | --- | --- |
| engines/workspaces/host/api.go、host.go、三个 launcher.go、Zhaixing/archive.go | 中。仅解首个 JSON 值会漏掉尾随内容与超限尾部。共用完整读取、重复来源及凭据头检查，浏览器提供 Fetch Metadata 时仅允许同源。增加三分钟请求读取时限，退出关闭活跃连接。原生客户端可以省略 Origin，仍需通过各自鉴权。 | TestAPIBoundary、TestSession |
| engines/shiguang/main.go | 中。拒绝重复 Origin、会话和内容类型头、空会话、第二个 JSON 值，保留原有 Host 和精确 Origin 校验。 | TestSessionEnvelope |
| engines/shiguang/output.go | 中。硬链接不可用时原有 M4A 直出回退到有损转码。验证音轨后保留硬链接快路径，失败时从同一打开的文件分块排他复制、响应取消并同步写盘。 | TestDirectAudio、TestAudioStagingCollisionAndCancel、TestConversion |
| engines/workspaces/Feidu/transfer.go、launcher.go | 中。待确认配对码独立限制为两分钟，六次新发码每分钟，五次错误确认作废。轮询不延长时限。检查设备标识并拒绝下载表单中的歧义凭据，停止时撤销状态。 | TestPairLife、TestTransfer、原续传及过期组 |
| engines/workspaces/Lueying/record.go、capture.go | 高。每段写入和播放对照新建文件身份、大小和已打开句柄。结束、空文件清理及重复完成也检查身份，拒绝同大小替换。PNG 在像素解码前检查单边 16384、总像素 3200 万，保留请求体 40 MiB 上限。 | TestRecordPieces、TestOCRBudget |
| engines/workspaces/Zhaixing/fetch.go | 中。补充保留地址段和 IPv6 区域标识检查，字面地址及重定向先校验，沿用解析后按允许的数值地址直连且不使用环境代理。重定向清除 Referer，连接失败不回传含查询参数的 URL，转码后超 12 MiB 报错。 | TestRedirectPolicy、既有解析与工作簿组 |

## 本机回归

使用仓库的 .dev/sg110/go/bin/go.exe，GOTOOLCHAIN=local、GOPROXY=off，依赖使用 vendor。分别在 engines/workspaces 和 engines/shiguang 运行以下命令。

    go test -v -mod=vendor -count=1 -timeout=180s ./...

FFmpeg 使用 build/Omnora-3.1.5-dev/engines/ffmpeg 的本地引擎，仅为测试进程设置 PATH。用仓库 testdata/v.mp4 与 testdata/a.mp4 复用流生成 .dev/p316/module-av.mp4，作为 TEST_MEDIA。测试日志在 .dev/p316/workspaces-316-final.log 和 .dev/p316/shiguang-316-final.log。

工作区及公共服务 25 项通过。拾光及其子包 95 项通过、3 项跳过。跳过 TestPublicMetadata、TestBrowserFixture、TestOmnoraMediaExport。新增 6 个 Go 测试，扩展 1 个现有测试。首次缺 FFmpeg，补上后 TestDirectAudio 显示字节变化，本机最小文件试验确认硬链接被拒绝，修复后通过。中途 TestSession 还发现空 Origin 的兼容性回归，修正后原有断言通过。

### 安装版与补充测试

在最终旁装目录运行 `tests/check_local_modules.py`。飞渡、掠影和摘星拒绝空令牌、旧令牌和错误来源，正确会话的 ping 与退出请求成功，退出后原端口不再接受连接。桌面 `--verify-workspaces` 对三个工作窗口各完成两轮认证启动与退出。拾光的 `--verify-network-media` 离线交接通过。

飞渡的 `TestTransfer` 增加叶证书指纹不符时在 HTTP 之前拒绝、已配对设备使用错误会话被拒和首块之后关闭空闲连接再续传。指纹校验在受控回环测试客户端执行。工作区再跑 25 项普通测试和 1 个模糊测试的六个种子，均通过。另在 engines/workspaces 执行 `go test -mod=vendor -parallel 1 -run '^$' -fuzz '^FuzzDecodeJSON$' -fuzztime=20s ./host`，记录 3555 次执行，未出现断言失败。覆盖单值 JSON 和限长边界。日志为 feidu-rest.log 及 fuzz-ipc.log。

拾光首次 `--verify-shiguang` 在第二轮返回 23。单测重跑返回 0，两轮应用级开关正常，均出现临时目录占用提示。验证进程已退出但 Edge 仍有无窗口后台进程。按启动时间、路径、父子关系和本次临时配置核对后，仅回收了两次测试对应的实例。原始记录为 last-shiguang.stderr 及 retest-shiguang.stderr。

新增 `tests/check_browser_lifecycle.py` 作为自检外层的 Windows x64 测试工具。使用独立浏览器目录，先将子进程加入新建的匿名 Job，成功后才启动自检。第一次在 Job 已清空时遇到 Windows 缓存文件仍被占用。补充有界等待与测试目录身份核对，复测见 `browser-job2.log`。主程序返回 0，宽限期结束后 Job 还有 9 个进程，测试工具只回收本次 Job，确认归零并清理测试目录，返回 2。该工具是回归检测，不能保证日常会话自动清理。先前中断的临时目录不做批量删除。

### 后续修复

拾光 Windows 自检使用 `engines/shiguang/probe_windows.go`。每次创建专用浏览器配置，启动时通过 Windows 进程属性把浏览器绑定到独立 Job。创建失败停止启动，异常退出依赖句柄关闭回收，正常退出主动回收并核对活动进程数。只处理桌面验证进程提供的专用目录与进程树，不改变正常用户会话。未获得保护的普通浏览器窗口不纳入这个 Job。

拾光新增 3 个进程生命周期测试，覆盖首进程先退、子进程残留等场景。更新后模块回归为 98 通过、3 跳过。四个独立程序和公共服务的普通 Go 测试合计 123 通过、3 跳过。真实浏览器结果单列在[本机记录](LOCAL-3.1.6.md)。

本轮新包的 `browser4.log` 显示两轮认证均通过，等待结束时残留为 0，专用临时目录已清理。外层测试启动器返回 0，未触发额外强制回收。飞渡、掠影、摘星的窗口重开及回环接口复测通过。

## 仍需验证

- 飞渡仅使用回环 TLS 客户端等自动测试，指纹比对不等同于真实手机浏览器强制固定证书。待补真实断网重连及高并发限流验收。
- 掠影使用合成分块和 PNG，未测真实录制、系统权限、长时间音画同步和崩溃恢复。路径复核与最终改名、删除仍有时间窗口，同一文件原位等长篡改不能仅靠身份与长度发现。
- 摘星检查了既有 CSV 公式前缀保护和归档 HTML 的转义及 CSP，未覆盖所有活动内容与 DNS 变化组合。拾光真实登录、临时浏览器目录异常清理与所有交接清单未完成端到端复核。
- 本次没有为上述独立 Go 模块新增 OS 沙箱。主程序 C++ 进程身份、非 HTTP 管道和完整前端自动化需另行验收。
