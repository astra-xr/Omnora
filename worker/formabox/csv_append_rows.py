"""Append rows from bounded local CSV/TSV files with spreadsheet-safe cells."""

from codecs import BOM_UTF8
import csv
from dataclasses import dataclass
from io import BytesIO, TextIOWrapper
import os
import re

from .core import choice, extended_path, param, report, tool, truth
from .datatools import csv_field
from .file_snapshot import file_stamp, read_stable_file

ENCODINGS = {'utf-8': 'utf-8-sig', 'gb18030': 'gb18030'}
DELIMITERS = {'逗号': ',', '分号': ';', '制表符': '\t'}
MAX_FILES = 32
FILE_BYTES = 8 * 1024**2
TOTAL_BYTES = 32 * 1024**2
OUTPUT_BYTES = 64 * 1024**2
MAX_ROWS = 100_000
MAX_COLUMNS = 512
MAX_HEADER_CHARS = 256
MAX_CELLS = 1_000_000
_CANONICAL_DECIMAL = re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]*[1-9])?')


@dataclass(frozen=True)
class GeneratedDecimal:
    """A program-computed, canonical decimal, never an untrusted cell string."""

    text: str

    def __post_init__(self):
        if (not isinstance(self.text, str) or not 1 <= len(self.text) <= 96
                or self.text == '-0' or not _CANONICAL_DECIMAL.fullmatch(self.text)):
            raise ValueError('无法写出非标准的计算数值')


def read_csv(ctx, path, ordinal, encoding, delimiter, *, remaining_bytes, remaining_rows, remaining_cells,
             validate=None, action='合并'):
    ctx.check()
    label = f'第 {ordinal} 份输入'
    path = extended_path(path)
    if path.suffix.lower() not in ('.csv', '.tsv'):
        raise ValueError(f'{label}不是 CSV/TSV 文件')
    changed = f'{label}不是普通文件或在读取期间发生变化'
    limit = min(FILE_BYTES, remaining_bytes)
    too_large = f'{label}超出单份 8 MiB 或全部输入大小上限'
    try:
        with read_stable_file(path, changed, validate=validate) as (stream, size):
            if size > limit:
                raise ValueError(too_large)
            stamp = file_stamp(os.fstat(stream.fileno()))
            raw = stream.read(size + 1)
            if len(raw) != size:
                raise ValueError(changed)
    except OSError:
        raise ValueError(f'无法读取{label}') from None
    # Both accepted encodings map NUL to a single zero byte. Keep the bounded
    # input snapshot; do not retain a second complete Unicode copy/StringIO
    # allocation while collecting records. newline='' preserves quoted CR/LF.
    if encoding == 'gb18030' and raw.startswith(BOM_UTF8):
        raise ValueError(f'{label}无法按所选编码读取')
    if b'\0' in raw:
        raise ValueError(f'{label}包含空字符')
    with TextIOWrapper(BytesIO(raw), encoding=encoding, newline='') as decoded:
        reader = csv.reader(decoded, delimiter=delimiter, strict=True)
        try:
            headers = tuple(next(reader, ()))
            if not 1 <= len(headers) <= MAX_COLUMNS:
                raise ValueError(f'{label}需要 1–512 列表头')
            if any(not value.strip() or len(value) > MAX_HEADER_CHARS for value in headers):
                raise ValueError(f'{label}出现空表头或超出 256 字符的列名')
            if len(set(headers)) != len(headers):
                raise ValueError(f'{label}出现重复表头')
            width = len(headers)
            row_budget = min(remaining_rows, remaining_cells // width)
            data = []
            for index, row in enumerate(reader, 1):
                if index % 128 == 0:
                    ctx.check()
                if index > row_budget:
                    raise ValueError(f'{action}限 100000 条数据行及 100 万原始或输出数据单元格')
                if len(row) != width:
                    raise ValueError(f'{label}第 {index + 1} 条逻辑记录的列数与表头不符')
                data.append(row)
        except UnicodeError:
            raise ValueError(f'{label}无法按所选编码读取') from None
        except csv.Error:
            raise ValueError(f'{label}的 CSV 格式或字段大小无效（第 {reader.line_num} 个物理行）') from None
    ctx.check()
    return headers, data, len(raw), stamp


def check_sources(paths, stamps, *, action='合并'):
    for ordinal, (path, expected) in enumerate(zip(paths, stamps), 1):
        try:
            if file_stamp(extended_path(path).stat()) == expected:
                continue
        except OSError:
            pass
        raise ValueError(f'第 {ordinal} 份输入在{action}期间发生变化或无法读取，请重试')


class _CappedUTF8:
    """Text sink for csv.writer, with an exact on-disk byte budget (including BOM)."""

    def __init__(self, stream):
        self.stream = stream
        self.written = len(BOM_UTF8)
        stream.write(BOM_UTF8)

    def write(self, text):
        data = text.encode('utf-8')
        if self.written + len(data) > OUTPUT_BYTES:
            raise ValueError('合并结果超过 64 MiB 上限')
        self.stream.write(data)
        self.written += len(data)
        return len(text)


def write_csv(ctx, target, headers, groups):
    # Materialize column names only. Each group may supply a single-pass row
    # iterator: joins/unpivots do not have to hold a second complete table.
    headers = tuple(headers)
    safe_headers = [csv_field(value) for value in headers]
    if len(set(safe_headers)) != len(headers):
        raise ValueError('启用公式保护后表头冲突，请先修改源表列名')
    protected_headers = sum(left != right for left, right in zip(headers, safe_headers))
    protected_values = blanks_added = 0
    with extended_path(target).open('xb') as stream:
        writer = csv.writer(_CappedUTF8(stream), quoting=csv.QUOTE_ALL)
        writer.writerow(safe_headers)
        for source_headers, rows in groups:
            ctx.check()
            positions = {column: index for index, column in enumerate(source_headers)}
            projection = None if tuple(source_headers) == headers else [positions.get(column) for column in headers]
            missing = len(headers) - len(source_headers)
            for index, row in enumerate(rows):
                if index % 128 == 0:
                    ctx.check()
                protected = []
                for value in row:
                    if type(value) is GeneratedDecimal:
                        protected.append(value.text)
                    else:
                        safe = csv_field(value)
                        protected_values += value != safe
                        protected.append(safe)
                writer.writerow(protected if projection is None else
                                ('' if slot is None else protected[slot] for slot in projection))
                blanks_added += missing
    return dict(protected_header_cells=protected_headers, protected_data_cells=protected_values,
                missing_cells_filled=blanks_added)


@tool('data.csv_append_rows', '文档', '批量 CSV 纵向合并', [
    param('encoding', '所有输入的编码', 'UTF-8', 'choice', ['UTF-8', 'GB18030']),
    param('delimiter', '所有输入的分隔符', '逗号', 'choice', list(DELIMITERS)),
    param('allow_new_columns', '不同表头取并集，缺项留空', 'false', 'bool'),
    param('include_report', '生成仅含计数的 JSON 报告', 'false', 'bool'),
], minimum=2, maximum=MAX_FILES,
      description='按输入顺序纵向合并 CSV/TSV，默认列名集合必须相同，可重排。输出为逗号分隔的 UTF-8 BOM CSV；'
                  '疑似公式文本会加单引号保护，报告不含路径、表头或单元格内容。')
def append_csv_rows(ctx, inputs, params):
    encoding = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    delimiter = DELIMITERS[choice(params, 'delimiter', tuple(DELIMITERS))]
    combine_headers = truth(params['allow_new_columns'])
    headers = {}
    groups = []
    stamps = []
    rows_total = bytes_total = cells_total = 0
    progress_total = len(inputs) + 1
    for ordinal, path in enumerate(inputs, 1):
        ctx.tick(ordinal - 1, progress_total, f'正在读取第 {ordinal} 份输入')
        columns, rows, size, stamp = read_csv(ctx, path, ordinal, encoding, delimiter,
                                               remaining_bytes=TOTAL_BYTES - bytes_total,
                                               remaining_rows=MAX_ROWS - rows_total,
                                               remaining_cells=MAX_CELLS - cells_total)
        if headers and not combine_headers and headers.keys() != set(columns):
            raise ValueError(f'第 {ordinal} 份输入的表头与第一份不同，未合并')
        headers.update(dict.fromkeys(columns))
        if len(headers) > MAX_COLUMNS:
            raise ValueError('合并后的表头超过 512 列')
        groups.append((columns, rows))
        stamps.append(stamp)
        rows_total += len(rows)
        bytes_total += size
        cells_total += len(rows) * len(columns)
        if rows_total * len(headers) > MAX_CELLS:
            raise ValueError('合并后的输出数据超过 100 万单元格')
    check_sources(inputs, stamps)
    ctx.tick(len(inputs), progress_total, '正在写入新 CSV')
    target = ctx.path('csv-merged-rows.csv')
    counters = write_csv(ctx, target, headers, groups)
    check_sources(inputs, stamps)
    outputs = [target]
    if truth(params['include_report']):
        outputs += report(ctx, 'csv-merge-counts.json', dict(
            input_files=len(inputs), input_rows=[len(rows) for _, rows in groups],
            output_rows=rows_total, output_columns=len(headers), **counters))
    ctx.tick(progress_total, progress_total, 'CSV 合并完成')
    return outputs
