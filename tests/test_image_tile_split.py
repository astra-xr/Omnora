import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageOps

from formabox.core import Cancelled, execute
from formabox.image_tile_split import COORDINATES, INDEX_NAME


def run(paths, output, *, cancel=None, progress=None, **params):
    request = dict(tool='image.tile_split', inputs=list(map(str, paths)), output=str(output), params=params)
    if cancel is not None:
        request['cancel'] = str(cancel)
    return execute(request, progress or (lambda *_a, **_k: None))


def test_real_cli_odd_grid_reconstructs_every_upright_pixel(tmp_path):
    source = tmp_path / '私有原图.png'
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = 'Source name must not be exported'
    with Image.new('RGBA', (7, 11)) as original:
        original.putdata([((x * 13 + y * 5) % 256, (x * 5 + y * 25) % 256,
                           (x * 9 + y * 79) % 256, (x * 128 + y * 59) % 256)
                          for y in range(11) for x in range(7)])
        original.save(source, exif=exif)
    before = source.read_bytes()
    proc = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'image.tile_split',
                           '-i', str(source), '-o', str(tmp_path / '输出'),
                           '--param', 'rows=3', '--param', 'columns=4'],
                          capture_output=True, encoding='utf-8', timeout=45)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    event = [json.loads(line) for line in proc.stdout.splitlines()][-1]
    assert event['event'] == 'result'
    files = [Path(path) for path in event['files']]
    assert len(files) == 13 and files[-1].name == INDEX_NAME
    content = files[-1].read_text(encoding='utf-8')
    index = json.loads(content)
    assert index['coordinates'] == COORDINATES and index['image_size'] == [11, 7]
    assert index['rows'] == 3 and index['columns'] == 4
    assert '私有原图' not in content and 'Source name' not in content
    assert [entry['file'] for entry in index['tiles']] == [path.name for path in files[:-1]]
    seen = [0] * (11 * 7)
    with Image.new('RGBA', (11, 7)) as reconstructed, Image.open(source) as original:
        for i, (entry, path) in enumerate(zip(index['tiles'], files[:-1])):
            row, column = divmod(i, 4)
            assert (entry['row'], entry['column']) == (row + 1, column + 1)
            assert entry == event['details'][i]['image_tile_split']
            left, top, right, bottom = entry['box']
            assert (right - left) in (2, 3) and (bottom - top) in (2, 3)
            for y in range(top, bottom):
                for x in range(left, right):
                    seen[y * 11 + x] += 1
            with Image.open(path) as tile:
                assert not tile.getexif() and tile.format == 'PNG' and tile.mode == 'RGBA'
                assert tile.size == (right - left, bottom - top)
                reconstructed.paste(tile, (left, top))
        with ImageOps.exif_transpose(original) as expected:
            assert reconstructed.tobytes() == expected.tobytes()
    assert set(seen) == {1}  # no gaps or duplicated boundary pixels
    assert source.read_bytes() == before


def test_single_axis_grid_can_skip_json_and_uses_transparent_pixels(tmp_path):
    source = tmp_path / 'input.png'
    with Image.new('RGBA', (8, 2), (31, 71, 131, 0)) as im:
        im.save(source)
    result = run([source], tmp_path / 'out', rows=1, columns=8, include_index=False)
    assert len(result['files']) == 8
    for number, path in enumerate(result['files']):
        with Image.open(path) as tile:
            assert tile.size == (1, 2) and tile.getpixel((0, 0)) == (31, 71, 131, 0)
        assert result['details'][number]['image_tile_split']['box'] == [number, 0, number + 1, 2]


def test_grid_bounds_and_unsupported_inputs_never_publish(tmp_path):
    source, animated, corrupt = tmp_path / 'input.png', tmp_path / 'animated.gif', tmp_path / 'bad.png'
    with Image.new('RGB', (3, 2), 'red') as im, Image.new('RGB', (3, 2), 'green') as second:
        im.save(source)
        im.save(animated, save_all=True, append_images=[second], duration=80, loop=0)
    corrupt.write_bytes(b'broken input')
    output = tmp_path / 'out'
    for paths, rows, columns, message in [
        ([source], 2, 4, '空切片'), ([source], 1, 1, '总块数'), ([source], 16, 16, '总块数'),
        ([source, source], 2, 2, '数量'),
        ([animated], 2, 2, '动画'), ([corrupt], 2, 2, '损坏'),
    ]:
        with pytest.raises(ValueError, match=message):
            run(paths, output, rows=rows, columns=columns)
        assert output.exists() and not list(output.iterdir())


def test_cancelling_after_first_tile_discards_the_staged_output(tmp_path):
    source = tmp_path / 'base.png'
    with Image.new('RGB', (24, 12), 'white') as image:
        image.save(source)
    output, marker = tmp_path / 'out', tmp_path / 'cancel'
    def progress(event, **details):
        if event == 'progress' and details['current'] == 1:
            marker.touch()
    with pytest.raises(Cancelled):
        run([source], output, rows=2, columns=3, cancel=marker, progress=progress)
    assert not list(output.iterdir())
