"""Explicit, worksheet-scoped XLSX text redaction; formulas are never edited."""
from io import BytesIO
from pathlib import Path
import json
import re

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from .core import tool, param
from .advanced_documents import SENSITIVE_NUMBERS
from .core import truth


def _redaction_ends(value, patterns, literals):
    # All matches use the original text. One endpoint per start bounds
    # memory by the cell length even when many short terms overlap.
    ends = [0] * len(value)
    for pattern in patterns:
        for match in pattern.finditer(value):
            start, end = match.span()
            if end > start:
                ends[start] = max(ends[start], end)
    for term in literals:
        start = value.find(term)
        while start != -1:
            ends[start] = max(ends[start], start + len(term))
            start = value.find(term, start + 1)
    return ends


def _redact_text(value, patterns, literals, *, ends=None):
    if ends is None:
        ends = _redaction_ends(value, patterns, literals)
    spans = []
    for start, end in enumerate(ends):
        if not end:
            continue
        if spans and start < spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    if not spans:
        return value
    chunks = []
    previous_end = 0
    for start, end in spans:
        chunks.extend((value[previous_end:start], '████'))
        previous_end = end
    chunks.append(value[previous_end:])
    return ''.join(chunks)


@tool('privacy.xlsx_text', '隐私', 'XLSX 单表正文脱敏', [
    param('worksheet', '工作表完整名称', ''),
    param('columns', '列字母，用逗号分隔，例如 A,C,AA', ''),
    param('terms', '需要遮盖的原文，用 | 分隔', ''),
    param('numbers', '遮盖匹配的手机号、身份证号和车牌', 'true', 'bool'),
    param('preview', '仅生成检查报告，不生成工作簿副本', 'true', 'bool'),
], maximum=1, description='仅遮盖指定工作表与列的普通文本。公式、未选列及其他工作表不脱敏；富文本跳过。隐藏内容、批注与元数据不保证清除；报告不含原文。', engines=('openpyxl',))
def redact_workbook_text(ctx, inputs, params):
    [path] = inputs
    if Path(path).suffix.lower() != '.xlsx' or path.stat().st_size > 32 * 1024**2:
        raise ValueError('请选择小于 32 MiB 的 .xlsx 工作簿')
    worksheet, columns, terms = (params[key] for key in ('worksheet', 'columns', 'terms'))
    if not all(isinstance(value, str) for value in (worksheet, columns, terms)):
        raise ValueError('工作表、列与遮盖词必须是文本')
    raw_columns = columns.upper().split(',')
    if not worksheet or len(raw_columns) > 64 or any(not re.fullmatch('[A-Z]{1,3}', col.strip()) for col in raw_columns):
        raise ValueError('请填写工作表名称及 1–64 个列字母，例如 A,C,AA')
    selected = {column_index_from_string(col.strip()) for col in raw_columns}
    if max(selected) > 16384 or len(terms) > 4000:
        raise ValueError('列不得超出 XFD，遮盖词不得超过 4000 字符')
    literals = sorted({term.strip() for term in terms.split('|') if term.strip()}, key=len, reverse=True)
    if len(literals) > 40:
        raise ValueError('最多输入 40 个遮盖词')
    patterns = [pattern for _, pattern in SENSITIVE_NUMBERS] if truth(params['numbers']) else []
    if not patterns and not literals:
        raise ValueError('请填写遮盖词或启用号码匹配')
    from zipfile import ZipFile
    with path.open('rb') as stream:
        data = stream.read(32 * 1024**2 + 1)
    if len(data) > 32 * 1024**2:
        raise ValueError('工作簿超过 32 MiB')
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 2000 or sum(item.file_size for item in entries) > 96 * 1024**2:
            raise ValueError('解压后的工作簿超过安全上限')
        if any(item.filename.startswith(('xl/externalLinks/', 'xl/activeX/', 'xl/embeddings/', 'xl/pivot', 'xl/drawings/', 'customXml/')) or
               'vbaProject' in item.filename or not item.filename.isascii() for item in entries):
            raise ValueError('含不受支持的外部链接、图形、嵌入、宏或透视表；未生成副本')
        for item in entries:
            if item.filename.lower().endswith(('.xml', '.rels')):
                xml = archive.read(item).lower()
                if b'\0' in xml or b'<!doctype' in xml or b'<!entity' in xml:
                    raise ValueError('工作簿包含不受支持的 XML 声明')
    workbook = load_workbook(BytesIO(data), data_only=False, keep_links=False, rich_text=True)
    try:
        if worksheet not in workbook.sheetnames:
            raise ValueError('未找到指定工作表，请填写完整名称')
        sheet = workbook[worksheet]
        changes, formulas, rich_skipped, examples = 0, 0, 0, []
        preview = truth(params['preview'])
        if sheet.max_row > 100000 or sheet.max_row * len(selected) > 300000:
            raise ValueError('所选列范围过大，最多检查 300000 个单元格')
        from openpyxl.cell.rich_text import CellRichText
        ordered_columns = sorted(selected)
        for row in range(1, sheet.max_row + 1):
            if row % 128 == 1:
                ctx.check()
            for column in ordered_columns:
                cell = sheet.cell(row=row, column=column)
                if cell.data_type == 'f':
                    formulas += 1
                    continue
                value = cell.value
                if isinstance(value, CellRichText):
                    rich_skipped += 1
                    continue
                if not isinstance(value, str) or cell.data_type in {'e', 'f'}:
                    continue
                replacement = _redact_text(value, patterns, literals)
                if value == replacement:
                    continue
                changes += 1
                if len(examples) < 100:
                    examples.append(cell.coordinate)
                if not preview:
                    cell.value = replacement
                    cell.data_type = 's'  # text resembling a formula stays text
        ctx.check()
        report = ctx.path('xlsx-redaction-report.json')
        report.write_text(json.dumps(dict(preview=preview, matches=changes, formulas_skipped=formulas,
                                          rich_text_skipped=rich_skipped, sample_cells=examples),
                                     ensure_ascii=False, indent=2), encoding='utf-8')
        if preview:
            return [report]
        target = ctx.path('脱敏正文.xlsx')
        workbook.save(target)
        return [target, report]
    finally:
        workbook.close()
