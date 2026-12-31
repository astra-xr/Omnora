"""Measure text accuracy with the Windows package and generated, non-private inputs."""
import os
from pathlib import Path
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

from formabox.core import execute, exe
from formabox.imageops import bundled_engine


def edits(expected, actual):
    row = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        previous, row = row, [i]
        for j, right in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
    return row[-1]


def recognize(source, language, sample):
    original = source.read_bytes()
    result = execute(dict(tool='image.ocr', inputs=[str(source)], params={'language': language},
                          output=str(source.parent / 'out')), lambda *args, **kwargs: None)
    output, = result['files']
    assert source.read_bytes() == original
    actual = ''.join(Path(output).read_text(encoding='utf-8').split())
    expected = ''.join(sample.split())
    print(f'{source.stem} {language} {expected} -> {actual!r} edits={edits(expected, actual)}/{len(expected)}',
          flush=True)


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


if __name__ == '__main__':
    measure()
