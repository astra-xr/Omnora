import json
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw

from formabox.core import Cancelled, execute
from formabox.image_contact_sheet import GAP, INDEX_NAME, LABEL_HEIGHT, MARGIN
import formabox.image_contact_sheet as contact


def fixture(path, color, *, size=(100, 80)):
    with Image.new('RGB', size, color) as image:
        image.save(path)
    return path


def run(paths, output, *, cancel=None, progress=None, **params):
    request = dict(tool='image.contact_sheet', inputs=list(map(str, paths)), output=str(output), params=params)
    if cancel:
        request['cancel'] = str(cancel)
    response = execute(request, progress or (lambda *_a, **_kw: None))
    return [Path(path) for path in response['files']]


def test_real_cli_pagination_and_default_index_privacy(tmp_path):
    inputs = tmp_path / 'private-sources'
    inputs.mkdir()
    colors = [(220, 10, 20), (10, 160, 40), (0, 10, 240), (180, 140, 25), (160, 20, 180)]
    sources = [fixture(inputs / f'个人资料-{number}.png', color) for number, color in enumerate(colors)]
    source_bytes = [path.read_bytes() for path in sources]
    output = tmp_path / 'output'
    command = [sys.executable, '-m', 'formabox', 'apply', 'image.contact_sheet', '--output', str(output),
               '--param', 'columns=2', '--param', 'rows=1', '--param', 'thumb_width=100', '--param', 'thumb_height=80']
    for source in sources:
        command += ['--input', str(source)]
    run_cli = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=60)
    assert run_cli.returncode == 0, run_cli.stdout + run_cli.stderr
    rows = [json.loads(line) for line in run_cli.stdout.splitlines()]
    assert rows[-1]['event'] == 'result'
    outputs = [Path(path) for path in rows[-1]['files']]
    assert [path.name for path in outputs] == ['contact-sheet-001.png', 'contact-sheet-002.png',
                                               'contact-sheet-003.png', INDEX_NAME]
    index_text = outputs[-1].read_text(encoding='utf-8')
    index = json.loads(index_text)
    assert index['version'] == 1
    assert [item['number'] for page in index['pages'] for item in page['items']] == [1, 2, 3, 4, 5]
    assert [item['column'] for page in index['pages'] for item in page['items']] == [1, 2, 1, 2, 1]
    assert all('name' not in item for page in index['pages'] for item in page['items'])
    assert '个人资料' not in index_text and 'private-sources' not in index_text
    assert '个人资料' not in run_cli.stdout and 'private-sources' not in run_cli.stdout
    for number, color in enumerate(colors):
        with Image.open(outputs[number // 2]) as sheet:
            assert sheet.mode == 'RGB' and sheet.format == 'PNG'
            assert sheet.size == (2 * MARGIN + 200 + GAP, 2 * MARGIN + 80 + LABEL_HEIGHT)
            col = number % 2
            x = MARGIN + col * (100 + GAP)
            assert sheet.getpixel((x + 50, MARGIN + 40)) == color
            label = sheet.crop((x, MARGIN + 80, x + 100, MARGIN + 80 + LABEL_HEIGHT))
            assert label.getextrema()[0][0] < 100  # built-in numbering drawn in each cell
    assert [path.read_bytes() for path in sources] == source_bytes


def test_exif_orientation_and_explicit_basename_index(tmp_path):
    folder = tmp_path / 'parent-private'
    folder.mkdir()
    source = folder / '练习图.png'
    exif = Image.Exif()
    exif[274] = 6
    exif[315] = 'PrivateAuthor'
    with Image.new('RGB', (20, 60), (10, 20, 231)) as image:
        ImageDraw.Draw(image).rectangle((0, 0, 19, 29), fill=(221, 15, 10))
        image.save(source, exif=exif)
    before = source.read_bytes()
    png, index = run([source], tmp_path / 'out', rows=1, columns=1, thumb_width=100,
                     thumb_height=80, include_names=True)
    with Image.open(png) as sheet:
        # A clockwise rotation takes the stored top (red) half to the right.
        assert sheet.getpixel((MARGIN + 35, MARGIN + 40)) == (10, 20, 231)
        assert sheet.getpixel((MARGIN + 65, MARGIN + 40)) == (221, 15, 10)
        assert sheet.getpixel((MARGIN + 50, MARGIN + 20)) == (242, 244, 248)
        assert not sheet.getexif() and 'exif' not in sheet.info
    contents = index.read_text(encoding='utf-8')
    assert json.loads(contents)['pages'][0]['items'][0]['name'] == source.name
    assert 'parent-private' not in contents and 'PrivateAuthor' not in contents
    assert source.read_bytes() == before


def test_bad_or_animated_second_image_publishes_nothing(tmp_path):
    source = fixture(tmp_path / 'input.png', 'green')
    broken = tmp_path / 'broken.png'
    broken.write_bytes(b'not an image')
    animated = tmp_path / 'animated.gif'
    with Image.new('RGB', (16, 16), 'red') as one, Image.new('RGB', (16, 16), 'blue') as two:
        one.save(animated, save_all=True, append_images=[two], duration=80, loop=0)
    for invalid, error in [(broken, '图片损坏'), (animated, '多帧')]:
        output = tmp_path / (invalid.stem + '-out')
        with pytest.raises(ValueError, match=error):
            run([source, invalid], output, rows=1, columns=1)
        assert output.exists() and not list(output.iterdir())


def test_pixel_budgets_and_cancel_avoid_publication(tmp_path, monkeypatch):
    source = fixture(tmp_path / 'input.png', 'green', size=(100, 80))
    output = tmp_path / 'out'
    with pytest.raises(ValueError, match='联系表尺寸'):
        run([source], output, rows=12, columns=8, thumb_width=512, thumb_height=512)
    assert not list(output.iterdir())
    monkeypatch.setattr(contact, 'MAX_BATCH_PIXELS', 10_000)
    with pytest.raises(ValueError, match='图片总像素'):
        run([source, source], output, rows=1, columns=1)
    assert not list(output.iterdir())
    monkeypatch.setattr(contact, 'MAX_BATCH_PIXELS', 100_000)
    cancel = tmp_path / 'cancel'
    def progress(event, **values):
        if event == 'progress' and values['current'] == 1:
            cancel.touch()
    with pytest.raises(Cancelled):
        run([source, source], output, rows=1, columns=1, cancel=cancel, progress=progress)
    assert not list(output.iterdir())
