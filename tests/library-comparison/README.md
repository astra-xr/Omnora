# 复跑：资料库配置备份、引用交集、任务产物血缘

使用与万象相同的 Qt 6 开发工具；不需要界面、网络或真实用户资料。

```sh
cmake -S tests/library-comparison -B build/library-comparison -DCMAKE_PREFIX_PATH="<Qt 6>"
cmake --build build/library-comparison --config Release
ctest --test-dir build/library-comparison -C Release --output-on-failure
```

测试创建临时的真实 ProjectCatalog，检查同引用交集、增减与设置冲突、备份不覆盖和不保存文件/成员身份，随后创建真实项目任务记录并验证上下游双向对应。同名不同路径的文件不会制造血缘边。
