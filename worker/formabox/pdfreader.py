"""Read pages on demand and export PDF-native annotations on a new copy."""

from contextlib import closing
from ctypes import byref, c_double, c_int, c_ushort
from itertools import islice
import math

import pypdfium2 as pdfium
from pypdfium2 import raw

from .core import checked_path, extended_path

MAX_PAGES = 1500
MAX_BYTES = 256 * 1024**2
MAX_HITS = 250
GRID = 10000
COLORS = {'yellow': 'ffc857', 'green': '5bd6a3', 'blue': '66acff', 'pink': 'ff87a7'}
MARK_TYPES = {
    raw.FPDF_ANNOT_TEXT: '便签', raw.FPDF_ANNOT_FREETEXT: '文字批注', raw.FPDF_ANNOT_HIGHLIGHT: '高亮',
    raw.FPDF_ANNOT_UNDERLINE: '下划线', raw.FPDF_ANNOT_STRIKEOUT: '删除线', raw.FPDF_ANNOT_SQUARE: '矩形框',
}
EXISTING_MARKS = {'/Text', '/FreeText', '/Highlight', '/Underline', '/StrikeOut', '/Square'}


def revision(path):
    properties = path.stat()
    return f'{properties.st_size}:{properties.st_mtime_ns}:{properties.st_ino}'


def page_index(value, count):
    if type(value) is not int or not 0 <= value < count:
        raise ValueError('页码超出范围')
    return value


def metadata(document):
    sizes = []
    for index in range(len(document)):
        width, height = document.get_page_size(index)
        if not all(math.isfinite(dim) and 0.1 <= dim <= 100000 for dim in (width, height)):
            raise ValueError(f'第 {index + 1} 页尺寸无效')
        sizes.append([width, height])
    outline = []
    for entry in islice(document.get_toc(max_depth=12), 2000):
        target = entry.get_dest()
        page = target.get_index() if target else -1
        if 0 <= page < len(document):
            outline.append(dict(title=entry.get_title()[:256], level=entry.level, page=page))
    return dict(sizes=sizes, outline=outline)


def render_pages(document, request, output):
    pages = request.get('pages')
    if not isinstance(pages, list) or not 1 <= len(pages) <= 4:
        raise ValueError('单次渲染 1–4 页')
    rows = []
    for index in dict.fromkeys(page_index(value, len(document)) for value in pages):
        with closing(document[index]) as page:
            width, height = page.get_size()
            scale = min(3.0, 1800 / max(width, height))
            name = f'page-{index}.png'
            with closing(page.render(scale=scale, draw_annots=True)) as bitmap, bitmap.to_pil() as image:
                image.save(output / name)
            rows.append(dict(page=index, image=name, annotations=existing_annotations(page)))
    return dict(pages=rows)


def existing_annotations(page):
    found = []
    for index in range(min(80, raw.FPDFPage_GetAnnotCount(page))):
        annotation = raw.FPDFPage_GetAnnot(page, index)
        if not annotation:
            continue
        try:
            subtype = raw.FPDFAnnot_GetSubtype(annotation)
            kind = MARK_TYPES.get(subtype)
            if not kind:
                continue
            text = ''
            size = raw.FPDFAnnot_GetStringValue(annotation, b'Contents', None, 0)
            if 2 < size <= 8192:
                value = (c_ushort * (size // 2))()
                if raw.FPDFAnnot_GetStringValue(annotation, b'Contents', value, size) == size:
                    text = bytes(value)[:-2].decode('utf-16-le', errors='replace')
            found.append(dict(kind=kind, text=text, index=index, editable=subtype == raw.FPDF_ANNOT_TEXT))
        finally:
            raw.FPDFPage_CloseAnnot(annotation)
    return found


def viewport_point(page, x, y):
    horizontal, vertical = c_int(), c_int()
    if not raw.FPDF_PageToDevice(page, 0, 0, GRID, GRID, 0, x, y, byref(horizontal), byref(vertical)):
        raise ValueError('无法定位 PDF 文本')
    return tuple(max(0, min(GRID, value)) for value in (horizontal.value, vertical.value))


def pdf_point(page, x, y):
    horizontal, vertical = c_double(), c_double()
    if not raw.FPDF_DeviceToPage(page, 0, 0, GRID, GRID, 0, x, y, byref(horizontal), byref(vertical)):
        raise ValueError('无法定位 PDF 批注')
    return horizontal.value, vertical.value


def bounds(points):
    x, y = zip(*points)
    return [min(x), min(y), max(x), max(y)]


def corners(rect):
    x, y, right, bottom = rect
    return [(x, y), (right, y), (x, bottom), (right, bottom)]


def search(document, request):
    query = request.get('query')
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 120 or '\0' in query:
        raise ValueError('请输入 1–120 个字符搜索')
    matches = []
    for index in range(len(document)):
        with closing(document[index]) as page, closing(page.get_textpage()) as text:
            text.count_rects()
            with closing(text.search(query.strip(), match_case=request.get('match_case') is True)) as finder:
                while hit := finder.get_next():
                    if len(matches) == MAX_HITS:
                        return dict(matches=matches, limited=True)
                    start, count = hit
                    boxes = []
                    for i in range(min(25, text.count_rects(start, count))):
                        box = bounds(viewport_point(page, *point) for point in corners(text.get_rect(i)))
                        if box[0] < box[2] and box[1] < box[3]:
                            boxes.append(box)
                    matches.append(dict(page=index, boxes=boxes))
    return dict(matches=matches, limited=False)


def selection(document, request):
    index = page_index(request.get('page'), len(document))
    with closing(document[index]) as page, closing(page.get_textpage()) as text:
        return dict(text=text.get_text_bounded()[:50000])


def native_annotation(page, item):
    from pypdf.annotations import Highlight, Rectangle, Text
    from pypdf.generic import ArrayObject, FloatObject, NameObject

    if not isinstance(item, dict):
        raise ValueError('批注格式无效')
    kind, rect, comment = item.get('kind'), item.get('rect'), item.get('text', '')
    color = COLORS.get(str(item.get('color')), COLORS['yellow'])
    if (not isinstance(rect, list) or len(rect) != 4 or
            any(type(value) is not int or not 0 <= value <= GRID for value in rect) or
            rect[0] >= rect[2] or rect[1] >= rect[3]):
        raise ValueError('批注区域无效')
    if not isinstance(comment, str) or len(comment) > 1000 or '\0' in comment:
        raise ValueError('便签最多 1000 个字符')
    points = [pdf_point(page, *point) for point in corners(rect)]
    area = tuple(bounds(points))
    if kind == 'note' and comment.strip():
        annotation = Text(rect=area, text=comment.strip())
        annotation[NameObject('/Name')] = NameObject('/Comment')
    elif kind == 'box':
        annotation = Rectangle(area)
    elif isinstance(kind, str) and kind in ('highlight', 'underline', 'strike'):
        quad = ArrayObject([FloatObject(coordinate) for point in points for coordinate in point])
        annotation = Highlight(rect=area, quad_points=quad, highlight_color=color, printing=True)
        annotation[NameObject('/Subtype')] = NameObject(
            {'highlight': '/Highlight', 'underline': '/Underline', 'strike': '/StrikeOut'}[kind]
        )
    else:
        raise ValueError('批注类型或内容无效')
    annotation[NameObject('/C')] = ArrayObject([FloatObject(int(color[i:i+2], 16) / 255) for i in (0, 2, 4)])
    return annotation


def edit_existing_annotations(writer, edits):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

    removed = {}
    visited = set()
    for change in edits:
        if not isinstance(change, dict):
            raise ValueError('批注改动格式无效')
        page = page_index(change.get('page'), len(writer.pages))
        index = change.get('index')
        items = writer.pages[page].get('/Annots', ArrayObject()).get_object()
        if (not isinstance(items, ArrayObject) or type(index) is not int or
                not 0 <= index < len(items) or (page, index) in visited):
            raise ValueError('原有批注的编号无效或重复')
        visited.add((page, index))
        annotation = items[index].get_object()
        if not isinstance(annotation, DictionaryObject) or annotation.get('/Subtype') not in EXISTING_MARKS:
            raise ValueError('该项不能作为普通批注编辑')
        operation = change.get('operation')
        if operation == 'remove':
            indexes = removed.setdefault(page, set())
            indexes.add(index)
            if '/Popup' in annotation:
                popup = annotation.raw_get('/Popup')
                indexes.update(offset for offset, value in enumerate(items) if value == popup)
        elif operation == 'text' and annotation.get('/Subtype') == '/Text':
            text = change.get('text')
            if not isinstance(text, str) or len(text) > 1000 or '\0' in text:
                raise ValueError('便签最多 1000 个字符')
            annotation[NameObject('/Contents')] = TextStringObject(text)
            annotation.pop('/RC', None)
        else:
            raise ValueError('该批注不支持此项修改')
    for page, indexes in removed.items():
        items = writer.pages[page]['/Annots']
        items[:] = [value for index, value in enumerate(items) if index not in indexes]
    if removed:
        writer.compress_identical_objects(remove_identicals=False, remove_orphans=True)


def annotated_copy(document, source, request, output):
    from pypdf import PdfReader, PdfWriter

    additions, bookmarks = request.get('annotations'), request.get('bookmarks')
    existing = request.get('existing_edits', [])
    if not isinstance(additions, list) or len(additions) > 400:
        raise ValueError('一次最多添加 400 条批注')
    if not isinstance(existing, list) or len(existing) > 400:
        raise ValueError('一次最多修改 400 条原有批注')
    if not isinstance(bookmarks, list) or len(bookmarks) > 200 or not (additions or bookmarks or existing):
        raise ValueError('请选择要保存的批注或书签，书签上限 200 个')
    with source.open('rb') as stream:
        original = PdfReader(stream)
        if original.is_encrypted:
            raise ValueError('请先解密 PDF 再导出带批注副本')
        writer = PdfWriter(clone_from=original)
        edit_existing_annotations(writer, existing)
        for item in additions:
            if not isinstance(item, dict):
                raise ValueError('批注格式无效')
            index = page_index(item.get('page'), len(document))
            with closing(document[index]) as page:
                writer.add_annotation(index, native_annotation(page, item))
        if bookmarks:
            parent = writer.add_outline_item('万象书签', page_index(bookmarks[0].get('page') if
                                             isinstance(bookmarks[0], dict) else None, len(document)))
            for bookmark in bookmarks:
                title = bookmark.get('title') if isinstance(bookmark, dict) else None
                if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100 or '\0' in title:
                    raise ValueError('书签名称需要 1–100 个字符')
                writer.add_outline_item(title.strip(), page_index(bookmark.get('page'), len(document)), parent=parent)
        path = output / 'annotated.pdf'
        writer.write(path)
    return dict(export=path.name, size=path.stat().st_size)


def read_pdf(request):
    path = extended_path(checked_path(request.get('path')))
    signature = revision(path)
    if not path.is_file() or path.suffix.lower() != '.pdf' or path.stat().st_size > MAX_BYTES:
        raise ValueError('请选择不超过 256 MiB 的 PDF 文件')
    action = request.get('action')
    if action != 'open' and request.get('signature') != signature:
        raise ValueError('源 PDF 已变化，请重新打开')
    try:
        pdf = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as error:
        if getattr(error, 'err_code', None) == raw.FPDF_ERR_PASSWORD:
            raise ValueError('请先使用解密工具解密 PDF') from error
        raise
    with closing(pdf) as document:
        if not 1 <= len(document) <= MAX_PAGES:
            raise ValueError('阅读器支持 1–1500 页的 PDF')
        if action == 'open':
            result = metadata(document)
        elif action == 'pages':
            result = render_pages(document, request, extended_path(checked_path(request.get('output'))))
        elif action == 'search':
            result = search(document, request)
        elif action == 'text':
            result = selection(document, request)
        elif action == 'export':
            result = annotated_copy(document, path, request, extended_path(checked_path(request.get('output'))))
        else:
            raise ValueError('未知的 PDF 阅读操作')
    if revision(path) != signature:
        raise ValueError('源 PDF 已变化，请重新打开')
    return dict(result, signature=signature)
