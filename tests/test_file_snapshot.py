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


def test_transfer_is_bounded_by_opened_size_on_growth(tmp_path):
    from hashlib import sha256
    from io import BytesIO
    import pytest
    from formabox.core import Context

    source = tmp_path / 'source.bin'
    original = b'a' * (1024**2 + 16)
    source.write_bytes(original)

    class GrowingSink(BytesIO):
        def write(self, data):
            if self.tell() == 0:
                with source.open('ab') as writer:
                    writer.write(b'new tail should never be read')
            return super().write(data)

    sink = GrowingSink()
    with pytest.raises(ValueError, match='source changed'):
        file_snapshot.transfer_stable_file(Context(tmp_path), source, 'source changed', sink=sink)
    assert sink.getvalue() == original
    assert source.read_bytes().endswith(b'new tail should never be read')
    source.write_bytes(b'')
    assert file_snapshot.transfer_stable_file(
        Context(tmp_path), source, 'source changed', hash_bytes=True,
    ) == (0, sha256(b'').hexdigest())


def test_transfer_aborts_on_short_write_and_midstream_cancel(tmp_path):
    from io import BytesIO
    import pytest
    from formabox.core import Cancelled, Context

    source = tmp_path / 'source.bin'
    source.write_bytes(b'x' * (1024**2 + 16))
    marker = tmp_path / 'cancel'

    class ShortSink(BytesIO):
        def write(self, data):
            return super().write(data[:-1])

    class CancellingSink(BytesIO):
        def write(self, data):
            marker.touch()
            return super().write(data)

    with pytest.raises(OSError, match='未写入全部'):
        file_snapshot.transfer_stable_file(Context(tmp_path), source, 'source changed', sink=ShortSink())
    target = CancellingSink()
    with pytest.raises(Cancelled):
        file_snapshot.transfer_stable_file(Context(tmp_path, marker), source, 'source changed', sink=target)
    assert len(target.getvalue()) == 1024**2
    assert source.stat().st_size == 1024**2 + 16
