# 万象 3.1.2 · Windows x64

[发行页](https://github.com/astra-xr/Omnora/releases/tag/v3.1.2) · [安装与升级](../INSTALL.md) · [网络媒体](../NETWORK-MEDIA.md)

3.1.2 集成拾光 1.1.0。处理工具仍为 184 项。新增独立的网络媒体页面，提供分享链接识别、TXT 导入、搜索、封面、批量下载和后续处理入口。

## 发布与验收

[正式版 b07094e](https://github.com/astra-xr/Omnora/commit/b07094e2f409ee7ca764916cf53336ec1f3ad278) 对应标签 `v3.1.2`。[持续集成](https://github.com/astra-xr/Omnora/actions/runs/51287192084) 4 项通过，[正式发布](https://github.com/astra-xr/Omnora/actions/runs/51287191998) 最终 19 项通过。详见[测试记录](../TESTING.md)。

- [构建](https://github.com/astra-xr/Omnora/actions/runs/51287191998/job/158429061704)使用 Python 3.13.17。后端 2,126 项通过、10 项跳过，CTest 28 项通过。打包时检查了拾光 1.1.0 和 IPC 协议版本。
- [全新安装](https://github.com/astra-xr/Omnora/actions/runs/51287191998/job/158452450243)通过注册、启动、文件导入、内置处理引擎和卸载验证。工具冒烟 182 项通过，0 项失败。HEIC 导出需要可用的编码组件，ONNX 人声分离需要兼容的模型和运行时，这两项在正式包测试中受阻。
- 16 个历史版本分别验证拒绝改装其他目录、文件占用时回滚、解除占用后原地升级、保留任务数据和收藏、卸载。包含[3.1.1 升级到 3.1.2](https://github.com/astra-xr/Omnora/actions/runs/51287191998/job/158452450962)。
- [首次上传前](https://github.com/astra-xr/Omnora/actions/runs/51287191998/job/158470167717)没有确认到同一份发行草稿，流程停止。[单独重试发布](https://github.com/astra-xr/Omnora/actions/runs/51287191998/job/158471353780)复用了原安装包，6 个附件上传成功。

## 下载与核验

[Windows x64 完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.2/Omnora-3.1.2-Windows-x64-Full-Setup.exe) · [SHA-256 校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.2/Omnora-3.1.2-Windows-x64-Full-Setup.exe.sha256)

从公开发行页下载的完整安装包共 434,705,721 字节，文件版本和产品版本均为 3.1.2。对下载的 EXE 计算 SHA-256，结果与公开校验文件、GitHub 附件摘要和升级测试使用的安装包摘要一致。下载后可运行 `Get-FileHash -Algorithm SHA256 .\Omnora-3.1.2-Windows-x64-Full-Setup.exe` 复核。

```text
aefda63d701966526fd5298ebde62642d1769d9e5efa5b15bfc17a71d2ffb293  Omnora-3.1.2-Windows-x64-Full-Setup.exe
```

## 使用限制

搜索和下载取决于平台返回的可用来源和访问权限。开发测试中真实搜索曾遇到平台验证。尚未完成真实登录、授权作品下载及全部浏览器组合的验证。安装器未做 Authenticode 签名。
