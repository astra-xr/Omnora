# 安全问题报告 / Security reporting

万象默认在本机处理文件，但文件解析、外部引擎、插件和本地缓存仍有安全边界。请阅读 [详细安全说明](docs/SECURITY.md)。

3.1.6 已[正式发布](docs/maintenance/RELEASE-3.1.6.md)。实际 Windows 隔离入口见[覆盖矩阵](docs/maintenance/ISOLATION-MATRIX-3.1.6.md)。报告问题时请注明使用源码、随包程序或外置引擎。浏览器临时配置、任务回执和正文索引可能含有隐私数据，切勿直接附上整个目录。

## 如何报告

优先使用 [GitHub 私密漏洞报告](https://github.com/astra-xr/Omnora/security/advisories/new)（若仓库已启用）。若该入口不可用，请通过 [Issues](https://github.com/astra-xr/Omnora/issues) 仅请求维护者提供私密联系渠道，不要公开漏洞利用细节、个人数据或敏感样本。

报告请包含受影响版本、环境、复现条件、影响、可脱敏的最小样本和建议修复（如有）。请给维护者合理时间调查与修复。项目暂未承诺固定响应时限或漏洞赏金。

建议使用最新 [正式版](https://github.com/astra-xr/Omnora/releases/latest)。不承诺所有旧版本均获得安全补丁。安装包当前未签名；校验文件不代表发布者认证。

## English

Prefer GitHub private vulnerability reporting if enabled. If unavailable, open an issue requesting a private contact channel without disclosing exploit details or sensitive data. Include affected versions, environment, reproduction conditions and impact. No fixed response SLA or bounty is promised. See the detailed security boundaries linked above.
