# 3.1.6 本地更新安全专项

本地候选构建未配置正式公钥和证书，保留手动检查、校验摘要和打开下载文件夹。界面在下载完成后区分仅核验 SHA-256 与已验证 Ed25519 清单。不会自动执行安装包。未推送、未提交密钥、未访问真实签发服务。

## 修复记录

| 位置 | 原有缺口 | 本轮措施 |
| --- | --- | --- |
| worker/formabox/update_signature.py、update_check.py、update_release.py | 只支持单一公钥，移除配置后容易回到仅摘要模式 | 固定构建策略、限时接受上一把公钥、优先吊销、拒绝不完整策略，沿用 v1 清单与 90 天有效期 |
| desktop/appupdate.cpp | 只保存最高版本，无法识别同版本改包和签发时间倒退 | 下载或复用完成且取得版本锁后保存版本、摘要、签发及核验时间。检查、下载前、接收后和打开目录前均检查既有记录，拒绝签名降级、同版本不同摘要、签发时间倒退、系统时间早于核验时间。相同签名的未过期缓存仍可复验 |
| worker/formabox/update_download.py | 改名后没有核对最终文件，缓存最后一次验签期间可能变化 | 正式文件名下核对文件身份和完整 SHA-256，末次核对父目录、文件快照、网络来源标记、过期、时钟回拨、取消及超时。只尝试清理本次发布且身份仍匹配的单链接文件，旧缓存不改写。网络来源标记使用扩展路径 |
| worker/formabox/update_authenticode.py | 缺少可选的 Windows 签名身份门禁 | 固定证书后调用系统目录内的 Windows PowerShell 核对 Authenticode 信任状态、签名类型、时间戳证书和签名叶证书 SHA-256。签发清单、下载交付和缓存复用均经过这一门禁 |

## 维护者接入

1. 在受审查构建内设置 update_signature.py 的 REQUIRE_SIGNATURE 为 True，PINNED_KEY_HEX 为 32 字节 Ed25519 公钥的小写十六进制，PUBLISHER_CERT_SHA256 为签名证书 DER 的小写 SHA-256。配置缺失或冲突时停止内置下载。签名门禁不从网络、环境变量或用户设置取密钥。
2. 轮换时通过受现有密钥保护的过渡构建预置新主钥。PREVIOUS_KEYS 是由旧公钥、允许签发起始 UTC 秒、停用 UTC 秒组成的三元组序列。旧钥仅在窗口内接受，到期立即失效。REVOKED_KEYS 是禁止接受的公钥元组，主钥被吊销后必须重新配置。吊销经审查构建分发，不能远程撤回未更新客户端的信任。
3. 使用 scripts/sign_update_installer.ps1 指定 Installer、独立 OutputDirectory、可信 SDK SignTool、现有当前用户证书 CertificateThumbprint、PublisherCertificateSHA256 和获准的 HTTPS TimestampServer。脚本签临时副本，核对证书和时间戳，通过后排他改名。失败保留临时副本供维护者核查。脚本需要授权联网请求时间戳，本轮只解析语法。
4. 再调用 scripts/sign_update_manifest.py，使用匹配固定公钥的加密 PEM 和标准输入密码。先签安装包再算摘要。不得将测试密钥或签名用于发布。

## 适用边界

本机 QSettings 连续性记录防范更新源回退，不防同一用户删除记录或替换应用。时钟检查依赖本机时间，没有外部可信时钟。Windows 验证使用系统信任策略和时间戳证书存在性检查，真实证书链、吊销联网、正式时间戳和轮换上线均待外部条件验证。发布后增加一次顺序读以验证最终安装包。手动打开文件夹后文件仍可能被修改，程序不会代表用户执行该文件。

## 本地回归

- 使用项目 Python 执行 `python -B -m pytest tests/test_update_signature.py tests/test_update_download.py tests/test_update_check.py -q -p no:cacheprovider --tb=short -rs`，最终 168 通过、0 失败、5 因沙箱内链接创建不可用跳过。首轮发现 27 个长路径来源标记错误，修复后 2 个测试操作标记仍未使用扩展路径，一并修正后重跑。
- 新增 8 项 Python 用例，涵盖临时测试密钥轮换和吊销、缺失主钥、时钟异常、改名瞬间替换或取消或过期、模拟固定证书门禁及本机 Windows 拒绝无签名文件。新增桌面模拟响应场景仅验证状态连续性，实际 Ed25519 验证在 Python 专项中执行。桌面结果参见整合 CTest。
- 使用 PowerShell Language.Parser 检查签发脚本，语法通过。未运行生产签发。
