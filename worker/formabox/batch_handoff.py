"""Copy and hand off a selected file tree without disclosing its absolute paths."""
import hashlib
import json
import os
import stat
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from .core import checked_path, display_path, extended_path, path_is_link, safe_name, tool

MAX_ENTRIES = 20_000
MANIFEST = 'SHA256-MANIFEST.json'
INTERNAL_RECEIPT = '.omnora-commit.json'


def _relative_member(parts):
    if len(parts) > 64:
        raise ValueError('所选目录超过 64 层')
    for part in parts:
        safe_name(part)
        if len(part.encode('utf-8')) > 255 or len(part.encode('utf-16-le')) > 510:
            raise ValueError('所选目录含有不可移植的超长文件名')
    return PurePosixPath(*parts)


def _selection(ctx, inputs):
    entries = []
    names = set()

    def collect(path, parts):
        ctx.check()
        if path_is_link(path):
            raise ValueError('不支持符号链接、目录联接或重解析点')
        member = _relative_member(parts)
        key = unicodedata.normalize('NFC', member.as_posix()).casefold()
        if key in names:
            raise ValueError(f'相对路径冲突：{member}（不区分大小写）')
        if len(entries) >= MAX_ENTRIES:
            raise ValueError(f'最多处理 {MAX_ENTRIES} 项文件和目录，请分批处理')
        names.add(key)

        if path.is_dir():
            entries.append((path, member, True))
            # Validate parents as well as the directory itself, including directories
            # that might have been moved or converted into a link during a long scan.
            checked_path(str(display_path(path)))
            with os.scandir(path) as children:
                paths = []
                for child in children:
                    ctx.check()
                    if len(paths) >= MAX_ENTRIES:
                        raise ValueError(f'最多处理 {MAX_ENTRIES} 项文件和目录，请分批处理')
                    if child.name.casefold() != INTERNAL_RECEIPT:
                        paths.append((child.name, Path(child.path)))
            for name, child in sorted(paths):
                collect(child, (*parts, name))
        elif path.is_file():
            entries.append((path, member, False))
        else:
            raise ValueError('只支持普通文件和目录')

    for source in inputs:
        source = extended_path(source)
        if not source.name:
            raise ValueError('请选择具体文件或子文件夹，不支持整个磁盘')
        if source.name.casefold() == INTERNAL_RECEIPT:
            raise ValueError('万象内部任务回执不作为交付文件')
        collect(source, (source.name,))
    return entries


def _write_exact(ctx, source, sink):
    digest = hashlib.sha256()
    size = 0
    source = extended_path(checked_path(str(display_path(source))))
    before = source.stat()
    # Prevent following a last-component symlink when the platform has a
    # no-follow open. Also match the opened file to the scanned entry.
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
    flags |= getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(source, flags), 'rb') as original:
        opened = os.fstat(original.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
            raise ValueError('读取前原文件已变化，请重试')
        while block := original.read(1024**2):
            ctx.check()
            sink.write(block)
            digest.update(block)
            size += len(block)
        after = os.fstat(original.fileno())
    if (size != before.st_size or after.st_size != before.st_size or after.st_mtime_ns != before.st_mtime_ns):
        raise ValueError('读取期间原文件已变化，请重试')
    return dict(bytes=size, sha256=digest.hexdigest())


@tool('file.copy_tree', '文件', '保留目录结构复制',
      description='复制选中文件和目录，保留相对目录结构和空文件夹，跳过万象内部任务回执。不改原件。')
def copy_tree(ctx, inputs, params):
    entries = _selection(ctx, inputs)
    destination = extended_path(ctx.path('tree'))
    destination.mkdir()
    for index, (source, member, directory) in enumerate(entries):
        ctx.tick(index, len(entries), member.name)
        target = destination.joinpath(*member.parts)
        if directory:
            target.mkdir()
        else:
            with target.open('xb') as output:
                _write_exact(ctx, source, output)
    return [destination]


@tool('file.zip_handoff', '文件', '打包 ZIP 交付与 SHA-256 清单',
      description='保留相对目录结构，把 SHA-256 和字节数写入 ZIP 内的清单。不记录源文件绝对路径，跳过万象内部任务回执。')
def zip_handoff(ctx, inputs, params):
    entries = _selection(ctx, inputs)
    output = ctx.path('handoff.zip')
    manifest = []
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        for index, (source, member, directory) in enumerate(entries):
            ctx.tick(index, len(entries), member.name)
            name = f'files/{member.as_posix()}'
            if directory:
                archive.mkdir(name + '/')
            else:
                with archive.open(name, 'w', force_zip64=True) as sink:
                    checksum = _write_exact(ctx, source, sink)
                manifest.append(dict(path=name, **checksum))
        archive.writestr(MANIFEST, json.dumps(dict(version=1, algorithm='sha256', files=manifest),
                                              ensure_ascii=False, indent=2).encode('utf-8') + b'\n')
    return [output]
