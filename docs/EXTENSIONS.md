# 万象声明式插件 API 1

本地插件可以把受支持的内置工具组成一个新工作流。开发者只需编写 UTF-8 JSON 清单。万象在任务进程中执行每一步，沿用已有的输入校验、超时、取消和产物提交。

## 安装和运行

1. 从左侧进入「本地插件」，点「安装插件」并选择 [清理文本并生成统计](../examples/extensions/text-audit.omnora-plugin.json)。
2. 查看清单显示的作者、版本、权限和工具步骤，确认后点「启用」。新安装的插件默认禁用。
3. 回到工作台选择 UTF-8 文本和输出目录，再在插件页点「运行」。任务中心会显示插件名称和版本，可以打开统计报告。
4. 「禁用」会禁止提交新的插件任务，「卸载」会删除安装记录。已提交的工作流使用提交时的步骤快照，历史和产物仍可查看。

## 编写自己的插件

- 将文件保存为 `名称.omnora-plugin.json`，最大 64 KiB。可以从示例复制结构。
- `api` 必须是整数 `1`。`id` 由 2–4 个点分隔的小写段组成，每段以字母开头，最长 24 字符，后续允许小写字母、数字或连字符。建议使用自己的命名空间。`version` 使用三段数字，例如 `1.0.0`。
- 写明 `name`、`description`、`author` 和 `license`。`permissions` 填写 `["input.read", "output.write"]`，分别对应读取工作台所选文件、在所选目录生成产物。
- `steps` 包含 1–8 个有序步骤。每步填写 `tool` 和 `params`，后一步接收前一步的产物。工具要求的输入格式仍然适用。

| 工具 ID | 开放参数 |
| --- | --- |
| `text.clean` | 可选布尔值 `dedup` 和 `blank`，默认均为 `true` |
| `text.stats` | `{}` |
| `file.hash` | 可选 `algorithm`，支持 `sha256`（默认）和 `sha512` |
| `file.identify` | `{}` |

安装时检查 API、权限、参数和编号。打开插件窗口和提交前都会从本机重新读入并校验安装记录。更换同编号版本时先卸载旧清单，再安装和启用新清单。

当前应用运行时解释声明式清单。作者和许可证来自清单声明，界面展示的作者信息未经签名验证。[权限边界](SECURITY.md)

## Windows 可执行插件协议原型

`OmnoraExtensionIsolation.exe --verify` 使用同目录的 `OmnoraExtensionProbe.exe` 执行原生隔离和协议自检。签名包通过 `omnora-cli.exe native-plugin` 安装和运行，共用同一套进程隔离和协议检查。

原生传输协议的版本独立于声明式清单 API。头部为 16 字节，四个字段均按 32 位小端无符号整数编码。长度按字节计算，头部后紧接一段数据。

| 方向 | 第 0–3 字节 | 第 4–7 字节 | 第 8–11 字节 | 第 12–15 字节 | 随后的数据 |
| --- | --- | --- | --- | --- | --- |
| 标准输入 | ASCII `OMXQ` | API `1` | 输入长度 | 单次产物配额 | 请求数据 |
| 标准输出 | ASCII `OMXR` | API `1` | 产物长度 | 保留字段 `0` | 单个产物 |

输入上限和宿主允许的产物配额上限均为 1 MiB，探针任务实际给定 4 KiB 产物配额。探针请求的数据为内部测试夹具。产物必须有内容且精确符合声明长度。宿主在只接收一帧、子进程成功退出并核对产物内容后，将产物写入私有暂存文件，再同目录提交到宿主指定的名称。协议中没有产物路径字段。目标已存在时保留原文件。超时、子进程失败或协议不符时回收测试工作目录。[安全边界](SECURITY.md)

## Windows 签名插件包准入

用发行方通过独立可信渠道提供的 **PEM Ed25519 公钥**校验本地包。结果包含已验证的插件编号、版本和协议，以及包文件、程序、签名公钥的 SHA-256。公钥指纹按 32 字节原始公钥计算。命令返回 0 时表示本次读取的包通过校验，返回 1 时包含具体错误。

```powershell
.\dist\omnora-cli.exe verify-native-plugin .\demo.omnora-native.zip --trusted-key .\publisher.pem
```

包是单卷、无注释的 `.omnora-native.zip`。根目录恰好包含 `manifest.json`、`signature.ed25519` 和 `plugin.exe`。使用 ZIP Stored，三个成员均为普通文件条目，省略扩展字段。`plugin.exe` 是最多 16 MiB 的 Windows x64 PE32+ 程序，清单最多 64 KiB。清单字段如下，生成时将摘要占位值换成 `plugin.exe` 的小写十六进制 SHA-256。

```json
{
  "format": "omnora-native-1",
  "id": "example.demo",
  "version": "1.0.0",
  "platform": "windows-x64",
  "protocol": 1,
  "permissions": ["input.read", "output.write"],
  "executable_sha256": "程序文件的 SHA-256"
}
```

用 Ed25519 对 `b'Omnora native plugin manifest v1\0'` 与清单原始 UTF-8 字节的拼接结果签名。将 64 字节原始签名保存为 `signature.ed25519`。签名后保留清单的空白和换行。公钥独立分发。准入校验时先验证签名，再读取清单的协议和权限，最后校验程序摘要及 PE 文件头。

## 安装与运行签名插件

桌面在「设置 → 隐私与安全 → 本地插件 → 签名插件」点「安装签名包」，依次选择包和通过可信渠道另行取得的公钥。校验完成后会显示插件编号、版本和公钥指纹。输入已核对的发行方指纹以确认安装。若包在审核后变化，应重新校验。

在工作台选好一个输入文件与输出目录后，打开已启用的插件，填写产物文件名并点「运行」。任务中心可取消任务、查看执行记录和已提交产物。取消或失败后没有新产物。

在 Windows x64 核对发行方指纹后，将已确认的 64 位小写十六进制指纹赋给 `$fingerprint`。安装保存包快照和公钥，插件默认禁用。最多安装 16 个。同一编号的后续版本从更新入口处理。CLI 返回插件编号、版本和状态。[Windows 独立示例](../examples/extensions/native-uppercase.cpp)

```powershell
$omnora = '.\dist\omnora-cli.exe'
& $omnora native-plugin install .\demo.omnora-native.zip --trusted-key .\publisher.pem --confirm-signer $fingerprint
& $omnora native-plugin list
& $omnora native-plugin enable example.demo
& $omnora native-plugin run example.demo -i .\input.txt -o .\output.txt
& $omnora native-plugin disable example.demo
& $omnora native-plugin uninstall example.demo
```

每次运行重新检查保存的签名、发行方、程序摘要、授权及协议版本。一次读取一个非空文件，输入与产物均限制在 1 MiB。命令行需要指定已存在的输出目录和一个新文件名，目标已存在时保留。桌面在所选目录内给每个任务创建独立目录。禁用阻止后续启动，已运行的插件可以完成。撤销或卸载还会结束未完成的隔离运行。已提交的产物保留。

## 同一发行方更新与回退

1. 在「签名插件」选择已安装的插件，点「选择更新包…」。万象用首次安装时确认的发行方公钥检查同编号的包。核对确认框的当前版本和候选版本，再点「确认更新」。
2. 更新后保留启用或禁用状态，也保留更新前的一个已验证快照。需要恢复时点「回退上一版…」并确认。万象重验快照后切换，回退机会随此次使用消耗。
3. 更新版本须高于此次安装曾使用的最高版本。例如从 1.10.0 回退到 1.2.0 后，1.9.0 和 1.10.0 都会被拒绝，1.10.1 可以进入审核。卸载会移除该安装的快照与版本记录。

尚未开始运行的桌面任务继续使用提交时锁定的包摘要和授权编号。当前包不符时任务失败，可用当前版本重新提交。若手动回退恢复了同一摘要且授权保持有效，也可原任务重试。普通更新后，运行中已取得的程序快照继续在隔离宿主中完成，已有产物和历史照常保留。

CLI 的审核回执包含 `current_sha256` 和 `package_sha256`。提交更新时传入审核所得的两项摘要。提交回退时使用列表中当前包摘要与 `rollback.package_sha256`。

```powershell
$package = '.\demo-1.10.0.omnora-native.zip'
$review = & $omnora native-plugin preview-update example.demo $package | ConvertFrom-Json
if ($review.event -eq 'result') {
    & $omnora native-plugin update example.demo $package --expect-current $review.current_sha256 --confirm-package $review.package_sha256
}
```

需要回退时，再查看当前记录并确认目标快照。

```powershell
$state = & $omnora native-plugin list | ConvertFrom-Json
$plugin = $state.plugins | Where-Object id -EQ 'example.demo'
if ($plugin.rollback) {
    & $omnora native-plugin rollback example.demo --expect-current $plugin.package_sha256 --confirm-package $plugin.rollback.package_sha256
}
```

## 撤销签名插件授权

在「签名插件」选中插件，点「撤销授权…」并确认。撤销作用于当前 Windows 用户下的这一插件。正在运行的隔离进程会收到停止请求，排队任务启动时会报告授权失效。已经提交的产物、安装包和回退快照保留。

要恢复使用，点「重新授权…」，输入重新核对的发行方指纹，再手动启用。启用、更新和回退都无法恢复已撤销的授权。旧任务绑定的授权已经失效，需重新提交。卸载会删除安装和授权记录，重新安装需要重新核对并确认发行方。

CLI 可用 `native-plugin revoke` 撤销，重新授权需要列表中的当前授权编号与重新核对的发行方指纹。

```powershell
& $omnora native-plugin revoke example.demo
```

日后需要恢复时执行以下命令。

```powershell
$state = & $omnora native-plugin list | ConvertFrom-Json
$plugin = $state.plugins | Where-Object id -EQ 'example.demo'
& $omnora native-plugin authorize example.demo --expect-grant $plugin.grant_id --confirm-signer $fingerprint
& $omnora native-plugin enable example.demo
```

## 离线社区目录

在「签名插件」点「社区目录…」。打开目录 JSON、对应的签名文件及独立取得的维护者 PEM 公钥，再输入已核对的维护者指纹。验证通过后可在本机浏览、搜索、复制来源地址。目录阅读不安装插件，也不会访问来源地址。当前可以导入第三方提供的签名目录，万象未预置公共目录或维护者公钥。

安装时先选目录中的具体版本，再选择本地签名包和独立取得的发行方 PEM 公钥。万象会核对包的 SHA-256、编号、版本和发行方指纹。确认发行方指纹后才写入安装记录，插件默认禁用。确认安装时会再次读取和核对目录及包。已经安装的同编号插件从「选择更新包…」进行更新。

目录格式为 `omnora-community-catalog-1`。每个版本一个条目，使用 UTF-8 JSON，文件最多 128 KiB、128 个条目。条目不能重复，同一插件编号在同一个目录内只能有一个发行方指纹。

```json
{
  "format": "omnora-community-catalog-1",
  "name": "示例社区目录",
  "entries": [{
    "id": "example.demo",
    "version": "1.0.0",
    "name": "示例插件",
    "description": "在本机处理所选文件",
    "source": "https://example.org/plugins/demo",
    "package_sha256": "替换为整个 ZIP 的 64 位小写十六进制 SHA-256",
    "signer_sha256": "替换为发行方 32 字节原始公钥的 64 位小写十六进制 SHA-256"
  }]
}
```

维护者使用 Ed25519 签署 `b'Omnora community catalog v1\0'` 与目录原始 UTF-8 文件字节的拼接值。将 64 字节原始签名另存为 `.sig`。目录维护者公钥和插件发行方公钥分别从各自的可信来源获取。

```powershell
$trust = @('--signature', '.\community.sig', '--catalog-key', '.\curator.pem',
           '--catalog-signer', $verifiedCuratorFingerprint)
$catalog = & $omnora native-plugin catalog-list .\community.json @trust | ConvertFrom-Json
$selection = @('.\community.json', 'example.demo', '1.0.0', '.\demo.omnora-native.zip',
               '--catalog-sha256', $catalog.catalog_sha256, '--trusted-key', '.\publisher.pem')
& $omnora native-plugin catalog-check @selection @trust
```

决定安装时，再执行确认。

```powershell
& $omnora native-plugin catalog-install @selection @trust --confirm-signer $verifiedPublisherFingerprint
```

## 签发离线社区目录

目录维护者可用 `native-plugin catalog-build` 签发本地目录。先通过独立取得的发行方公钥运行 `verify-native-plugin`，取得插件编号、版本、包摘要和发行方指纹。把确认的值放入编制清单。

```json
{
  "format": "omnora-community-catalog-plan-1",
  "name": "示例社区目录",
  "entries": [{
    "id": "example.demo",
    "version": "1.0.0",
    "name": "示例插件",
    "description": "在本机处理所选文件",
    "source": "https://example.org/plugins/demo",
    "package": "materials/demo.omnora-native.zip",
    "key": "materials/publisher.pem",
    "package_sha256": "替换为核对后的包 SHA-256",
    "signer_sha256": "替换为核对后的发行方公钥 SHA-256"
  }]
}
```

相对路径以编制清单所在目录为准。签发时会重验每个包、发行方公钥和审核资料。输出父目录需已存在，输出目录使用新名称。

```powershell
& $omnora native-plugin catalog-build .\plan.json --output .\distributable --signing-key .\curator-private.pem --expect-curator $verifiedCuratorFingerprint
```

签名私钥是加密 PEM 时加上 `--password-stdin`，从标准输入提供一行密码。签发只生成 `community.json`、`community.sig` 和 `curator.pem` 三个供交付的文件，CLI 回执包含目录与维护者公钥的 SHA-256。相同清单、插件包和密钥可生成逐字节一致的结果。接收方从独立可信渠道取得维护者指纹和插件发行方公钥，再按上述导入流程复验。

## 3.0.1 本地社区目录候选

本地验收交接目录为 `build/Omnora-3.0.1-community-candidate`，含目录、签名、编制方公钥、编译并签名的大写文本插件包、独立的发行方公钥和预期 SHA-256。离线接收时分别比对两个指纹，核对包后手动安装，再显式启用。候选使用临时验收密钥，分发文件只含公钥和签名。正式渠道需由维护者使用自己长期保管的密钥重新签发。[离线社区目录](#离线社区目录)

## 编译独立插件示例

独立示例将 ASCII 小写转大写，保留其余字节，并检查自身运行在 AppContainer。宿主在放行前验证 LPAC 的访问规则。在 x64 开发者终端编译后，用上述格式把生成的 EXE 放入包的 `plugin.exe` 条目。

```powershell
cl /nologo /std:c++20 /O2 /GS- /Fenative-uppercase.exe examples/extensions/native-uppercase.cpp /link /SUBSYSTEM:WINDOWS /ENTRY:PluginEntry /NODEFAULTLIB kernel32.lib
```
