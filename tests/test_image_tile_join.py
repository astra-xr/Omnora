import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageOps

from formabox.core import Cancelled, execute
import formabox.image_tile_join as join


def cli(tool, sources, output, *params):
    command = [sys.executable, '-m', 'formabox', 'apply', tool, '-o', str(output)]
    for path in sources:
        command += ['-i', str(path)]
    for option in params:
        command += ['--param', option]
    process = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=45)
    assert process.returncode == 0, process.stdout + process.stderr
    event = [json.loads(line) for line in process.stdout.splitlines()][-1]
    assert event['event'] == 'result'
    return [Path(path) for path in event['files']], event['details']


def run(sources, output, *, columns=0, progress=None, cancel=None):
    request = dict(tool='image.tile_join', inputs=list(map(str, sources)), output=str(output), params=dict(columns=columns))
    if cancel is not None:
        request['cancel'] = str(cancel)
    return execute(request, progress or (lambda *_a, **_k: None))


def png(path, size, color):
    with Image.new('RGBA', size, color) as image:
        image.save(path)
    return path


def test_actual_cli_split_join_odd_dimensions_lossless_with_shuffled_tiles(tmp_path):
    original = tmp_path / '奇数网格原图.png'
    exif = Image.Exif()
    exif[274] = 6
    with Image.new('RGBA', (9, 13)) as image:
        image.putdata([((x * 21 + y) % 256, (x + y * 17) % 256, (2 * x + y) % 256, (x * 9 + y) % 256)
                       for y in range(13) for x in range(9)])
        image.save(original, exif=exif)
    before = original.read_bytes()
    tiles, split_details = cli('image.tile_split', [original], tmp_path / '切片',
                               'rows=2', 'columns=4', 'include_index=false')
    assert len(tiles) == 8 and len(split_details) == 8
    original_tiles = [path.read_bytes() for path in tiles]
    shuffled = [tiles[index] for index in (7, 1, 6, 2, 5, 3, 4, 0)]
    joined, details = cli('image.tile_join', shuffled, tmp_path / '还原')
    assert details == [dict(image_tile_join=dict(rows=2, columns=4, size=[13, 9],
                                                column_widths=[3, 3, 3, 4], row_heights=[4, 5], order='names'))]
    with Image.open(joined[0]) as actual, Image.open(original) as raw, ImageOps.exif_transpose(raw) as expected:
        assert actual.format == 'PNG' and actual.mode == 'RGBA' and not actual.getexif()
        assert actual.size == expected.size and actual.tobytes() == expected.tobytes()
    assert original.read_bytes() == before
    assert [path.read_bytes() for path in tiles] == original_tiles


def test_manual_columns_place_inputs_in_selection_order(tmp_path):
    inputs = [png(tmp_path / name, size, color) for name, size, color in (
        ('d.png', (3, 2), (50, 60, 70, 0)), ('c.png', (4, 2), (70, 80, 90, 1)),
        ('b.png', (3, 3), (20, 30, 40, 255)), ('a.png', (4, 3), (100, 110, 120, 127)),
    )]
    result = run(inputs, tmp_path / 'out', columns=2)
    entry = result['details'][0]['image_tile_join']
    assert entry == dict(rows=2, columns=2, size=[7, 5], column_widths=[3, 4], row_heights=[2, 3], order='selection')
    with Image.open(result['files'][0]) as joined:
        assert joined.getpixel((0, 1)) == (50, 60, 70, 0)
        assert joined.getpixel((6, 1)) == (70, 80, 90, 1)
        assert joined.getpixel((0, 4)) == (20, 30, 40, 255)
        assert joined.getpixel((6, 4)) == (100, 110, 120, 127)


def test_missing_duplicate_mixed_dimensions_and_invalid_sources_publish_nothing(tmp_path):
    a = png(tmp_path / 'tile-r01-c01.png', (3, 2), 'red')
    b = png(tmp_path / 'tile-r01-c02.png', (4, 2), 'green')
    c = png(tmp_path / 'tile-r02-c01.png', (2, 3), 'blue')
    d = png(tmp_path / 'tile-r02-c02.png', (4, 3), 'purple')
    extra = png(tmp_path / 'extra.png', (7, 2), 'white')
    depth, nonpng, animated = [tmp_path / name for name in ('deep.png', 'not.png', 'movie.png')]
    with Image.new('I;16', (3, 2), 20_000) as image:
        image.save(depth)
    with Image.new('RGB', (3, 2), 'red') as first, Image.new('RGB', (3, 2), 'green') as second:
        first.save(nonpng, format='JPEG')
        first.save(animated, save_all=True, append_images=[second], duration=80, loop=0, format='PNG')
    out = tmp_path / 'out'
    for paths, columns, error in [
        ([a, d], 0, '坐标不完整'), ([a, a], 0, '重复'), ([a, extra], 0, '切片文件名|自动排列'),
        ([a, b, c], 2, '完整网格'), ([a, b, c, d], 2, '不一致'), ([a, extra], 2, '相差 1'),
        ([a, depth], 2, '高位深'), ([a, nonpng], 2, 'PNG'), ([a, animated], 2, '动画'),
    ]:
        with pytest.raises(ValueError, match=error):
            run(paths, out, columns=columns)
        assert out.exists() and not list(out.iterdir())


def test_budget_and_cancellation_prevent_atomic_publish(tmp_path, monkeypatch):
    first = png(tmp_path / 'tile-r01-c01.png', (12, 8), 'red')
    second = png(tmp_path / 'tile-r01-c02.png', (12, 8), 'green')
    output, marker = tmp_path / 'out', tmp_path / 'cancel'
    monkeypatch.setattr(join, 'MAX_PIXELS', 190)
    with pytest.raises(ValueError, match='总像素'):
        run([first, second], output)
    assert not list(output.iterdir())
    monkeypatch.setattr(join, 'MAX_PIXELS', 1000)
    def progress(event, **fields):
        if event == 'progress' and fields['current'] == 1:
            marker.touch()
    with pytest.raises(Cancelled):
        run([first, second], output, cancel=marker, progress=progress)
    assert not list(output.iterdir())
