import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageOps, PngImagePlugin

from formabox.core import execute
from formabox.image_palette import REPORT_NAME


def run(paths, output, **params):
    result = execute(dict(tool='image.palette', inputs=list(map(str, paths)), output=str(output), params=params),
                     lambda *_args, **_kw: None)
    return [Path(path) for path in result['files']]


def test_actual_cli_exact_colors_alpha_and_readable_png(tmp_path):
    source = tmp_path / '私人截图.png'
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text('Comment', 'Private PNG metadata')
    with Image.new('RGBA', (4, 2)) as image:
        image.putdata([(255, 0, 0, 255), (255, 255, 255, 0), (0, 255, 0, 128), (255, 0, 0, 255),
                       (0, 0, 255, 255), (255, 255, 0, 0), (230, 230, 230, 0), (0, 0, 255, 255)])
        image.save(source, pnginfo=metadata)
    original = source.read_bytes()
    proc = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'image.palette', '-i', str(source),
                           '-o', str(tmp_path / '输出'), '--param', 'colors=3'],
                          capture_output=True, encoding='utf-8', timeout=45)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = [json.loads(line) for line in proc.stdout.splitlines()][-1]
    assert result['event'] == 'result'
    png, json_path = map(Path, result['files'])
    payload = json.loads(json_path.read_text(encoding='utf-8'))
    assert json_path.name == REPORT_NAME
    assert payload['percent_basis'] == 'opacity_weight'
    row = payload['images'][0]
    assert row['sampled_pixels'] == 8 and row['visible_sampled_pixels'] == 5
    assert row['transparent_sampled_pixels'] == 3 and row['opacity_weight_total'] == 1148
    colors = row['colors']
    assert [item['hex'] for item in colors] == ['#0000FF', '#FF0000', '#00FF00']
    assert [item['sample_count'] for item in colors] == [2, 2, 1]
    assert [item['opacity_weight'] for item in colors] == [510, 510, 128]
    assert [item['percent'] for item in colors] == [44.43, 44.42, 11.15]
    with Image.open(png) as swatch:
        assert swatch.size == (620, 284) and swatch.format == 'PNG'
        assert not swatch.info
        for index, item in enumerate(colors):
            assert swatch.getpixel((235, 110 + 60 * index)) == tuple(item['rgb'])
            # The label lies inside the patch and has a contrasting ink value.
            with swatch.crop((40, 105 + 60 * index, 175, 137 + 60 * index)) as label:
                assert label.getcolors() and len(label.getcolors()) > 1
    assert source.read_bytes() == original
    assert '私人截图' not in json_path.read_text(encoding='utf-8')
    assert 'Private PNG metadata' not in json_path.read_text(encoding='utf-8')


def test_bounded_nearest_sampling_and_order_are_deterministic(tmp_path):
    large = tmp_path / 'gradient.png'
    with Image.linear_gradient('L').resize((900, 500)) as gradient:
        with ImageOps.colorize(gradient, '#C20A0A', '#031A8F') as colors:
            colors.save(large)
            # Output palette representatives have to occur in original pixels.
            observed = {rgb for _, rgb in colors.getcolors(256)}
    exif_source = tmp_path / 'upright.png'
    exif = Image.Exif()
    exif[274] = 6
    with Image.new('RGB', (14, 35), '#AADDEE') as second:
        second.save(exif_source, exif=exif)
    first, = run([large, exif_source], tmp_path / 'out', colors=4, swatch=False)
    second, = run([large, exif_source], tmp_path / 'out', colors=4, swatch=False)
    assert first.read_bytes() == second.read_bytes()
    gradient, upright = json.loads(first.read_text(encoding='utf-8'))['images']
    assert gradient['clustered'] and gradient['sample_size'] == [256, 142]
    assert all(tuple(item['rgb']) in observed for item in gradient['colors'])
    assert sum(item['sample_count'] for item in gradient['colors']) == 256 * 142
    assert sum(item['percent'] for item in gradient['colors']) == pytest.approx(100)
    assert upright['image_size'] == [35, 14]
    assert upright['colors'][0]['hex'] == '#AADDEE'
    assert upright['colors'][0]['percent'] == 100


def test_bad_animated_or_fully_transparent_reject_whole_batch(tmp_path):
    solid, empty = tmp_path / 'solid.png', tmp_path / 'transparent.png'
    animated, broken = tmp_path / 'animated.gif', tmp_path / 'broken.png'
    with Image.new('RGB', (20, 30), 'purple') as first, Image.new('RGB', (20, 30), 'orange') as second:
        first.save(solid)
        first.save(animated, save_all=True, append_images=[second], duration=80, loop=0)
    with Image.new('RGBA', (20, 20), (11, 21, 31, 0)) as transparent:
        transparent.save(empty)
    broken.write_text('not an image', encoding='utf-8')
    output = tmp_path / 'out'
    for invalid, error in [(empty, '完全透明'), (animated, '多帧'), (broken, '损坏')]:
        with pytest.raises(ValueError, match=error):
            run([solid, invalid], output)
        assert output.exists() and not list(output.iterdir())
