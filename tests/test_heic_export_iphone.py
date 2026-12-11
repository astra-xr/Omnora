"""Opt-in round trip for an existing upstream iPhone portrait HEIC."""
import hashlib
import os
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

from formabox.core import execute


def test_export_actual_rotated_iphone_heic(tmp_path):
    sample = os.getenv('OMNORA_TEST_IPHONE_HEIC')
    if not sample:
        pytest.skip('set OMNORA_TEST_IPHONE_HEIC to the pinned upstream fixture')
    heif = pytest.importorskip('pillow_heif')
    if not heif.libheif_info().get('HEIF'):
        pytest.skip('pillow-heif has no available HEVC encoder')
    heif.register_heif_opener()
    path = Path(sample)
    original = path.read_bytes()
    assert hashlib.sha256(original).hexdigest() == '73f604d7353df4848505a1f45a5517f736857fe047372f95c2f3d671df92c22c'
    with Image.open(path) as image:
        assert image.getexif().get(271) == 'Apple' and image.getexif().get(272, '').startswith('iPhone')
        assert image.info['original_orientation'] == 6 and image.getexif().get(274, 1) == 1
        assert image.size == (3024, 4032)
        reference = image.convert('RGB').resize((96, 128))
    result = execute({'tool': 'image.heic', 'inputs': [str(path)], 'output': str(tmp_path / 'out'),
                      'params': {'quality': 90}}, lambda *_args, **_kwargs: None)
    output, = map(Path, result['files'])
    with Image.open(output) as image:
        assert image.format == 'HEIF' and image.size == (3024, 4032) and image.n_frames == 1
        assert image.getexif().get(274, 1) == 1
        rendered = image.convert('RGB').resize((96, 128))
    assert max(ImageStat.Stat(ImageChops.difference(reference, rendered)).mean) < 4
    inverted = reference.transpose(Image.Transpose.ROTATE_180)
    assert sum(ImageStat.Stat(ImageChops.difference(inverted, rendered)).mean) > 16
    assert path.read_bytes() == original
