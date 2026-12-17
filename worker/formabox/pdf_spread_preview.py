"""Render one explicitly selected print surface for the split-spread cut guide."""

from contextlib import closing
import hashlib
from io import BytesIO
import math
import os
from pathlib import Path
import re
import stat

import pypdfium2 as pdfium
from pypdf import PdfWriter

from .core import Context, display_path, extended_path
from .csv_join import local_path
from .file_snapshot import file_stamp, read_stable_file
from .pdf_print_forms import (MAX_BYTES, DrawingLimits, draw_surface, drawing_version, fit_matrix,
                              page_form, parse_print_pdf, visible_geometry)
from .pdf_split_spread import MAX_PAGES
from .protocol import validate_request


MAX_EDGE = 1440
MAX_PIXELS = 2_000_000
MAX_SURFACE_BYTES = 64 * 1024**2
MAX_PNG_BYTES = 8 * 1024**2
IMAGE = 'spread.png'
SOURCE_CHANGED = '源 PDF 已变化，请重新打开切线预览'
LOCAL_ONLY = '切线预览只接受本机文件和本机临时目录的绝对路径'
TEMP_ONLY = '切线预览需要专用的空临时目录'
REQUEST_KEYS = frozenset({'path', 'output', 'page', 'expectedRevision', 'protocol_version'})


def _path(value):
    if (not isinstance(value, str) or len(value) > 32767 or
            any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in value)
            or not Path(value).is_absolute()):
        raise ValueError(LOCAL_ONLY)
    return local_path(value, message=LOCAL_ONLY)


def _source_path(value):
    return _path(str(display_path(Path(value))))


def _empty_output(value):
    path = extended_path(_path(value))
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or next(path.iterdir(), None) is not None:
        raise ValueError(TEMP_ONLY)
    return path, info


def _revision(stream, size, stamp):
    # Hash the complete bounded input before and after preview, not just the
    # selected page or mtime. Bypass Python's read-ahead cache: seek(0) on
    # BufferedReader can still replay bytes that were edited in place.
    # The only other stream consumer (pypdf) runs between these two hashes.
    fd = stream.fileno()
    if size != stamp[2] or file_stamp(os.fstat(fd)) != stamp:
        raise ValueError(SOURCE_CHANGED)
    digest = hashlib.sha256(('omnora-spread-preview-v1:' + ':'.join(map(str, stamp)) + '\n').encode('ascii'))
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        left = size
        while left:
            block = os.read(fd, min(left, 1024**2))
            if not block:
                raise ValueError(SOURCE_CHANGED)
            digest.update(block)
            left -= len(block)
        if os.read(fd, 1) or file_stamp(os.fstat(fd)) != stamp:
            raise ValueError(SOURCE_CHANGED)
        return digest.hexdigest()
    finally:
        os.lseek(fd, 0, os.SEEK_SET)


class _SurfaceBuffer(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_SURFACE_BYTES:
            raise ValueError('当前页绘图数据超过 64 MiB 预览限制')
        return super().write(data)


def _raster(ctx, reader, source, bounds, rotation, width, height):
    # Reuse the actual spread tool's vector/crop renderer. Do not pass the
    # source catalog, its annotations or interactive form tree to PDFium.
    writer = PdfWriter()
    writer.pdf_header = drawing_version(reader)
    page = writer.add_blank_page(width, height)
    form = page_form(ctx, writer, source, bounds, DrawingLimits())
    matrix = fit_matrix(bounds, rotation, (0, 0, width, height))
    draw_surface(writer, page, (('/Spread', form, matrix),))
    with _SurfaceBuffer() as view, BytesIO() as png:
        writer.write(view)
        view.seek(0)
        try:
            with closing(pdfium.PdfDocument(view)) as document, closing(document[0]) as rendered:
                actual_w, actual_h = rendered.get_size()
                if not (math.isclose(width, actual_w, rel_tol=2e-6, abs_tol=.02)
                        and math.isclose(height, actual_h, rel_tol=2e-6, abs_tol=.02)):
                    raise ValueError('预览尺寸与页面裁切范围不一致')
                # PDFium rounds each edge up. Reserve one pixel per axis so
                # even square/near-square rasters stay within both caps.
                scale = min(6.0, (MAX_EDGE - 1) / max(actual_w, actual_h),
                            (math.sqrt(MAX_PIXELS) - 2) / math.sqrt(actual_w * actual_h))
                with closing(rendered.render(scale=scale, draw_annots=False, may_draw_forms=False,
                                             limit_image_cache=True)) as bitmap, bitmap.to_pil() as image:
                    if max(image.size) > MAX_EDGE or math.prod(image.size) > MAX_PIXELS:
                        raise ValueError('切线预览图像尺寸超限')
                    image.save(png, format='PNG', compress_level=4)
        except pdfium.PdfiumError as error:
            raise ValueError('无法渲染这一页 PDF 的切线预览') from error
        if not 0 < png.tell() <= MAX_PNG_BYTES:
            raise ValueError('切线预览图像大小超限')
        return png.getvalue()


def _publish(requested_dir, expected, raster):
    directory, current = _empty_output(requested_dir)
    if not os.path.samestat(expected, current):
        raise ValueError(TEMP_ONLY)
    path = directory / IMAGE
    own = None
    try:
        with path.open('xb') as image:
            own = os.fstat(image.fileno())
            if image.write(raster) != len(raster):
                raise OSError('切线预览图像未完整写入')
    except OSError:
        if own is not None:
            # Never remove a pre-existing or replaced file on failure.
            try:
                if os.path.samestat(own, path.lstat()):
                    path.unlink()
            except OSError:
                pass
        raise


def preview_spread(request):
    validate_request(request)
    if set(request) - REQUEST_KEYS:
        raise ValueError('切线预览请求含不支持的字段')
    index = request.get('page')
    if type(index) is not int or not 0 <= index < MAX_PAGES:
        raise ValueError('预览页码超出范围')
    expected = request.get('expectedRevision')
    if 'expectedRevision' in request and (
        not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected)
    ):
        raise ValueError('无效的 PDF 预览版本，请重新打开切线预览')
    output, directory_identity = _empty_output(request.get('output'))
    try:
        path = extended_path(_path(request.get('path')))
        first = path.stat()
    except FileNotFoundError as error:
        if expected:
            raise ValueError(SOURCE_CHANGED) from error
        raise
    if path.suffix.lower() != '.pdf' or not stat.S_ISREG(first.st_mode):
        raise ValueError('请选择一份普通 PDF 文件')
    ctx = Context(output)
    with read_stable_file(path, SOURCE_CHANGED, expected=first, validate=_source_path) as (stream, size):
        if not 0 < size <= MAX_BYTES:
            raise ValueError('请选择不超过 256 MiB 的非空 PDF')
        stamp = file_stamp(os.fstat(stream.fileno()))
        revision = _revision(stream, size, stamp)
        if expected and revision != expected:
            raise ValueError(SOURCE_CHANGED)
        with parse_print_pdf(stream, size, MAX_PAGES, MAX_BYTES) as (reader, total):
            if index >= total:
                raise ValueError('预览页码超出范围')
            source = reader.pages[index]
            bounds, rotation, _unit = visible_geometry(source)
            width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
            if rotation % 180:
                width, height = height, width
            raster = _raster(ctx, reader, source, bounds, rotation, width, height)
        if _revision(stream, size, stamp) != revision:
            raise ValueError(SOURCE_CHANGED)
    _publish(request['output'], directory_identity, raster)
    return {'page': index, 'total': total, 'width': width, 'height': height,
            'orientation': 'landscape' if width > height else 'other',
            'image': IMAGE, 'revision': revision}
