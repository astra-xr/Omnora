import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import folder_hash_manifest as manifest
from formabox.core import Cancelled, execute


def request(tmp_path, source=None):
    return dict(tool='folder.file_hash_manifest',
                inputs=[str(source or (tmp_path/'私有目录'))], output=str(tmp_path/'导出'))


def run(tmp_path, source=None, progress=lambda *_a, **_kw: None):
    result = execute(request(tmp_path, source), progress)
    path, = map(Path, result['files'])
    return path.read_bytes()


def test_real_cli_manifest_is_deterministic_and_relocatable(tmp_path):
    source = tmp_path/'私有目录'
    folder = source/'nested'
    folder.mkdir(parents=True)
    (folder/'原文.data').write_bytes(b'private text')
    (source/'A.bin').touch()
    (source/'z.bin').write_bytes(b'123')
    cli = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'folder.file_hash_manifest',
                          '-i', str(source), '-o', str(tmp_path/'导出')],
                         capture_output=True, check=True, encoding='utf-8')
    path, = map(Path, json.loads(cli.stdout.splitlines()[-1])['files'])
    assert path.name == 'folder-sha256.json'
    raw = path.read_bytes()
    assert 'private text' not in raw.decode('utf-8')
    assert '私有目录' not in raw.decode('utf-8')
    expected = [('A.bin', b''), ('nested/原文.data', b'private text'), ('z.bin', b'123')]
    assert json.loads(raw) == dict(version=1, algorithm='sha256', file_count=3, total_bytes=15,
                                  skipped_special=0, files=[
                                      dict(path=relative, bytes=len(data),
                                           sha256=hashlib.sha256(data).hexdigest())
                                      for relative, data in expected])
    assert (folder/'原文.data').read_bytes() == b'private text'
    relocated = source.rename(tmp_path/'另一目录')
    assert run(tmp_path, relocated) == raw


def test_empty_directory_is_a_valid_manifest(tmp_path):
    source = tmp_path/'私有目录'
    source.mkdir()
    data = json.loads(run(tmp_path))
    assert data['files'] == [] and data['file_count'] == data['total_bytes'] == 0


def test_skip_links_and_special_entries(tmp_path):
    source = tmp_path/'私有目录'
    source.mkdir()
    target = tmp_path/'secret'
    target.write_bytes(b'some private content')
    try:
        (source/'loop').symlink_to(source, target_is_directory=True)
        (source/'external').symlink_to(target)
    except OSError:
        pytest.skip('test needs filesystem link privileges')
    if hasattr(os, 'mkfifo'):
        os.mkfifo(source/'pipe')
    data = json.loads(run(tmp_path))
    assert data['files'] == []
    assert data['skipped_special'] == 2 + int(hasattr(os, 'mkfifo'))


@pytest.mark.parametrize('limit', ['MAX_DEPTH', 'MAX_ENTRIES', 'MAX_FILE_BYTES',
                                   'MAX_TOTAL_BYTES', 'MAX_REPORT_BYTES'])
def test_bounds_and_rollback(tmp_path, monkeypatch, limit):
    folder = tmp_path/'私有目录'/'nested'
    folder.mkdir(parents=True)
    (folder/'some.epub').write_bytes(b'contents')
    monkeypatch.setattr(manifest, limit, 0)
    with pytest.raises(ValueError, match='超过'):
        run(tmp_path)
    assert not list((tmp_path/'导出').iterdir())


def test_early_hash_already_computed_is_checked_again(tmp_path, monkeypatch):
    source = tmp_path/'私有目录'
    source.mkdir()
    first = source/'first.dat'
    first.write_bytes(b'abcd')
    (source/'second.dat').touch()
    original = manifest.sha256

    def edit_first(ctx, path, expected):
        digest = original(ctx, path, expected)
        if path.name == 'second.dat':
            with first.open('r+b') as handle:
                handle.write(b'changed')
        return digest

    monkeypatch.setattr(manifest, 'sha256', edit_first)
    with pytest.raises(ValueError, match='发生变化'):
        run(tmp_path)
    assert not list((tmp_path/'导出').iterdir())


def test_mid_read_cancel_no_output(tmp_path, monkeypatch):
    source = tmp_path/'私有目录'
    source.mkdir()
    (source/'file.bin').write_bytes(b'ab' * 1024)
    cancel = tmp_path/'cancel'
    original = manifest.os.fstat

    def mark_cancel(fd):
        info = original(fd)
        cancel.touch()
        return info

    monkeypatch.setattr(manifest.os, 'fstat', mark_cancel)
    with pytest.raises(Cancelled):
        execute(dict(request(tmp_path), cancel=str(cancel)), lambda *_a, **_kw: None)
    assert not list((tmp_path/'导出').iterdir())


def test_bad_root_and_names(tmp_path):
    source = tmp_path/'not-folder'
    source.touch()
    with pytest.raises(ValueError, match='普通目录'):
        run(tmp_path, source)
    for name in ('abc\u202edef', 'x/other', 'C:drive', 'a\nb', '文' * 86):
        with pytest.raises(ValueError, match='名称|文件名'):
            manifest.portable_name(name)
    assert not list((tmp_path/'导出').iterdir())


@pytest.mark.parametrize('first,second,as_dirs', [
    ('Straße.txt', 'STRASSE.txt', False),
    ('Café', 'Cafe\u0301', True),
    ('Archive', 'archive', True),
])
def test_ambiguous_names_rejected_before_hashing(tmp_path, monkeypatch, first, second, as_dirs):
    source = tmp_path / '私有目录'
    source.mkdir()
    for index, name in enumerate((first, second)):
        path = source / name
        if path.exists():
            pytest.skip('host filesystem merges these two spellings')
        if as_dirs:
            path.mkdir()
            path = path / f'different-{index}.bin'
        path.write_bytes(b'abc')
    monkeypatch.setattr(manifest, 'sha256', lambda *a: pytest.fail('hash before name check'))
    with pytest.raises(ValueError, match='Unicode'):
        run(tmp_path)
    assert not list((tmp_path / '导出').iterdir())


def test_distinct_parents_may_use_same_basename_and_reader_budget_applies(tmp_path, monkeypatch):
    from formabox import delivery_verify

    source = tmp_path / '私有目录'
    for relative in ('a/Café.txt', 'b/Cafe\u0301.txt'):
        target = source / relative
        target.parent.mkdir(parents=True)
        target.write_bytes(b'data')
    raw = run(tmp_path)
    assert json.loads(raw)['file_count'] == 2
    monkeypatch.setattr(delivery_verify, 'MAX_MANIFEST', len(raw) - 1)
    with pytest.raises(ValueError, match='清单超过'):
        run(tmp_path)
    assert len(list((tmp_path / '导出').iterdir())) == 1
