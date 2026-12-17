# 万象 3.1.0 · Windows x64 发布验收

[发行页面](https://github.com/astra-xr/Omnora/releases/tag/v3.1.0) · [更新日志](../../CHANGELOG.md) · [安装与升级](../INSTALL.md) · [Windows 测试明细](../TESTING.md)

## 本版范围

自 3.0.6 正式版起累计增加 12 项工具。3.0.7 作为中间开发版本保留记录。合入 3.1.0 R13 时对照 237 个文件摘要，在独立基线上验证补丁，逐段保留本地文档和 Windows 自检调整。两份候选说明均为历史材料。

## 本机验证

Windows Release 构建、后端、CTest、Qt Quick、Node 与九项桌面自检已完成。使用本机依赖和原生测试安装器隔离验收。正式安装包另由 GitHub Actions 使用锁定依赖和 NSIS 构建。

- 使用 `scripts/package-windows.ps1 -LocalNative` 生成两版完整测试包，采用临时目录和合成数据。3.1.0 安装、CLI 版本、`--verify-install`、帮助、复核工作流和 UI 通过。首次卸载检查早于异步清理，随后确认主程序已移除。复测与另一安装事务重叠，卸载被拒绝，单独重试后清理完成，已有安装登记未变。
- 从本机重新构建的 3.0.6 测试包开始，在中文自选目录中锁住 worker 文件，升级返回失败且旧程序、任务及产物指纹保持不变。解锁后重试成功，测试目录仅有一份主程序。通过升级前后的真实哈希任务、旧任务 ID 和历史产物复读、帮助及复习操作，卸载后复核个人样本和历史数据仍在。
- 本机侧载模式未登记为正式安装。注册表收藏保留、已有安装拒绝另选目录和公开安装包升级由下述工作流另验。

## 正式发布 · 2026-12-17

标签 `v3.1.0` 指向 [850390b](https://github.com/astra-xr/Omnora/commit/850390b51cb293ccd7df488459dc4e69f8d89d72)。[持续集成](https://github.com/astra-xr/Omnora/actions/runs/49995992982) 4 项通过。[发布工作流](https://github.com/astra-xr/Omnora/actions/runs/49995992808) 的构建、14 组升级及发布共 16 项全部成功。

- [Windows x64 完整安装包冒烟](https://github.com/astra-xr/Omnora/actions/runs/49995992808/job/154110656230) 验证了安装登记、「发送到」导入、桌面启动、内置 worker 和卸载。安装态工具实跑 182 项通过，2 项缺少可选组件，详见[测试明细](../TESTING.md)。
- [3.0.6 → 3.1.0](https://github.com/astra-xr/Omnora/actions/runs/49995992808/job/154137083262) 与其余 13 组均拒绝另选目录，未创建第二份安装。锁定文件后旧程序与卸载器恢复，旧版可启动。解锁后不指定目录重试，登记位置不变，版本更新为 3.1.0。收藏值、历史数据库样本及个人文件保留，卸载后历史与个人文件仍在。设置检查覆盖收藏项，未逐项比对全部偏好。

[官网下载](https://astra-xr.github.io/Omnora/download/) · [Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.0/Omnora-3.1.0-Windows-x64-Full-Setup.exe) · [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.0/Omnora-3.1.0-Windows-x64-Full-Setup.exe.sha256)

安装包共 431,977,695 字节。GitHub 附件摘要与公开校验文件一致。

`b72201ca17a6a81f6b256513f8b8814ce0c2b677ce6cc823d9ccc9220070c2a0`

## 仍待人工验证

物理多屏、触控板、中文输入法、跨应用剪贴板和实际应用内联网下载尚未逐项验收。应用内检查或核验下载不会自动执行安装器。
