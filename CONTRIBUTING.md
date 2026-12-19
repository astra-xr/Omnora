# 参与万象开发 / Contributing

欢迎提交问题、文档修正、测试样本和代码贡献。请先阅读 [项目定位](README.md)、[开发指南](docs/developer/README.md) 和 [AGENTS.md](AGENTS.md)。

## 报告问题

在 [Issues](https://github.com/astra-xr/Omnora/issues) 说明软件版本、Windows 版本与架构、复现步骤、预期与实际结果、相关工具及错误信息。优先使用合成或脱敏样本；不要上传私密文件、密码或完整个人路径。安全问题请按 [漏洞报告](SECURITY.md) 处理。

## 提交改动

1. 从 main 创建独立分支，较大的架构或产品改动先讨论。
2. 保持改动聚焦，复用现有工具注册表和进程协议；新增工具同时更新说明、参数、测试及状态记录。
3. 按 [开发指南](docs/developer/README.md) 运行相关测试。Windows 专属行为须注明实际测试环境，未执行的测试不得标记通过。
4. 提交 PR，说明动机、改动、验证命令与结果、失败或跳过项、兼容性和已知风险。UI 改动附真实截图。
5. 默认不覆盖或删除原件，不提交生成的安装包、私人数据、密钥或未经许可的第三方内容。

文档改动无需自动提升软件版本；功能发布由维护者按实际验收决定。项目源码采用 [MIT 许可](LICENSE)，第三方组件须保留各自许可。仅提交你有权贡献的内容。

## 工具目录维护

工具清单或中文离线帮助变更后，在仓库根目录运行 `python scripts/build_tool_docs.py`，再运行 `python scripts/build_tool_docs.py --check`。请将生成的[工具目录](docs/features/README.md)与相关改动一起提交。

## English

Issues, documentation fixes, tests and focused pull requests are welcome. Include reproduction steps, the version and Windows environment, and sanitized samples. See the developer guide for build/test commands. Do not claim unrun tests passed or include private data. Discuss large changes first and report security issues privately where possible. Contributions must be compatible with the project's MIT license and applicable third-party terms.
