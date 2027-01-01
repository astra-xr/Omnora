"""Read pages on demand and export PDF-native annotations on a new copy."""

from contextlib import closing, contextmanager
from ctypes import byref, c_double, c_int, c_ushort
from itertools import islice
from pathlib import Path
from shutil import copyfileobj
from unicodedata import category
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import math
import os

import pypdfium2 as pdfium
from pypdfium2 import raw

from .core import checked_path, extended_path

MAX_PAGES = 1500
MAX_BYTES = 256 * 1024**2
MAX_HITS = 250
MAX_PAGE_TEXT = 50000
MAX_NEW_ANNOTATIONS = 400
MAX_BOOKMARKS = 200
READING_NOTE_LABELS = {
    'note': '便签', 'box': '矩形框', 'highlight': '高亮', 'underline': '下划线', 'strike': '删除线',
}
BIDI_CONTROLS = frozenset('\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')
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


def reader_page_labels(source, count):
    """Read catalog labels only on demand; never infer them from printed text."""
    from pypdf import PdfReader
    from .core import Context
    from .pdf_page_labels_index import build_label_index

    with source.open('rb') as stream:
        original = PdfReader(stream)
        if original.is_encrypted:
            raise ValueError('请先解密 PDF 再读取页码标签')
        root = original.trailer['/Root']
        if '/PageLabels' not in root:
            return dict(page_count=count, labels=[])
        if root['/Pages'].get('/Count') != count or len(original.pages) != count:
            raise ValueError('PDF 页面结构不一致，无法定位页码标签')
        # Reuse the bounded range parser, not the tool that writes a JSON report.
        index = build_label_index(Context(source.parent), original, count)
    labels = [row['page_label'] for row in index['pages']]
    if any(category(c) in ('Cc', 'Cs', 'Zl', 'Zp') or c in BIDI_CONTROLS for label in labels for c in label):
        raise ValueError('PDF 页码标签包含无法安全显示的控制字符')
    return dict(page_count=count, labels=labels)


def requested_pages(request, count):
    pages = request.get('pages')
    if not isinstance(pages, list) or not 1 <= len(pages) <= 4:
        raise ValueError('单次渲染 1–4 页')
    return list(dict.fromkeys(page_index(value, count) for value in pages))


def render_pages(document, request, output=None, *, pixels=None):
    rows = []
    for index in requested_pages(request, len(document)):
        with closing(document[index]) as page:
            width, height = page.get_size()
            if not all(math.isfinite(dim) and 0.1 <= dim <= 100000 for dim in (width, height)):
                raise ValueError('PDF 页面尺寸无效')
            scale = min(3.0, 1800 / max(width, height))
            if pixels is not None:
                with closing(page.render(scale=scale, draw_annots=True, rev_byteorder=True)) as bitmap:
                    w, h = bitmap.width, bitmap.height
                    if not (1 <= w <= 1801 and 1 <= h <= 1801 and bitmap.stride == w * 3):
                        raise ValueError('PDF 页面预览无效')
                    if pixels.write(bitmap.buffer) != w * h * 3:
                        raise OSError('PDF 页面预览写入失败')
                rows.append(dict(page=index, width=w, height=h, annotations=existing_annotations(page)))
                continue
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
            if 2 < size <= 8192 and size % 2 == 0:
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


SEARCH_SNIPPET_LIMIT = 120


def search_snippet(text, total, start, count):
    if (type(total) is not int or type(start) is not int or type(count) is not int or
            not 0 <= start < total or not 0 < count <= total - start):
        return ''
    room = SEARCH_SNIPPET_LIMIT - 2
    first = max(0, start - max(0, (room - count) // 2))
    end = min(total, first + room)
    if count <= room:
        first = max(0, end - room)
    try:
        value = text.get_text_range(first, end - first, errors='replace')
    except (pdfium.PdfiumError, AssertionError, IndexError, ValueError, OverflowError):
        return ''  # optional context must not lose a valid hit
    if not isinstance(value, str):
        return ''
    plain = ' '.join(''.join(
        '\ufffd' if category(char) == 'Cs' else ' ' if category(char) == 'Cc' else char
        for char in value if char not in BIDI_CONTROLS
    ).split())
    if not plain:
        return ''
    return ('…' if first else '') + plain[:room] + ('…' if end < total or len(plain) > room else '')


def search_options(request, page_count):
    query = request.get('query')
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 120 or '\0' in query:
        raise ValueError('请输入 1–120 个字符搜索')
    if 'start_page' in request or 'end_page' in request:
        if 'start_page' not in request or 'end_page' not in request:
            raise ValueError('搜索范围需要同时提供起始页和结束页')
        start_page = page_index(request['start_page'], page_count)
        end_page = page_index(request['end_page'], page_count)
        if start_page > end_page:
            raise ValueError('搜索起始页不能大于结束页')
    else:
        start_page, end_page = 0, page_count - 1
    whole_word = request.get('whole_word', False)
    if type(whole_word) is not bool:
        raise ValueError('全词匹配选项需要为布尔值')
    query = query.strip()
    match_case = request.get('match_case') is True
    return query, match_case, whole_word, start_page, end_page


def search(document, request):
    query, match_case, whole_word, start_page, end_page = search_options(request, len(document))
    matches = []
    result = dict(matches=matches, limited=False, start_page=start_page, end_page=end_page)
    for index in range(start_page, end_page + 1):
        with closing(document[index]) as page, closing(page.get_textpage()) as text:
            text.count_rects()
            try:
                total_chars = text.count_chars()
            except pdfium.PdfiumError:
                total_chars = None
            # Use PDFium's native boundaries, not a language segmenter.
            with closing(text.search(query, match_case=match_case, match_whole_word=whole_word)) as finder:
                while hit := finder.get_next():
                    start, count = hit
                    boxes = []
                    for i in range(min(25, text.count_rects(start, count))):
                        box = bounds(viewport_point(page, *point) for point in corners(text.get_rect(i)))
                        if box[0] < box[2] and box[1] < box[3]:
                            boxes.append(box)
                    # PDFium can still find text fully outside the viewed page box.
                    # Without an on-page rectangle there is no position to highlight.
                    if not boxes:
                        continue
                    if len(matches) == MAX_HITS:
                        return dict(result, limited=True)
                    matches.append(dict(page=index, boxes=boxes, snippet=search_snippet(text, total_chars, start, count)))
    return result


def selection(document, request):
    index = page_index(request.get('page'), len(document))
    with closing(document[index]) as page, closing(page.get_textpage()) as text:
        # Decode before cutting so a supplementary character cannot be split.
        # NUL is not usable in the Windows text clipboard; preserve its place.
        extracted = text.get_text_bounded(errors='replace').replace('\0', '\ufffd')
    truncated = len(extracted) > MAX_PAGE_TEXT
    # Avoid leaving half of a PDFium CRLF line separator at the boundary.
    end = MAX_PAGE_TEXT
    if truncated and extracted[end - 1:end + 1] == '\r\n':
        end -= 1
    return dict(text=extracted[:end], page=index, truncated=truncated)


def valid_export_text(value, limit):
    if not isinstance(value, str) or len(value) > limit or '\0' in value:
        return False
    try:
        value.encode('utf-16-le')
    except UnicodeEncodeError:
        return False
    return True


def annotation_fields(item):
    if not isinstance(item, dict):
        raise ValueError('批注格式无效')
    kind, rect, comment = item.get('kind'), item.get('rect'), item.get('text', '')
    if (not isinstance(rect, list) or len(rect) != 4 or
            any(type(value) is not int or not 0 <= value <= GRID for value in rect) or
            rect[0] >= rect[2] or rect[1] >= rect[3]):
        raise ValueError('批注区域无效')
    if not valid_export_text(comment, 1000):
        raise ValueError('便签最多 1000 个有效字符')
    if not isinstance(kind, str) or kind not in READING_NOTE_LABELS or (kind == 'note' and not comment.strip()):
        raise ValueError('批注类型或内容无效')
    return kind, rect, comment


def native_annotation(page, item):
    from pypdf.annotations import Highlight, Rectangle, Text
    from pypdf.generic import ArrayObject, FloatObject, NameObject

    kind, rect, comment = annotation_fields(item)
    color = COLORS.get(str(item.get('color')), COLORS['yellow'])
    points = [pdf_point(page, *point) for point in corners(rect)]
    area = tuple(bounds(points))
    if kind == 'note':
        annotation = Text(rect=area, text=comment.strip())
        annotation[NameObject('/Name')] = NameObject('/Comment')
    elif kind == 'box':
        annotation = Rectangle(area)
    else:
        quad = ArrayObject([FloatObject(coordinate) for point in points for coordinate in point])
        annotation = Highlight(rect=area, quad_points=quad, highlight_color=color, printing=True)
        annotation[NameObject('/Subtype')] = NameObject(
            {'highlight': '/Highlight', 'underline': '/Underline', 'strike': '/StrikeOut'}[kind]
        )
    annotation[NameObject('/C')] = ArrayObject([FloatObject(int(color[i:i+2], 16) / 255) for i in (0, 2, 4)])
    return annotation


def plan_existing_edits(original, edits):
    from pypdf.generic import ArrayObject, DictionaryObject

    removed = {}
    text_edits = {}
    visited = set()
    for change in edits:
        if not isinstance(change, dict):
            raise ValueError('批注改动格式无效')
        page = page_index(change.get('page'), len(original.pages))
        index = change.get('index')
        items = original.pages[page].get('/Annots', ArrayObject()).get_object()
        if (not isinstance(items, ArrayObject) or type(index) is not int or
                not 0 <= index < len(items) or (page, index) in visited):
            raise ValueError('原有批注的编号无效或重复')
        visited.add((page, index))
        annotation = items[index].get_object()
        subtype = annotation.get('/Subtype') if isinstance(annotation, DictionaryObject) else None
        if not isinstance(subtype, str) or subtype not in EXISTING_MARKS:
            raise ValueError('该项不能作为普通批注编辑')
        operation = change.get('operation')
        if operation == 'remove':
            indexes = removed.setdefault(page, set())
            indexes.add(index)
            if '/Popup' in annotation:
                popup = annotation.raw_get('/Popup')
                indexes.update(offset for offset, value in enumerate(items) if value == popup)
        elif operation == 'text' and subtype == '/Text':
            text = change.get('text')
            if not valid_export_text(text, 1000):
                raise ValueError('便签最多 1000 个有效字符')
            text_edits[page, index] = text
        else:
            raise ValueError('该批注不支持此项修改')
    return removed, text_edits


def apply_existing_edits(writer, removed, text_edits):
    from pypdf.generic import NameObject, TextStringObject

    for (page, index), text in text_edits.items():
        annotation = writer.pages[page]['/Annots'][index].get_object()
        annotation[NameObject('/Contents')] = TextStringObject(text)
        annotation.pop('/RC', None)
    for page, indexes in removed.items():
        items = writer.pages[page]['/Annots']
        items[:] = [value for index, value in enumerate(items) if index not in indexes]
    if removed:
        from .core import remove_unused_pdf_objects
        remove_unused_pdf_objects(writer)


def bookmark_fields(bookmark, count):
    title = bookmark.get('title') if isinstance(bookmark, dict) else None
    if not isinstance(title, str) or not title.strip() or not valid_export_text(title.strip(), 100) or '\0' in title:
        raise ValueError('书签名称需要 1–100 个有效字符')
    return title.strip(), page_index(bookmark.get('page'), count)


def prepare_export(document, original, additions, bookmarks, existing):
    if len(original.pages) != len(document):
        raise ValueError('PDF 批注与页面结构不一致，无法导出')
    removed, text_edits = plan_existing_edits(original, existing)
    native = []
    for item in additions:
        if not isinstance(item, dict):
            raise ValueError('批注格式无效')
        index = page_index(item.get('page'), len(document))
        with closing(document[index]) as page:
            native.append((index, native_annotation(page, item)))
    outline = [bookmark_fields(bookmark, len(document)) for bookmark in bookmarks]
    return native, outline, removed, text_edits


def annotated_copy(document, source, request, output=None):
    from pypdf import PdfReader, PdfWriter

    additions, bookmarks = request.get('annotations'), request.get('bookmarks')
    existing = request.get('existing_edits', [])
    if not isinstance(additions, list) or len(additions) > MAX_NEW_ANNOTATIONS:
        raise ValueError('一次最多添加 400 条批注')
    if not isinstance(existing, list) or len(existing) > 400:
        raise ValueError('一次最多修改 400 条原有批注')
    if not isinstance(bookmarks, list) or len(bookmarks) > MAX_BOOKMARKS or not (additions or bookmarks or existing):
        raise ValueError('请选择要保存的批注或书签，书签上限 200 个')
    with source.open('rb') as stream:
        original = PdfReader(stream)
        if original.is_encrypted:
            raise ValueError('请先解密 PDF 再导出带批注副本')
        native, outline, removed, text_edits = prepare_export(document, original, additions, bookmarks, existing)
        if output is None:
            return dict(annotations_added=len(native), bookmarks_added=len(outline), existing_edited=len(text_edits),
                        existing_removed=len(existing) - len(text_edits))
        path = output / 'annotated.pdf'
        if path.exists() and path.samefile(source):
            raise ValueError('不能覆盖原始 PDF')
        writer = PdfWriter(clone_from=original)
        apply_existing_edits(writer, removed, text_edits)
        for index, annotation in native:
            writer.add_annotation(index, annotation)
        if outline:
            parent = writer.add_outline_item(title='万象书签', page_number=outline[0][1])
            for title, index in outline:
                writer.add_outline_item(title=title, page_number=index, parent=parent)
        writer.write(path)
    return dict(export=path.name, size=path.stat().st_size)


def literal_note_lines(text):
    # Every user line carries four leading spaces inside a fenced block. It
    # cannot close the fence, become a heading, or activate images/autolinks.
    # Keep ordinary Unicode (including joined emoji), but discard controls
    # that can change display order or inject extra lines.
    return [
        '    ' + ''.join(char for char in line.expandtabs(4)
                         if category(char) != 'Cc' and char not in BIDI_CONTROLS)
        for line in text.strip().splitlines()
    ]


def prepare_reading_notes(source, count, request, *, selected=None):
    include_source_name = False if selected is not None else request.get('include_source_name', False)
    if type(include_source_name) is not bool:
        raise ValueError('包含来源文件名选项需要为布尔值')
    additions, bookmarks = request.get('annotations'), request.get('bookmarks')
    if not isinstance(additions, list) or len(additions) > MAX_NEW_ANNOTATIONS:
        raise ValueError('一次最多导出 400 条本次批注')
    if not isinstance(bookmarks, list) or len(bookmarks) > MAX_BOOKMARKS:
        raise ValueError('一次最多导出 200 条本次书签')
    if selected is None and not (additions or bookmarks):
        raise ValueError('没有本次新增的批注或书签可导出')
    groups = {}
    for item in additions:
        kind, _, text = annotation_fields(item)
        index = page_index(item.get('page'), count)
        if selected is None or index in selected:
            groups.setdefault(index, []).append((READING_NOTE_LABELS[kind], text))
    for bookmark in bookmarks:
        title, index = bookmark_fields(bookmark, count)
        if selected is None or index in selected:
            groups.setdefault(index, []).append(('书签', title))

    lines = ['# PDF 阅读笔记', '',
             '仅包含本次新增的批注和书签。未提取标记区域的原文，也不包含原有批注或书签。', '']
    if include_source_name:
        # Use the already resolved native path, never an extra client label or
        # PDF metadata. Path.name also strips Windows extended/UNC parents.
        lines.extend(('## 来源文件名', '', '```', *literal_note_lines(source.name), '```', ''))
    if selected is not None:
        lines.extend(('仅列出选定页的笔记；页码以原 PDF 为准，页码对照见 page-map.csv。', ''))
        if not groups:
            lines.extend(('选定页没有本次新增的批注或书签。', ''))
    for index, entries in sorted(groups.items()):
        lines.extend((f'## 第 {index + 1} 页', ''))
        for label, value in entries:
            lines.extend((f'### {label}', ''))
            literal = literal_note_lines(value)
            if any(line.strip() for line in literal):
                lines.extend(('```', *literal, '```', ''))
            else:
                lines.extend(('（无附加文字）', ''))
    return '\n'.join(lines).encode('utf-8'), dict(annotations_added=len(additions), bookmarks_added=len(bookmarks))


def new_export_file(output, prefix):
    path = output / f'.{prefix}-{uuid4().hex}'
    return open(path, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600))


@contextmanager
def review_workspace(output):
    scratch = output / f'.reading-review-pages-{uuid4().hex}'
    scratch.mkdir(mode=0o700)
    try:
        yield scratch
    finally:
        (scratch / 'matched-pages.pdf').unlink(missing_ok=True)
        scratch.rmdir()


def write_reading_notes(source, signature, output, notes):
    payload, result = notes
    path = output / 'reading-notes.md'
    # Publish only a complete file; never open a pre-existing target for
    # writing (it could be a link). Qt then handles the actual Save As.
    temporary = None
    try:
        with new_export_file(output, 'reading-notes') as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        if revision(source) != signature:
            raise ValueError('源 PDF 已变化，请重新打开')
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return dict(result, export=path.name, size=len(payload))


def checked_match_pages(pages, count):
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_HITS:
        raise ValueError('请选择 1–250 个命中页')
    indexes = [page_index(value, count) for value in pages]
    if any(left >= right for left, right in zip(indexes, indexes[1:])):
        raise ValueError('命中页必须按原页码升序且不重复')
    return indexes


def export_match_pages(document, source, signature, request, output, *, staged=False):
    from pypdf import PageObject, PdfReader, PdfWriter

    count = len(document)
    indexes = checked_match_pages(request.get('pages'), count)
    kept = {'/Type', '/Resources', '/Contents', '/MediaBox', '/CropBox', '/BleedBox',
            '/TrimBox', '/ArtBox', '/Rotate', '/UserUnit', '/Group'}
    target = output / 'matched-pages.pdf'
    temporary = None
    try:
        with source.open('rb') as source_stream:
            original = PdfReader(source_stream)
            if original.is_encrypted:
                raise ValueError('请先解密 PDF 再导出命中页')
            if len(original.pages) != count:
                raise ValueError('PDF 页面结构不一致，无法导出')
            writer = PdfWriter()
            if original.pdf_header in ('%PDF-1.4', '%PDF-1.5', '%PDF-1.6', '%PDF-1.7', '%PDF-2.0'):
                writer.pdf_header = original.pdf_header
            for index in indexes:
                # Restrict only the page dictionary. Recursively excluding
                # keys could strip same-named but valid resources or fonts.
                page = PageObject()
                page.update({key: value for key, value in original.pages[index].items() if key in kept})
                writer.add_page(page)
            if staged:
                # The AppContainer can create files but cannot rename or delete them.
                with target.open('xb') as stream:
                    writer.write(stream)
                return
            with new_export_file(output, 'matched-pages') as stream:
                temporary = Path(stream.name)
                writer.write(stream)
                size = stream.tell()
        if size <= 0 or size > MAX_BYTES:
            raise ValueError('命中页副本超过 256 MiB 或为空')
        if target.exists() and target.samefile(source):
            raise ValueError('不能覆盖原始 PDF')
        if revision(source) != signature:
            raise ValueError('源 PDF 已变化，请重新打开')
        temporary.replace(target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return dict(export=target.name, size=size, page_count=len(indexes), pages=indexes)


def export_review_bundle(document, source, signature, request, output, *, verified=None):
    count = len(document)
    indexes = checked_match_pages(request.get('pages'), count)
    notes, _ = prepare_reading_notes(source, count,
        dict(annotations=request.get('annotations', []), bookmarks=request.get('bookmarks', [])),
        selected=set(indexes))
    mapping = ('source_page,bundle_page\n' + ''.join(
        f'{page + 1},{i}\n' for i, page in enumerate(indexes, 1))).encode('ascii')
    target = output / 'reading-review.zip'
    temporary = None
    try:
        with review_workspace(output) as scratch:
            if verified is None:
                selected = export_match_pages(document, source, signature, request, scratch)
                pdf_path = scratch / selected['export']
            else:
                pdf_path = verified
                selected = dict(size=pdf_path.stat().st_size)
            if selected['size'] + len(notes) + len(mapping) > MAX_BYTES:
                raise ValueError('复习包内容超过 256 MiB')
            with new_export_file(output, 'reading-review') as stream:
                temporary = Path(stream.name)
                with ZipFile(stream, 'w', compression=ZIP_DEFLATED, compresslevel=3) as archive:
                    with pdf_path.open('rb') as source_pdf, \
                            archive.open('selected-pages.pdf', 'w') as member:
                        copyfileobj(source_pdf, member, 1024 * 1024)
                    archive.writestr(ZipInfo('reading-notes.md'), notes)
                    archive.writestr(ZipInfo('page-map.csv'), mapping)
                size = stream.tell()
        if size <= 0 or size > MAX_BYTES:
            raise ValueError('复习包超过 256 MiB 或为空')
        if target.exists() and target.samefile(source):
            raise ValueError('不能覆盖原始 PDF')
        if revision(source) != signature:
            raise ValueError('源 PDF 已变化，请重新打开')
        temporary.replace(target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return dict(export=target.name, size=size, page_count=len(indexes), pages=indexes)


READ_FIELDS = {
    'open': ('initial_page',), 'page-labels': (), 'pages': ('pages',), 'text': ('page',),
    'search': ('query', 'match_case', 'whole_word', 'start_page', 'end_page'),
    'preflight': ('annotations', 'bookmarks', 'existing_edits'),
    'export-notes': (),  # Only a count is needed. Notes and source name stay outside.
}


def read_view(document, path, request, *, staged=False):
    action = request['action']
    if action == 'open':
        result = metadata(document)
        if staged and 'initial_page' in request:
            index = min(request['initial_page'], len(document) - 1)
            # Keep metadata usable even when the initial page needs a separate retry.
            try:
                with Path('out/pages.rgb').open('xb') as pixels:
                    result.update(render_pages(document, {'pages': [index]}, pixels=pixels))
            except (pdfium.PdfiumError, ValueError, OverflowError):
                pass
        return result
    if action == 'page-labels':
        return reader_page_labels(path, len(document))
    if action == 'pages':
        if staged:
            with Path('out/pages.rgb').open('xb') as pixels:
                return render_pages(document, request, pixels=pixels)
        return render_pages(document, request, extended_path(checked_path(request.get('output'))))
    if action == 'search':
        return search(document, request)
    if action == 'text':
        return selection(document, request)
    if action == 'preflight':
        return annotated_copy(document, path, request)
    if action == 'export-notes':
        return {}
    raise ValueError('未知的 PDF 阅读操作')


def staged_reader(source, request=None):
    """The isolated parser has no access to the caller's paths or cache."""
    import errno
    import json
    if request is None:
        request = json.loads(Path('request.json').read_bytes())
    try:
        with closing(pdfium.PdfDocument(str(source))) as doc:
            if not 1 <= len(doc) <= MAX_PAGES:
                return 'count'
            if request['action'] in ('export', 'extract-pages', 'verify-copy'):
                return [len(doc), staged_copy(doc, source, request)]
            return [len(doc), read_view(doc, source, request, staged=True)]
    except pdfium.PdfiumError as exc:
        return 'encrypted' if getattr(exc, 'err_code', None) == raw.FPDF_ERR_PASSWORD else 'invalid'
    except OSError as exc:
        return 'space' if exc.errno == errno.ENOSPC else 'invalid'
    except (ValueError, OverflowError, IndexError, KeyError, RecursionError):
        return 'invalid'


def staged_copy(document, source, request):
    """Run inside a single-document container. Only fixed filenames may be created."""
    action = request['action']
    indexes = range(len(document))
    report = {}
    if action == 'export':
        report = annotated_copy(document, source, request)
        annotated_copy(document, source, request, Path('out'))
    elif action == 'extract-pages':
        indexes = checked_match_pages(request['pages'], len(document))
        export_match_pages(document, source, revision(source), request, Path('out'), staged=True)
    else:
        from pypdf import PdfReader
        with source.open('rb') as stream:
            copy = PdfReader(stream, strict=True)
            if copy.is_encrypted or len(copy.pages) != len(document):
                raise ValueError('PDF 副本页数异常')
            if request['selected'] and any('/Annots' in p for p in copy.pages):
                raise ValueError('选页副本不应包含批注')
    layout = []
    for index in indexes:
        with closing(document[index]) as page:
            layout.append([*page.get_size(), page.get_rotation()])
    return dict(layout=layout, report=report)


def read_pdf(request):
    path = extended_path(checked_path(request.get('path')))
    signature = revision(path)
    if not path.is_file() or path.suffix.lower() != '.pdf' or path.stat().st_size > MAX_BYTES:
        raise ValueError('请选择不超过 256 MiB 的 PDF 文件')
    action = request.get('action')
    if not isinstance(action, str):
        raise ValueError('未知的 PDF 阅读操作')
    if action != 'open' and request.get('signature') != signature:
        raise ValueError('源 PDF 已变化，请重新打开')
    if action in READ_FIELDS:
        from . import pdf_sandbox
        if broker := pdf_sandbox.packaged_broker():
            from .pdf_reader_sandbox import isolated_view
            count, result = isolated_view(broker, path, signature, request)
            if action == 'export-notes':
                output = extended_path(checked_path(request.get('output')))
                notes = prepare_reading_notes(path, count, request)
                result = write_reading_notes(path, signature, output, notes)
            return dict(result, signature=signature)
    elif action in ('export-review-bundle', 'export-match-pages', 'export'):
        from . import pdf_sandbox
        if broker := pdf_sandbox.packaged_broker():
            from .pdf_reader_sandbox import isolated_export
            result = isolated_export(broker, path, signature, request)
            return dict(result, signature=signature)
    else:
        raise ValueError('未知的 PDF 阅读操作')
    try:
        pdf = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as error:
        if getattr(error, 'err_code', None) == raw.FPDF_ERR_PASSWORD:
            raise ValueError('请先使用解密工具解密 PDF') from error
        raise ValueError('PDF 格式异常、内容不完整或暂时无法读取，请检查原文件。') from error
    with closing(pdf) as document:
        if not 1 <= len(document) <= MAX_PAGES:
            raise ValueError('阅读器支持 1–1500 页的 PDF')
        if action == 'export-review-bundle':
            result = export_review_bundle(document, path, signature, request,
                                          extended_path(checked_path(request.get('output'))))
        elif action == 'export-match-pages':
            result = export_match_pages(document, path, signature, request,
                                        extended_path(checked_path(request.get('output'))))
        elif action == 'export-notes':
            output = extended_path(checked_path(request.get('output')))
            result = prepare_reading_notes(path, len(document), request)
        elif action == 'export':
            result = annotated_copy(document, path, request, extended_path(checked_path(request.get('output'))))
        else:
            result = read_view(document, path, request)
    if revision(path) != signature:
        raise ValueError('源 PDF 已变化，请重新打开')
    if action == 'export-notes':
        result = write_reading_notes(path, signature, output, result)
    return dict(result, signature=signature)
