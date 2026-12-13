"""Insert blank separator sheets between source PDF pages."""

import re

from pypdf import PageObject, PdfReader, PdfWriter

from .core import choice, extended_path, integer, param, tool
from .pdf_duplex_interleave import MAX_BYTES, MAX_PAGES, PDF_VERSIONS, add_scan_page, file_token

MAX_SEPARATORS = 256
RANGE = re.compile(r'\s*([0-9]{1,4})(?:\s*[-–－]\s*([0-9]{1,4}))?\s*')
GEOMETRY = frozenset({'/MediaBox', '/CropBox', '/BleedBox', '/TrimBox', '/ArtBox', '/Rotate', '/UserUnit'})


def separator_positions(params, count):
    mode = choice(params, 'mode', ('interval', 'selected'))
    if mode == 'interval':
        every = integer(params, 'every_pages', 1, MAX_PAGES)
        selected = range(every, count, every)
        if len(selected) > MAX_SEPARATORS:
            raise ValueError('最多插入 256 张分隔页，请增大间隔')
        result = set(selected)
    else:
        raw = params['after_pages']
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 1024:
            raise ValueError('请指定原 PDF 页码，例如 2,5-7')
        result = set()
        for part in re.split(r'[,，、;；]', raw):
            match = RANGE.fullmatch(part)
            if not match:
                raise ValueError('页码格式应为 2,5-7')
            first, last = int(match[1]), int(match[2] or match[1])
            if not 1 <= first <= last <= count:
                raise ValueError('指定页码超出原 PDF 范围或顺序无效')
            for page in range(first, last + 1):
                if page in result:
                    raise ValueError('指定页码重复，请检查范围')
                if len(result) == MAX_SEPARATORS:
                    raise ValueError('最多插入 256 张分隔页')
                result.add(page)
    if not result:
        raise ValueError('此间隔没有可插入的位置；可改用指定页码模式')
    if count + len(result) > MAX_PAGES:
        raise ValueError('插入后的 PDF 最多支持 1500 页')
    return result


def make_separator_writer(ctx, document, count, positions):
    writer = PdfWriter()
    if document.pdf_header in PDF_VERSIONS:
        writer.pdf_header = document.pdf_header
    for i in range(count):
        ctx.tick(i, count, f'复制原第 {i + 1} 页')
        original = document.pages[i]
        add_scan_page(writer, original, False)
        if i + 1 in positions:
            ctx.check()
            box = original.mediabox
            blank = PageObject.create_blank_page(width=float(box.width), height=float(box.height))
            blank.update({key: value for key, value in original.items() if key in GEOMETRY})
            writer.add_page(blank)
    return writer


@tool('pdf.insert_separators', 'PDF', 'PDF 插入空白分隔页', [
    param('mode', '插入模式（interval=固定间隔，selected=指定页码）', 'interval', 'choice', ['interval', 'selected']),
    param('every_pages', '固定间隔：每几页插入（末尾不加）', '5', 'number'),
    param('after_pages', '指定页码：在哪些原页之后插入，如 2,5-7', ''),
], maximum=1, engines=['pypdf'],
      description='按固定间隔或原 PDF 页码插入空白分隔页。分隔页沿用前一页的纸型、裁切框和方向。'
                  '原件不改，不带原目录、批注、附件或交互表单。')
def insert_pdf_separators(ctx, inputs, params):
    source = extended_path(inputs[0])
    if source.suffix.lower() != '.pdf' or not source.is_file():
        raise ValueError('请选择一份普通 PDF 文件')
    token = file_token(source)
    if not 0 < token[2] <= MAX_BYTES:
        raise ValueError('请选择不超过 256 MiB 的非空 PDF')
    with source.open('rb') as stream:
        document = PdfReader(stream)
        if document.is_encrypted:
            raise ValueError('请先解密 PDF 再插入分隔页')
        declared = document.trailer['/Root']['/Pages'].get('/Count')
        if isinstance(declared, int) and declared > MAX_PAGES:
            raise ValueError('原 PDF 页数超出 1500 页')
        count = len(document.pages)
        if not 1 <= count <= MAX_PAGES:
            raise ValueError('支持 1–1500 页的 PDF')
        positions = separator_positions(params, count)
        writer = make_separator_writer(ctx, document, count, positions)
        ctx.check()
        output = ctx.path('with-separators.pdf')
        path = extended_path(output)
        with path.open('xb') as dest:
            writer.write(dest)
        if not 0 < path.stat().st_size <= MAX_BYTES:
            raise ValueError('插入分隔页后的 PDF 为空或超过 256 MiB')
    if file_token(source) != token:
        raise ValueError('源 PDF 在处理期间发生变化，请重试')
    ctx.result_details[output] = {'pdf_separators': {
        'source_pages': count, 'separator_count': len(positions), 'inserted_after': sorted(positions),
    }}
    return [output]
