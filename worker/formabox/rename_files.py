"""A reviewed, copy-only batch rename. Receipts bind file metadata, not file contents."""
import base64
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import hashlib
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import stat
import time
import unicodedata

from PIL import Image

from .core import (TOOLS, checked_path, choice, display_path, extended_path,
                   integer, output_path, safe_name, stat_is_link, truth)
from .file_snapshot import file_stamp, read_stable_file, transfer_stable_file


# Stays within the desktop's 16 MiB inspection reply. Limits also apply to a
# direct/workflow invocation, so a reviewed batch and an unreviewed one agree.
MAX_FILES = 10_000
MAX_VISITED = 50_000
MAX_DEPTH = 128
MAX_ROWS_BYTES = 12 * 1024**2
CHANGED = '原文件、名称或顺序已变化，请重新预览'
VERSION = 'omnora:rename-plan:2:'


@dataclass(slots=True)
class Entry:
    path: Path
    info: os.stat_result
    row: dict


def _sources(ctx, inputs):
    """Same file-first/sorted depth-first order and path deduplication as regular_files.
    Bound a single directory listing too, before sorting or serializing it.
    """
    seen, visited = set(), 0

    def count():
        nonlocal visited
        if ctx:
            ctx.check()
        visited += 1
        if visited > MAX_VISITED:
            raise ValueError(f'批量改名最多检查 {MAX_VISITED:,} 个输入和目录条目，请分批处理')

    def walk(folder, depth):
        if depth > MAX_DEPTH:
            raise ValueError(f'目录超过 {MAX_DEPTH} 层，请分批处理')
        checked_path(str(display_path(folder)))
        dirs, files = [], []
        with os.scandir(folder) as listing:
            for item in listing:
                count()
                info = item.stat(follow_symlinks=False)
                if stat_is_link(info):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    dirs.append(item.name)
                elif stat.S_ISREG(info.st_mode):
                    files.append(item.name)
        for name in sorted(files):
            yield folder / name
        for name in sorted(dirs):
            yield from walk(folder / name, depth + 1)

    for path in inputs:
        count()
        path = extended_path(path)
        info = path.lstat()
        if stat_is_link(info):
            raise ValueError(CHANGED)
        if stat.S_ISREG(info.st_mode):
            expanded = (path,)
        elif stat.S_ISDIR(info.st_mode):
            expanded = walk(path, 0)
        else:
            raise ValueError(CHANGED)
        for candidate in expanded:
            if ctx:
                ctx.check()
            key = os.path.normcase(str(display_path(candidate)))
            if key not in seen:
                if len(seen) >= MAX_FILES:
                    raise ValueError(f'批量改名每批最多 {MAX_FILES:,} 个普通文件，请分批处理')
                seen.add(key)
                yield candidate


def _info(path):
    info = path.lstat()
    if stat_is_link(info) or not stat.S_ISREG(info.st_mode):
        raise ValueError(CHANGED)
    return info


def _photo_date(path, info):
    with read_stable_file(path, CHANGED, expected=info) as (stream, _):
        try:
            with Image.open(stream) as image:
                exif = image.getexif()
                value = exif.get_ifd(34665).get(36867) or exif.get(36867)
            date = datetime.strptime(str(value), '%Y:%m:%d %H:%M:%S').strftime('%Y-%m-%d')
        except (OSError, ValueError, TypeError, SyntaxError):
            date = None
    if date is None:
        raise ValueError('没有有效的 EXIF 拍摄日期')
    return date


def _key(name):
    return unicodedata.normalize('NFC', name).casefold()


def _entries(ctx, inputs, params):
    from .datatools import safe_expression, regex_replace

    mode = choice(params, 'mode', ('number', 'replace', 'regex', 'photo_date'))
    start = integer(params, 'start', 0, 10**9) if mode == 'number' else 0
    digits = integer(params, 'digits', 1, 12) if mode == 'number' else 1
    find = str(params['find'])
    if mode == 'replace' and not find:
        raise ValueError('请输入要替换的文字')
    expression = safe_expression(find) if mode == 'regex' else None
    replacement = str(params['replacement'])
    if expression is not None and len(replacement) > 1024:
        raise ValueError('替换字符串最多 1024 个字符')
    overrides = params['manual_names']
    if overrides == '':
        overrides = {}
    if (not isinstance(overrides, dict) or len(overrides) > 1000
            or any(not isinstance(key, str) or not key or len(key) > 32768
                   or not isinstance(value, str) or not value or len(value) > 255
                   for key, value in overrides.items())):
        raise ValueError('自定义文件名参数无效，最多可修改 1000 项，每项最多 255 字符')
    remaining = set(overrides)
    deadline = time.monotonic() + 3
    entries, row_bytes = [], 0
    for index, path in enumerate(_sources(ctx, inputs)):
        source = output_path(path)
        info = _info(path)
        name, error = '', ''
        try:
            if source in overrides:
                remaining.discard(source)
                name = overrides[source]
            elif mode == 'number':
                if len(str(params['prefix'])) > 255:
                    raise ValueError('新文件名过长')
                stem = str(params['prefix']) + str(index + start).zfill(digits)
                if truth(params['keep_name']):
                    stem += '-' + path.stem
            elif mode == 'replace':
                # Avoid constructing a huge intermediate from a long replacement.
                n = path.stem.count(find)
                if len(path.stem) + n * (len(replacement) - len(find)) > 255:
                    raise ValueError('新文件名过长')
                stem = path.stem.replace(find, replacement)
            elif mode == 'regex':
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ValueError('批量正则耗时过长，请分批处理')
                stem = regex_replace(expression, replacement, path.stem, min(left, .05))
            else:
                stem = _photo_date(path, info) + '-' + path.stem
            if source not in overrides:
                if not stem.strip():
                    raise ValueError('新文件名不能为空')
                name = stem + path.suffix
            name = safe_name(name)
            if len(name.encode('utf-16-le')) > 510 or (os.name != 'nt' and len(os.fsencode(name)) > 255):
                raise ValueError('新文件名过长')
        except ValueError as exc:
            error = str(exc)
        row = dict(source=source, old=path.name, name=name, error=error, custom=source in overrides)
        row_bytes += len(json.dumps(row, ensure_ascii=False).encode('utf-8')) + 2
        if row_bytes > MAX_ROWS_BYTES:
            raise ValueError('批量改名预览数据过多，请缩小输入范围并分批处理')
        entries.append(Entry(path, info, row))
    if remaining:
        raise ValueError('自定义文件名对应的原文件已不在输入中，请返回后重新预览')
    if not entries:
        raise ValueError('没有可重命名的普通文件')
    used = Counter(_key(item.row['name']) for item in entries if not item.row['error'])
    for item in entries:
        if not item.row['error'] and used[_key(item.row['name'])] > 1:
            item.row['error'] = '新文件名重复（不区分大小写）'
    return entries


def _receipt(entries):
    digest = hashlib.sha256(VERSION.encode('ascii'))
    for item in entries:
        parts = (item.row['source'], item.row['name'], file_stamp(item.info))
        # JSON escapes embedded newlines; each line is exactly one ordered input.
        digest.update(json.dumps(parts, ensure_ascii=True, separators=(',', ':')).encode('ascii'))
        digest.update(b'\n')
    # Full 256-bit digest in an opaque, versioned 64-character identifier:
    # existing desktop clients check the length, legacy IDs were all hex.
    return VERSION + base64.urlsafe_b64encode(digest.digest()).rstrip(b'=').decode('ascii')


def _verify_batch(ctx, inputs, entries):
    # Re-expand: a new or missing member in a selected folder invalidates the
    # receipt too. A previously copied source may change while later ones copy.
    for item, path in zip_longest(entries, _sources(ctx, inputs)):
        if (item is None or path is None or path != item.path or
                file_stamp(_info(path)) != file_stamp(item.info)):
            raise ValueError(CHANGED)


def preview_rename(request):
    values = request.get('inputs')
    params = request.get('params', {})
    if not isinstance(values, list) or not values or not isinstance(params, dict):
        raise ValueError('请选择待重命名的文件')
    if len(values) > MAX_VISITED:
        raise ValueError(f'批量改名最多检查 {MAX_VISITED:,} 个输入和目录条目，请分批处理')
    spec = TOOLS['file.rename'][0]['params']
    options = {param['key']: param['default'] for param in spec}
    if params.keys() - options.keys():
        raise ValueError('未知的重命名参数')
    options.update(params)
    inputs = [checked_path(value) for value in values]
    try:
        entries = _entries(None, inputs, options)
        _verify_batch(None, inputs, entries)
    except FileNotFoundError as exc:
        raise ValueError(CHANGED) from exc
    return dict(rows=[item.row for item in entries], plan=_receipt(entries))


def _copy(ctx, entry, dest):
    with dest.open('xb') as sink:
        transfer_stable_file(ctx, entry.path, CHANGED, expected=entry.info, sink=sink)
    # Keep the same metadata policy as core.copy_file; the final batch check
    # also covers a source edited between the transfer and this metadata copy.
    if os.name == 'nt':
        os.utime(dest, ns=(entry.info.st_atime_ns, entry.info.st_mtime_ns))
    else:
        shutil.copystat(entry.path, dest)


def run_rename(ctx, inputs, params):
    expected = params['expected_plan']
    if not isinstance(expected, str):
        raise ValueError('无效的预览校验值，请重新预览')
    if expected and (not expected.startswith(VERSION) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', expected[len(VERSION):])):
        if re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('这是旧版改名预览，未记录原文件版本，请重新预览')
        raise ValueError('无效的预览校验值，请重新预览')
    if params['manual_names'] and not expected:
        raise ValueError('请先预览自定义文件名')
    try:
        entries = _entries(ctx, inputs, params)
        for entry in entries:
            if entry.row['error']:
                raise ValueError(f"{entry.row['old']}：{entry.row['error']}")
        if expected and expected != _receipt(entries):
            raise ValueError(CHANGED)
        outputs = []
        for i, entry in enumerate(entries):
            ctx.tick(i, len(entries), entry.row['old'])
            dest = ctx.path(entry.row['name'])
            _copy(ctx, entry, dest)
            outputs.append(dest)
        _verify_batch(ctx, inputs, entries)
    except FileNotFoundError as exc:
        raise ValueError(CHANGED) from exc
    return outputs
