"""Bounded vector page surfaces for local PDF print layout tools."""

from contextlib import closing, contextmanager, nullcontext
from math import isfinite

import pypdf
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject,
                            IndirectObject, NameObject, NullObject, NumberObject,
                            RectangleObject, StreamObject)

from .core import extended_path
from .file_snapshot import read_stable_file
from .pdf_duplex_interleave import PDF_VERSIONS


MAX_BYTES = 256 * 1024**2
MAX_PAGE_CONTENT_BYTES = 16 * 1024**2
MAX_CONTENT_BYTES = 128 * 1024**2
MAX_CONTENT_STREAMS = 1024
MAX_RESOURCE_CONTAINERS = 100_000
RESOURCE_KEYS = ('/ExtGState', '/ColorSpace', '/Pattern', '/Shading', '/XObject',
                 '/Font', '/ProcSet', '/Properties')
CONTENT_FILTERS = frozenset(('/FlateDecode', '/LZWDecode', '/ASCIIHexDecode', '/ASCII85Decode',
                             '/RunLengthDecode', '/Fl', '/LZW', '/AHx', '/A85', '/RL'))
NUMERIC = (FloatObject, NumberObject, int, float)
CHANGED = '源 PDF 无法稳定读取，可能已在处理期间改动或移走，请重试'
UNREADABLE = 'PDF 内容无法读取，或包含不支持的结构'


def _rectangle(obj):
    if not isinstance(obj, ArrayObject) or len(obj) != 4:
        raise ValueError('无效的 PDF 页面范围')
    values = tuple(item.get_object() for item in obj)
    if not all(isinstance(value, NUMERIC) and not isinstance(value, bool) for value in values):
        raise ValueError('无效的 PDF 页面坐标')
    x0, y0, x1, y1 = map(float, values)
    if (not all(isfinite(value) and abs(value) <= 100_000 for value in (x0, y0, x1, y1))
            or x1 <= x0 or y1 <= y0):
        raise ValueError('PDF 页面尺寸或坐标无效，或超出范围')
    return x0, y0, x1, y1


def visible_geometry(page):
    media = _rectangle(page['/MediaBox'])
    crop = _rectangle(page['/CropBox']) if '/CropBox' in page else media
    bounds = (max(media[0], crop[0]), max(media[1], crop[1]),
              min(media[2], crop[2]), min(media[3], crop[3]))
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    unit = page['/UserUnit'] if '/UserUnit' in page else 1
    rotation = page.rotation
    if (not isinstance(rotation, int) or isinstance(rotation, bool) or rotation % 90
            or not isinstance(unit, NUMERIC) or isinstance(unit, bool) or not isfinite(unit)
            or not 0 < unit <= 75_000):
        raise ValueError('无效的 PDF 页面旋转或页面缩放单位')
    if (min(width, height) < 0.1 or max(width, height) * unit > 100_000):
        raise ValueError('PDF 可见页面尺寸无效，或超出范围')
    return bounds, rotation % 360, float(unit)


def fit_matrix(bounds, rotation, box):
    x0, y0, x1, y1 = bounds
    width, height = x1 - x0, y1 - y0
    if rotation == 90:
        a, b, c, d, tx, ty = 0, -1, 1, 0, -y0, x1
        width, height = height, width
    elif rotation == 180:
        a, b, c, d, tx, ty = -1, 0, 0, -1, x1, y1
    elif rotation == 270:
        a, b, c, d, tx, ty = 0, 1, -1, 0, y1, -x0
        width, height = height, width
    else:
        a, b, c, d, tx, ty = 1, 0, 0, 1, -x0, -y0
    left, bottom, slot_width, slot_height = box
    scale = min(slot_width / width, slot_height / height)
    return (a * scale, b * scale, c * scale, d * scale,
            tx * scale + left + (slot_width - width * scale) / 2,
            ty * scale + bottom + (slot_height - height * scale) / 2)


def _external_stream(stream):
    return any(key in stream for key in ('/F', '/FFilter', '/FDecodeParms', '/Ref', '/OPI'))


def _reader_policy():
    # Newer pypdf can use an external image decoder. This task does not render
    # images. Disable that decoder for this call when the scoped API is available.
    apply = getattr(pypdf, 'apply_configuration', None)
    return apply(jbig2dec_binary=None) if apply is not None else nullcontext()


class DrawingLimits:
    def __init__(self):
        self.references = set()
        self.containers = 0
        self.remaining_content = MAX_CONTENT_BYTES

    def inspect_resources(self, ctx, *roots):
        # Inspect metadata only; nested image/font data is not decompressed here.
        walkable = (DictionaryObject, ArrayObject, IndirectObject)
        stack = [(iter(roots), 0)]
        while stack:
            children, depth = stack[-1]
            node = next(children, None)
            if node is None:
                stack.pop()
                continue
            if isinstance(node, IndirectObject):
                key = node.idnum, node.generation
                if key in self.references:
                    continue
                self.references.add(key)
                node = node.get_object()
            if not isinstance(node, (DictionaryObject, ArrayObject)):
                continue
            self.containers += 1
            if depth > 64 or self.containers > MAX_RESOURCE_CONTAINERS:
                raise ValueError('PDF 绘图资源过多或嵌套过深')
            if self.containers % 128 == 0:
                ctx.check()
            if isinstance(node, DictionaryObject):
                kind = node['/Type'] if '/Type' in node else None
                if kind in ('/OCG', '/OCMD') or (isinstance(node, StreamObject) and '/OC' in node):
                    raise ValueError('暂不支持含可选图层的 PDF，请先另存普通打印版')
                if kind in ('/Catalog', '/Page', '/Pages', '/Annot', '/Action', '/Filespec', '/EmbeddedFile'):
                    raise ValueError('暂不支持 PDF 绘图资源内的文档引用')
                if isinstance(node, StreamObject) and (
                    _external_stream(node) or ('/Subtype' in node and node['/Subtype'] == '/PS')
                ):
                    raise ValueError('暂不支持引用外部文件或 PostScript 的 PDF')
                members = node.values()
            else:
                members = node
            stack.append(((value for value in members if isinstance(value, walkable)), depth + 1))

    def content(self, ctx, page):
        contents = page['/Contents'] if '/Contents' in page else NullObject()
        streams = contents if isinstance(contents, ArrayObject) else (contents,)
        if len(streams) > MAX_CONTENT_STREAMS:
            raise ValueError('单页 PDF 绘图流数量过多')
        data = bytearray()
        for stream in streams:
            ctx.check()
            stream = stream.get_object()
            if isinstance(stream, NullObject):
                continue
            if not isinstance(stream, StreamObject):
                raise ValueError('PDF 页面的绘图流结构有误')
            if _external_stream(stream):
                raise ValueError('暂不支持引用外部文件的 PDF 绘图流')
            filters = stream['/Filter'] if '/Filter' in stream else NullObject()
            if not isinstance(filters, NullObject):
                names = filters if isinstance(filters, ArrayObject) else (filters,)
                if any(not isinstance(name := item.get_object(), NameObject) or name not in CONTENT_FILTERS
                       for item in names):
                    raise ValueError('PDF 页面绘图流使用不支持的压缩方式')
            part = stream.get_data()
            size = len(part) + (0 if part.endswith(b'\n') else 1)
            if size > self.remaining_content or len(data) + size > MAX_PAGE_CONTENT_BYTES:
                raise ValueError('PDF 绘图流过大（单页最多 16 MiB，合计最多 128 MiB）')
            self.remaining_content -= size
            data += part
            if not part.endswith(b'\n'):
                data += b'\n'
        return bytes(data)


def page_form(ctx, writer, page, bounds, limits):
    data = limits.content(ctx, page)
    if not data.strip():
        return None
    resources = page['/Resources'] if '/Resources' in page else DictionaryObject()
    if not isinstance(resources, DictionaryObject):
        raise ValueError('PDF 绘图资源结构有误')
    # Copy only standard drawing resources; no page links/actions, widgets, or document catalog.
    resources = DictionaryObject({NameObject(key): resources.raw_get(key)
                                  for key in RESOURCE_KEYS if key in resources})
    group = page['/Group'] if '/Group' in page else None
    if group is not None:
        if not isinstance(group, DictionaryObject) or group.get('/S') != '/Transparency':
            raise ValueError('PDF 透明度组结构有误')
        group = DictionaryObject({NameObject(key): group.raw_get(key)
                                  for key in ('/Type', '/S', '/CS', '/I', '/K') if key in group})
    limits.inspect_resources(ctx, resources, group or DictionaryObject())
    form = DecodedStreamObject()
    form.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Form'),
                 NameObject('/FormType'): NumberObject(1), NameObject('/BBox'): RectangleObject(bounds),
                 NameObject('/Resources'): resources})
    if group:
        form[NameObject('/Group')] = group
    # Form BBox clips to the visible crop. Each form has its own graphics state and resources.
    # Embedding compressed page drawing commands retains text, vector paths, and source images.
    form.set_data(data)
    return writer._add_object(form.flate_encode().clone(writer))


def draw_surface(writer, sheet, placements):
    """Attach original vectors/images as isolated Form XObjects of a new page."""
    objects, commands = DictionaryObject(), []
    for alias, form, matrix in placements:
        if form is None:
            continue
        objects[NameObject(alias)] = form
        encoded = ' '.join(f'{value:.12f}'.rstrip('0').rstrip('.') for value in matrix)
        commands.append(f'q {encoded} cm {alias} Do Q\n')
    if commands:
        sheet[NameObject('/Resources')] = DictionaryObject({NameObject('/XObject'): objects})
        stream = DecodedStreamObject()
        stream.set_data(''.join(commands).encode('ascii'))
        sheet[NameObject('/Contents')] = writer._add_object(stream)


def drawing_version(reader, minimum='%PDF-1.4'):
    header = reader.pdf_header
    return max(header, minimum) if header in PDF_VERSIONS else minimum


@contextmanager
def parse_print_pdf(stream, size, max_pages, max_bytes):
    """Inspect an already opened, stable PDF reader; the caller owns its stream."""
    if not 0 < size <= max_bytes:
        raise ValueError('请选择不超过 256 MiB 的非空 PDF')
    stream.seek(0)
    try:
        with _reader_policy(), closing(PdfReader(stream, strict=True)) as reader:
            if reader.is_encrypted:
                raise ValueError('请先解密 PDF 再处理')
            if '/OCProperties' in reader.root_object:
                raise ValueError('暂不支持含可选图层的 PDF，请先另存普通打印版')
            declared = reader.root_object['/Pages']['/Count']
            if not isinstance(declared, int) or not 1 <= declared <= max_pages:
                raise ValueError(f'支持 1–{max_pages} 页的 PDF，原 PDF 页数须有效')
            count = len(reader.pages)
            if count != declared:
                raise ValueError('PDF 页数与实际页面结构不一致')
            yield reader, count
    except (PyPdfError, KeyError, IndexError, TypeError, AttributeError, OverflowError,
            RecursionError, NotImplementedError) as error:
        raise ValueError(UNREADABLE) from error


@contextmanager
def read_print_pdf(ctx, path, max_pages, max_bytes):
    source = extended_path(path)
    if source.suffix.lower() != '.pdf' or not source.is_file():
        raise ValueError('请选择一份普通 PDF 文件')
    ctx.check()
    with read_stable_file(source, CHANGED) as (stream, size):
        with parse_print_pdf(stream, size, max_pages, max_bytes) as opened:
            yield opened


class _BoundedOutput:
    """Apply the output byte cap during, not after, serialization."""

    def __init__(self, destination, ctx, max_bytes, operation):
        self.destination, self.ctx, self.written = destination, ctx, 0
        self.max_bytes, self.operation = max_bytes, operation

    def write(self, data):
        end = self.written + len(data)
        if end > self.max_bytes:
            raise ValueError(f'{self.operation}后的 PDF 超过 256 MiB')
        if end // (1024**2) != self.written // (1024**2):
            self.ctx.check()
        if self.destination.write(data) != len(data):
            raise OSError('未写入全部 PDF 数据')
        self.written = end
        return len(data)

    def tell(self):
        return self.written

    def flush(self):
        self.destination.flush()


def write_print_pdf(ctx, writer, target, pages, max_bytes, operation):
    ctx.check()
    path = extended_path(target)
    with path.open('xb') as destination:
        writer.write(_BoundedOutput(destination, ctx, max_bytes, operation))
    ctx.check()
    # Reopen the staged structure before the enclosing transaction commits it.
    with path.open('rb') as destination:
        try:
            with closing(PdfReader(destination, strict=True)) as check:
                if check.is_encrypted or len(check.pages) != pages:
                    raise ValueError(f'{operation}结果页数核验失败')
        except PyPdfError as error:
            raise ValueError(f'{operation}结果无法读取') from error
    ctx.check()
