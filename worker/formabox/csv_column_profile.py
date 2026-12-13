"""Summarize column completeness without retaining source values in the report."""

import json

from .core import choice, param, report, tool
from .csv_append_rows import (DELIMITERS, ENCODINGS, FILE_BYTES, MAX_CELLS,
                              MAX_COLUMNS, MAX_HEADER_CHARS, MAX_ROWS, read_csv)
from .csv_compare import check_snapshot


@tool('data.csv_column_profile', '文档', 'CSV 列完整性统计', [
    param('columns', '表头 JSON 数组（空白代表所有列）', ''),
    param('encoding', '编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('delimiter', '分隔符', '逗号', 'choice', list(DELIMITERS)),
], maximum=1, description='报告空白、非空、外侧空白、首个空白记录及非空字段字符数范围，不包含列名、文件名或值。')
def csv_column_profile(ctx, inputs, params):
    [source] = inputs
    raw = params.get('columns', '')
    if not isinstance(raw, str) or len(raw) > 65536:
        raise ValueError('列选择须为 JSON 字符串数组')
    selected = None
    if raw.strip():
        try:
            selected = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError('列选择须为 JSON 字符串数组') from None
        if (not isinstance(selected, list) or not 1 <= len(selected) <= MAX_COLUMNS
                or any(not isinstance(c, str) or not c.strip() or len(c) > MAX_HEADER_CHARS for c in selected)
                or len(set(selected)) != len(selected)):
            raise ValueError('列选择须为不重复的表头数组')
    codec = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    delimiter = DELIMITERS[choice(params, 'delimiter', tuple(DELIMITERS))]
    header, rows, _, stamp = read_csv(ctx, source, 1, codec, delimiter, remaining_bytes=FILE_BYTES,
                                     remaining_rows=MAX_ROWS, remaining_cells=MAX_CELLS)
    index_of = {name: i for i, name in enumerate(header)}
    if selected is not None and any(name not in index_of for name in selected):
        raise ValueError('部分选择的表头不存在（须完全匹配）')
    positions = range(len(header)) if selected is None else [index_of[name] for name in selected]
    profiles = [{'column': i + 1, 'blank': 0, 'nonblank': 0, 'outer_whitespace': 0,
                 'min_codepoints': None, 'max_codepoints': None, 'first_blank_record': None}
                for i in positions]
    for record, row in enumerate(rows, 2):
        if record % 128 == 2:
            ctx.check()
        for profile in profiles:
            value = row[profile['column'] - 1]
            trimmed = value.strip()
            profile['outer_whitespace'] += value != trimmed
            if not trimmed:
                profile['blank'] += 1
                if profile['first_blank_record'] is None:
                    profile['first_blank_record'] = record
                continue
            length = len(value)
            profile['nonblank'] += 1
            if profile['min_codepoints'] is None or length < profile['min_codepoints']:
                profile['min_codepoints'] = length
            if profile['max_codepoints'] is None or length > profile['max_codepoints']:
                profile['max_codepoints'] = length
    ctx.check()
    check_snapshot(source, stamp, '源表格')
    return report(ctx, 'csv-column-profile.json', {
        'version': 1, 'data_rows': len(rows), 'columns': profiles, 'record_includes_header': True,
        'length_basis': 'untrimmed_nonblank_unicode_codepoints',
    })
