"""Copy and hand off a selected file tree without disclosing its absolute paths."""
import json
import os
import stat
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from .core import checked_path, display_path, extended_path, safe_name, stat_is_link, tool

from .file_snapshot import file_stamp, read_stable_file, transfer_stable_file

MAX_ENTRIES = 20_000
MANIFEST = 'SHA256-MANIFEST.json'
INTERNAL_RECEIPT = '.omnora-commit.json'
CHANGED = '读取期间所选文件或目录已变化，请重试'


def _relative_member(parts):
    if len(parts) > 64:
        raise ValueError('所选目录超过 64 层')
    for part in parts:
        safe_name(part)
        if any(unicodedata.category(char) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for char in part):
            raise ValueError('所选目录含不可移植的控制字符')
        if len(part.encode('utf-8')) > 255 or len(part.encode('utf-16-le')) > 510:
            raise ValueError('所选目录含有不可移植的超长文件名')
    return PurePosixPath(*parts)


def _selection(ctx, inputs):
    entries = []
    names = set()

    def collect(path, parts):
        ctx.check()
        info = path.lstat()
        if stat_is_link(info):
            raise ValueError('不支持符号链接、目录联接或重解析点')
        member = _relative_member(parts)
        key = unicodedata.normalize('NFC', member.as_posix()).casefold()
        if key in names:
            raise ValueError(f'相对路径冲突：{member}（不区分大小写）')
        if len(entries) >= MAX_ENTRIES:
            raise ValueError(f'最多处理 {MAX_ENTRIES} 项文件和目录，请分批处理')
        names.add(key)

        if stat.S_ISDIR(info.st_mode):
            entries.append((path, member, info))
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
        elif stat.S_ISREG(info.st_mode):
            entries.append((path, member, info))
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


def _check_snapshot(ctx, entries):
    # Directory timestamps can remain unchanged across edits on Windows.
    # Match direct children against the bounded selection without opening new files.
    children = {}
    for _, member, _ in entries:
        ctx.check()
        if len(member.parts) > 1:
            children.setdefault(member.parent, set()).add(member.name)

    for path, member, before in entries:
        ctx.check()
        try:
            checked_path(str(display_path(path)))
            current = path.lstat()
            if stat_is_link(current) or current.st_mode != before.st_mode or file_stamp(current) != file_stamp(before):
                raise ValueError(CHANGED)
            if stat.S_ISDIR(before.st_mode):
                remaining = children.get(member, set())
                with os.scandir(path) as listing:
                    for child in listing:
                        ctx.check()
                        if child.name.casefold() == INTERNAL_RECEIPT:
                            continue
                        if child.name not in remaining:
                            raise ValueError(CHANGED)
                        remaining.remove(child.name)
                if remaining:
                    raise ValueError(CHANGED)
        except OSError:
            raise ValueError(CHANGED) from None


def _write_exact(ctx, source, sink, expected, *, hash_bytes=False):
    try:
        size, checksum = transfer_stable_file(
            ctx, source, CHANGED, expected=expected, sink=sink, hash_bytes=hash_bytes,
        )
    except FileNotFoundError:
        raise ValueError(CHANGED) from None
    return dict(bytes=size, sha256=checksum)


@tool('file.copy_tree', '文件', '保留目录结构复制',
      description='复制选中文件和目录，保留相对目录结构和空文件夹，跳过万象内部任务回执。不改原件。')
def copy_tree(ctx, inputs, params):
    entries = _selection(ctx, inputs)
    destination = extended_path(ctx.path('tree'))
    destination.mkdir()
    for index, (source, member, before) in enumerate(entries):
        ctx.tick(index, len(entries), member.name)
        target = destination.joinpath(*member.parts)
        if stat.S_ISDIR(before.st_mode):
            target.mkdir()
        else:
            with target.open('xb') as output:
                _write_exact(ctx, source, output, before)
    _check_snapshot(ctx, entries)
    return [destination]


def _manifest_bytes(files):
    doc = dict(version=1, algorithm='sha256', files=list(files.values()))
    return json.dumps(doc, ensure_ascii=False, indent=2).encode('utf-8') + b'\n'


def _plan_zip(ctx, entries):
    # Import after tool registration: the reader imports our manifest name.
    from . import delivery_verify as verify, folder_hash_manifest as folder

    if len(entries) + 1 > verify.MAX_ZIP_ENTRIES:
        raise ValueError('ZIP 条目加清单超过核验上限，请分批交付')
    files = {}
    total = name_bytes = 0
    for _, member, before in entries:
        ctx.check()
        name = f'files/{member.as_posix()}'
        if len(name) > 16_384:
            raise ValueError('ZIP 内路径超过 16384 个字符，请缩短目录层级')
        if stat.S_ISDIR(before.st_mode):
            continue
        total += before.st_size
        if before.st_size > folder.MAX_FILE_BYTES or total > folder.MAX_TOTAL_BYTES:
            raise ValueError('交付文件超过核验大小上限（单个 2 GiB，合计 8 GiB），请分批处理')
        # Bound allocations before encoding JSON. A SHA-256 hex string always
        # occupies 64 bytes, so the final serialized length is known before I/O.
        name_bytes += len(name.encode('utf-8'))
        if name_bytes > verify.MAX_MANIFEST:
            raise ValueError('校验清单超过 8 MiB，请分批交付')
        files[name] = dict(path=name, bytes=before.st_size, sha256='0' * 64)
    if len(_manifest_bytes(files)) > verify.MAX_MANIFEST:
        raise ValueError('校验清单超过 8 MiB，请分批交付')
    return files


@tool('file.zip_handoff', '文件', '打包 ZIP 交付与 SHA-256 清单',
      description='保留相对目录结构，把 SHA-256 和字节数写入 ZIP 内的清单。不记录源文件绝对路径，跳过万象内部任务回执。')
def zip_handoff(ctx, inputs, params):
    from .delivery_verify import BoundedZipReader, zip_entries

    entries = _selection(ctx, inputs)
    files = _plan_zip(ctx, entries)
    output = ctx.path('handoff.zip')
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        for index, (source, member, before) in enumerate(entries):
            ctx.tick(index, len(entries), member.name)
            name = f'files/{member.as_posix()}'
            if stat.S_ISDIR(before.st_mode):
                archive.mkdir(name + '/')
            else:
                with archive.open(name, 'w', force_zip64=True) as sink:
                    checksum = _write_exact(ctx, source, sink, before, hash_bytes=True)
                files[name].update(checksum)
        ctx.check()
        archive.writestr(MANIFEST, _manifest_bytes(files))
    # Read the real central directory (including ZIP64 extras, empty folders
    # and UTF-8 names) under exactly the verifier's budget. No payload rehash.
    ctx.check()
    with read_stable_file(output, '暂存 ZIP 已变化，请重试') as (stream, _):
        with zipfile.ZipFile(BoundedZipReader(stream)) as archive:
            zip_entries(ctx, archive)
    _check_snapshot(ctx, entries)
    return [output]
