# 3.1.6 本地依赖与构建核验

检查日期为本机 2027-01-01。没有将源码、安装包、个人文件或账号交给外部扫描服务。依赖版本声明及实际构建分别核对。正式发布仍需审查分发义务和签名。

## Python

对照 [PyPI 固定版本接口](https://docs.pypi.org/api/json/#get-a-release)，逐个读取 [Windows 锁文件](../../packaging/windows/runtime-requirements.txt) 中 23 个版本的公告，剔除已撤回项。计数反映公告条目，不代表应用中可以触发的漏洞数。更新仅用于项目独立依赖目录。三个新轮子均从 PyPI 官方文件域获取并核对元数据中的 SHA-256，保留原有 cffi 2.1.1。

| 组件 | 原版本 | 原公告数 | 最终版本 | 复查公告数 |
|---|---|---:|---|---:|
| Pillow | 12.3.0 | 59 | 13.0.0 | 1 |
| pypdf | 5.9.0 | 116 | 7.4.2 | 0 |
| cryptography | 47.0.0 | 7 | 51.0.1 | 0 |

Pillow 的 [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) 涉及 ImageMath。查询时未列修复版。项目 worker 源码未发现直接调用，间接调用仍需复核。没有忽略该公告。

| Windows 轮子 | SHA-256 |
|---|---|
| pypdf-7.4.2-py3-none-any.whl | `50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7` |
| pillow-13.0.0-cp313-cp313-win_amd64.whl | `9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42` |
| cryptography-51.0.1-cp311-abi3-win_amd64.whl | `4cff43c6fde29acf0466adca952a9be5832e08fc4486d2e2bc500578b15c4854` |

升级初测中，两项 PDF 压缩测试暴露已删除参数。改用默认去重策略和明确保留独立批注的新版接口，并兼容旧开发环境。91 项专项复测通过。全量回归中的 170 条弃用警告来自测试样本的书签 API。改用具名参数后，关联的十份测试文件按弃用即失败复测 192 项通过。组装时发现 Python 包版本与锁文件不符会停止。

## Go 与原生组件

使用 Go 1.27.5、govulncheck 1.11.0、[Go 官方漏洞库](https://vuln.go.dev/) 的 2026-12-16 21:59:06 UTC 快照。按二进制模式检查拾光、飞渡、掠影、摘星。首次摘星得到 19 条记录。通过官方模块代理和校验和数据库升级 x/net 0.48.0 到 0.64.0、x/text 0.32.0 到 0.44.0，同步 go.mod、go.sum 与 vendor。最低 Go 版本改为 1.26.0，与拾光一致。

`go mod verify` 通过，工作窗口四个包的 vendor 回归通过。按更新后的模块重新构建并复查，所用数据库未报告新二进制命中。此结论受数据库时间及二进制识别能力限制。中间包曾包含更新前的模块，SBOM 的源码一致性门禁拒绝了该包。实际交付以[最终记录](LOCAL-3.1.6.md)为准。

在拾光浏览器回收修复和 C++ 重编后，再次对 Release 目录四个 Go 二进制运行 `govulncheck -mode=binary`。四项返回 0，未报告匹配，数据库时间保持不变。见 `vuln4-version.log` 和 `scan4-*.log`。新版安装时另有 `parser-stdlib.zip` 与 `parser-pypdf.zip`，由同版本解释器在构建期生成。归档来自随包源码，供隔离进程导入，未引入第三方组件。SBOM 记录归档自身摘要。

扩展原有 CycloneDX 1.6 输出，保留 Python 包、文件、Go 构建信息和 PE 导入边，同时比对嵌入 JavaScript 文件及其许可证。原生安装包按文件摘要和安装清单核对，单独验证由存根派生的卸载器和旁装标记。导入表不能覆盖所有动态加载路径。Qt、FFmpeg、Tesseract、Whisper、LibreOffice 的文件清单及许可证随包，尚未完成这些组件的全量 CVE 匹配和逐项分发法律审查。

## 构建来源

4 份本地工作流中 36 处 Action 引用固定为完整提交。匿名比对上游版本引用与提交，Qt 使用上游 v4 分支对应提交，其余按标签解析。默认只读，发布作业单独申请写权限。本轮没有触发远程工作流。没有验证跨主机可复现构建或生成受正式发布身份签名的来源证明。

复验数据在项目的 `.dev/p316` 下，包括 `pypi-scan.json`、`pypi-after.json`、`scan-*.log`、`updated-*.log`、`goup.log`、`gotest2.log` 和 `ctest3.log`。这些文件是本地记录，未经正式签名。

本地另存 `build/Omnora-3.1.6-delivery/Omnora-3.1.6-local.provenance.json`，记录安装器和 SBOM 摘要、编译环境、依赖锁文件及脚本摘要。用 `.dev/p316/verify_delivery.py --check` 可比对源码工作区、MSVC Release 目录与旁装结果。只对本次版本和路径有效，缺少 Git 身份及独立签发方，不能代替签名。

## 安装包中的敏感信息模式

运行 `python -B tests/check_privacy_scanner.py` 验证跨块匹配和合成样本，随后运行 `python -B scripts/check_package_privacy.py <安装包>`。前一包 22649 个 ZIP 成员，本轮 22651 个，均有 6 处命中，原始扫描返回 1。复核没有修改扫描规则，未输出任何密钥内容。确认两次对应文件逐字节一致。外层匹配不递归覆盖归档，另对两个解释器档案的 594 份代码执行受信源码比对。独立重编时 csv.pyc 的序列化字节有差异，所有代码对象与各自源文件重新编译的代码对象相等。

| 命中位置 | 复核依据 | 处置 |
|---|---|---|
| 20368、20423、20424、20425、20432 | Cryptodome/SelfTest 下五份上游测试文件的 SHA-256 均与已安装 pycryptodomex 的 RECORD 一致 | 上游公开测试材料，保留原始命中。这些文件不属于万象的更新签发身份 |
| 21876 | PIL/ImageFont.py 与已校验的 Pillow 13.0.0 轮子相同，匹配点在 load_default 内的字体数据中 | 访问密钥模式误报 |

扫描限于若干敏感文件名、私钥及凭据文本格式，不覆盖任意混淆、二次封装、运行期凭据或所有授权信息。后续可以评估第三方自测资源是否需要随包，并保留上游许可和必要的验证能力。
