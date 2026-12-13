import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image
import pytest

from formabox.core import execute


def _run(out, paths, **params):
    return execute(dict(tool='image.resolution_audit', output=str(out), inputs=list(map(str, paths)), params=params),
                   lambda *_args, **_kwargs: None)


def test_cli_checks_exif_pixels_and_ignores_bad_image(tmp_path):
    p = tmp_path / '隐私-扫描.jpg'
    q = tmp_path / '宽图.png'
    r = tmp_path / '坏图.jpeg'
    with Image.new('RGB', (36, 20)) as image:
        exif = image.getexif()
        exif[274] = 6
        image.save(p, exif=exif)
        image.save(q)
    r.write_bytes(b'not image')
    originals = {x: hashlib.sha256(x.read_bytes()).digest() for x in (p, q, r)}
    command = [sys.executable, '-m', 'formabox', 'apply', 'image.resolution_audit',
               '-i', str(p), '-i', str(q), '-i', str(r), '-o', str(tmp_path / 'report'),
               '--param', 'min_height=32', '--param', 'orientation=portrait']
    root = Path(__file__).resolve().parents[1]
    executed = subprocess.run(command, capture_output=True, text=True, timeout=20,
                              env={**os.environ, 'PYTHONPATH': str(root / 'worker'), 'PYTHONUTF8': '1'})
    assert executed.returncode == 0, executed.stdout + executed.stderr
    [report] = (tmp_path / 'report').rglob('*.json')
    data = report.read_text(encoding='utf-8')
    assert all(value not in data for value in (p.name, q.name, r.name, str(tmp_path)))
    payload = json.loads(data)
    assert payload['totals'] == {'pass': 1, 'mismatch': 1, 'unreadable': 1}
    a, b, c = payload['images']
    assert (a['width'], a['height'], a['orientation']) == (20, 36, 'portrait')
    assert b['issues'] == ['height_too_small', 'wrong_orientation']
    assert c['issues'] == ['invalid_or_unsupported']
    assert all(hashlib.sha256(x.read_bytes()).digest() == digest for x, digest in originals.items())


def test_inconsistent_limits_fail_without_report(tmp_path):
    p = tmp_path / 'a.png'
    with Image.new('L', (20, 20)) as image:
        image.save(p)
    o = tmp_path / 'out'
    with pytest.raises(ValueError, match='最小尺寸'):
        _run(o, [p], min_width='22', max_width='21')
    assert not list(o.rglob('*.json'))


def test_names_are_opt_in_and_multiframe_is_explicit(tmp_path):
    p = tmp_path / '动画.gif'
    with Image.new('RGB', (12, 12), 'red') as still, Image.new('RGB', (12, 12), 'blue') as second:
        still.save(p, save_all=True, append_images=[second], duration=100)
    o = tmp_path / 'out'
    result = _run(o, [p], include_names='true')
    assert result['files']
    [report] = o.rglob('*.json')
    [image] = json.loads(report.read_text(encoding='utf-8'))['images']
    assert image == dict(number=1, basename=p.name, status='unreadable', issues=['multiple_frames'])
