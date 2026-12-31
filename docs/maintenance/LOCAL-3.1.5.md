# 万象 3.1.5 本地开发记录

2026-12-31，Windows x64。本机工作区没有 Git 元数据。基线为 [3.1.4 正式版](RELEASE-3.1.4.md)发布后的本地源码，包含上轮 PDF 转 PNG 隔离。未推送、未运行线上工作流、未发布安装包或变更官网。开发目录与此前各版本分开。

## 本机试用

直接启动 `build/Omnora-3.1.5-dev/Omnora.exe`。根目录的日常启动器仍指向 3.1.3-SG208。常规启动会使用当前用户的本地设置和任务数据。测试使用自检参数及单独临时目录，保留原有版本。

1. 在页面工作台选择 PDF 和图片。多份文件按输入顺序生成缩略图。工作台总容量 300 页，每批最多选择 32 个文件。仅支持单帧图片，多帧 TIFF 应先拆分。
2. 运行「PDF 纸张与装订检查」或「PDF 扫描质量初筛」，用 `2,1,3` 核对源页顺序、纸型和旋转。上限 150 个不同源页。可选的方向估计只处理前 20 个选页，低置信度仍显示未知。
3. 「PDF 疑似重复页检查」最多 500 页、128 MiB。报告按可见缩略图、物理尺寸及旋转分组。相同缩略图不代表原页内容完全相同，需人工复核。不会删除页面。
4. 「PDF 转 PNG」按指定页序导出，允许重复页。单份 PDF 一次最多导出 10000 张，单页最多 8000 万像素。可分段处理或降低 DPI。
5. 在阅读器中打开有旋转页和批注的 PDF，检查目录、页码标签、文字与搜索高亮。切换文件再打开，核对续读位置。文档变化后不沿用旧位置。批注预检只显示统计，实际导出另行确认。

## 本地构建

使用 Qt 6.8.3 MSVC x64、Visual Studio 2022、已有 Go 1.27.5 和项目内 vendor 依赖；Python 3.13.17 开发环境与随包 Python 分别核验。使用独立的源码副本避免 Qt 递归扫描历史构建。构建前同步源码，变更后同步并增量重编。下列步骤只针对 3.1.5 的开发目录。

```powershell
$d = '.dev/p315'
$app = 'build/Omnora-3.1.5-dev'
$env:GOPROXY = 'off'
$env:GOTOOLCHAIN = 'local'
robocopy.exe . "$d/src" /e /xj /mt:4 /r:1 /w:1 /xd .dev .venv build .git .pytest_cache __pycache__ formabox_worker.egg-info /xf Omnora.exe
cmake -S "$d/src" -B "$d/release" -G "Visual Studio 17 2022" -A x64 `
  "-DCMAKE_PREFIX_PATH=D:/Assembler/Qt/6.8.3/msvc2022_64" `
  "-DOMNORA_GO_EXECUTABLE:FILEPATH=D:/tool/FormaBox/.dev/sg110/go/bin/go.exe" `
  "-DOMNORA_LAUNCHER_DIR:STRING=build/Omnora-3.1.5-dev" -DOMNORA_BUILD_TESTS=ON
$env:CL = '/MP4'
cmake --build "$d/release" --config Release --parallel 4 -- /p:CL_MPCount=4
cmake --build "$d/release" --config Release --target Omnora --parallel 4 -- /p:CL_MPCount=4
cmake --install "$d/release" --config Release --prefix "$app"
```

开发目录沿用本机 3.1.4 开发版的 Python、引擎、许可证与 Visual C++ 运行库。桌面、CLI、隔离启动器和附属模块由本轮项目编译。同步 `worker` 时排除 `__pycache__` 与旧的可编辑安装元数据。测试前核对随包解释器的实际导入路径。不要将开发目录当作正式安装包。

## 离线核对

阅读器优化后的本地 `Omnora.exe` 的 SHA-256 为 `e88ba9705cac52dc3b0b1978720a53a82b504773d004c10a1f6adef7b79d5e24`。用 `scripts/runtime_sbom.py` 生成 `build/Omnora-3.1.5-dev.cdx.json`，再加 `--check` 离线复算。两次输出均为 `3.1.5 22619 446d0bedda0c821e5fcc54c34f512c99ae71244d8d20b51d0f954ab6e4ba7819`。对比第一批清单，仅 `Omnora.exe`、`pdfreader.py`、`pdf_reader_sandbox.py`、`pdf_sandbox.py` 和 `office_guard.py` 有变化。运行后目录可能新增缓存，以上清单只对应验收时的本机文件，不提供正式签名。

## 隔离范围

预览每份输入都需要暂存运行库和原件副本，多个文件依次处理。单文件预览上限保留 60 秒，多文件每多一份增加 5 秒，总计最多 215 秒。隔离进程一次返回最多 64 页、256 MiB 原始 RGB；检查报告只保留必要的统计。图片插页由单独的图片解码进程生成白底缩略图。源文件名和目录不传给解析器。

第二批增加阅读器隔离。首屏与文档信息合并后，后续每次渲染最多 4 页，桌面缓存最多 24 页。切换文件或版本变化后，先按新文档核对显示位置。搜索坐标与批注在进入显示缓存前验证。批注副本、选页副本与复习包的实际导出仍由普通 worker 处理。

工作台合成、压缩预览、OCR、其他图片工具和压缩包仍需分批处理。强退后磁盘副本、多任务低空间、干净系统、签名、升级和回滚仍需验收。[测试记录](../TESTING.md) · [安全边界](../SECURITY.md) · [下一步](NEXT.md)
