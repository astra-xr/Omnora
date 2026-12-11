"""Editable text conversion, word-level OCR and PDF text comparison."""

import csv
from contextlib import closing
from pathlib import Path
import re
from statistics import median
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as XML
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import ImageOps

from .core import choice, extended_path, integer, param, report, tool
from .imageops import ocr_engine, run_tesseract
from .pdfops import pages
from .pdfprocessing import open_pdf, render_page

WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
XML.register_namespace('w', WORD)


def recognition(ctx, source, page, engine, language, dpi, layout, enhanced):
    with TemporaryDirectory(prefix='ocr-layout-', dir=ctx.root) as folder:
        image = Path(folder) / 'sample.png'
        data = Path(folder) / 'result.tsv'
        with closing(render_page(page, 4000, dpi / 72)) as bitmap, bitmap.to_pil() as rendered:
            dimensions = rendered.size
            if enhanced:
                with ImageOps.autocontrast(rendered.convert('L')) as prepared:
                    prepared.save(image, dpi=(dpi, dpi))
            else:
                rendered.save(image, dpi=(dpi, dpi))
        return dimensions, ocr_word_rows(ctx, image, data, engine, language, layout)


def ocr_word_rows(ctx, image, data, engine, language, layout):
    with image.open('rb') as input_file, data.open('wb') as output_file:
        run_tesseract(ctx, engine, 'stdin', 'stdout', '-l', language, '--psm', str(layout),
                       '-c', 'tessedit_create_tsv=1', '-c', 'tessedit_create_txt=0',
                       stdin_file=input_file, stdout_file=output_file, timeout=120)
    rows = []
    with data.open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream, delimiter='\t', quoting=csv.QUOTE_NONE):
            text = (row.get('text') or '').strip()
            if row.get('level') == '5' and text:
                rows.append(dict(text=text, confidence=float(row['conf']),
                                 box=[int(row[key]) for key in ('left', 'top', 'width', 'height')],
                                 line=[int(row[key]) for key in ('block_num', 'par_num', 'line_num')]))
                if len(rows) > 15000:
                    raise ValueError('单页 OCR 结果超出 15000 个词')
    return rows


OCR_OPTIONS = [param('pages', '页码范围（空为全部）', ''), param('language', 'OCR 语言', 'chi_sim+eng'),
               param('dpi', 'OCR 渲染 DPI', '240', 'number'),
               param('layout', '区域布局', '3', 'choice', ['3', '4', '6', '11']),
               param('enhance', '增强扫描对比度', 'true', 'bool')]


@tool('pdf.ocr_layout', 'PDF', '扫描 PDF 版面 OCR', OCR_OPTIONS, maximum=1, engines=['pypdfium2', 'tesseract'],
      description='导出逐词文本、位置、行号及置信度。布局 3 自动，4 单列，6 单块，11 稀疏文字。')
def ocr_layout(ctx, inputs, params):
    import pypdfium2 as pdfium

    from .core import truth

    source = extended_path(inputs[0])
    original = open_pdf(source)
    selected = pages(params['pages'], len(original.pages))
    if len(selected) > 80:
        raise ValueError('版面 OCR 每次最多 80 页')
    dpi = integer(params, 'dpi', 120, 360)
    layout = choice(params, 'layout', ('3', '4', '6', '11'))
    language = str(params['language'])
    engine = ocr_engine(ctx, language)
    rows = []
    total = 0
    with closing(pdfium.PdfDocument(str(source))) as document:
        for index, page_number in enumerate(selected):
            ctx.tick(index, len(selected), f'版面识别 · 第 {page_number+1} 页')
            with closing(document[page_number]) as page:
                dimensions, words = recognition(ctx, source, page, engine, language, dpi, layout, truth(params['enhance']))
            total += len(words)
            if total > 100000:
                raise ValueError('OCR 结果超出 100000 个词，请缩小页码范围')
            rows.append(dict(page=page_number+1, pixels=dimensions, words=words))
    if not total:
        raise ValueError('未识别到可导出的文字')
    return report(ctx, '版面识别.json', dict(units='pixels', origin='top-left', pages=rows))


def word_paragraph(body, text='', *, page_break=False):
    paragraph = XML.SubElement(body, f'{{{WORD}}}p')
    run = XML.SubElement(paragraph, f'{{{WORD}}}r')
    if page_break:
        XML.SubElement(run, f'{{{WORD}}}br', {f'{{{WORD}}}type': 'page'})
    else:
        element = XML.SubElement(run, f'{{{WORD}}}t', {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'})
        element.text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]', '', text)


def write_word(ctx, path, groups):
    root = XML.Element(f'{{{WORD}}}document')
    body = XML.SubElement(root, f'{{{WORD}}}body')
    for index, text in enumerate(groups):
        ctx.check()
        if index:
            word_paragraph(body, page_break=True)
        if isinstance(text, str):
            for line in text.splitlines() or ['']:
                word_paragraph(body, line)
        else:
            for block in text:
                if isinstance(block, str):
                    word_paragraph(body, block)
                else:
                    word_table(ctx, body, block)
    write_word_package(path, root)


def word_table(ctx, body, rows):
    tag = f'{{{WORD}}}'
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


def table_layout(ctx, layer):
    count = layer.count_chars()
    if not 0 < count <= 10_000:
        return None
    glyphs = []
    for index in range(count):
        if index % 128 == 0:
            ctx.check()
        char = layer.get_text_range(index, 1)
        if not char or char.isspace():
            continue
        left, bottom, right, top = layer.get_charbox(index, loose=True)
        if right > left and top > bottom:
            glyphs.append((left, (top + bottom) / 2, right, char, top - bottom))
    if not glyphs:
        return None
    size = median(glyph[4] for glyph in glyphs)
    lines = []
    for glyph in sorted(glyphs, key=lambda item: -item[1]):
        if not lines or lines[-1][0][1] - glyph[1] > max(2, size * .55):
            lines.append([])
        lines[-1].append(glyph)
    rows = []
    for line in lines:
        cells = []
        right = 0
        for x, _, end, char, _ in sorted(line, key=lambda item: item[0]):
            gap = x - right
            if not cells or gap > max(18, size * 2.4):
                cells.append([x, char, end])
            else:
                cells[-1][1] += (' ' if gap > max(1.5, size * .28) else '') + char
                cells[-1][2] = end
            right = end
        rows.append(cells)
    blocks = []
    reordered = False
    index = 0
    while index < len(rows):
        first = rows[index]
        stop = index + 1
        aligned = [first]
        full_rows = 1
        tolerance = max(5, size * .6)
        if 2 <= len(first) <= 12:
            while stop < len(rows):
                mapped = [None] * len(first)
                previous = -1
                for cell in rows[stop]:
                    matches = [i for i in range(previous + 1, len(first))
                               if (abs(cell[0] - first[i][0]) <= tolerance
                                   or abs(cell[2] - first[i][2]) <= tolerance)]
                    if len(matches) != 1:
                        break
                    previous = matches[0]
                    mapped[previous] = cell
                else:
                    filled = sum(cell is not None for cell in mapped)
                    if filled >= max(2, len(first)-1):
                        full_rows += int(filled == len(first))
                        aligned.append(mapped)
                        stop += 1
                        continue
                break
        # Two broad columns of prose are easily mistaken for table rows.
        # Keep editable text in reading order rather than invent a Word table.
        parallel_prose = len(first) == 2 and sum(
            all(cell and len(cell[1].split()) >= 5 for cell in line)
            for line in aligned) >= 3
        if full_rows >= 3 and not parallel_prose:
            blocks.append([[cell[1] if cell else '' for cell in line] for line in aligned])
            index = stop
        elif parallel_prose:
            reordered = True
            blocks.extend(cell[1] for column in range(2) for line in aligned
                          if (cell := line[column]))
            index = stop
        else:
            blocks.append('    '.join(cell[1] for cell in first))
            index += 1
    return blocks if reordered or any(isinstance(block, list) for block in blocks) else None


def write_word_package(path, root, *, jpeg=False):
    with ZipFile(path, 'x', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              + ('<Default Extension="xml" ContentType="application/xml"/>'
                 '<Default Extension="jpg" ContentType="image/jpeg"/>' if jpeg else '') +
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>')
        archive.writestr('_rels/.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
        archive.writestr('word/document.xml', XML.tostring(root, encoding='utf-8', xml_declaration=True))


@tool('pdf.docx', 'PDF', 'PDF 转可编辑 Word',
      [param('pages', '页码范围（空为全部）', ''), param('ocr', '识别无文字层页面', 'false', 'bool'),
       param('tables', '尝试重建对齐文字表格', 'false', 'bool'),
       param('language', 'OCR 语言', 'chi_sim+eng')], maximum=8, engines=['pypdfium2'],
      description='提取正文并按源页分页，可选扫描 OCR 或重建规则对齐的文字表格；复杂公式、不规则多栏、图片和扫描表格需另行排版。')
def pdf_word(ctx, inputs, params):
    from itertools import groupby

    import pypdfium2 as pdfium

    from .core import truth

    outputs = []
    use_ocr = truth(params['ocr'])
    use_tables = truth(params['tables'])
    language = str(params['language'])
    engine = None
    for index, raw in enumerate(inputs, 1):
        path = extended_path(raw)
        selected = pages(params['pages'], len(open_pdf(path).pages))
        if len(selected) > 100:
            raise ValueError('单个 Word 最多转换 100 页')
        groups = []
        length = 0
        with closing(pdfium.PdfDocument(str(path))) as document:
            for step, page_number in enumerate(selected):
                ctx.tick(index-1 + step / len(selected), len(inputs), f'{path.name} · 第 {page_number+1} 页')
                with closing(document[page_number]) as page, closing(page.get_textpage()) as textpage:
                    text = textpage.get_text_bounded().strip()
                    layout = table_layout(ctx, textpage) if text and use_tables else None
                    if not text and use_ocr:
                        if engine is None:
                            engine = ocr_engine(ctx, language)
                        _, words = recognition(ctx, path, page, engine, language, 240, 3, True)
                        text = '\n'.join(' '.join(word['text'] for word in line)
                                         for _, line in groupby(words, key=lambda row: row['line']))
                length += len(text)
                if length > 1_000_000:
                    raise ValueError('提取结果过长，请缩小页码范围')
                groups.append(layout or text)
        if not length:
            raise ValueError(f'{path.name}: 没有可转换的文字，请启用扫描 OCR')
        output = ctx.path(f'{index:04d}-{path.stem}.docx')
        write_word(ctx, output, groups)
        outputs.append(output)
    return outputs


def labeled_pdf_lines(ctx, path):
    import pypdfium2 as pdfium

    open_pdf(path)
    count = 0
    with closing(pdfium.PdfDocument(str(path))) as document:
        for index in range(len(document)):
            ctx.check()
            with closing(document[index]) as page, closing(page.get_textpage()) as layer:
                lines = layer.get_text_bounded().splitlines()
                count += sum(map(len, lines))
                if count > 350000:
                    raise ValueError('文字对比每份 PDF 限 35 万字符，可先拆分长文档')
                yield from ((index+1, ' '.join(line.split())) for line in lines if line.strip())


@tool('pdf.text_compare', 'PDF', 'PDF 文字差异', minimum=2, maximum=2, engines=['pypdfium2'],
      description='按文字行比较两版 PDF，差异带原文档页码。扫描页需先识别。')
def pdf_text_compare(ctx, inputs, params):
    entries = [list(labeled_pdf_lines(ctx, extended_path(path))) for path in inputs]
    if not all(entries):
        raise ValueError('两份 PDF 都要有文字层，扫描件可先做 OCR')
    from difflib import SequenceMatcher

    old, new = entries
    matcher = SequenceMatcher(None, [text for _, text in old], [text for _, text in new])
    edits = []
    for label, left, end_left, right, end_right in matcher.get_opcodes():
        ctx.check()
        if label != 'equal':
            edits.append(dict(kind=label, old=old[left:end_left], new=new[right:end_right]))
    file = ctx.path('PDF文字差异.txt')
    with file.open('x', encoding='utf-8') as output:
        output.write(f'A: {inputs[0].name}\nB: {inputs[1].name}\n差异 {len(edits)} 处\n')
        for edit in edits:
            output.write('\n')
            for side, symbol in (('old', '- A'), ('new', '+ B')):
                for page, text in edit[side]:
                    output.write(f'{symbol} · 第 {page} 页: {text}\n')
    return [file]
