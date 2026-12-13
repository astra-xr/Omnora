"""Append rows from bounded local CSV/TSV files with spreadsheet-safe cells."""

from codecs import BOM_UTF8
import csv
from io import StringIO
import os

from .core import choice, extended_path, param, report, tool, truth
from .datatools import csv_field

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


def file_stamp(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def read_csv(ctx, path, ordinal, encoding, delimiter, *, remaining_bytes, remaining_rows, remaining_cells):
    ctx.check()
    label = f'第 {ordinal} 份输入'
    path = extended_path(path)
    if path.suffix.lower() not in ('.csv', '.tsv') or not path.is_file():
        raise ValueError(f'{label}不是 CSV/TSV 文件')
    try:
        with path.open('rb') as stream:
            stamp = file_stamp(os.fstat(stream.fileno()))
            raw = stream.read(min(FILE_BYTES, remaining_bytes) + 1)
            if file_stamp(os.fstat(stream.fileno())) != stamp:
                raise ValueError(f'{label}在读取期间发生变化')
    except OSError:
        raise ValueError(f'无法读取{label}') from None
    if len(raw) > min(FILE_BYTES, remaining_bytes):
        raise ValueError(f'{label}超出单份 8 MiB 或全部输入 32 MiB 上限')
    try:
        if encoding == 'gb18030' and raw.startswith(BOM_UTF8):
            raise UnicodeError
        text = raw.decode(encoding)
    except UnicodeError:
        raise ValueError(f'{label}无法按所选编码读取') from None
    if '\0' in text:
        raise ValueError(f'{label}包含空字符')
    reader = csv.reader(StringIO(text, newline=''), delimiter=delimiter, strict=True)
    data = []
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
        for index, row in enumerate(reader, 1):
            if index % 128 == 0:
                ctx.check()
            if index > row_budget:
                raise ValueError('合并限 100000 条数据行及 100 万原始或输出数据单元格')
            if len(row) != width:
                raise ValueError(f'{label}第 {index + 1} 条逻辑记录的列数与表头不符')
            data.append(row)
    except csv.Error:
        raise ValueError(f'{label}的 CSV 格式或字段大小无效（第 {reader.line_num} 个物理行）') from None
    ctx.check()
    return headers, data, len(raw), stamp


def check_sources(paths, stamps):
    for ordinal, (path, expected) in enumerate(zip(paths, stamps), 1):
        try:
            if file_stamp(extended_path(path).stat()) == expected:
                continue
        except OSError:
            pass
        raise ValueError(f'第 {ordinal} 份输入在合并期间发生变化或无法读取，请重试')


def write_csv(ctx, target, headers, groups):
    safe_headers = [csv_field(value) for value in headers]
    if len(set(safe_headers)) != len(headers):
        raise ValueError('启用公式保护后表头冲突，请先修改源表列名')
    protected_headers = sum(left != right for left, right in zip(headers, safe_headers))
    protected_values = 0
    blanks_added = 0
    # Every field is quoted, so delimiters inside data remain literal even
    # when the CSV is opened in a spreadsheet with a different separator.
    buffer = StringIO(newline='')
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    width = len(headers)
    written = len(BOM_UTF8)

    with extended_path(target).open('xb') as stream:
        stream.write(BOM_UTF8)

        def write_row(row):
            nonlocal written
            buffer.seek(0)
            buffer.truncate(0)
            writer.writerow(row)
            encoded = buffer.getvalue().encode('utf-8')
            written += len(encoded)
            if written > OUTPUT_BYTES:
                raise ValueError('合并结果超过 64 MiB 上限')
            stream.write(encoded)

        write_row(safe_headers)
        for source_headers, rows in groups:
            ctx.check()
            positions = {column: index for index, column in enumerate(source_headers)}
            projection = [positions.get(column) for column in headers]
            blanks_added += (width - len(source_headers)) * len(rows)
            for index, row in enumerate(rows):
                if index % 128 == 0:
                    ctx.check()
                protected = [csv_field(value) for value in row]
                protected_values += sum(left != right for left, right in zip(row, protected))
                write_row('' if slot is None else protected[slot] for slot in projection)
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
