# Getting started with Omnora

[网络媒体 (Network Media)](../NETWORK-MEDIA.md) handles Douyin share links, keyword searches and batches. Use it only for your own or authorized videos.

[English overview](../../README.en.md) · [中文手册](README.md)

Omnora 3.1.2 runs on Windows 10 (1809 or later) and Windows 11, x64. The desktop interface and offline help are in Simplified Chinese.

## Install or upgrade

1. Open the [official release](https://github.com/astra-xr/Omnora/releases/tag/v3.1.2). Download the file ending in `Full-Setup.exe` and its matching `.sha256` file. You can skip the engine source archives.
2. In the download folder, run the [PowerShell verification commands](../INSTALL.md). Stop if the hashes differ. The installer is unsigned. Matching hashes do not establish publisher identity.
3. Close Omnora and run the installer. For upgrades, use the same Windows account and installation directory.

## Try a batch conversion

Drag a few photos into the workspace. Press Ctrl+K and search for **图片格式转换** (image conversion). Choose a format, quality and output folder. Click **运行** (Run), then open **历史记录** (History) to inspect the copies.

| Chinese label | Where it leads |
| --- | --- |
| 全部工具 | Browse the [tool catalog](../features/README.md) |
| 帮助中心 | Search offline instructions or press F1 on a tool page |
| 万能文档查看器 | Open documents with Ctrl+O and search with Ctrl+F |
| 自动化 | Preview a workflow with 预演 before running it |
| 设置 → 版本更新 | Check for updates manually |

PDF pages retain their layout. Office files and ebooks use a structured view. Scanned documents need a text layer for search. Some tools require optional components or model downloads.

File processing runs locally. Optional full-text indexes store plaintext on disk. Review exported logs before [reporting a problem](../../CONTRIBUTING.md). Report vulnerabilities [privately](../../SECURITY.md).
