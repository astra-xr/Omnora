# 万象 3.0.5 验收记录

## Windows 本机验收

- Windows x64、MSVC 19.44、Qt 6.8.3 Release 构建通过。使用 Intel Iris Xe D3D11 打开首页、全部工具、图片分类和设置。100% 和 150% 缩放的 `--verify-visual-ui` 通过。凸镜随分类切换滑动并回弹，柔光随指针移动。一次冷启动采样中，点击图片分类约 1 秒后才观察到凸镜移动。
- `--verify-ui`、`--verify-runtime` 通过。首次运行时自检受沙箱 AppContainer 创建限制，沙箱外复测通过。11 项 CTest、24 项 Node 测试和两档缩放共 18 项 Qt QuickTest 通过。
- Worker 全量首轮 626 通过、2 失败、8 跳过。沙箱外目录联接和硬链接复测通过。按用例去重汇总为 629 通过、0 遗留失败、7 跳过。跳过项涉及 5 项符号链接权限和 2 项 Windows 不支持的文件名。
- 通过任务队列验证了图片切片乱序拼回、SRT 按起点拼接和 PDF 空白分隔页。分别检查像素、时间轴、页数及纸型，输入文件摘要一致。

Windows Python 3.12 CI 发现同一文件的路径与句柄时间戳可能不同，造成读取误报。后续提交统一 Windows 文件创建时间的读取方式，并追加回归用例。参考 [CPython #157671](https://github.com/python/cpython/issues/157671)。

## 发行包

v3.0.5 指向 `5e46b0d`。发布构建 Worker 632 项通过、6 项跳过，CTest 11 项通过。安装态 170 个工具实跑通过，HEIC 和 ONNX 分轨因缺少可选组件跳过，0 项失败。从 0.9.0 到 3.0.4 的 12 组历史版本升级与回滚均通过。公开安装包的 SHA-256 为 `713a55806cd40ac7bea96108a9af9b200bde50e2af81710f7a0e68b04d141991`。[GitHub Release](https://github.com/astra-xr/Omnora/releases/tag/v3.0.5) · [Windows 发布验收](https://github.com/astra-xr/Omnora/actions/runs/49080004565) · [GitHub Pages](https://astra-xr.github.io/Omnora/download/)

Windows 完整安装包由 GitHub Actions 构建，经新装和历史版本升级验证后发布。本轮为 31 个新增工具补齐安装态冒烟测试样本，从本机 dist 的 Worker 实际提交任务并校验输出，31 项均通过。发布页提供安装包、SHA-256 和第三方组件对应附件。线上构建与部署结果以 GitHub Actions 为准。
