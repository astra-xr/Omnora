# Omnora

A free, open-source, privacy-first file processing and automation workspace for Windows.

**3.1.6 · Windows x64 · MIT** | [简体中文](README.md) | [Website](https://astra-xr.github.io/Omnora/) | [Download stable 3.1.6](https://github.com/astra-xr/Omnora/releases/tag/v3.1.6) | [Documentation (Chinese)](docs/README.md)

[Quick start in English](docs/user/quickstart.en.md) · [185 tools](docs/features/README.md) · [Viewer formats](docs/user/viewer.md)

The interface is in Simplified Chinese. The English guide includes a menu translation table.

![Omnora Windows workspace](site/assets/workbench-glass.webp)

Convert, read, organize and batch-process files in one workspace. Chain repetitive operations and manage local projects, inputs and outputs. Routine file processing runs on your computer without an account; originals are preserved by default.

## Features

| Workspace | Examples |
| --- | --- |
| PDF & OCR | Merge, split, reorder, compress, searchable scans, annotations, bookmarks, reference pages and booklet imposition |
| Images | Conversion, batch compression, cropping, watermarking, background removal and metadata cleaning |
| Media & subtitles | Transcoding, trimming, joining, mixing, offline transcription and subtitle editing |
| Documents & data | Office to PDF, Markdown editing, CSV joins and aggregation, JSON/XML/YAML conversion |
| Document viewer | Multi-document sessions, text and heading search, text comparison, navigation history and limited large/unknown-file previews |
| Files & projects | Batch renaming, duplicate reports, archives, hash verification, local libraries and optional full-text indexing |
| Automation | Visual branching workflows, dry runs, human review, recovery, directory watching and scheduled triggers |
| Study | Split and reassemble notes, review selected material, self-test in rounds and export PDF study packs |
| Privacy & extensions | Metadata cleanup, reviewed redaction, sanitized diagnostics, local declarative and signed plugins |

PDF pages are rendered visually. Office documents, ebooks and web pages mainly use structured reading rather than original-layout rendering. Some formats and tools require optional components or model downloads.

## Two workflows in practice

**Convert a photo folder.** Select the output format and quality once, then review the copies in History.

![Batch image conversion](site/assets/batch.webp)

**Organize study materials.** The study template routes scanned PDFs to OCR, office documents to PDF conversion and photos to compression.

![Study workflow branches](site/assets/automation.webp)

## Download and install

[Full Windows x64 installer](https://github.com/astra-xr/Omnora/releases/download/v3.1.6/Omnora-3.1.6-Windows-x64-Full-Setup.exe) · [SHA-256](https://github.com/astra-xr/Omnora/releases/download/v3.1.6/Omnora-3.1.6-Windows-x64-Full-Setup.exe.sha256) · [Release notes](https://github.com/astra-xr/Omnora/releases/tag/v3.1.6) · [Installation guide](docs/INSTALL.md)

Supports 64-bit Windows 10 (1809+) and Windows 11. The full installer bundles Qt, Python, FFmpeg, Tesseract, LibreOffice, whisper.cpp and OpenCV. Optional models and components have separate requirements. The installer is not Authenticode-signed; Windows may warn about an unknown publisher. A checksum verifies file consistency, not publisher identity.

Close Omnora and run the installer using the original installation account to upgrade in place. Registered Windows x64 installations can request and verify an update download; users run the installer manually.

## Getting started

Drag files into the workspace or use Ctrl+K to find a tool. Set parameters and an output location, run the task, and inspect its outputs or diagnostics in the history. Save repeated operations as presets or workflows.

Version 3.1.6 isolates PDF exports and validates them in a separate process. It also extends Office redaction and brings update checks and diagnostics together in Privacy and Security.

Version 3.1.5 loads PDF metadata and the initial page together. Page rendering, search, annotation checks and PNG export run in isolated Windows processes. A failed preview preserves existing files.

Version 3.1.4 isolates bundled Office conversion on Windows and adds Office body text redaction and temporary disk space checks.

Version 3.1.3 adds LAN file transfer, screen capture and recording, and web collection. Shiguang 2.0.8 supports Bilibili and Douyin. Preview downloaded files in a handoff manifest before adding them to the workspace. Edge is the default browser. [Release details](docs/maintenance/RELEASE-3.1.3.md).

Version 3.1.2 adds **网络媒体 (Network Media)**. Paste Douyin share links, import a UTF-8 text list or search by keyword. Preview covers, select videos, retry downloads and send results to video conversion, audio extraction or compression. Only save content you own or have permission to download. Search and dynamic pages may require Edge, Chrome or Chromium. The installer includes the Go engine. [Guide in Chinese](docs/NETWORK-MEDIA.md).

Version 3.1.1 flags invalid PDF page ranges before queuing. For 47 tools that process files independently, you can fix and retry only the failed inputs. Successful outputs stay intact. [Details in Chinese](docs/maintenance/ERROR-FEEDBACK-R13.md) · [3.1.1 verification](docs/maintenance/RELEASE-3.1.1.md).

Version 3.1.0 increases the tool count from 172 to 184 and adds note reassembly, cross-document reading, study rounds, PDF and CSV tools, delivery verification and manual updates. [Changelog](CHANGELOG.md) · [Release verification and remaining checks](docs/maintenance/RELEASE-3.1.0.md).

## Privacy and licensing

Routine file processing is local. Network Media requests, update checks and model downloads require networking. Optional full-text indexes are stored locally in plaintext SQLite and can be cleared. Process isolation is not a complete OS sandbox for every parser.

Omnora source code is [MIT-licensed](LICENSE); bundled third-party components retain their own licenses. [Security boundaries](docs/SECURITY.md) · [Dependencies](docs/DEPENDENCIES.md) · [Report a vulnerability](SECURITY.md).

## Development

C++20, Qt 6 and QML desktop with a separate Python worker and external engines. See the [developer guide](docs/developer/README.md), [contribution guide](CONTRIBUTING.md), [roadmap](ROADMAP.md), and [maintenance index](docs/maintenance/README.md). Most detailed documentation and the current UI are in Simplified Chinese.
