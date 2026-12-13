"""Compare file metadata returned by path and descriptor lookups."""

import os


def file_stamp(info: os.stat_result) -> tuple[int, int, int, int, int]:
    # On Windows, stat() and fstat() can put different clocks in st_ctime_ns.
    # Use creation time explicitly. Python 3.11 exposes it through st_ctime_ns.
    timestamp = getattr(info, 'st_birthtime_ns', info.st_ctime_ns) if os.name == 'nt' else info.st_ctime_ns
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, timestamp
