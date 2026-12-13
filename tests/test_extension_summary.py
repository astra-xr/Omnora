import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

from formabox import extension_summary as summary
from formabox.core import Cancelled, execute


def request(tmp_path, **params):
    return dict(tool='folder.extension_summary', inputs=[str(tmp_path/'私有目录')],
                output=str(tmp_path/'out'), params=params)


def run(tmp_path, **params):
    result = execute(request(tmp_path, **params), lambda *_a, **_kw: None)
    path, = map(Path, result['files'])
    return json.loads(path.read_text(encoding='utf-8'))


def test_real_cli_top_groups_and_privacy(tmp_path):
    source = tmp_path/'私有目录'
    nested = source/'子目录'
    nested.mkdir(parents=True)
    (source/'家庭.PDF').write_bytes(b'private')
    (nested/'秘密.pdf').write_bytes(b'123')
    (nested/'演示.tar.GZ').write_bytes(b'1234')
    (nested/'无名').touch()
    (nested/'.env').write_bytes(b'12')
    (nested/'abc.秘密后缀').touch()
    (nested/'abc.0123456789abcdef').touch()
    cli = subprocess.run([sys.executable, '-m', 'formabox', 'apply', 'folder.extension_summary',
                          '-i', str(source), '-o', str(tmp_path/'out'), '--param', 'top_n=2'],
                         capture_output=True, check=True, encoding='utf-8')
    output, = map(Path, json.loads(cli.stdout.splitlines()[-1])['files'])
    assert output.name == 'extension-summary.json'
    text = output.read_text(encoding='utf-8')
    assert not any(x in text for x in ('私有目录', '子目录', '秘密', '家庭', '演示', '012345', 'env', 'private'))
    data = json.loads(text)
    assert data['totals'] == dict(group_count=4, files=7, logical_bytes=16)
    assert data['omitted'] == dict(group_count=2, files=4, logical_bytes=2)
    assert data['groups'] == [dict(extension='.pdf', files=2, logical_bytes=10),
                              dict(extension='.gz', files=1, logical_bytes=4)]
    assert (source/'家庭.PDF').read_bytes() == b'private'
    all_rows = run(tmp_path, top_n=0)
    assert [g['extension'] for g in all_rows['groups']] == ['.pdf', '.gz', '无扩展名', '其他扩展名']
    assert all_rows['omitted'] == dict(group_count=0, files=0, logical_bytes=0)


def test_empty_ties_and_special_labels(tmp_path):
    source = tmp_path/'私有目录'
    source.mkdir()
    assert run(tmp_path)['groups'] == []
    for name in ('z.X', 'a.7Z', 'b.C++'):
        (source/name).touch()
    assert [r['extension'] for r in run(tmp_path)['groups']] == ['.7z', '.c++', '.x']
    assert summary.extension_label('hello.\u202emal') == '其他扩展名'
    assert summary.extension_label('..hidden') == '无扩展名'
    attr = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    assert summary.is_link(attr)


def test_special_entries_and_hard_links(tmp_path):
    source = tmp_path/'私有目录'
    source.mkdir()
    (tmp_path/'hidden.doc').write_bytes(b'private')
    (source/'item.bin').write_bytes(b'abc')
    try:
        os.link(source/'item.bin', source/'copy.bin')
        (source/'loop').symlink_to(source, target_is_directory=True)
        (source/'link.doc').symlink_to(tmp_path/'hidden.doc')
    except OSError:
        pytest.skip('test needs filesystem link privileges')
    if hasattr(os, 'mkfifo'):
        os.mkfifo(source/'pipe')
    data = run(tmp_path)
    assert data['skipped_special'] == 2 + int(hasattr(os, 'mkfifo'))
    assert data['groups'] == [dict(extension='.bin', files=2, logical_bytes=6)]


@pytest.mark.parametrize('name', ['MAX_ENTRIES', 'MAX_GROUPS', 'MAX_DEPTH'])
def test_limits_fail_without_partial_report(tmp_path, monkeypatch, name):
    folder = tmp_path/'私有目录'/'d'
    folder.mkdir(parents=True)
    (folder/'abc.txt').touch()
    monkeypatch.setattr(summary, name, 0)
    with pytest.raises(ValueError, match='超过'):
        run(tmp_path)
    assert not list((tmp_path/'out').iterdir())


def test_invalid_parameters_and_root(tmp_path):
    source = tmp_path/'私有目录'
    source.touch()
    with pytest.raises(ValueError, match='普通目录'):
        run(tmp_path)
    for value in (-1, 1001, True, 1.2):
        with pytest.raises(ValueError, match='top_n'):
            run(tmp_path, top_n=value)
    assert not list((tmp_path/'out').iterdir())


def test_unreadable_subdirectory_aborts_without_leaking_name(tmp_path, monkeypatch):
    blocked = tmp_path/'私有目录'/'不可读'
    blocked.mkdir(parents=True)
    original = os.scandir

    def deny(path):
        if str(path).endswith('不可读'):
            raise PermissionError(str(path))
        return original(path)

    monkeypatch.setattr(os, 'scandir', deny)
    with pytest.raises(ValueError, match='无法读取') as exc:
        run(tmp_path)
    assert '不可读' not in str(exc.value)
    assert not list((tmp_path/'out').iterdir())


def test_mid_scan_cancel(tmp_path):
    source = tmp_path/'私有目录'
    source.mkdir()
    for n in range(130):
        (source/f'{n}.txt').touch()
    marker = tmp_path/'cancel'
    with pytest.raises(Cancelled):
        execute(dict(request(tmp_path), cancel=str(marker)), lambda *_a, **_kw: marker.touch())
    assert not list((tmp_path/'out').iterdir())
