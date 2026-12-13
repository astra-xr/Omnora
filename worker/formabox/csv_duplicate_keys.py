"""Find repeated composite keys without copying cell data into the report."""

import csv
from io import StringIO
import json
import os

from .core import choice, extended_path, param, report, tool
from .csv_compare import (DELIMITERS, ENCODINGS, MAX_BYTES, MAX_CELLS, MAX_COLUMNS,
                          MAX_KEY_LENGTH, MAX_NAME_LENGTH, MAX_ROWS, check_snapshot, file_stamp)

SAMPLE_GROUPS = 100
SAMPLE_POSITIONS = 30


@tool('data.csv_duplicate_keys', '文档', 'CSV 组合键重复检查', [
    param('key_columns', '键列表头 JSON 数组（例如 ["地区","编号"]）'),
    param('delimiter', '分隔符', '逗号', 'choice', list(DELIMITERS)),
    param('encoding', '编码', 'UTF-8', 'choice', list(ENCODINGS)),
], maximum=1, description='按一列或多列原文组合分组，输出重复数量与行位置；跳过空键，不输出字段或文件名。')
def duplicate_csv_keys(ctx, inputs, params):
    [source] = inputs
    raw_columns = params.get('key_columns', '')
    try:
        requested = json.loads(raw_columns) if isinstance(raw_columns, str) and len(raw_columns) <= 8192 else None
    except (ValueError, RecursionError):
        requested = None
    if (not isinstance(requested, list) or not 1 <= len(requested) <= 16
            or any(not isinstance(c, str) or not c.strip() or len(c) > MAX_NAME_LENGTH for c in requested)
            or len(set(requested)) != len(requested)):
        raise ValueError('请选择 1–16 个不重复的表头（JSON 字符串数组）')
    codec = ENCODINGS[choice(params, 'encoding', ('utf-8', 'gb18030')).upper()]
    delimiter = DELIMITERS[choice(params, 'delimiter', tuple(DELIMITERS))]
    path = extended_path(source)
    ctx.check()
    try:
        if path.suffix.lower() not in ('.csv', '.tsv') or not path.is_file():
            raise ValueError('请选择 CSV 或 TSV 文件')
        with path.open('rb') as stream:
            stamp = file_stamp(os.fstat(stream.fileno()))
            raw = stream.read(MAX_BYTES + 1)
            if file_stamp(os.fstat(stream.fileno())) != stamp:
                raise ValueError('源表格读取期间发生变化')
    except OSError:
        raise ValueError('无法读取源表格') from None
    if len(raw) > MAX_BYTES:
        raise ValueError('输入不得超过 8 MiB')
    try:
        if codec == 'gb18030' and raw.startswith(b'\xef\xbb\xbf'):
            raise UnicodeError
        content = raw.decode(codec)
    except UnicodeError:
        raise ValueError('所选编码无法读取输入') from None
    if '\0' in content:
        raise ValueError('输入含空字符')
    reader = csv.reader(StringIO(content, newline=''), delimiter=delimiter, strict=True)
    keys = {}
    data_rows = blank_key_rows = 0
    try:
        header = next(reader, [])
        if (not 1 <= len(header) <= MAX_COLUMNS or len(set(header)) != len(header)
                or any(not name.strip() or len(name) > MAX_NAME_LENGTH for name in header)):
            raise ValueError('需要有效且唯一的表头')
        if not set(requested) <= set(header):
            raise ValueError('找不到指定表头（须完全匹配）')
        positions = [header.index(name) for name in requested]
        previous = reader.line_num
        for data_rows, row in enumerate(reader, 1):
            if data_rows % 128 == 1:
                ctx.check()
            if data_rows > MAX_ROWS or data_rows * len(header) > MAX_CELLS:
                raise ValueError('超出 100,000 条记录或 100 万单元格上限')
            coordinate = {'record': data_rows + 1, 'line_start': previous + 1, 'line_end': reader.line_num}
            previous = reader.line_num
            if len(row) != len(header):
                raise ValueError(f'第 {data_rows + 1} 条记录列数与表头不一致')
            key = tuple(row[index] for index in positions)
            if any(not value.strip() for value in key):
                blank_key_rows += 1
                continue
            if any(len(value) > MAX_KEY_LENGTH for value in key):
                raise ValueError(f'第 {data_rows + 1} 条记录键字段超过 512 字符')
            group = keys.setdefault(key, [0, []])
            group[0] += 1
            if len(group[1]) < SAMPLE_POSITIONS:
                group[1].append(coordinate)
    except csv.Error:
        raise ValueError(f'CSV 格式无效（第 {reader.line_num} 个物理行）') from None
    ctx.check()
    check_snapshot(source, stamp, '源表格')
    total_groups = total_rows = 0
    sample = []
    for count, coords in keys.values():
        if count > 1:
            total_groups += 1
            total_rows += count
            if len(sample) < SAMPLE_GROUPS:
                sample.append({'count': count, 'positions': coords, 'positions_truncated': count > len(coords)})
    return report(ctx, 'csv-duplicate-keys.json', {
        'version': 1, 'data_rows': data_rows, 'blank_key_rows': blank_key_rows,
        'duplicate_group_count': total_groups, 'duplicate_row_count': total_rows,
        'groups_truncated': total_groups > len(sample), 'groups': sample,
        'limits': {'sample_groups': SAMPLE_GROUPS, 'sample_positions_per_group': SAMPLE_POSITIONS,
                   'record_includes_header': True},
    })
