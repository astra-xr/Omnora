# 万象 3.1.6 安装与升级

适用于 64 位 Windows 10（1809 及以上）和 Windows 11。

1. 从 [GitHub 正式发行页](https://github.com/astra-xr/Omnora/releases/tag/v3.1.6) 确认版本为 3.1.6，下载[完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.6/Omnora-3.1.6-Windows-x64-Full-Setup.exe)和[校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.6/Omnora-3.1.6-Windows-x64-Full-Setup.exe.sha256)。在下载目录打开 PowerShell，按下方命令比对文件。若不一致，请停止安装并重新下载。
2. 保存工作，在拾光中暂停或完成下载，结束飞渡分享、掠影录制和摘星采集，退出各窗口及万象。从 3.1.5 或更早版本升级时，使用原来安装万象的 Windows 账户运行安装器。已有登记安装时沿用原目录，包括自选目录。无需先卸载，也不要把安装器解压到旧目录。
3. 从开始菜单打开万象，在设置中查看版本号，核对收藏、预设和历史记录。若提示文件占用，退出相关进程后重试。安装日志位于 `%LOCALAPPDATA%\Omnora\installer.log`。卸载入口位于 Windows 的「设置 → 应用」。

```powershell
$file = 'Omnora-3.1.6-Windows-x64-Full-Setup.exe'
$expected = ((Get-Content -LiteralPath "$file.sha256" -Raw).Trim() -split '\s+')[0]
if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $expected) { throw 'SHA-256 mismatch' }
```

安装器未做 Authenticode 签名。SHA-256 用于比对发布文件，不能证明发布者身份。

完整安装包包含拾光 2.0.8 和[三个 0.9.0 工作窗口](WORK-WINDOWS.md)，无需另装 Go 或 Python。拾光默认使用 Edge，允许自选浏览器。关键词搜索和部分动态作品需要 Edge、Chrome 或 Chromium。[网络媒体使用指南](NETWORK-MEDIA.md)

首次安装可直接选择安装位置。遇到文件占用、未知发布者或缺少组件时，请查看[常见问题](user/faq.md)。

## 以后如何更新

在「设置 → 版本更新」主动检查。旧版本没有此入口时，直接使用上面的完整安装包。已登记的 Windows x64 正式安装版可在确认后下载并核验更新，也会复核同版本缓存。请自行退出万象并运行下载好的安装器。项目版和便携副本只能检查更新。详见[更新机制](user/updates.md)。
