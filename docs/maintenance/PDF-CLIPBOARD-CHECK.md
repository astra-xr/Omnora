# PDF 摘录：把复制、读回和会话分开验证

**3.0.6 后续补丁，未发布。** [原 Windows 验收](RELEASE-3.0.6.md)的两次本机失败仍保留；没有证据表明用户在正常桌面复制必然失败，也不能用安装包流水线或云端离屏结果覆盖本机记录。

## 改了什么

Qt 6.8.3 的 [Windows 剪贴板实现](https://github.com/qt/qtbase/blob/v6.8.3/src/plugins/platforms/windows/qwindowsclipboard.cpp#L71-L88) 在 OLE **读取**失败后输出 `Unable to obtain clipboard`；[写入](https://github.com/qt/qtbase/blob/v6.8.3/src/plugins/platforms/windows/qwindowsclipboard.cpp#L248-L287)另有处理，已对部分占用做有限重试。这条日志不足以断定 PDF 文本提取失败，亦不足以判定 Windows 桌面被锁。

之前的复制函数无返回值，超长文字被拒或系统没有接收时仍会提示“已复制”。现在只在本次提交的 MIME 对象仍有效、确为剪贴板当前对象且内容一致时反馈成功。拒绝空内容、内含 NUL 或超过 500,000 个 UTF-16 码元的请求。失败时不读取其他提供方的文字，不清空、不延迟重写剪贴板。PDF 全页、选区、搜索上下文、命中页码及识别文字预览均使用同一返回结果。

`--verify-runtime` 仍点击实际 QML 操作，并对每次复制读取一次 Qt 剪贴板。逐项核验摘录、出处、隐私、页码和禁止复制空页；写入未确认、读回为空、内容不符都失败，日志只记录阶段。Windows 环境额外记录窗口站是否可见及当前线程桌面是否接收输入；`unknown` 表示查询不成功，不推断原因。**同一进程的读回不等于跨进程粘贴成功。**

## 验收

1. 常规自动化：启用 `-DOMNORA_BUILD_TESTS=ON`，构建后运行 `ctest --test-dir <构建目录> -C Release -R verify_clipboard_text --output-on-failure`。此项只在内存中检查无后端、拒绝超长和 NUL、相同旧值、对象失效、内容不符等边界，不访问系统剪贴板。另运行 `node --test tests/test_pdf_match_page_actions.mjs` 及 `python -m pytest -q tests/test_pdf_page_text.py`（设置 `PYTHONPATH=worker`）。
2. **下列操作会替换剪贴板内容。** 在专用、已登录并解锁的 Windows 交互式测试桌面中，准备好 Qt 运行库，显式运行构建产物 `verify_clipboard_text.exe --system`。父进程写入随机编号和中文引文，独立子进程读取并逐字核验。返回 0 才是跨进程通过；10 表示离屏环境不可验，14 为写入未确认，15 为子进程或读回失败。此项不安装、不在普通 CTest 自动运行。
3. 在同一测试桌面设置 `QT_FORCE_STDERR_LOGGING=1`，运行 `Omnora.exe --verify-runtime` 并留存退出码和诊断。检查 `full-page`、`selected-text`、`search-context`、`matched-pages` 四处。用不含私密内容的可选文字 PDF，在阅读器中点“复制带页码摘录”，分别整页及选择部分文字，粘贴到记事本；核对正文、文件名和页码，不应含上级目录。
4. 在原来失败的受限环境另跑并单独记录：记录平台、窗口站、桌面状态、首个失败阶段、Qt/OLE 错误和退出码；有失效时恢复到正常桌面手动重试。即使环境受限也不得跳过断言。对交互桌面、受限环境、安装态和自动化分别给结论。
