"""Group bounded CSV/TSV records by exact keys and optionally sum one decimal column."""

from dataclasses import dataclass
import json
import re
import unicodedata

from .core import choice, param, tool
from .csv_append_rows import (DELIMITERS, ENCODINGS, FILE_BYTES, MAX_CELLS, MAX_HEADER_CHARS,
                              MAX_ROWS, GeneratedDecimal, check_sources, read_csv, write_csv)
from .csv_join import BY_SUFFIX, DELIMITER_CHOICES, local_path as csv_local_path
from .datatools import csv_field


MAX_KEYS = 16
MAX_KEY_SETTING = 32768
MAX_DIGITS = 64
MAX_SCALE = 18
SCALE_FACTOR = 10**MAX_SCALE
LOCAL_ONLY = 'CSV 按键分组汇总只接受本机文件和输出目录，不支持网址或网络共享'
RECORD_COUNT = '记录数'
SUM_COLUMN = '求和值'
EMPTY_COUNT = '空值数'
_DECIMAL = re.compile(r'([+-]?)([0-9]+)(?:\.([0-9]+))?')


def local_path(value, *, allow_missing=False):
    return csv_local_path(value, allow_missing=allow_missing, message=LOCAL_ONLY)


def _key_columns(raw):
    error = f'分组键须为 1–{MAX_KEYS} 个不重复完整表头的 JSON 字符串数组'
    if not isinstance(raw, str) or len(raw) > MAX_KEY_SETTING:
        raise ValueError(error)
    try:
        values = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError(error) from None
    if (not isinstance(values, list) or not 1 <= len(values) <= MAX_KEYS
            or any(not isinstance(value, str) or not value.strip() or len(value) > MAX_HEADER_CHARS
                   for value in values)
            or len(values) != len(set(values))):
        raise ValueError(error)
    return tuple(values)


def _fold(text):
    normal = unicodedata.normalize('NFKC', text)
    return unicodedata.normalize('NFKC', normal.casefold()).strip()


def _group_headers(keys, sum_enabled):
    headers = (*keys, RECORD_COUNT, *((SUM_COLUMN, EMPTY_COUNT) if sum_enabled else ()))
    seen = set()
    for name in headers:
        serialized = csv_field(name)
        aliases = {_fold(name), _fold(serialized)}
        if seen & aliases:
            raise ValueError('输出列名在大小写、Unicode 等价或公式保护后冲突；请先区分键列名')
        if len(serialized) > MAX_HEADER_CHARS:
            raise ValueError('输出列名加公式保护后超过 256 字符')
        seen.update(aliases)
    return headers


def _scaled_decimal(value, record):
    # One fixed scale keeps arithmetic exact even when cancellation of large
    # positive and negative values leaves a tiny fractional difference.
    error = (f'第 {record} 条逻辑记录的求和列不是受支持的十进制数'
             f'（最多 {MAX_DIGITS} 位数字、小数最多 {MAX_SCALE} 位；不接受空白、指数或千位符）')
    if len(value) > MAX_DIGITS + 2 or not (match := _DECIMAL.fullmatch(value)):
        raise ValueError(error)
    sign, integer, fractional = match.groups()
    fractional = fractional or ''
    if len(integer) + len(fractional) > MAX_DIGITS or len(fractional) > MAX_SCALE:
        raise ValueError(error)
    amount = int(integer) * SCALE_FACTOR + int(fractional.ljust(MAX_SCALE, '0'))
    return -amount if sign == '-' else amount


def _render_decimal(scaled):
    integer, fractional = divmod(abs(scaled), SCALE_FACTOR)
    text = ('-' if scaled < 0 else '') + str(integer)
    if fractional:
        text += '.' + f'{fractional:0{MAX_SCALE}d}'.rstrip('0')
    return GeneratedDecimal(text)


@dataclass
class _Aggregate:
    rows: int = 0
    numbers: int = 0
    amount: int = 0


def _groups(ctx, records, key_slots, sum_slot, group_budget):
    groups = {}
    serialized_keys = set()
    for index, row in enumerate(records, 2):
        if index % 128 == 2:
            ctx.check()
        key = tuple(row[slot] for slot in key_slots)
        item = groups.get(key)
        if item is None:
            if len(groups) >= group_budget:
                raise ValueError('分组输出超过 10 万数据行或 100 万数据格')
            # Arbitrary key text is always protected. Distinct source groups
            # must not collapse to identical labels in the exported table.
            serialized = tuple(csv_field(piece) for piece in key)
            if serialized in serialized_keys:
                raise ValueError('不同分组的键在 CSV 公式保护后相同；请先区分键值')
            serialized_keys.add(serialized)
            item = groups[key] = _Aggregate()
        item.rows += 1
        if sum_slot is not None and row[sum_slot] != '':
            item.amount += _scaled_decimal(row[sum_slot], index)
            item.numbers += 1
    return groups


@tool('data.csv_group', '文档', 'CSV 按键分组汇总', [
    param('key_columns', '分组键列表头（JSON 字符串数组）'),
    param('sum_column', '求和列表头（可空，只统计条数）'),
    param('encoding', '输入编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('delimiter', '输入分隔符', BY_SUFFIX, 'choice', list(DELIMITER_CHOICES)),
], minimum=1, maximum=1,
      description='按一列或组合键将 CSV/TSV 原文精确分组，统计记录数，可对一列十进制数字求精确总和。')
def group_csv(ctx, inputs, params):
    key_names = _key_columns(params['key_columns'])
    sum_name = params['sum_column']
    if (not isinstance(sum_name, str) or len(sum_name) > MAX_HEADER_CHARS
            or (sum_name and not sum_name.strip())):
        raise ValueError('求和列须为完整表头，留空表示不求和')
    sum_enabled = sum_name != ''
    output_headers = _group_headers(key_names, sum_enabled)

    codec = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    fmt = choice(params, 'delimiter', DELIMITER_CHOICES)
    [source] = inputs
    source = local_path(str(source))
    local_path(str(ctx.root))
    if fmt == BY_SUFFIX:
        fmt = '制表符' if source.suffix.lower() == '.tsv' else '逗号'

    ctx.tick(0, 3, '读取待分组表格')
    headers, records, _, stamp = read_csv(
        ctx, source, 1, codec, DELIMITERS[fmt], remaining_bytes=FILE_BYTES,
        remaining_rows=MAX_ROWS, remaining_cells=MAX_CELLS, validate=local_path, action='分组汇总')
    index = {name: slot for slot, name in enumerate(headers)}
    if any(name not in index for name in key_names):
        raise ValueError('找不到所选分组键列；请核对编码、分隔符与完整表头')
    if sum_enabled and sum_name not in index:
        raise ValueError('找不到所选求和列；请核对完整表头')
    key_slots = tuple(index[name] for name in key_names)
    sum_slot = index[sum_name] if sum_enabled else None

    ctx.tick(1, 3, '分组并汇总记录')
    width = len(output_headers)
    groups = _groups(ctx, records, key_slots, sum_slot, min(MAX_ROWS, MAX_CELLS // width))
    summed = 0

    def output_rows():
        nonlocal summed
        for ordinal, (key, item) in enumerate(groups.items()):
            if ordinal % 128 == 0:
                ctx.check()
            row = [*key, str(item.rows)]
            if sum_enabled:
                row += [_render_decimal(item.amount) if item.numbers else '', str(item.rows - item.numbers)]
                summed += item.numbers
            yield row

    check_sources([source], [stamp], action='分组汇总')

    ctx.tick(2, 3, '写入分组汇总 CSV')
    target = ctx.path('csv-grouped.csv')
    protected = write_csv(ctx, target, output_headers, [(output_headers, output_rows())])
    ctx.result_details[target] = {'csv_group': dict(
        schema_version=1, input_rows=len(records), input_columns=len(headers),
        group_count=len(groups), key_columns=len(key_slots), output_columns=width,
        sum_enabled=sum_enabled, summed_values=summed,
        skipped_empty_values=len(records) - summed if sum_enabled else 0,
        protected_header_cells=protected['protected_header_cells'],
        protected_data_cells=protected['protected_data_cells'])}
    check_sources([source], [stamp], action='分组汇总')
    ctx.tick(3, 3, 'CSV 按键分组汇总完成')
    return [target]
