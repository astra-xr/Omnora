"""Cross-format documents and regenerated text redaction copies."""
from html import escape
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as XML
from zipfile import ZipFile

from .core import param, tool, truth
from .docworkbench import epub_read
from .pdfconversion import WORD, word_paragraph, write_word, write_word_package
from .privacystudio import SENSITIVE_NUMBERS
from .textops import office_export


def html_document(title, body):
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
        f'<title>{escape(title)}</title><style>'
        'body{font:12pt sans-serif} h1{font-size:20pt} p{white-space:pre-wrap}'
        'table{border-collapse:collapse} td{border:1px solid #888;padding:3px;overflow-wrap:anywhere}'
        '</style><body>' + body + '</body></html>'
    )


@tool('doc.epub_pdf', '文档', 'EPUB 章节转 PDF', maximum=1, engines=['LibreOffice'],
      description='按阅读顺序将 EPUB 的章节标题和正文重新排版成 PDF，适合文字类电子书。')
def epub_pdf(ctx, inputs, params):
    chapters = epub_read(ctx, inputs[0])
    sections = []
    for chapter in chapters:
        ctx.check()
        paragraphs = ''.join(f'<p>{escape(line)}</p>' for line in chapter['text'].splitlines() if line.strip())
        sections.append(f'<h1>{escape(chapter["name"])}</h1>{paragraphs}')
    with TemporaryDirectory(dir=ctx.root) as scratch:
        source = Path(scratch) / '电子书排版.html'
        source.write_text(html_document(inputs[0].stem, ''.join(sections)), encoding='utf8')
        return office_export(ctx, [source], 'pdf')


@tool('doc.sheet_to_word', '文档', 'Excel 工作表转 Word 表格', [
    param('worksheet', '工作表名称（留空转换全部）', ''),
], maximum=1, engines=['openpyxl'],
      description='将 XLSX 工作表的单元格值导出为可编辑 Word 表格，支持指定工作表。')
def sheet_to_word(ctx, inputs, params):
    from openpyxl import load_workbook

    source = inputs[0]
    if source.suffix.lower() != '.xlsx' or source.stat().st_size > 32 * 1024**2:
        raise ValueError('请选择不超过 32 MiB 的 XLSX')
    with ZipFile(source) as package:
        if sum(entry.file_size for entry in package.infolist()) > 80 * 1024**2:
            raise ValueError('工作簿解压体积超过 80 MiB')
    book = load_workbook(source, read_only=True, data_only=True, keep_links=False)
    tag = f'{{{WORD}}}'
    document = XML.Element(tag + 'document')
    body = XML.SubElement(document, tag + 'body')
    cells, chars = 0, 0
    try:
        selected = str(params['worksheet']).strip()
        worksheets = [sheet for sheet in book.worksheets if not selected or sheet.title == selected]
        if not worksheets:
            raise ValueError('找不到指定的工作表')
        for sheet in worksheets:
            ctx.check()
            if (sheet.max_row or 0) > 1000 or (sheet.max_column or 0) > 24:
                raise ValueError('单张工作表最多 1000 行、24 列，请对大表分批处理')
            rows = []
            for index, values in enumerate(sheet.iter_rows(values_only=True), 1):
                ctx.check()
                cells += len(values)
                if index > 1000 or len(values) > 24 or cells > 16_000:
                    raise ValueError('整个工作簿最多导出 16000 个单元格')
                text = ['' if value is None else str(value) for value in values]
                chars += sum(map(len, text))
                if chars > 1_000_000:
                    raise ValueError('单元格正文总长超过 100 万字符')
                rows.append(text)
            if rows:
                word_paragraph(body, sheet.title)
                table = XML.SubElement(body, tag + 'tbl')
                properties = XML.SubElement(table, tag + 'tblPr')
                XML.SubElement(properties, tag + 'tblW', {tag + 'w': '0', tag + 'type': 'auto'})
                borders = XML.SubElement(properties, tag + 'tblBorders')
                for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
                    XML.SubElement(borders, tag + edge, {tag + 'val': 'single', tag + 'sz': '4'})
                grid = XML.SubElement(table, tag + 'tblGrid')
                columns = max(map(len, rows))
                for _ in range(columns):
                    XML.SubElement(grid, tag + 'gridCol', {tag + 'w': str(9200 // columns)})
                for values in rows:
                    ctx.check()
                    row = XML.SubElement(table, tag + 'tr')
                    for value in values:
                        word_paragraph(XML.SubElement(row, tag + 'tc'), value)
        if not cells:
            raise ValueError('工作簿没有可导出的单元格')
    finally:
        book.close()
    output = ctx.path('工作表.docx')
    write_word_package(output, document)
    return [output]


def body_paragraphs(path):
    if path.suffix.lower() != '.docx' or path.stat().st_size > 64 * 1024**2:
        raise ValueError('请选择不超过 64 MiB 的 DOCX')
    with ZipFile(path) as package:
        entries = [entry for entry in package.infolist() if entry.filename == 'word/document.xml']
        if len(entries) != 1 or entries[0].file_size > 8 * 1024**2:
            raise ValueError('DOCX 缺少有效正文或正文超过 8 MiB')
        xml = package.read(entries[0])
    lower = xml.lower()
    if b'\0' in xml or b'<!doctype' in lower or b'<!entity' in lower:
        raise ValueError('DOCX 正文 XML 格式不受支持')
    body = XML.fromstring(xml).find(f'{{{WORD}}}body')
    if body is None:
        raise ValueError('DOCX 正文格式不受支持')
    tag = f'{{{WORD}}}'
    return [''.join(part.text or '' for part in paragraph.iter(tag + 't'))
            for paragraph in body.iter(tag + 'p')]


@tool('privacy.docx_text', '隐私', 'DOCX 正文脱敏副本', [
    param('terms', '需要遮盖的原文，用 | 分隔', ''),
    param('numbers', '遮盖匹配的手机号、身份证号和车牌', 'true', 'bool'),
], maximum=20, description='提取正文，遮盖指定字词及匹配号码，生成重新排版的纯文字 DOCX。')
def redact_word_text(ctx, inputs, params):
    value = params['terms']
    if not isinstance(value, str) or len(value) > 4000:
        raise ValueError('最多输入 4000 个字符的遮盖词')
    terms = sorted({term.strip() for term in value.split('|') if term.strip()}, key=len, reverse=True)
    if len(terms) > 40:
        raise ValueError('最多输入 40 个遮盖词')
    patterns = [pattern for _, pattern in SENSITIVE_NUMBERS] if truth(params['numbers']) else []
    if terms:
        patterns.append(re.compile('|'.join(map(re.escape, terms))))
    if not patterns:
        raise ValueError('请填写遮盖词或启用号码匹配')
    outputs = []
    for index, path in enumerate(inputs):
        ctx.tick(index, len(inputs), path.name)
        lines = body_paragraphs(path)
        if not any(line.strip() for line in lines):
            raise ValueError('DOCX 没有可提取的正文文字')
        for row, line in enumerate(lines):
            ctx.check()
            for pattern in patterns:
                line = pattern.sub('████', line)
            lines[row] = line
        destination = ctx.path(f'{index+1:04d}-{path.stem}-脱敏正文.docx')
        write_word(ctx, destination, ['\n'.join(lines)])
        outputs.append(destination)
    return outputs
