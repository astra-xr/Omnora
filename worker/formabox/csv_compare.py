"""Compare local CSV snapshots by an explicit, exact, unique key."""

import csv
from io import StringIO
import os

from .core import choice, extended_path, param, report, tool, truth

ENCODINGS = {'UTF-8': 'utf-8-sig', 'GB18030': 'gb18030'}
DELIMITERS = {'逗号': ',', '分号': ';', '制表符': '\t'}
MAX_BYTES = 8 * 1024**2
MAX_ROWS = 100_000
MAX_COLUMNS = 512
MAX_CELLS = 1_000_000
MAX_NAME_LENGTH = 256
MAX_KEY_LENGTH = 512
SAMPLE_LIMIT = 30
COLUMN_SAMPLE_LIMIT = 32


def file_stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_snapshot(ctx, path, side, key_column, encoding, delimiter, baseline=None, *, allow_schema_changes=False):
    ctx.check()
    path = extended_path(path)
    if path.suffix.lower() not in ('.csv', '.tsv') or not path.is_file():
        raise ValueError(f'{side}必须是 CSV 或 TSV 文件')
    try:
        with path.open('rb') as stream:
            opened = file_stamp(os.fstat(stream.fileno()))
            raw = stream.read(MAX_BYTES + 1)
            if file_stamp(os.fstat(stream.fileno())) != opened:
                raise ValueError(f'{side}在读取期间发生变化，请重新比较')
    except OSError:
        raise ValueError(f'无法读取{side}') from None
    if len(raw) > MAX_BYTES:
        raise ValueError(f'{side}超过每份 8 MiB 上限')
    try:
        if encoding == 'gb18030' and raw.startswith(b'\xef\xbb\xbf'):
            raise UnicodeError
        text = raw.decode(encoding)
    except UnicodeError:
        raise ValueError(f'{side}不能用所选编码读取，请核对 UTF-8 或 GB18030') from None
    if '\0' in text:
        raise ValueError(f'{side}包含空字符')
    ctx.check()
    rows = {}
    reader = csv.reader(StringIO(text, newline=''), delimiter=delimiter, strict=True)
    try:
        headers = tuple(next(reader, ()))
        if not 1 <= len(headers) <= MAX_COLUMNS:
            raise ValueError(f'{side}需有 1–512 列表头')
        if any(not name.strip() or len(name) > MAX_NAME_LENGTH for name in headers):
            raise ValueError(f'{side}含空表头或表头长度超过 256 字符')
        if len(set(headers)) != len(headers):
            raise ValueError(f'{side}含重复表头')
        positions = {name: index for index, name in enumerate(headers)}
        if key_column not in positions:
            raise ValueError(f'{side}没有指定的键列（表头须完全匹配）')
        if baseline is not None and not allow_schema_changes and positions.keys() != set(baseline):
            raise ValueError('两份快照的表头必须完全相同（列顺序不限）')
        # Keep new rows aligned to the old format on the shared columns.
        order = tuple(positions[name] for name in baseline if name in positions) if baseline is not None else None
        key_index = positions[key_column]
        for record, row in enumerate(reader, 2):
            count = record - 1
            if count % 128 == 0:
                ctx.check()
            if count > MAX_ROWS or count * len(headers) > MAX_CELLS:
                raise ValueError(f'{side}超过 100000 条数据记录或 100 万单元格上限')
            if len(row) != len(headers):
                raise ValueError(f'{side}第 {record} 条记录的列数与表头不一致')
            key = row[key_index]
            if not key.strip() or len(key) > MAX_KEY_LENGTH:
                raise ValueError(f'{side}第 {record} 条记录的键为空或超过 512 字符')
            if key in rows:
                raise ValueError(f'{side}第 {record} 条记录的键重复')
            rows[key] = tuple(row[i] for i in order) if order is not None else tuple(row)
    except csv.Error:
        raise ValueError(f'{side}的 CSV 格式或字段大小无效（第 {reader.line_num} 个物理行）') from None
    ctx.check()
    return headers, rows, opened


def check_snapshot(path, expected, side):
    try:
        if file_stamp(extended_path(path).stat()) == expected:
            return
    except OSError:
        pass
    raise ValueError(f'{side}在比较期间发生变化或已无法读取，请重新比较')


def summarize(ctx, headers, old, new, *, old_projection=None, include_samples=True):
    summary = dict(old_rows=len(old), new_rows=len(new), added=0, removed=0, changed=0, unchanged=0)
    samples = dict(added=[], removed=[], changed=[])
    for index, (key, after) in enumerate(new.items()):
        if index % 128 == 0:
            ctx.check()
        before = old.get(key)
        if before is None:
            summary['added'] += 1
            if include_samples and len(samples['added']) < SAMPLE_LIMIT:
                samples['added'].append(key)
            continue
        if old_projection is not None:
            before = tuple(before[index] for index in old_projection)
        if before == after:
            summary['unchanged'] += 1
        else:
            summary['changed'] += 1
            if include_samples and len(samples['changed']) < SAMPLE_LIMIT:
                changed = [name for name, previous, current in zip(headers, before, after) if previous != current]
                samples['changed'].append(dict(key=key, changed_columns=changed[:COLUMN_SAMPLE_LIMIT],
                                               changed_column_count=len(changed)))
    for index, key in enumerate(old):
        if index % 128 == 0:
            ctx.check()
        if key not in new:
            summary['removed'] += 1
            if include_samples and len(samples['removed']) < SAMPLE_LIMIT:
                samples['removed'].append(key)
    return summary, samples


@tool('data.csv_compare', '文档', 'CSV 快照对比', [
    param('key_column', '键列表头（必填、区分大小写）'),
    param('delimiter', '两份快照的分隔符', '逗号', 'choice', list(DELIMITERS)),
    param('reverse_order', '交换新旧快照', 'false', 'bool'),
    param('old_encoding', '旧快照编码（按交换后顺序）', 'UTF-8', 'choice', list(ENCODINGS)),
    param('new_encoding', '新快照编码（按交换后顺序）', 'UTF-8', 'choice', list(ENCODINGS)),
    param('summary_only', '仅统计，不输出键值样本', 'false', 'bool'),
    param('allow_schema_changes', '允许新增或删除列', 'false', 'bool'),
], minimum=2, maximum=2,
      description='按旧、新顺序选择两份 CSV/TSV（也可交换），按同名唯一键匹配。默认要求表头相同（允许重排列）。'
                  '允许列变动时只比较共有列；仅统计模式不输出键值样本，表头名称仍可能出现在本地 JSON。')
def csv_compare(ctx, inputs, params):
    key_column = params['key_column']
    if not isinstance(key_column, str) or not key_column.strip() or len(key_column) > MAX_NAME_LENGTH:
        raise ValueError('请填写与表头完全相同的键列名（最多 256 字符）')
    delimiter = DELIMITERS[choice(params, 'delimiter', tuple(DELIMITERS))]
    encodings = {label.lower(): name for label, name in ENCODINGS.items()}
    old_encoding = encodings[choice(params, 'old_encoding', tuple(encodings))]
    new_encoding = encodings[choice(params, 'new_encoding', tuple(encodings))]
    old, new = reversed(inputs) if truth(params['reverse_order']) else inputs
    allow_schema_changes = truth(params['allow_schema_changes'])
    summary_only = truth(params['summary_only'])
    ctx.tick(0, 3, '读取旧快照')
    headers, baseline, old_stamp = read_snapshot(ctx, old, '旧快照', key_column, old_encoding, delimiter)
    ctx.tick(1, 3, '读取新快照')
    new_headers, updated, new_stamp = read_snapshot(
        ctx, new, '新快照', key_column, new_encoding, delimiter, headers, allow_schema_changes=allow_schema_changes)
    ctx.tick(2, 3, '比较唯一键与字段')
    common = headers
    old_projection = None
    schema_changes = None
    if allow_schema_changes:
        old_names = set(headers)
        new_names = set(new_headers)
        common = tuple(name for name in headers if name in new_names)
        if len(common) != len(headers):
            old_projection = tuple(index for index, name in enumerate(headers) if name in new_names)
        schema_changes = dict(added_columns=[name for name in new_headers if name not in old_names],
                              removed_columns=[name for name in headers if name not in new_names],
                              compared_column_count=len(common) - 1)
    summary, samples = summarize(ctx, common, baseline, updated, old_projection=old_projection,
                                 include_samples=not summary_only)
    check_snapshot(old, old_stamp, '旧快照')
    check_snapshot(new, new_stamp, '新快照')
    ctx.tick(3, 3, '已比较两份快照')
    comparison = ('表头、键和值按解码后的字符串原样比较；不转换类型或大小写，不裁剪空白。'
                  '列顺序和记录顺序不影响比较。')
    if summary_only:
        comparison += '未记录键值样本；报告仍保留键列表头。'
    else:
        comparison += '新增、改动样本按新快照行序排列，删除样本按旧快照行序排列。'
    if allow_schema_changes:
        comparison += '匹配同一键的行只比较两表共有的非键列；新增、删除列单独列出，不计为行变动。'
    data = dict(schema_version=1, key_column=key_column, summary=summary, samples=samples,
                sample_limit_per_kind=SAMPLE_LIMIT, column_sample_limit_per_key=COLUMN_SAMPLE_LIMIT,
                comparison=comparison)
    if summary_only:
        data['summary_only'] = True
    if schema_changes is not None:
        data['schema_changes'] = schema_changes
    return report(ctx, 'csv-snapshot-compare.json', data)
