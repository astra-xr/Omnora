import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw, ImageOps

from formabox.core import execute


def run(paths, output, **params):
    return execute(dict(tool='image.pad_canvas', inputs=list(map(str, paths)), output=str(output), params=params),
                   lambda *_args, **_kwargs: None)


def test_real_cli_exact_canvas_exif_and_original_rgba_pixels(tmp_path):
    source = tmp_path / '待补边.png'
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = 'source metadata'
    with Image.new('RGBA', (4, 7), (220, 150, 60, 126)) as image:
        draw = ImageDraw.Draw(image)
        draw.point((0, 0), fill=(20, 30, 10, 1))
        draw.point((3, 6), fill=(100, 120, 140, 0))
        image.save(source, exif=exif)
    before = source.read_bytes()
    proc = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'image.pad_canvas', '-i', str(source),
                           '-o', str(tmp_path / '输出'), '--param', 'width=8', '--param', 'height=6',
                           '--param', 'anchor=bottom_right'],
                          capture_output=True, encoding='utf-8', timeout=45)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    result = [json.loads(line) for line in proc.stdout.splitlines()][-1]
    assert result['event'] == 'result'
    png, = map(Path, result['files'])
    entry = result['details'][0]['image_pad_canvas']
    assert entry == dict(input_size=[7, 4], placed_size=[7, 4], output_size=[8, 6],
                         box=[1, 2, 8, 6], scaled=False)
    with Image.open(png) as got, Image.open(source) as original:
        assert got.mode == 'RGBA' and got.format == 'PNG' and got.size == (8, 6)
        assert not got.getexif()
        assert got.getpixel((0, 4)) == (0, 0, 0, 0)
        assert got.getpixel((3, 0)) == (0, 0, 0, 0)
        with got.crop(entry['box']) as actual, ImageOps.exif_transpose(original) as expected:
            assert actual.tobytes() == expected.tobytes()
    assert source.read_bytes() == before


def test_explicit_shrink_batch_keeps_ratio_and_never_enlarges(tmp_path):
    red, blue = tmp_path / 'red.png', tmp_path / 'blue.png'
    with Image.new('RGB', (12, 8), 'red') as large, Image.new('RGB', (2, 3), 'blue') as small:
        large.save(red)
        small.save(blue)
    result = run([red, blue], tmp_path / 'out', width=6, height=6, fit='shrink', anchor='center')
    assert [Path(path).name for path in result['files']] == ['padded-001.png', 'padded-002.png']
    first, second = [row['image_pad_canvas'] for row in result['details']]
    assert first['scaled'] is True and first['placed_size'] == [6, 4] and first['box'] == [0, 1, 6, 5]
    assert second['scaled'] is False and second['placed_size'] == [2, 3] and second['box'] == [2, 1, 4, 4]
    for output, color in zip(result['files'], [(255, 0, 0, 255), (0, 0, 255, 255)]):
        with Image.open(output) as png:
            assert png.size == (6, 6)
            assert png.getpixel((3, 3)) == color and png.getpixel((0, 0)) == (0, 0, 0, 0)


def test_without_opt_in_reject_oversized_late_image_atomically(tmp_path):
    small, large = tmp_path / 'small.png', tmp_path / 'large.png'
    with Image.new('RGB', (3, 4), 'red') as first, Image.new('RGB', (9, 4), 'blue') as second:
        first.save(small)
        second.save(large)
    output = tmp_path / 'out'
    with pytest.raises(ValueError, match='转正后放不进'):
        run([small, large], output, width=8, height=6)
    assert output.exists() and not list(output.iterdir())
    with pytest.raises(ValueError, match='画布或批量输出总像素过大'):
        run([small], output, width=6000, height=6000)
    assert not list(output.iterdir())


def test_bad_animated_and_known_high_bit_depth_inputs_refuse_silent_loss(tmp_path):
    valid, animation = tmp_path / 'valid.png', tmp_path / 'animated.gif'
    corrupt, depth = tmp_path / 'corrupt.png', tmp_path / 'high-depth.png'
    with Image.new('RGB', (4, 6), 'red') as first, Image.new('RGB', (4, 6), 'blue') as second:
        first.save(valid)
        first.save(animation, save_all=True, append_images=[second], duration=70, loop=0)
    with Image.new('I;16', (6, 6), 20_000) as image:
        image.save(depth)
    corrupt.write_bytes(b'bad png data')
    output = tmp_path / 'out'
    for invalid, reason in [(animation, '多帧'), (corrupt, '图像损坏'), (depth, '高位深')]:
        with pytest.raises(ValueError, match=reason):
            run([valid, invalid], output, width=10, height=10)
        assert not list(output.iterdir())
