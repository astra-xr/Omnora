"""Compare file metadata returned by path and descriptor lookups."""

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import stat


def file_stamp(info: os.stat_result) -> tuple[int, int, int, int, int]:
    # On Windows, stat() and fstat() can put different clocks in st_ctime_ns.
    # Use creation time explicitly. Python 3.11 exposes it through st_ctime_ns.
    timestamp = getattr(info, 'st_birthtime_ns', info.st_ctime_ns) if os.name == 'nt' else info.st_ctime_ns
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, timestamp


# One bounded, cancellable reader for tools that make promises about the
# identity or digest of their inputs. Not a lock or a filesystem sandbox.
def _regular_snapshot(path, message):
    from .core import path_is_link
    if path_is_link(path):
        raise ValueError(message)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(message)
    return info


def _match_handle(named, opened):
    return (stat.S_ISREG(opened.st_mode) and os.path.samestat(named, opened)
            and named.st_size == opened.st_size and named.st_mtime_ns == opened.st_mtime_ns)


@contextmanager
def read_stable_file(path, message, *, expected=None, validate=None):
    if validate is None:
        from .core import checked_path, display_path
        validate = lambda p: checked_path(str(display_path(Path(p))))
    validate(str(path))
    named = _regular_snapshot(path, message)
    if expected is not None and file_stamp(named) != file_stamp(expected):
        raise ValueError(message)
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0)
    flags |= getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not _match_handle(named, opened):
            raise ValueError(message)
        yield stream, opened.st_size
        if file_stamp(os.fstat(stream.fileno())) != file_stamp(opened):
            raise ValueError(message)
        validate(str(path))
        current = _regular_snapshot(path, message)
        if file_stamp(current) != file_stamp(named) or not _match_handle(current, opened):
            raise ValueError(message)


def transfer_stable_file(ctx, path, message, *, expected=None, sink=None, hash_bytes=False, validate=None):
    ctx.check()
    digest = hashlib.sha256() if hash_bytes else None
    with read_stable_file(path, message, expected=expected, validate=validate) as (stream, size):
        remaining = size
        while remaining:
            ctx.check()
            block = stream.read(min(1024**2, remaining))
            if not block:
                raise ValueError(message)
            if sink is not None and sink.write(block) != len(block):
                raise OSError('未写入全部输出数据')
            if digest is not None:
                digest.update(block)
            remaining -= len(block)
        ctx.check()
    return size, digest.hexdigest() if digest is not None else None
