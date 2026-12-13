"""Build a portable SHA-256 manifest without modifying the source tree."""

import hashlib
import json
import os
import stat
import unicodedata

from .core import checked_path, display_path, extended_path, safe_name, tool
from .tree_inventory import is_link

MAX_ENTRIES = 10_000
MAX_DEPTH = 32
MAX_FILE_BYTES = 2 * 1024**3
MAX_TOTAL_BYTES = 8 * 1024**3
MAX_REPORT_BYTES = 8 * 1024**2
CHUNK = 1024**2
CHANGED = '扫描或读取期间源目录内容发生变化，请重新生成校验清单'


def snapshot(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def require_same(path, expected):
    current = path.lstat()
    if is_link(current) or snapshot(current) != snapshot(expected):
        raise ValueError(CHANGED)


def portable_name(name):
    try:
        safe_name(name)
    except ValueError:
        raise ValueError('目录存在不能移植的文件名，请分目录生成清单') from None
    if any(unicodedata.category(c) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for c in name):
        raise ValueError('目录存在含控制或不可解码字符的名称，未生成清单')


def collect(ctx, root):
    files, dirs = [], []
    scanned = skipped = total_bytes = 0

    def visit(folder, depth):
        nonlocal scanned, skipped, total_bytes
        ctx.check()
        if depth > MAX_DEPTH:
            raise ValueError(f'目录超过 {MAX_DEPTH} 层，请分目录生成清单')
        before = folder.lstat()
        if is_link(before) or not stat.S_ISDIR(before.st_mode):
            raise ValueError('请选择普通目录，不支持链接或重解析点')
        dirs.append((folder, before))
        with os.scandir(folder) as items:
            for item in items:
                ctx.check()
                scanned += 1
                if scanned > MAX_ENTRIES:
                    raise ValueError(f'目录超过 {MAX_ENTRIES:,} 个条目，请分目录生成清单')
                entry = item.stat(follow_symlinks=False)
                if is_link(entry) or not (stat.S_ISDIR(entry.st_mode) or stat.S_ISREG(entry.st_mode)):
                    skipped += 1
                    continue
                portable_name(item.name)
                path = folder / item.name
                relative = path.relative_to(root).as_posix()
                if len(relative.encode('utf-8')) > 1024:
                    raise ValueError('相对路径超过 1024 字节，请缩小目录范围')
                if stat.S_ISDIR(entry.st_mode):
                    visit(path, depth + 1)
                else:
                    # Use lstat for the snapshot; Windows DirEntry.stat can
                    # omit device and file IDs when no system call is needed.
                    info = path.lstat()
                    if is_link(info) or not stat.S_ISREG(info.st_mode):
                        raise ValueError(CHANGED)
                    if info.st_size > MAX_FILE_BYTES:
                        raise ValueError('存在单个文件超过大小上限（2 GiB）')
                    total_bytes += info.st_size
                    if total_bytes > MAX_TOTAL_BYTES:
                        raise ValueError('文件总大小超过上限（8 GiB），请分批生成清单')
                    files.append((relative, path, info))
        require_same(folder, before)

    visit(root, 0)
    return sorted(files, key=lambda row: row[0]), dirs, skipped, total_bytes


def sha256(ctx, path, expected):
    # Validate every path component before opening. Where supported, refuse a
    # last-component link at open as well; never hash a replacement handle.
    checked_path(str(display_path(path)))
    require_same(path, expected)
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    flags |= getattr(os, 'O_BINARY', 0)
    digest = hashlib.sha256()
    remaining = expected.st_size
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or not os.path.samestat(opened, expected)
                or opened.st_size != expected.st_size):
            raise ValueError(CHANGED)
        while remaining:
            ctx.check()
            block = stream.read(min(CHUNK, remaining))
            if not block:
                raise ValueError(CHANGED)
            remaining -= len(block)
            digest.update(block)
        if snapshot(os.fstat(stream.fileno())) != snapshot(opened):
            raise ValueError(CHANGED)
    require_same(path, expected)
    return digest.hexdigest()


@tool('folder.file_hash_manifest', '文件', '目录 SHA-256 校验清单', maximum=1,
      description='读取普通文件计算 SHA-256。生成含相对文件名、大小和摘要的 JSON，不含绝对路径或正文；跳过链接与重解析点。')
def folder_hash_manifest(ctx, inputs, params):
    try:
        files, dirs, skipped, total = collect(ctx, extended_path(inputs[0]))
        rows = []
        for number, (relative, path, info) in enumerate(files):
            if number % 32 == 0:
                ctx.tick(number, len(files), f'已校验 {number} 个文件')
            ctx.check()
            rows.append(dict(path=relative, bytes=info.st_size, sha256=sha256(ctx, path, info)))
        for path, before in dirs:
            ctx.check()
            require_same(path, before)
        for _, path, before in files:
            ctx.check()
            require_same(path, before)
    except OSError:
        raise ValueError('目录或文件无法读取，未生成不完整的清单') from None

    payload = json.dumps(dict(version=1, algorithm='sha256', file_count=len(rows),
                              total_bytes=total, skipped_special=skipped, files=rows),
                         ensure_ascii=False, indent=2).encode('utf-8')
    if len(payload) > MAX_REPORT_BYTES:
        raise ValueError('校验清单超过 8 MiB，请分批生成')
    ctx.check()
    output = ctx.path('folder-sha256.json')
    with output.open('xb') as handle:
        handle.write(payload)
    return [output]
