import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw, ImageOps

from formabox.core import execute
from formabox.image_trim_border import REPORT_NAME
import formabox.image_trim_border as trim


def run(paths, output, **params):
    return execute(dict(tool='image.trim_border', inputs=list(map(str, paths)), output=str(output), params=params),
                   lambda *_args, **_kw: None)


def test_actual_cli_exif_upright_alpha_and_equal_margin(tmp_path):
    source = tmp_path / '旋转源.png'
    exif = Image.Exif()
    exif[274] = 6
    with Image.new('RGBA', (12, 9), (221, 222, 223, 0)) as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((3, 2, 7, 6), fill=(220, 10, 100, 255))
        draw.point((3, 2), fill=(12, 230, 80, 1))
        image.save(source, exif=exif)
    before = source.read_bytes()
    proc = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'image.trim_border', '-i', str(source),
                           '-o', str(tmp_path / '输出'), '--param', 'margin=1'],
                          capture_output=True, encoding='utf-8', timeout=45)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = [json.loads(line) for line in proc.stdout.splitlines()][-1]
    assert result['event'] == 'result'
    png, report = map(Path, result['files'])
    assert report.name == REPORT_NAME
    payload = json.loads(report.read_text(encoding='utf-8'))
    assert payload['coordinates'] == 'exif_upright_xyxy'
    entry = payload['images'][0]
    assert entry == result['details'][0]['image_trim_border']
    assert entry['box'] == [1, 2, 8, 9] and entry['kept_margin'] == 1
    assert entry['input_size'] == [9, 12] and entry['output_size'] == [7, 7]
    with Image.open(png) as got, Image.open(source) as original:
        assert got.format == 'PNG' and got.mode == 'RGBA'
        with ImageOps.exif_transpose(original).crop(entry['box']) as want:
            assert got.tobytes() == want.tobytes()
        assert not got.getexif()
        assert got.getpixel((5, 1)) == (12, 230, 80, 1)
    assert source.read_bytes() == before


def test_solid_mode_is_explicit_and_preserves_interior_white_pixels(tmp_path):
    source = tmp_path / 'same-color-edge.png'
    with Image.new('RGBA', (24, 20), 'white') as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((4, 3, 18, 15), fill=(221, 17, 19, 255))
        draw.point((8, 7), fill='white')
        draw.point((5, 0), fill=(248, 250, 249, 255))
        image.save(source)
    before = source.read_bytes()
    for mode, tolerance, reason, box in (
        ('transparent', 24, 'no_removable_border', [0, 0, 24, 20]),
        ('solid', 6, 'mixed_perimeter', [0, 0, 24, 20]),
        ('solid', 8, 'trimmed', [4, 3, 19, 16]),
    ):
        result = run([source], tmp_path / 'output', mode=mode, tolerance=tolerance, include_report=False)
        assert len(result['files']) == 1
        row = result['details'][0]['image_trim_border']
        assert row['box'] == box and row['status'] == reason
        with Image.open(result['files'][0]) as got:
            assert got.getpixel((8 - box[0], 7 - box[1])) == (255, 255, 255, 255)
            assert got.getpixel((9 - box[0], 7 - box[1])) == (221, 17, 19, 255)
    assert source.read_bytes() == before


def test_uniform_and_transparent_window_solid_mode_are_not_destroyed(tmp_path):
    uniform = tmp_path / 'uniform.png'
    window = tmp_path / 'window.png'
    with Image.new('RGBA', (28, 23), '#edfcff') as image:
        image.save(uniform)
        ImageDraw.Draw(image).rectangle((6, 5, 20, 17), fill=(32, 40, 60, 0))
        image.save(window)
    result = run([uniform, window], tmp_path / 'out', mode='solid')
    details = [item['image_trim_border'] for item in result['details'][:2]]
    assert all(row['box'] == [0, 0, 28, 23] and row['output_size'] == [28, 23] for row in details)
    assert [row['status'] for row in details] == ['uniform_image', 'empty_crop_prevented']
    with Image.open(result['files'][1]) as got:
        assert got.getpixel((10, 10))[3] == 0
        assert got.getpixel((0, 0))[3] == 255


def test_empty_animated_bad_and_over_limit_reject_batch_atomically(tmp_path, monkeypatch):
    valid, empty = tmp_path / 'valid.png', tmp_path / 'empty.png'
    animated, bad = tmp_path / 'animated.gif', tmp_path / 'not-image.png'
    with Image.new('RGBA', (40, 30), 'blue') as first, Image.new('RGBA', (40, 30), 'red') as second:
        first.save(valid)
        first.save(animated, save_all=True, append_images=[second], duration=70, loop=0)
    with Image.new('RGBA', (20, 20), (99, 50, 111, 0)) as no_content:
        no_content.save(empty)
    bad.write_text('text only', encoding='utf-8')
    output = tmp_path / 'out'
    for invalid, error in [(empty, '完全透明'), (animated, '多帧'), (bad, '损坏')]:
        with pytest.raises(ValueError, match=error):
            run([valid, invalid], output)
        assert output.exists() and not list(output.iterdir())
    monkeypatch.setattr(trim, 'MAX_BATCH_PIXELS', 1500)
    with pytest.raises(ValueError, match='总像素'):
        run([valid, valid], output)
    assert not list(output.iterdir())
    with pytest.raises(ValueError, match='tolerance'):
        run([valid], output, tolerance=25)
    assert not list(output.iterdir())
