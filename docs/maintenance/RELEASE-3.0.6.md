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

## 发布验证

Windows 安装包由[发布工作流](https://github.com/astra-xr/Omnora/actions/workflows/release-windows.yml)构建。安装验证与历史升级、回滚通过后才创建公开版本。[全部版本](https://github.com/astra-xr/Omnora/releases) · [官网下载](https://astra-xr.github.io/Omnora/download/)
