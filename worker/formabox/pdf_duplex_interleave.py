"""Rebuild a duplex scan from separate PDF files of front and back sides."""

from math import isfinite

from pypdf import PageObject, PdfReader, PdfWriter

from .core import extended_path, param, tool, truth

MAX_BYTES = 256 * 1024**2
MAX_PAGES = 1500
PAGE_KEYS = frozenset({'/Type', '/Resources', '/Contents', '/MediaBox', '/CropBox', '/BleedBox',
                       '/TrimBox', '/ArtBox', '/Rotate', '/UserUnit', '/Group'})
PDF_VERSIONS = ('%PDF-1.3', '%PDF-1.4', '%PDF-1.5', '%PDF-1.6', '%PDF-1.7', '%PDF-2.0')


def file_token(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def add_scan_page(writer, original, rotate):
    try:
        unit = float(original.user_unit)
        rotation = original.rotation
        if not isfinite(unit) or unit <= 0 or not isinstance(rotation, int) or rotation % 90:
            raise ValueError
        for box in (original.mediabox, original.cropbox):
            if not all(isfinite(float(v)) for v in box):
                raise ValueError
            dimensions = (float(box.width) * unit, float(box.height) * unit)
            if not all(isfinite(v) and 0 < v <= 100000 for v in dimensions):
                raise ValueError
    except (AttributeError, TypeError, ValueError, OverflowError) as error:
        raise ValueError('扫描 PDF 含无效页面尺寸或旋转值') from error
    # Copy only page drawing and geometry. Nested resource aliases may reuse other names.
    page = PageObject()
    page.update({key: value for key, value in original.items() if key in PAGE_KEYS})
    if rotate:
        page.rotation = rotation + 180
    writer.add_page(page)


def arrange_sides(ctx, writer, fronts, backs, reverse_back, rotate_back):
    front_count, back_count = len(fronts), len(backs)
    if not front_count or not back_count or front_count + back_count > MAX_PAGES:
        raise ValueError('正面、反面都需有页，两份合计最多 1500 页')
    if front_count not in (back_count, back_count + 1):
        raise ValueError(f'正面 {front_count} 页，反面 {back_count} 页：页数须相同，或正面恰好多 1 页')
    for i, front in enumerate(fronts):
        ctx.tick(2 * i, front_count + back_count, f'第 {i + 1} 张纸')
        add_scan_page(writer, front, False)
        if i < back_count:
            ctx.check()
            back = backs[back_count - 1 - i if reverse_back else i]
            add_scan_page(writer, back, rotate_back)
    return front_count, back_count


@tool('pdf.duplex_interleave', 'PDF', '双面扫描交错合并', [
    param('swap_inputs', '交换正反面输入顺序', 'false', 'bool'),
    param('reverse_back', '倒序读取反面页', 'false', 'bool'),
    param('rotate_back', '只将反面页顺时针旋转 180°', 'false', 'bool'),
], minimum=2, maximum=2, engines=['pypdf'],
      description='按正面、反面的顺序添加两份扫描 PDF，交错生成新 PDF。正面可多一页作为末页。保留页面内容和纸型，不带原有书签、附件、批注或交互表单。')
def duplex_interleave(ctx, inputs, params):
    files = [extended_path(path) for path in inputs]
    if truth(params['swap_inputs']):
        files.reverse()
    if any(not path.is_file() or path.suffix.lower() != '.pdf' for path in files):
        raise ValueError('请选择两份普通 PDF 文件，顺序为正面、反面')
    if files[0].samefile(files[1]):
        raise ValueError('正面与反面必须是两份不同的 PDF')
    opened = [file_token(path) for path in files]
    if any(token[2] <= 0 for token in opened) or sum(token[2] for token in opened) > MAX_BYTES:
        raise ValueError('两份 PDF 不能为空，合计不得超过 256 MiB')
    writer = PdfWriter()
    with files[0].open('rb') as front, files[1].open('rb') as back:
        documents = [PdfReader(front), PdfReader(back)]
        if any(doc.is_encrypted for doc in documents):
            raise ValueError('请先解密两份扫描 PDF')
        headers = [doc.pdf_header for doc in documents]
        writer.pdf_header = max((header for header in headers if header in PDF_VERSIONS),
                                default=PDF_VERSIONS[0])
        declared = [doc.trailer['/Root']['/Pages'].get('/Count') for doc in documents]
        if all(isinstance(n, int) and n >= 0 for n in declared) and sum(declared) > MAX_PAGES:
            raise ValueError('两份 PDF 合计最多 1500 页')
        front_count, back_count = arrange_sides(ctx, writer, documents[0].pages, documents[1].pages,
                                                truth(params['reverse_back']), truth(params['rotate_back']))
        ctx.check()
        output = ctx.path('duplex-interleaved.pdf')
        with output.open('xb') as stream:
            writer.write(stream)
        if not 0 < output.stat().st_size <= MAX_BYTES:
            raise ValueError('合并后的 PDF 为空或超过 256 MiB')
    if opened != [file_token(path) for path in files]:
        raise ValueError('扫描 PDF 在处理期间发生变化，请重试')
    ctx.result_details[output] = {'duplex_interleave': {
        'front_pages': front_count, 'back_pages': back_count, 'total_pages': front_count + back_count,
        'reverse_back': truth(params['reverse_back']), 'rotate_back': truth(params['rotate_back']),
    }}
    return [output]
