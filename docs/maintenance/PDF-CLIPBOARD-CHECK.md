# PDF 摘录：把复制、读回和会话分开验证

本页保留 3.1.0 发行后候选 R4 的自检设计。3.1.1 的实测范围见[发布验收](RELEASE-3.1.1.md)，跨应用粘贴仍需人工复验。 [原 Windows 验收](RELEASE-3.0.6.md)的两次本机失败仍保留；没有证据表明用户在正常桌面复制必然失败，也不能用安装包流水线或云端离屏结果覆盖本机记录。

## 改了什么

Qt 6.8.3 的 [Windows 剪贴板实现](https://github.com/qt/qtbase/blob/v6.8.3/src/plugins/platforms/windows/qwindowsclipboard.cpp#L71-L88) 在 OLE **读取**失败后输出 `Unable to obtain clipboard`；[写入](https://github.com/qt/qtbase/blob/v6.8.3/src/plugins/platforms/windows/qwindowsclipboard.cpp#L248-L287)另有处理，已对部分占用做有限重试。这条日志不足以断定 PDF 文本提取失败，亦不足以判定 Windows 桌面被锁。

之前的复制函数无返回值，超长文字被拒或系统没有接收时仍会提示“已复制”。现在只在本次提交的 MIME 对象仍有效、确为剪贴板当前对象且内容一致时反馈成功。拒绝空内容、内含 NUL 或超过 500,000 个 UTF-16 码元的请求。失败时不读取其他提供方的文字，不清空、不延迟重写剪贴板。PDF 全页、选区、搜索上下文、命中页码及识别文字预览均使用同一返回结果。

## 选区与普通自检

在 PDF 的「页面文字」里，选择部分文字后按钮显示「复制选区和页码」，没有选区时显示「复制本页和页码」。选中文字后点击按钮（或键盘移至按钮按空格）不会因焦点转移顺带复制整页。选区支持多行；即使是一段字面 HTML，也按纯文本处理。翻页、重新读取、换文档后不要复用旧选区。引文只附文件名和物理页码，不附父目录。长页没有选区时会附截断提示。

普通交互桌面运行 `--verify-ui`（查看器查找摘要）或 `--verify-runtime`（PDF 整页、选区、命中上下文、命中页码）时，以上剪贴板检查默认输出 `SKIP clipboard`，不获取原剪贴板，也不通过「先读文本、事后写回」假装还原图片、HTML、文件列表等格式；其他界面和文件断言继续执行。Qt `offscreen` 在**进程内的虚拟剪贴板**执行原内容断言，不能证明系统跨应用交付。

只有**专用的、可丢弃剪贴板内容的原生测试桌面**才应显式设置 `OMNORA_VERIFY_EXCERPT_CLIPBOARD=1`。此时原有的写入失败、读回不符仍会导致测试失败（日志不记录引文正文），不会尝试保存或恢复旧内容。一次性托管 Windows 验收步骤显式设置此项以保留原断言；不把普通工作站自动视为测试桌面。此开关不启动测试，也不替代专门验证图片/文本粘贴的独立开关。

## 验收

1. 默认 CTest：启用 `-DOMNORA_BUILD_TESTS=ON` 后运行 `ctest --test-dir <构建目录> -C Release -R verify_clipboard_text --output-on-failure`。覆盖空后端、超长、NUL、失效对象、不同 MIME 提供方、内容不符、桌面门禁；不访问系统剪贴板。另可运行 `node --test tests/test_pdf_match_page_actions.mjs` 和 `python -m pytest -q tests/test_pdf_page_text.py`（`PYTHONPATH=worker`）。Qt Quick 测试 `PdfQuoteSelection` 覆盖真实鼠标拖选/点击、键盘扩选/空格、错误反馈、换页和换文档；该项使用记录入参的测试后端。
2. **以下会替换剪贴板，只能在专用、已登录且解锁的 Windows 测试桌面执行。** 在测试用 PowerShell 会话设置 `$env:QT_FORCE_STDERR_LOGGING='1'; $env:OMNORA_VERIFY_EXCERPT_CLIPBOARD='1'`，运行安装版 `Omnora.exe --verify-ui` 和 `Omnora.exe --verify-runtime`，分别留存退出码和日志。查找 `PASS clipboard` 的 `viewer-search-summary`、`full-page`、`selected-text`、`search-context`、`matched-pages`；`SKIP` 不算通过。Windows 诊断中的窗口站/桌面 `unknown` 表示查询不成功，不推断原因。这些通过仍是**同进程**检查。
3. 单独验证跨进程：准备好 Qt 运行库，在同一个专用桌面运行测试构建产物 `verify_clipboard_text.exe --system`。父进程写入随机编号和中文引文，独立子进程逐字核验。0 为通过；10 为离屏环境不可验，14 为写入未确认，15 为子进程或读回失败。该辅助程序不随安装包交付，不在普通 CTest 中自动调用。
4. 用非敏感、有文字层的真实 PDF 人工复验：选中跨两行的中间一段，点击「复制选区和页码」后粘贴到记事本，核对段前段后均未被带出；取消选择再用「复制本页和页码」核对全文。复核中文、换行、文件名和页码，且不出现上级目录。可在专用桌面再验证查看器摘要/复习清单预览与粘贴结果相同。分别记录安装版本、系统输入法、缩放、退出码和首个失败阶段；窗口站受限、无可用系统后端与内容错误要分别记录。
5. 云端 Linux 的虚拟剪贴板、Qt 控件事件、合成 MIME 单元测试都不能替代第 2–4 项。R4 云端会话中私有 Xvfb 因本地 UNIX socket 不可用而未能启动，未取得 Linux 原生跨进程粘贴证据；也不改变原 Windows 未通过/待复验记录。
