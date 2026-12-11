# Windows 11 Explorer 一级菜单原型（未随安装器启用）

当前安装器的「发送到」仍原样保留；它**不是** Windows 11 一级右键菜单。这里提供实验性的现代菜单 COM DLL 和 sparse MSIX 清单。它只从选择项取文件系统路径，将路径直接传给相邻的 `Omnora.exe --send-to`；不运行命令解释器、不改文件、不写自定义注册表。最多 100 个选择项，不处理虚拟 Shell 项或超出 Windows 命令行长度的请求，不拆分成多个应用实例。

用 Windows 11 x64 测试虚拟机、Visual Studio MSVC x64 和 Windows SDK 编译：

```powershell
cmake -S packaging/windows/explorer-command -B build/explorer -A x64
cmake --build build/explorer --config Release
ctest --test-dir build/explorer -C Release --output-on-failure
```

在**独立测试副本**中，将 `OmnoraExplorerCommand.dll` 放在 `Omnora.exe` 旁边。为两个模板填入同一包标识和证书主体（XML 转义），并给包清单填入四段版本号。把 `Omnora.identity.manifest.in` 中的 `msix` 元素合并到应用既有的内嵌 Win32 manifest 再构建，保留已有 DPI/UAC 等配置；不要替换整个现有 manifest，也不要修改已签名的二进制。

单独暂存填好的 `AppxManifest.xml` 和清单所列的三个 PNG（44×44、150×150 及 50×50 商店图标）。用 Windows SDK 的 `MakeAppx.exe pack /d <manifest staging> /nv /p <new file.msix>` 生成外部位置包，用 SignTool 和测试机已信任且与 Publisher 完全一致的证书签名。仅在测试虚机用 `Add-AppxPackage -Path <signed MSIX> -ExternalLocation <absolute test install directory>` 注册。不要将测试私钥或需要额外信任的证书放进正式安装包。详细规范见微软的 [Windows 11 Explorer 命令](https://learn.microsoft.com/en-us/windows/apps/desktop/modernize/integrate-packaged-app-with-file-explorer)及[稀疏包身份](https://learn.microsoft.com/en-us/windows/apps/desktop/modernize/grant-identity-to-nonpackaged-apps)。

Windows 验收门槛：新装和更新后直接在**一级菜单**看到「使用万象打开」；文件、文件夹、含空格及 Unicode 的多选路径正确导入；虚拟项和过大选择不启动应用；移除包后一级菜单消失、传统 Send To 仍然可用。还需在两种现有安装器中设计包签名、按用户注册、升级与卸载回滚后才能随版本发布。

3.0.3 已在 Windows x64 用 MSVC 和 Windows SDK 编译 DLL，命令行转义测试通过。直接加载 DLL 后用真实 Shell 项验证了 COM 工厂、中文文件与目录混合选择、参数原样传递，以及虚拟项和超过 100 项时的拒绝。另用隔离副本打包并测试签名，核对了稀疏 MSIX 与应用内嵌身份。测试身份尚未在 Explorer 注册，一级菜单显示、更新、移除及安装器集成仍待验收。[本机记录](../../../docs/TESTING.md#303--安装注册与-explorer-续验)

3.0.3 来宾夹具位于 `build/explorer-3.0.3-lab/Omnora-3.0.3-Explorer-Lab.zip`，包含同一测试身份下的新装与更新 MSIX、公钥证书、应用身份副本和验收脚本。测试使用现有锁定依赖安装器。应用身份副本已完成独立安装、启动和卸载验收。
