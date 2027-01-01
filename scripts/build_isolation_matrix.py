"""Cross-check registry, source decorators and packaged parser routing offline."""
import argparse
import ast
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'worker/formabox'
OUTPUT = ROOT / 'docs/maintenance/ISOLATION-MATRIX-3.1.6.md'
PDF = {'pdf.render', 'pdf.binding_check', 'pdf.scan_quality', 'pdf.duplicate_page_report'}
TRANSFORM = {'pdf.split', 'pdf.split_groups', 'pdf.select', 'pdf.compress', 'pdf.text'}
MEDIA_PROBE = set('audio.trim video.trim video.gif video.snapshot audio.timeline audio.transcribe subtitle.extract'.split())


def implementations():
    result = {}
    for path in sorted(WORKER.glob('*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        for fn in tree.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            for tag in fn.decorator_list:
                if isinstance(tag, ast.Call) and getattr(tag.func, 'id', None) == 'tool':
                    key = ast.literal_eval(tag.args[0])
                    if key in result:
                        raise ValueError('工具 ID 重复 ' + key)
                    result[key] = f'[{fn.name}](../../worker/formabox/{path.name}#L{fn.lineno})'
    return result


def route(key, engines):
    if key == 'pdf.merge':
        return 'A · 同一合并任务内的指定 PDF'
    if key in PDF | TRANSFORM:
        return 'A · PDF 逐文档'
    if key == 'folder.batch':
        return 'W · 按子工具分派'
    if key == 'privacy.office_copy':
        return 'W + A · Office 正文提取'
    partial = [name for name in engines if name in ('ffmpeg', 'whisper-cli', 'tesseract', 'LibreOffice')]
    if partial:
        return 'W + A · ' + ' / '.join(partial)
    return 'W'


def render():
    sys.path.insert(0, str(WORKER.parent))
    try:
        from formabox.preflight_media import PDF_INPUTS, IMAGE_INPUTS
    finally:
        sys.path.pop(0)
    manifest = json.loads((ROOT / 'docs/tools-manifest.json').read_text(encoding='utf-8-sig'))
    functions = implementations()
    keys = {item['id'] for item in manifest}
    if len(manifest) != 185 or len(keys) != len(manifest) or keys != functions.keys():
        raise ValueError(f'工具清单和源码不一致，请复核 {sorted(keys ^ functions.keys())}')
    if not PDF | MEDIA_PROBE | PDF_INPUTS | IMAGE_INPUTS <= keys:
        raise ValueError('隔离或预检规则包含未注册工具')
    reader = (WORKER / 'pdfreader.py').read_text(encoding='utf-8')
    export = 'A · 逐文档导出' if 'isolated_export(broker,' in reader else 'W'
    rows = [f"""# 万象 3.1.6 本地解析入口矩阵

由 [生成器](../../scripts/build_isolation_matrix.py) 对照工具清单、源码装饰器与预检集合生成。共 {len(keys)} 项。执行列是人工核对的路由规则，不能证明所有间接调用已隔离。行号或预检变化后应重跑生成器，隔离策略变化还需人工复核。

- W 表示普通 worker 路径，含非解析任务及尚无 OS 隔离证据的分支。Job Object 只管理进程。
- A 表示 Windows 正确随包时指定环节走 AppContainer。W + A 只覆盖指定引擎或提取环节，其他读写、辅助解析及可选分支仍按 W 对待。
- 源码运行和外置引擎不继承随包保证，统一按 W 或外部普通进程对待。引擎列来自清单，空项不代表无依赖。
- 预检列限 [inspect_document](../../worker/formabox/preflight_media.py) 的独立解析分支。其余入口仍有参数、格式或路径检查。

## 其他入口

|入口|随包边界|复核位置|
|---|---|---|
|阅读器打开、首屏、翻页、搜索、批注读取、文字及批注预检|A · 逐文档|[reader](../../worker/formabox/pdfreader.py)|
|阅读器批注、选页、命中页副本和复习包|{export}|[reader](../../worker/formabox/pdf_reader_sandbox.py)|
|页面工作台 PDF 与单帧图缩略图|A · 逐文档|[preview_pages](../../worker/formabox/pdfworkbench.py)|
|PDF 压缩预览、跨页切线|W|[preview_compression](../../worker/formabox/pdfworkbench.py) / [preview_spread](../../worker/formabox/pdf_spread_preview.py)|
|图片编辑、隐私、扫描预览和选区|W|[preview_tool](../../worker/formabox/studio_preview.py) / [编辑器](../../worker/formabox/imageworkbench.py)|
|视频帧、音频探测预览|W + A · ffmpeg|[preview_tool](../../worker/formabox/studio_preview.py)|
|项目和资料库搜索、正文索引|W|[索引](../../worker/formabox/local_index.py)|
|拖入、工作流预览和 CSV 表头|W · 桌面端也需单独复核|[命令路由](../../worker/formabox/__main__.py)|
|文档查看、集合搜索、正文比较|W · 未核实全链路隔离|[命令路由](../../worker/formabox/__main__.py)|

## 工具

|工具 ID|执行|预检|声明引擎|源码|
|---|---|---|---|---|"""]
    for item in manifest:
        key = item['id']
        engines = item.get('engines', [])
        pre = ('A · PDF 页数' if key in PDF_INPUTS - {'pdf.decrypt'} else 'W · PDF' if key in PDF_INPUTS
               else 'W · Pillow' if key in IMAGE_INPUTS else 'A · ffmpeg' if key in MEDIA_PROBE else '—')
        rows.append(f"|{key}|{route(key, engines)}|{pre}|{', '.join(engines) or '—'}|{functions[key]}|")
    return '\n'.join(rows) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    opts = parser.parse_args()
    result = render()
    if opts.check:
        if OUTPUT.read_text(encoding='utf-8') != result:
            parser.error('隔离矩阵与源码不一致')
    else:
        OUTPUT.write_text(result, encoding='utf-8', newline='\n')
    print(OUTPUT.name)
