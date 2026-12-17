import hashlib
import json
import os
import random
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

import pytest
from PIL import Image

from formabox import batch_handoff, delivery_verify, folder_hash_manifest
from formabox.core import Context, execute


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


def test_zip_and_reader_share_inclusive_limits_and_roll_back_overflow(tmp_path, monkeypatch):
    source = tmp_path / '资料'
    (source / '空').mkdir(parents=True)
    (source / '一').write_bytes(b'abc')
    (source / '二').write_bytes(b'de')
    first = Path(run('file.zip_handoff', [source], tmp_path / 'baseline')['files'][0])
    with zipfile.ZipFile(first) as packed:
        marker_size = packed.getinfo(batch_handoff.MANIFEST).file_size
        # Small archive without a comment: 22 bytes follow the central directory.
        directory_size = first.stat().st_size - packed.start_dir - 22
    limits = [
        (folder_hash_manifest, 'MAX_FILE_BYTES', 3, '大小上限'),
        (folder_hash_manifest, 'MAX_TOTAL_BYTES', 5, '大小上限'),
        (delivery_verify, 'MAX_ZIP_ENTRIES', 5, '条目'),
        (delivery_verify, 'MAX_MANIFEST', marker_size, '清单超过'),
        (delivery_verify, 'MAX_ZIP_DIRECTORY', directory_size, '目录记录'),
    ]
    for module, key, bound, _ in limits:
        monkeypatch.setattr(module, key, bound)
    accepted = run('file.zip_handoff', [source], tmp_path / 'zip')['files']
    report, = run('file.verify_zip_handoff', accepted, tmp_path / 'checks')['files']
    result = json.loads(Path(report).read_bytes())
    assert result['verdict'] == 'match' and result['counts']['matched'] == 2
    for module, key, bound, message in limits:
        out = tmp_path / key
        with monkeypatch.context() as patch:
            patch.setattr(module, key, bound - 1)
            if key != 'MAX_ZIP_DIRECTORY':
                patch.setattr(batch_handoff, '_write_exact', lambda *a, **kw: pytest.fail('payload read'))
            with pytest.raises(ValueError, match=message):
                run('file.zip_handoff', [source], out)
        assert not list(out.iterdir())
    assert (source / '一').read_bytes() == b'abc' and (source / '二').read_bytes() == b'de'


def test_zip_path_budget_includes_files_prefix(tmp_path):
    # POSIX can have a much lower absolute path limit. Test the format bound
    # independently of the host filesystem with 64 portable components.
    source = tmp_path / 'file'
    source.touch()
    member = PurePosixPath(*(['d' * 255] * 63), 'f' * 250)
    assert len(f'files/{member}') == 16_384
    ctx = Context(tmp_path)
    batch_handoff._plan_zip(ctx, [(source, member, source.stat())])
    with pytest.raises(ValueError, match='路径超过'):
        batch_handoff._plan_zip(ctx, [(source, member.with_name('f' * 251), source.stat())])


def test_copy_tree_does_not_inherit_zip_budgets_or_hash_payloads(tmp_path, monkeypatch):
    source = tmp_path / 'example.bin'
    source.write_bytes(b'not a handoff')
    monkeypatch.setattr(folder_hash_manifest, 'MAX_FILE_BYTES', 0)
    monkeypatch.setattr(folder_hash_manifest, 'MAX_TOTAL_BYTES', 0)
    monkeypatch.setattr(delivery_verify, 'MAX_MANIFEST', 0)
    monkeypatch.setattr(delivery_verify, 'MAX_ZIP_DIRECTORY', 0)
    original = batch_handoff.transfer_stable_file

    def copy_only(*args, **kwargs):
        assert not kwargs['hash_bytes']
        return original(*args, **kwargs)

    monkeypatch.setattr(batch_handoff, 'transfer_stable_file', copy_only)
    copied, = run('file.copy_tree', [source], tmp_path / 'out')['files']
    assert (Path(copied) / source.name).read_bytes() == source.read_bytes()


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


@pytest.mark.parametrize('tool', ['file.copy_tree', 'file.zip_handoff'])
@pytest.mark.parametrize('change', ['replacement', 'late_edit', 'new_child'])
def test_handoff_rejects_changed_tree_without_publication(tmp_path, tool, change):
    source = tmp_path / 'selected'
    source.mkdir()
    first, last = source / 'a.txt', source / 'z.txt'
    first.write_bytes(b'hello')
    last.write_bytes(b'world')
    replacement = tmp_path / 'replacement'
    replacement.write_bytes(b'other')
    out = tmp_path / 'out'
    changed = False

    def progress(event, **details):
        nonlocal changed
        if event != 'progress' or changed:
            return
        member = details.get('message')
        if change == 'replacement' and member == first.name:
            replacement.replace(first)
        elif change == 'late_edit' and member == last.name:
            first.write_bytes(b'HELLO!')
        elif change == 'new_child' and member == last.name:
            (source / 'new.txt').write_bytes(b'new')
        else:
            return
        changed = True

    with pytest.raises(ValueError, match='已变化'):
        execute(dict(tool=tool, inputs=[str(source)], output=str(out), params={}), progress)
    assert changed and list(out.iterdir()) == []


@pytest.mark.parametrize('tool', ['file.copy_tree', 'file.zip_handoff'])
def test_handoff_rechecks_nested_names_with_unchanged_directory_stamp(tmp_path, tool, monkeypatch):
    root = tmp_path / 'root'
    nested = root / 'empty'
    nested.mkdir(parents=True)
    (root / 'z.txt').write_bytes(b'last')
    out = tmp_path / 'out'
    stamp = batch_handoff.file_stamp
    monkeypatch.setattr(batch_handoff, 'file_stamp',
                        lambda info: () if stat.S_ISDIR(info.st_mode) else stamp(info))

    def add_child(event, **details):
        if event == 'progress' and details.get('message') == 'z.txt':
            (nested / 'added.txt').write_bytes(b'new')

    with pytest.raises(ValueError, match='已变化'):
        execute(dict(tool=tool, inputs=[str(root)], output=str(out), params={}), add_child)
    assert (nested / 'added.txt').is_file() and not list(out.iterdir())


def test_cli_handoff_hash_and_sync_agree_on_whole_tree(tmp_path):
    import sys

    def invoke(tool, inputs, destination, **params):
        request = dict(tool=tool, inputs=list(map(str, inputs)), output=str(destination), params=params)
        run = subprocess.run(
            [sys.executable, '-m', 'formabox', 'run', '--request', '-'],
            input=json.dumps(request), capture_output=True, encoding='utf-8',
            env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}, timeout=60,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        return list(map(Path, json.loads(run.stdout.splitlines()[-1])['files']))

    source, reference = tmp_path / '资料源', tmp_path / '对照'
    source.mkdir()
    reference.mkdir()
    originals = {}
    before = {}
    for n in range(240):
        name = f'分组{n // 20:02}/数据{n:03}.txt'
        target = source / name
        target.parent.mkdir(exist_ok=True)
        originals[name] = f'{n} 中文内容'.encode() * 30
        target.write_bytes(originals[name])
        if n % 3:
            side = reference / name
            side.parent.mkdir(exist_ok=True)
            before[name] = originals[name] if n % 3 == 1 else b'old version'
            side.write_bytes(before[name])

    archive, = invoke('file.zip_handoff', [source], tmp_path / 'zip')
    tree, = invoke('file.copy_tree', [source], tmp_path / 'tree')
    sha, = invoke('folder.file_hash_manifest', [source], tmp_path / 'sha')
    plan, = invoke('folder.sync_plan', [source, reference], tmp_path / 'plan')
    package, summary = invoke('folder.sync_apply', [plan], tmp_path / 'sync', include_updates=True)
    manifest = json.loads(sha.read_bytes())['files']
    with zipfile.ZipFile(archive) as packed:
        assert packed.testzip() is None
        entries = {row['path']: row for row in json.loads(packed.read('SHA256-MANIFEST.json'))['files']}
        assert len(entries) == len(manifest) == len(originals)
        for row in manifest:
            name = row['path']
            entry = f'files/{source.name}/{name}'
            body = originals[name]
            assert entries[entry] == {**row, 'path': entry}
            assert (tree / source.name / name).read_bytes() == packed.read(entry) == body
            assert row['sha256'] == hashlib.sha256(body).hexdigest()
    report = json.loads(summary.read_bytes())
    assert len(report['copied']) == len(report['staged_updates']) == 80
    assert report['original_target_modified'] is False
    for name in report['copied'] + report['staged_updates']:
        assert (package / name).read_bytes() == originals[name]
    assert {p.relative_to(reference).as_posix(): p.read_bytes() for p in reference.rglob('*.txt')} == before
