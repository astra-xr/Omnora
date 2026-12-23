# 万象更新日志

## 3.1.2 · 网络媒体

[发行说明](https://github.com/astra-xr/Omnora/releases/tag/v3.1.2) · [使用指南](docs/NETWORK-MEDIA.md) · [发布验收](docs/maintenance/RELEASE-3.1.2.md)

- **新增「网络媒体」**。在万象里使用拾光 1.1.0，粘贴抖音分享文案、短链接或完整链接，也可以导入 UTF-8 TXT。程序识别作品并去重，每批最多 100 条。
- **搜索和选择**。按关键词查找作品，预览封面、作者、标题与时长。支持全选、反选、加载更多和批量下载，可在「画质优先」与「兼容优先」之间选择。
- **接续处理**。在下载任务中查看进度、取消或重试。完成后可直接转到视频转码、音频提取和视频压缩。
- **发布维护**。增加本地直发入口和增量同步预览，安装冒烟与历史升级可并行执行。

## 3.1.1 · 2026-12-22

[下载与发行说明](https://github.com/astra-xr/Omnora/releases/tag/v3.1.1) · [发布验收](docs/maintenance/RELEASE-3.1.1.md)

- **拆分 PDF 前检查页码**。对只有一页的文档输入第 2 页，工作台会提示总页数和有效范围。改回第 1 页后提示消失，再点「开始处理」即可。被拦截的请求不会入队或写出文件。
- **只重试失败的文件**。47 项支持逐文件处理的工具会保留已成功的结果。修正输入后，点击「仅重试失败项」即可沿用参数创建新任务。合并 PDF 等依赖完整顺序的操作仍按整批处理。
- **从任务查找失败原因**。工作台、任务中心和历史记录显示对应任务的原因与建议。「技术详情」可查看错误代码，也可以复制脱敏信息用于反馈。
- **阅读与数据处理**。从文档列表打开 PDF 后可返回原列表，在同一会话切换文档后能接续查找。改进大文档和资料库检索，CSV 关联、分组和宽表转长表会逐行写出结果。

[失败项重试](docs/maintenance/ERROR-FEEDBACK-R13.md) · [接续阅读](docs/maintenance/READING-CONTINUITY-R4.md) · [检索与 CSV](docs/maintenance/OPTIMIZATION-3.1.0-R1.md) · [安装与升级](docs/INSTALL.md)

## 3.1.0 · 2026-12-17

从 3.0.6 正式版的 172 项工具增至 184 项，离线帮助覆盖全部工具并提供 38 篇页面指南。

- 整理讲义：按 Markdown 标题拆分、检查编号缺口与重号、合订或合并独立笔记。原样拼回前应确认首尾章节齐全。
- 阅读与复习：多文档检索、文本对照、阅读回跳、筛选难点和分轮遮词自测。
- PDF 与表格：双页扫描拆分、小册子拼版、书签和批注复习、CSV 关联与汇总及宽转长。
- 交付与排障：目录 SHA-256 清单核验、清单对比、交付 ZIP 或报告汇总、工作流预演及脱敏 TXT/JSON 日志。
- 手动更新：检查官方稳定版；已登记的 Windows x64 安装版可确认下载和核验，退出应用后手动运行安装器。

[下载与发行说明](https://github.com/astra-xr/Omnora/releases/tag/v3.1.0) · [发布验收](docs/maintenance/RELEASE-3.1.0.md) · [安装与升级](docs/INSTALL.md)

## 历史正式版本

| 版本 | 主要记录 |
| --- | --- |
| 3.0.6 | 窗口壁纸及工具目录、图标显示修复：[验收](docs/maintenance/RELEASE-3.0.6.md) |
| 3.0.5 | 正式玻璃界面及工具扩展：[验收](docs/maintenance/RELEASE-3.0.5.md) |
| 3.0.4 | [发布验收](docs/maintenance/RELEASE-3.0.4.md) |
| 3.0.3 | [发布验收](docs/maintenance/RELEASE-3.0.3.md) |
| 3.0.2 | [发布验收](docs/maintenance/RELEASE-3.0.2.md) |

3.0.7 为中间开发候选，非独立正式发布。更多版本及原始说明见 [GitHub Releases](https://github.com/astra-xr/Omnora/releases) 和 [发布索引](docs/releases/README.md)。
