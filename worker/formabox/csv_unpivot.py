"""Turn explicitly selected columns of a bounded local CSV/TSV into rows."""

import json
import unicodedata

from .core import choice, param, tool
from .csv_append_rows import (DELIMITERS, ENCODINGS, FILE_BYTES, MAX_CELLS, MAX_COLUMNS,
                              MAX_HEADER_CHARS, MAX_ROWS, check_sources, read_csv, write_csv)
from .csv_join import BY_SUFFIX, DELIMITER_CHOICES, local_path as csv_local_path
from .datatools import csv_field


MAX_SELECTION_CHARS = 128 * 1024
LOCAL_ONLY = 'CSV 宽表转长表只接受本机文件和输出目录，不支持网址或网络共享'


def local_path(value, *, allow_missing=False):
    return csv_local_path(value, allow_missing=allow_missing, message=LOCAL_ONLY)


def _selection(raw, label, *, allow_empty=False):
    invalid = f'{label}须为不重复的完整表头 JSON 字符串数组'
    if not isinstance(raw, str) or len(raw) > MAX_SELECTION_CHARS:
        raise ValueError(invalid)
    try:
        names = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError(invalid) from None
    if (not isinstance(names, list) or len(names) > MAX_COLUMNS or (not names and not allow_empty)
            or any(not isinstance(name, str) or not name.strip() or len(name) > MAX_HEADER_CHARS
                   for name in names)
            or len(set(names)) != len(names)):
        raise ValueError(invalid)
    return names


def _new_name(value, label):
    if (not isinstance(value, str) or not value.strip() or len(value) > MAX_HEADER_CHARS
            or any(unicodedata.category(ch) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for ch in value)):
        raise ValueError(f'{label}须为非空、最多 {MAX_HEADER_CHARS} 字符的单行名称')
    return value


def _folded(name):
    # Only detect ambiguous column names here. Selection below deliberately
    # uses exact original text, not any normalized spellings.
    normal = unicodedata.normalize('NFKC', name)
    return unicodedata.normalize('NFKC', normal.casefold()).strip()


def _unambiguous(headers, label):
    seen = set()
    for name in headers:
        aliases = {_folded(name), _folded(csv_field(name))}
        if seen & aliases:
            raise ValueError(f'{label}在大小写、Unicode 等价或公式保护后有重名，请明确区分列名')
        seen.update(aliases)


def _plan(headers, ids, values, field_name, value_name):
    _unambiguous(headers, '原表表头')
    index = {name: i for i, name in enumerate(headers)}
    for names, label in ((ids, '固定列'), (values, '转行列')):
        if any(name not in index for name in names):
            raise ValueError(f'{label}中有未找到的表头；请核对编码、分隔符和完整名称')
    if set(ids) & set(values):
        raise ValueError('固定列与转行列不得重叠')
    output_headers = (*ids, field_name, value_name)
    if len(output_headers) > MAX_COLUMNS:
        raise ValueError('长表表头超过 512 列')
    _unambiguous(output_headers, '长表表头')
    if any(len(csv_field(name)) > MAX_HEADER_CHARS for name in output_headers):
        raise ValueError('长表列名加上公式保护后超过 256 字符，请缩短名称')
    return output_headers, tuple(index[name] for name in ids), tuple((name, index[name]) for name in values)


def _unpivot(ctx, rows, fixed, metrics, *, skip_empty, budget, counts):
    candidates = 0
    # Source-cell and output budgets cover both examined and emitted records.
    for row in rows:
        prefix = [row[i] for i in fixed]
        for name, index in metrics:
            if candidates % 128 == 0:
                ctx.check()
            candidates += 1
            value = row[index]
            if skip_empty and value == '':
                counts['skipped'] += 1
                continue
            if counts['written'] >= budget:
                raise ValueError('宽表转长表输出超过 10 万数据行或 100 万数据格')
            counts['written'] += 1
            yield (*prefix, name, value)


@tool('data.csv_unpivot', '文档', 'CSV 宽表转长表', [
    param('id_columns', '固定列表头（JSON 字符串数组，无固定列用 []）', '[]'),
    param('value_columns', '转行列表头（JSON 字符串数组）'),
    param('field_column', '新字段名称列', '字段'),
    param('value_column', '新字段值列', '值'),
    param('skip_empty', '跳过值为空字符串的记录', 'false', 'bool'),
    param('encoding', '输入编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('delimiter', '输入分隔符', BY_SUFFIX, 'choice', list(DELIMITER_CHOICES)),
], minimum=1, maximum=1,
      description='从 CSV/TSV 选定固定列及多个指标列，将每个指标列展开为字段和值两列，按原记录和所选列顺序输出。')
def unpivot_csv(ctx, inputs, params):
    ids = _selection(params['id_columns'], '固定列', allow_empty=True)
    values = _selection(params['value_columns'], '转行列')
    field_name = _new_name(params['field_column'], '字段名称列')
    value_name = _new_name(params['value_column'], '字段值列')
    skip_empty = choice(params, 'skip_empty', ('true', 'false')) == 'true'
    codec = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    fmt = choice(params, 'delimiter', DELIMITER_CHOICES)
    [source] = inputs
    source = local_path(str(source))
    local_path(str(ctx.root))
    if fmt == BY_SUFFIX:
        fmt = '制表符' if source.suffix.lower() == '.tsv' else '逗号'

    ctx.tick(0, 3, '读取原始宽表')
    headers, records, _, stamp = read_csv(
        ctx, source, 1, codec, DELIMITERS[fmt], remaining_bytes=FILE_BYTES,
        remaining_rows=MAX_ROWS, remaining_cells=MAX_CELLS, validate=local_path, action='转长表')
    output_headers, fixed, metrics = _plan(headers, ids, values, field_name, value_name)
    ctx.tick(1, 3, '按记录和所选指标列展开')
    width = len(output_headers)
    budget = min(MAX_ROWS, MAX_CELLS // width)
    if not skip_empty and len(records) * len(metrics) > budget:
        raise ValueError('宽表转长表输出超过 10 万数据行或 100 万数据格')
    counts = dict(written=0, skipped=0)
    rows = _unpivot(ctx, records, fixed, metrics, skip_empty=skip_empty, budget=budget, counts=counts)
    check_sources([source], [stamp], action='转长表')

    ctx.tick(2, 3, '写入长表 CSV')
    target = ctx.path('csv-unpivoted.csv')
    protected = write_csv(ctx, target, output_headers, [(output_headers, rows)])
    ctx.result_details[target] = {'csv_unpivot': dict(
        schema_version=1, input_rows=len(records), input_columns=len(headers),
        fixed_columns=len(fixed), metric_columns=len(metrics), output_rows=counts['written'], output_columns=width,
        skipped_empty_values=counts['skipped'], protected_header_cells=protected['protected_header_cells'],
        protected_data_cells=protected['protected_data_cells'])}
    check_sources([source], [stamp], action='转长表')
    ctx.tick(3, 3, 'CSV 宽表转长表完成')
    return [target]
