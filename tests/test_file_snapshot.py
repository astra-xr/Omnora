import os
from types import SimpleNamespace

from formabox import file_snapshot


def test_windows_path_and_handle_may_report_different_ctimes(monkeypatch):
    monkeypatch.setattr(file_snapshot, 'os', SimpleNamespace(name='nt'))
    fields = dict(st_dev=7, st_ino=11, st_size=8, st_mtime_ns=40, st_birthtime_ns=20)
    named = SimpleNamespace(**fields, st_ctime_ns=20)
    opened = SimpleNamespace(**fields, st_ctime_ns=50)
    assert file_snapshot.file_stamp(named) == file_snapshot.file_stamp(opened)
    for key in ('st_ino', 'st_size', 'st_mtime_ns', 'st_birthtime_ns'):
        changed = SimpleNamespace(**(fields | {key: 99}), st_ctime_ns=50)
        assert file_snapshot.file_stamp(named) != file_snapshot.file_stamp(changed)


def test_path_and_handle_agree_after_file_update(tmp_path):
    path = tmp_path / 'input.txt'
    path.write_bytes(b'original')
    before = file_snapshot.file_stamp(path.stat())
    path.write_bytes(b'changed!')
    previous_times = path.stat()
    os.utime(path, ns=(previous_times.st_atime_ns, previous_times.st_mtime_ns + 2_000_000_000))
    with path.open('rb') as stream:
        opened = file_snapshot.file_stamp(os.fstat(stream.fileno()))
        assert stream.read() == b'changed!'
        assert file_snapshot.file_stamp(os.fstat(stream.fileno())) == opened
        assert file_snapshot.file_stamp(path.stat()) == opened
    assert opened != before
