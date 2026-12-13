# 万象 3.0.5 · Windows 桌面壁纸 · 未发布源码候选

沿用图片工作台右侧编辑预览，仅 Windows 显示「设为壁纸」。确认框显示预览和实际输出尺寸，确认时复核 revision、导出文件及大小；应用不注册为 worker 工具，不能从工作流、批量规则或 CLI 自动执行。转成封装普通 BMP，存于当前用户本机应用数据的 Wallpapers 文件夹，无网络、无提权。保留至多 32 个副本、合计 512 MiB，不自动删除旧副本。渲染以不透明深色铺底，不截断编辑区域。不修改 Windows 的填充选项、锁屏或指定显示器。

实际使用 Windows 原生桌面背景接口，验收应由维护者在测试账号/桌面下自愿进行：使用编辑后的 PNG/JPG、检查取消不改、修改预览后须重新确认、图片中文路径、关闭万象后背景仍保留、系统策略禁止时有错误提示。之后可用 Windows 个性化恢复原背景。Linux 仅测试图像准备和界面不开放入口，**不能代替实际 Windows 设置测试**。

原生接口参考：[Microsoft Win32 SystemParametersInfoW 文档](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-systemparametersinfow)。
