"""Bounded many-to-one joins of local delimited snapshots, with exact keys."""

import json
import os
from pathlib import Path
import re
from unicodedata import normalize

from .core import checked_path, choice, display_path, param, report, tool
from .csv_append_rows import (DELIMITERS, ENCODINGS, FILE_BYTES, MAX_CELLS, MAX_COLUMNS,
                              MAX_HEADER_CHARS, MAX_ROWS, check_sources, read_csv, write_csv)
from .datatools import csv_field
from .protocol import InvalidRequest


MAX_KEY_COLUMNS = 16
MAX_KEY_CHARS = 512
MAX_KEY_SETTING = 32768
BY_SUFFIX = '按扩展名'
DELIMITER_CHOICES = (BY_SUFFIX, *DELIMITERS)
LOCAL_ONLY = 'CSV 按键关联只接受本机文件和输出目录，不支持网址或网络共享'


def local_path(value, *, allow_missing=False, message=LOCAL_ONLY):
    """Reject URL, UNC and Windows mapped remote volumes before filesystem reads."""
    if isinstance(value, str) and value.strip():
        raw = value.strip()
        if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*://', raw):
            raise InvalidRequest(message)
        name = str(display_path(Path(value).expanduser()))
        if name.replace('\\', '/').startswith('//'):
            raise InvalidRequest(message)
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            anchor = Path(name).absolute().anchor
            if anchor.replace('\\', '/').startswith('//'):
                raise InvalidRequest(message)
            drive_type = ctypes.WinDLL('kernel32').GetDriveTypeW
            drive_type.argtypes = [wintypes.LPCWSTR]
            drive_type.restype = wintypes.UINT
            if drive_type(anchor) == 4:  # DRIVE_REMOTE
                raise InvalidRequest(message)
    return checked_path(value, allow_missing=allow_missing)


def _keys(raw, side):
    error = f'{side}键需要 1–{MAX_KEY_COLUMNS} 个不重复表头的 JSON 字符串数组'
    if not isinstance(raw, str) or len(raw) > MAX_KEY_SETTING:
        raise ValueError(error)
    try:
        values = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError(error) from None
    if (not isinstance(values, list) or not 1 <= len(values) <= MAX_KEY_COLUMNS
            or any(not isinstance(value, str) or not value.strip() or len(value) > MAX_HEADER_CHARS
                   for value in values)
            or len(set(values)) != len(values)):
        raise ValueError(error)
    return values


def _slots(headers, keys, side):
    position = {name: index for index, name in enumerate(headers)}
    if any(name not in position for name in keys):
        raise ValueError(f'{side}找不到所选键列；请核对编码、分隔符和完整表头')
    return tuple(position[name] for name in keys)


def _key(row, slots, side, number):
    values = tuple(row[i] for i in slots)
    if any(len(value) > MAX_KEY_CHARS for value in values):
        raise ValueError(f'{side}第 {number} 条逻辑记录的键字段超过 {MAX_KEY_CHARS} 字符')
    # Blank keys never match, but do not trim anything from nonblank values.
    return None if any(not value.strip() for value in values) else values


def _header_identity(name):
    # Output names must be unambiguous after spreadsheet formula protection.
    # This deliberately does not affect how source key names or values match.
    return normalize('NFC', csv_field(name).casefold())


def _output_headers(left, extra):
    used = {_header_identity(name) for name in left}
    if len(used) != len(left):
        raise ValueError('左表表头在大小写、Unicode 等价或公式保护后发生冲突，请先改名')
    reserved = {_header_identity(name) for name in extra} - used
    added, renamed = [], 0
    for name in extra:
        unique, identity = name, _header_identity(name)
        if identity in used:
            sequence = 1
            while True:
                suffix = '_右表' if sequence == 1 else f'_右表_{sequence}'
                unique = name[:MAX_HEADER_CHARS - len(suffix)] + suffix
                identity = _header_identity(unique)
                if identity not in used and identity not in reserved:
                    break
                sequence += 1
            renamed += 1
        else:
            reserved.discard(identity)
        used.add(identity)
        added.append(unique)
    return (*left, *added), renamed


def _delimiter(path, value):
    if value == BY_SUFFIX:
        return '\t' if path.suffix.lower() == '.tsv' else ','
    return DELIMITERS[value]


@tool('data.csv_join', '文档', 'CSV 按键横向关联', [
    param('left_keys', '左表键列表头（JSON 字符串数组）'),
    param('right_keys', '右表键列表头（留空沿用左表名称）'),
    param('mode', '关联方式', 'left', 'choice', ['left', 'inner']),
    param('left_encoding', '左表编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('right_encoding', '右表编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('left_delimiter', '左表分隔符', BY_SUFFIX, 'choice', list(DELIMITER_CHOICES)),
    param('right_delimiter', '右表分隔符', BY_SUFFIX, 'choice', list(DELIMITER_CHOICES)),
    param('include_report', '另存仅含计数的 JSON 报告', 'true', 'bool'),
], minimum=2, maximum=2,
      description='先选左表，再选唯一键的右表，按一列或组合键追加右表非键列。保持左表顺序，不覆盖原件。')
def join_csv(ctx, inputs, params):
    left_keys = _keys(params['left_keys'], '左表')
    raw_right = params['right_keys']
    right_keys = left_keys if isinstance(raw_right, str) and not raw_right.strip() else _keys(raw_right, '右表')
    if len(left_keys) != len(right_keys):
        raise ValueError('左右表键列数必须相同，并按对应顺序填写')
    mode = choice(params, 'mode', ('left', 'inner'))
    include_report = choice(params, 'include_report', ('true', 'false')) == 'true'
    paths = tuple(local_path(str(path)) for path in inputs)
    local_path(str(ctx.root))

    tables, stamps = [], []
    rows_remaining, cells_remaining = MAX_ROWS, MAX_CELLS
    for index, (side, path) in enumerate(zip(('left', 'right'), paths), 1):
        ctx.tick(index - 1, 4, f'读取第 {index} 份表格')
        codec = ENCODINGS[choice(params, f'{side}_encoding', tuple(ENCODINGS))]
        delimiter = _delimiter(path, choice(params, f'{side}_delimiter', DELIMITER_CHOICES))
        header, rows, _, stamp = read_csv(
            ctx, path, index, codec, delimiter, remaining_bytes=FILE_BYTES,
            remaining_rows=rows_remaining, remaining_cells=cells_remaining, validate=local_path, action='关联')
        tables.append((header, rows))
        stamps.append(stamp)
        rows_remaining -= len(rows)
        cells_remaining -= len(rows) * len(header)
    (left, left_rows), (right, right_rows) = tables

    left_slots = _slots(left, left_keys, '左表')
    right_slots = _slots(right, right_keys, '右表')
    right_key_set = set(right_slots)
    extra = tuple(i for i in range(len(right)) if i not in right_key_set)
    if len(left) + len(extra) > MAX_COLUMNS:
        raise ValueError('关联后的表头超过 512 列')
    headers, renamed = _output_headers(left, tuple(right[i] for i in extra))

    ctx.tick(2, 4, '校验右表唯一键并对齐记录')
    lookup = {}
    for index, row in enumerate(right_rows):
        if index % 128 == 0:
            ctx.check()
        key = _key(row, right_slots, '右表', index + 2)
        if key is None:
            raise ValueError(f'右表第 {index + 2} 条逻辑记录有空键')
        if key in lookup:
            raise ValueError(f'右表第 {index + 2} 条逻辑记录的键重复；须先确认每组键只对应一条记录')
        lookup[key] = index

    used = set()
    matched = blank = emitted = 0
    empty = [''] * len(extra)
    width = len(headers)
    row_budget = MAX_CELLS // width

    def joined_rows():
        nonlocal matched, blank, emitted
        for index, row in enumerate(left_rows):
            if index % 128 == 0:
                ctx.check()
            key = _key(row, left_slots, '左表', index + 2)
            right_index = lookup.get(key)
            blank += key is None
            if right_index is not None:
                matched += 1
                used.add(right_index)
                additions = [right_rows[right_index][i] for i in extra]
            elif mode == 'left':
                additions = empty
            else:
                continue
            if emitted >= row_budget:
                raise ValueError('关联后的输出超过 100 万单元格')
            emitted += 1
            yield row + additions

    check_sources(paths, stamps, action='关联')
    ctx.tick(3, 4, '写入关联 CSV')
    target = ctx.path('csv-joined.csv')
    counts = write_csv(ctx, target, headers, [(headers, joined_rows())])
    counts['missing_cells_filled'] = (len(left_rows) - matched) * len(extra) if mode == 'left' else 0
    summary = dict(schema_version=1, mode=mode, left_rows=len(left_rows), right_rows=len(right_rows),
                   matched_left_rows=matched, unmatched_left_rows=len(left_rows) - matched,
                   blank_left_key_rows=blank, used_right_rows=len(used), unused_right_rows=len(right_rows) - len(used),
                   appended_right_columns=len(extra), renamed_right_columns=renamed,
                   output_rows=emitted, output_columns=width, **counts)
    ctx.result_details[target] = {'csv_join': summary}
    outputs = [target]
    if include_report:
        outputs += report(ctx, 'csv-join-counts.json', summary)
    check_sources(paths, stamps, action='关联')
    ctx.tick(4, 4, 'CSV 按键关联完成')
    return outputs
