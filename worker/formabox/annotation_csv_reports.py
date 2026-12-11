"""Portable PDF annotation notes and value-free CSV quality reports."""
from contextlib import closing
import csv
from io import StringIO
import re
from unicodedata import category

from .core import choice, extended_path, param, report, tool
from .datatools import read_utf8

# Pattern labels report shapes only, without deciding whether a date is valid,
# what a date means, or whether text should be converted into a number.
DATE_SHAPES = tuple((label, re.compile(regex)) for label, regex in (
    ('YYYY-M-D', r'[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}'),
    ('YYYY/M/D', r'[0-9]{4}/[0-9]{1,2}/[0-9]{1,2}'),
    ('YYYY.M.D', r'[0-9]{4}\.[0-9]{1,2}\.[0-9]{1,2}'),
    ('D/M/YYYY 或 M/D/YYYY', r'[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}'),
    ('D-M-YYYY 或 M-D-YYYY', r'[0-9]{1,2}-[0-9]{1,2}-[0-9]{4}'),
))
ZERO_PREFIX = re.compile(r'[+-]?0[0-9]+')
MAX_SAMPLES = 30


@tool('data.csv_quality', '文档', 'CSV 导入体检', [
    param('delimiter', '分隔符', '逗号', 'choice', ['逗号', '分号', '制表符']),
    param('header', '首条记录是表头', 'true', 'bool'),
], maximum=1, description='只读检查列数不齐、同列混用日期外形、整数文本前导零；不推断或转换值，报告只含计数与位置。')
def csv_import_quality(ctx, inputs, params):
    from .core import truth
    [source] = inputs
    if source.suffix.lower() not in {'.csv', '.tsv'}:
        raise ValueError('请选择 CSV 或 TSV')
    delimiter = {'逗号': ',', '分号': ';', '制表符': '\t'}[
        choice(params, 'delimiter', ('逗号', '分号', '制表符'))]
    reader = csv.reader(StringIO(read_utf8(source), newline=''), delimiter=delimiter, strict=True)
    expected = None
    records = data_rows = ragged = zero_total = 0
    ragged_samples, zero_samples, date_columns = [], [], {}
    try:
        for row in reader:
            records += 1
            if records == 1 or records % 128 == 0:
                ctx.check()
            if records > 100000 or len(row) > 4096:
                raise ValueError('CSV 体检最多支持 100000 条记录及 4096 列')
            if expected is None:
                expected = len(row)
                if not expected:
                    raise ValueError('第一条记录为空，无法确定预期列数')
                if truth(params['header']):
                    continue
            data_rows += 1
            if len(row) != expected:
                ragged += 1
                if len(ragged_samples) < MAX_SAMPLES:
                    ragged_samples.append(dict(record=records, columns=len(row)))
            # Additional columns of ragged rows don't belong to the baseline
            # schema; they still count for leading zeros, not mixed dates.
            for column, field in enumerate(row, 1):
                value = field.strip()
                if ZERO_PREFIX.fullmatch(value):
                    zero_total += 1
                    if len(zero_samples) < MAX_SAMPLES:
                        zero_samples.append(dict(record=records, column=column))
                if column > expected:
                    continue
                for label, pattern in DATE_SHAPES:
                    if pattern.fullmatch(value):
                        row_stats = date_columns.setdefault(column, {}).setdefault(label, dict(count=0, first_record=records))
                        row_stats['count'] += 1
                        break
    except csv.Error:
        raise ValueError(f'CSV 格式无效，解析停止在第 {reader.line_num} 个物理行（未生成报告）') from None
    if expected is None:
        raise ValueError('CSV 没有记录')
    mixed = [dict(column=column, shapes=shapes)
             for column, shapes in sorted(date_columns.items()) if len(shapes) > 1]
    return report(ctx, 'csv-import-quality.json', dict(records=records, data_rows=data_rows, expected_columns=expected,
        ragged_rows=ragged, ragged_samples=ragged_samples, leading_zero_cells=zero_total,
        leading_zero_samples=zero_samples, mixed_date_column_count=len(mixed),
        mixed_date_column_samples=mixed[:MAX_SAMPLES],
        limits='坐标使用从 1 开始的逻辑记录和列（表头计入记录号）；日期只比较外形，不验证或解释日期。'))


def note_lines(text):
    # An indented code block displays annotation text literally. Remove
    # invisible controls (including bidi overrides), but retain newlines.
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\t', '    ')
    return ['    ' + ''.join(char for char in line if category(char) not in ('Cc', 'Cf', 'Cs'))
            for line in text.split('\n')]


@tool('pdf.annotations_markdown', 'PDF', 'PDF 批注导出 Markdown', maximum=10,
      description='将已写入 PDF 的批注类型、页码和便签文字导出为纯文本 Markdown。不提取高亮对应的正文，也不改原 PDF。',
      engines=('pypdfium2',))
def pdf_annotations_markdown(ctx, inputs, params):
    from .pdfreader import MAX_BYTES, MAX_PAGES, existing_annotations, pdfium, raw
    outputs = []
    for ordinal, path in enumerate(inputs, 1):
        if path.suffix.lower() != '.pdf' or path.stat().st_size > MAX_BYTES:
            raise ValueError('请选择不超过 256 MiB 的 PDF')
        with closing(pdfium.PdfDocument(str(extended_path(path)))) as document:
            if len(document) > MAX_PAGES:
                raise ValueError('批注导出最多支持 1500 页')
            target = ctx.path(f'{ordinal:04d}-PDF-批注.md')
            with extended_path(target).open('w', encoding='utf-8', newline='\n') as stream:
                stream.write('# PDF 批注\n\n仅列出 PDF 内已保存的受支持批注；不提取标记下方的正文。过长文字或无法读取的文字不导出。\n')
                found = False
                text_budget = 8 * 1024**2
                for index in range(len(document)):
                    ctx.check()
                    with closing(document[index]) as page:
                        clipped = raw.FPDFPage_GetAnnotCount(page) > 80
                        annotations = existing_annotations(page)
                    if not annotations and not clipped:
                        continue
                    found = True
                    stream.write(f'\n## 第 {index + 1} 页\n\n')
                    if clipped:
                        stream.write('本页只检查了前 80 条 PDF 批注记录。\n\n')
                    for item in annotations:
                        stream.write(f'### {item["kind"]}\n\n')
                        lines = note_lines(item['text']) if item['text'] else []
                        if any(line.strip() for line in lines):
                            literal = '\n'.join(lines) + '\n\n'
                            text_budget -= len(literal.encode('utf-8'))
                            if text_budget < 0:
                                raise ValueError('可导出的批注文字超过 8 MiB，未生成报告')
                            stream.write(literal)
                        else:
                            stream.write('没有可导出的批注文字。\n\n')
                if not found:
                    stream.write('\n没有发现受支持的批注。\n')
        outputs.append(target)
    return outputs
