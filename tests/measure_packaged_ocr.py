"""Measure text accuracy with the Windows package and generated, non-private inputs."""
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont, ImageOps

from formabox.core import execute, exe
from formabox.imageops import bundled_engine


def edits(expected, actual):
    row = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        previous, row = row, [i]
        for j, right in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
    return row[-1]


def recognize(source, language, sample, preparation=0):
    original = source.read_bytes()
    start = perf_counter()
    result = execute(dict(tool='image.ocr', inputs=[str(source)], params={'language': language},
                          output=str(source.parent / 'out')), lambda *args, **kwargs: None)
    seconds = perf_counter() - start
    output, = result['files']
    assert source.read_bytes() == original
    actual = ''.join(Path(output).read_text(encoding='utf-8').split())
    expected = ''.join(sample.split())
    errors = edits(expected, actual)
    print(f'{source.stem} {language} {expected} -> {actual!r} edits={errors}/{len(expected)} '
          f'cer={errors / len(expected):.4f} ocr_ms={seconds * 1000:.1f} prep_ms={preparation * 1000:.1f}', flush=True)
    return errors, len(expected), seconds + preparation


def variants(root, font_dir):
    size = 48
    cases = [('low', '万象本地文字识别测试', 160, 189, 0),
             ('skew', '扫描文件校对测试', 0, 255, 3),
             ('mixed', '文件编号 A37 PDF 2026', 0, 255, 0)]
    totals = {}
    for filename in ('msyh.ttc', 'simsun.ttc', 'simhei.ttf'):
        if not (font_dir / filename).is_file():
            print(f'SKIP missing font {filename}', flush=True)
            continue
        font = ImageFont.truetype(str(font_dir / filename), size)
        for label, sample, ink, paper, angle in cases:
            source = root / f'{filename}-{label}.png'
            candidate = source.with_stem(source.stem + '-candidate')
            x, y, right, bottom = font.getbbox(sample)
            with Image.new('L', (right - x + 2 * size, bottom - y + 2 * size), paper) as image:
                ImageDraw.Draw(image).text((size - x, size - y), sample, font=font, fill=ink)
                with image.rotate(angle, Image.Resampling.BICUBIC, expand=True, fillcolor=paper) as scan:
                    scan.save(source)
            start = perf_counter()
            with Image.open(source) as original, ImageOps.autocontrast(original) as corrected:
                dims = tuple(round(value * 32 / size) for value in original.size)
                with corrected.resize(dims, Image.Resampling.LANCZOS) as reduced:
                    reduced.save(candidate)
            elapsed = perf_counter() - start
            for language in ('chi_sim+eng', 'chi_sim'):
                for name, path, prep in [('raw', source, 0), ('candidate', candidate, elapsed)]:
                    errors, count, duration = recognize(path, language, sample, prep)
                    data = totals.setdefault((name, language), [0, 0, 0, 0])
                    data[0] += errors
                    data[1] += count
                    data[2] += duration
                    data[3] += 1
    for (name, lang), (errors, count, duration, n) in sorted(totals.items()):
        print(f'variants {name} {lang} n={n} edits={errors}/{count} cer={errors / count:.4f} '
              f'mean_ms={duration * 1000 / n:.1f}', flush=True)


def measure():
    package = Path(sys.executable).resolve().parents[1]
    assert exe('tesseract') == bundled_engine('tesseract')
    assert Path(exe('tesseract')).resolve().is_relative_to(package)
    assert (package / 'OmnoraOcrSandbox.exe').is_file()
    font_file = Path(os.environ['SystemRoot']) / 'Fonts/msyh.ttc'
    samples = ('万象本地文字识别测试', '扫描文件 PDF 2026', '文档处理工具\n中文识别测试')
    with tempfile.TemporaryDirectory(prefix='ocr-sizes-') as directory:
        root = Path(directory)
        for size in (16, 32, 64, 96):
            font = ImageFont.truetype(str(font_file), size)
            for index, sample in enumerate(samples):
                source = root / f'文字样本-{size}-{index}.png'
                spacing = size // 2
                with Image.new('L', (1, 1)) as canvas:
                    x, y, w, h = ImageDraw.Draw(canvas).multiline_textbbox(
                        (0, 0), sample, font=font, spacing=spacing)
                with Image.new('RGB', (w - x + size * 2, h - y + size * 2), 'white') as image:
                    ImageDraw.Draw(image).multiline_text((size - x, size - y), sample,
                                                        font=font, fill='black', spacing=spacing)
                    image.save(source)
                    if size > 32:
                        scaled = source.with_stem(source.stem + '-scaled')
                        dims = tuple(round(value * 32 / size) for value in image.size)
                        with image.resize(dims, Image.Resampling.LANCZOS) as small:
                            small.save(scaled)
                for language in ('chi_sim+eng', 'chi_sim'):
                    recognize(source, language, sample)
                if size > 32:
                    recognize(scaled, 'chi_sim+eng', sample)
        variants(root, font_file.parent)


if __name__ == '__main__':
    measure()
