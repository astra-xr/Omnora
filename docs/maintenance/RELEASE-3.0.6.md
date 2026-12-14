# 万象 3.0.6 验收记录

## Windows 本机

在 Windows x64 使用 Qt 6.8.3 MSVC、Ninja 构建 Release 并启动桌面程序。构建启用 `-DOMNORA_BUILD_TESTS=ON`。本地回归结果与发布流水线分开统计。

| 项目 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| `ctest --test-dir build/windows-release306 -C Release --output-on-failure` | 11 | 0 | 0 |
| `OmnoraVisualLabTests.exe`，100% 与 150% 缩放 | 34 | 0 | 0 |
| `node --test tests/*.mjs` | 24 | 0 | 0 |
| `Omnora.exe --verify-visual-ui`、`--verify-ui` | 2 | 0 | 0 |
| `Omnora.exe --verify-runtime` | 0 | 1 | 0 |

自检覆盖深浅主题、本地图片选择和恢复、右侧工具目录透出壁纸、分类凸镜悬停和反向切换、连续折叠后重新排版及上下滚动时图标显示。窗口壁纸测试使用临时文件和独立配置。跨重启手动选图未验。

本机运行时检查在 PDF 摘录阶段报告 `Unable to obtain clipboard`，复测仍失败。没有把此结果记为通过。未在本机重跑 Worker 全量测试或覆盖现用安装。

## GitHub 发布验证 · 2026-12-15

[v3.0.6](https://github.com/astra-xr/Omnora/releases/tag/v3.0.6) · [3b87135](https://github.com/astra-xr/Omnora/commit/3b871359c8f4bd3d1c86e95494ba09b4886d189e) · [Windows 发布验证](https://github.com/astra-xr/Omnora/actions/runs/49329232819) · [构建与测试](https://github.com/astra-xr/Omnora/actions/runs/49329232737) · [官网部署](https://github.com/astra-xr/Omnora/actions/runs/49329232804)

Windows 发布构建的 Worker 回归 632 项通过、6 项跳过，CTest 11 项通过。安装态通过运行时验证和 170 项工具实跑，0 失败。HEIC 导出和 ONNX 分轨因缺少可选组件跳过。0.9.0 至 3.0.5 的 13 组升级与回滚均通过。

安装包为 `Omnora-3.0.6-Windows-x64-Full-Setup.exe`。GitHub 附件摘要与 [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.0.6/Omnora-3.0.6-Windows-x64-Full-Setup.exe.sha256) 一致。

`48f2297d7381ddb898ac3226d3e821d8b77623cc816427efa0812bfd40b3431a`

[官网下载](https://astra-xr.github.io/Omnora/download/) · [保留的 v3.0.5](https://github.com/astra-xr/Omnora/releases/tag/v3.0.5)
