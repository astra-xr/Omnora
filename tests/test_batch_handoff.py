import hashlib
import json
import os
import random
import stat
import subprocess
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from formabox.core import execute


def run(tool, sources, destination, **params):
    return execute(dict(tool=tool, inputs=[str(path) for path in sources],
                        output=str(destination), params=params), lambda *args, **kwargs: None)


def test_copy_tree_and_zip_handoff_preserve_nested_and_empty(tmp_path):
    source = tmp_path / '资料'
    sub = source / '中文' / 'nested'
    sub.mkdir(parents=True)
    empty = source / '空'
    empty.mkdir()
    contents = b'\x00\x01contents\xff'
    (sub / 'name.bin').write_bytes(contents)
    plain = tmp_path / '独立.txt'
    plain.write_bytes(b'independent')
    (source / '.omnora-commit.json').write_text(str(tmp_path), encoding='utf-8')
    out = tmp_path / 'out'
    copy = Path(run('file.copy_tree', [source, plain], out)['files'][0])
    assert (copy / '资料/中文/nested/name.bin').read_bytes() == contents
    assert (copy / '资料/空').is_dir()
    assert (copy / '独立.txt').read_bytes() == b'independent'
    assert not (copy / '资料/.omnora-commit.json').exists()
    archive_path = Path(run('file.zip_handoff', [source, plain], out)['files'][0])
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert 'files/资料/空/' in names
        assert all(not name.startswith('/') and '..' not in name.split('/') for name in names)
        data = archive.read('SHA256-MANIFEST.json')
        assert str(tmp_path).encode('utf-8') not in data
        manifest = json.loads(data)
        assert manifest['algorithm'] == 'sha256'
        assert {row['path'] for row in manifest['files']} == {'files/资料/中文/nested/name.bin', 'files/独立.txt'}
        for entry in manifest['files']:
            body = archive.read(entry['path'])
            assert entry['bytes'] == len(body)
            assert entry['sha256'] == hashlib.sha256(body).hexdigest()
    assert (sub / 'name.bin').read_bytes() == contents


@pytest.mark.parametrize('tool', ['file.copy_tree', 'file.zip_handoff'])
def test_no_partial_result_for_collision(tmp_path, tool):
    first = tmp_path / 'first'
    second = tmp_path / 'second'
    first.mkdir()
    second.mkdir()
    a, b = first / 'abc.txt', second / 'ABC.txt'
    a.write_bytes(b'a')
    b.write_bytes(b'b')
    out = tmp_path / 'out'
    with pytest.raises(ValueError, match='相对路径冲突'):
        run(tool, [a, b], out)
    assert list(out.iterdir()) == []


@pytest.mark.parametrize('tool', ['file.copy_tree', 'file.zip_handoff'])
@pytest.mark.parametrize('link_kind', ['symlink', 'junction'] if os.name == 'nt' else ['symlink'])
def test_no_partial_result_for_directory_link(tmp_path, tool, link_kind):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'first.txt').write_bytes(b'local file')
    external = tmp_path / 'external'
    external.mkdir()
    protected = external / 'protected.txt'
    protected.write_bytes(b'outside the selection')
    link = source / 'outside-link'
    if link_kind == 'junction':
        subprocess.run([
            'powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
            "$ErrorActionPreference = 'Stop'; "
            'New-Item -ItemType Junction -Path $env:OMNORA_TEST_LINK -Target $env:OMNORA_TEST_TARGET | Out-Null',
        ], env={**os.environ, 'OMNORA_TEST_LINK': str(link), 'OMNORA_TEST_TARGET': str(external)},
            check=True, capture_output=True, timeout=15)
    else:
        try:
            link.symlink_to(external, target_is_directory=True)
        except NotImplementedError:
            pytest.skip('platform does not support symbolic links')
        except OSError as error:
            if getattr(error, 'winerror', None) != 1314:
                raise
            pytest.skip('Windows token lacks symbolic link privileges')

    out = tmp_path / 'out'
    try:
        if link_kind == 'junction':
            assert link.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
        else:
            assert link.is_symlink()
        assert (link / protected.name).read_bytes() == b'outside the selection'
        with pytest.raises(ValueError, match='不支持符号链接'):
            run(tool, [source], out)
        assert list(out.iterdir()) == []
        assert protected.read_bytes() == b'outside the selection'
    finally:
        if link_kind == 'junction':
            link.rmdir()
        else:
            link.unlink()


def test_real_oversize_image_shortlist_and_retry_from_original(tmp_path):
    noisy = tmp_path / 'noise.png'
    flat = tmp_path / 'flat.png'
    Image.frombytes('RGB', (96, 96), random.Random(91022).randbytes(96*96*3)).save(noisy)
    Image.new('RGB', (96, 96), 'beige').save(flat)
    original = noisy.read_bytes()
    out = tmp_path / 'out'
    first = run('image.compress', [noisy, flat], out, format='png', target_kib=1, keep_dimensions=True)
    outputs = [Path(path) for path in first['files']]
    oversized = first['details'][0]['image_target_retry']
    assert 'image_target_retry' not in first['details'][1]
    assert outputs[0].stat().st_size > 1024 >= outputs[1].stat().st_size
    with Image.open(outputs[0]) as candidate:
        assert candidate.size == (96, 96)
    assert Path(oversized['path']) == noisy
    verified = {key: oversized[key] for key in ('bytes', 'modified_ms')}
    second = run('image.compress', [noisy], out, format='png', target_kib=1, quality=60,
                 keep_oversize=True, retry_sources=[verified])
    result = Path(second['files'][0])
    assert len(second['files']) == 1
    assert result.parent != outputs[0].parent
    assert result.stat().st_size <= 1024
    assert noisy.read_bytes() == original
    noisy.write_bytes(original + b'changed')
    with pytest.raises(ValueError, match='原图自压缩后已变化'):
        run('image.compress', [noisy], out, format='png', target_kib=1, retry_sources=[verified])
    assert len(list(out.iterdir())) == 2
