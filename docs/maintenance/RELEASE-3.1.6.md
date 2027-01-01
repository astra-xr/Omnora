# 万象 3.1.6 正式发布

2027-01-02 发布 Windows 10 / 11 x64 完整安装包。[源码提交](https://github.com/astra-xr/Omnora/commit/1e6280d2f09c587f9ef1f4d42020ac038a1e9954) · [GitHub Release](https://github.com/astra-xr/Omnora/releases/tag/v3.1.6) · [下载页](https://astra-xr.github.io/Omnora/download/)

- [完整安装包](https://github.com/astra-xr/Omnora/releases/download/v3.1.6/Omnora-3.1.6-Windows-x64-Full-Setup.exe)，443.8 MB（443,779,450 字节）
- [校验文件](https://github.com/astra-xr/Omnora/releases/download/v3.1.6/Omnora-3.1.6-Windows-x64-Full-Setup.exe.sha256) 与 GitHub 附件摘要一致，SHA-256 为 `1ae93556f52078ee4abba06fc54de62d363ac579a1c4b790923b43bd09712b12`。
- 安装器未做 Authenticode 签名。摘要只核验文件一致性。

## 验收

[Windows 构建及验收](https://github.com/astra-xr/Omnora/actions/runs/53166809558) 完成构建、安装冒烟和 20 组历史升级及回滚，新增 3.1.5 基线。发布共 6 项附件。

正式构建的 Python 回归通过 2488 项、跳过 10 项，CTest 30 项全部通过。[安装冒烟](https://github.com/astra-xr/Omnora/actions/runs/53166809558/job/164655272533) 中 185 项工具有 183 项通过、0 项失败。HEIC 导出和 ONNX 分轨缺少可选组件，签名插件生命周期检查缺少测试样本，均未验证。[本机旁装包](LOCAL-3.1.6.md)与正式安装包分别构建，摘要不能混用。[变更记录](../../CHANGELOG.md) · [后续工作](NEXT.md)
