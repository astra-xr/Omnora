# 万象声明式插件：最小开发套件（API 1）

只需一个 UTF-8 JSON 清单，无需打包 Python/C++ 程序，不联网，也不使用签名插件入口。复制 [两步文本示例](../extensions/text-audit.omnora-plugin.json)，修改插件编号、说明和步骤。允许的参数见 [声明式插件 API](../../docs/EXTENSIONS.md)。

有项目所用的 Qt 6 开发工具时，在仓库根目录构建独立验证器：

```sh
cmake -S examples/plugin-sdk -B build/plugin-sdk -DCMAKE_PREFIX_PATH="<Qt 6 安装目录>"
cmake --build build/plugin-sdk --config Release
ctest --test-dir build/plugin-sdk -C Release --output-on-failure
```

下面以 POSIX 终端和单配置 CMake 为例；MSVC 多配置生成器的可执行文件通常在 `build/plugin-sdk/Release/omnora-plugin-sdk.exe`，运行前需让 Qt 运行库可见。PowerShell 5.1 导出图需通过 `cmd /c` 进行原生字节重定向，避免生成 UTF-16 文件。

```sh
sdk=build/plugin-sdk/omnora-plugin-sdk
sample=examples/extensions/text-audit.omnora-plugin.json
"$sdk" validate "$sample"
"$sdk" graph "$sample" > build/plugin-sdk/example-graph.json
mkdir -p build/plugin-sdk/example-output
PYTHONPATH=worker python -m formabox apply-workflow build/plugin-sdk/example-graph.json \
  -i examples/plugin-sdk/input.txt -o build/plugin-sdk/example-output
```

验证成功退出 0；清单错误退出 1，解释写入 stderr；用法或环境错误退出 2。工具在临时目录调用桌面的实际安装校验，不修改应用插件目录。校验能确认清单权限、参数和结构，不能证明处理特定文件成功。使用同一份清单导出图，并通过实际 worker 用测试样本复跑，可检查中间产物、最终 `statistics.json` 和工作流报告。最后在界面中安装该清单、手动启用并提交一次，可另外验证应用的安装与任务交互。

本地 Worker 依赖已准备好时，运行自动烟测：

```sh
python examples/plugin-sdk/smoke.py "$sdk"
```
