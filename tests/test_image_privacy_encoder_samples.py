"""Optional independent encoders and opt-in licensed real camera fixture."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from PIL import Image, ImageOps, features

from formabox.image_privacy_avif import AvifContainer
from formabox.image_privacy_formats import jpeg_blocks
from test_image_privacy import encoded_chunks, fingerprint, run


def pixels(path):
    with Image.open(path) as image:
        display = ImageOps.exif_transpose(image).convert('RGBA')
        return display.size, display.tobytes(), image.info.get('icc_profile')


@pytest.mark.parametrize('encoder', ['libaom-av1', 'librav1e'])
def test_ffmpeg_avif_encoding_is_preserved(encoder, tmp_path):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg or not features.check('avif'):
        pytest.skip('requires FFmpeg and AVIF-capable Pillow')
    encoders = subprocess.run([ffmpeg, '-hide_banner', '-encoders'], capture_output=True, text=True,
                              check=True, timeout=15)
    if not any(encoder in line.split()[:2] for line in encoders.stdout.splitlines()):
        pytest.skip(f'FFmpeg has no {encoder} encoder')
    source = tmp_path / 'pattern.png'
    original = tmp_path / f'{encoder}.avif'
    with Image.new('RGB', (48, 32)) as image:
        image.putdata([((x * 13) % 256, (y * 17) % 256, ((x+y) * 29) % 256)
                       for y in range(32) for x in range(48)])
        image.save(source)
    subprocess.run([ffmpeg, '-v', 'error', '-threads', '1', '-i', str(source),
                    '-pix_fmt', 'yuv420p', '-frames:v', '1', '-c:v', encoder, '-threads', '1',
                    str(original)], check=True, capture_output=True, timeout=30)
    before = original.read_bytes()
    copies, report = run([original], tmp_path / 'result')
    assert report['counts'] == {'success': 1}
    assert report['images'][0]['pixels_match']
    assert original.read_bytes() == before
    assert pixels(copies[0]) == pixels(original)

    def bitstreams(data):
        parsed = AvifContainer(data)
        return {i: data[extent.start:extent.end] for i, extent in parsed.extents.items()
                if parsed.items[i].kind == b'av01'}

    streams = bitstreams(before)
    assert streams and all(streams.values())
    assert bitstreams(copies[0].read_bytes()) == streams


@pytest.mark.parametrize('options,magic,compression', [
    ({'big_tiff': True}, b'II+\x00', 1),
    ({'compression': 'group4'}, b'II*\x00', 4),
])
def test_special_tiff_fails_closed_even_with_rewrite(tmp_path, options, magic, compression):
    if compression == 4 and not features.check('libtiff'):
        pytest.skip('requires libtiff compression')
    source = tmp_path / 'scientific-or-bilevel.tiff'
    with Image.new('1', (63, 51)) as image:
        image.putdata([(x ^ y) % 3 == 0 for y in range(51) for x in range(63)])
        image.save(source, description='private acquisition', **options)
    original = source.read_bytes()
    assert original.startswith(magic)
    with Image.open(source) as image:
        assert image.tag_v2[259] == compression
        image.load()
    copies, report = run([source], tmp_path / 'result', allow_tiff_rewrite=True)
    assert not copies and report['counts'] == {'failed': 1}
    assert source.read_bytes() == original


def test_real_fujifilm_makernote_cleanup(tmp_path):
    path = os.getenv('OMNORA_TEST_FUJIFILM_EXIF_SAMPLE')
    if not path:
        pytest.skip('set OMNORA_TEST_FUJIFILM_EXIF_SAMPLE to the licensed pinned fixture')
    source = Path(path)
    before = source.read_bytes()
    assert hashlib.sha256(before).hexdigest() == '40afc753b4e83d72cfa1080ae7a10310e0fcbb9e4f6ebdf32c7b2f1553c83fe3'
    with Image.open(source) as image:
        note = image.getexif().get_ifd(34665)[37500]
        assert isinstance(note, bytes) and len(note) >= 100
    copies, report = run([source], tmp_path / 'result')
    assert report['counts'] == {'success': 1}
    assert report['images'][0]['removed']['maker'] >= 1
    after = copies[0].read_bytes()
    assert note in before and note not in after
    assert source.read_bytes() == before
    assert fingerprint(source) == fingerprint(copies[0])
    assert pixels(source) == pixels(copies[0])
    assert encoded_chunks(source, jpeg_blocks) == encoded_chunks(copies[0], jpeg_blocks)
