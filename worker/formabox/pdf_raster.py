"""PDFium operations, also used inside the minimal Windows parser runtime."""
from contextlib import closing, ExitStack
import errno
import json
from math import ceil, isfinite, nextafter
from pathlib import Path
import re

MAX_PIXELS = 80_000_000
MAX_BATCH = 256 * 1024**2
MAX_PAGES = 64
MAX_EXPORTS = 10_000
PRINT_MODES = ('print', 'osd')
METADATA_MODES = (*PRINT_MODES, 'duplicate')
DUPLICATE_EDGE = 256
DUPLICATE_LIMIT = 500


def page_intervals(value, count):
    """Validate and yield [start, stop) pairs; inspection never expands a page range."""
    if not str(value).strip():
        yield 0, count
        return
    for segment in str(value).split(','):
        match = re.fullmatch(r'\s*(\d+)\s*(?:-\s*(\d+)\s*)?', segment)
        if not match:
            raise ValueError('页码格式应为 1,3-5；请用英文逗号分隔')
        # Avoid expanding a range or formatting arbitrarily large decimal strings.
        lo, hi = (piece.lstrip('0') or '0' for piece in (match[1], match[2] or match[1]))
        label = segment.strip() if len(segment.strip()) <= 24 else '所选页码'
        if len(lo) > len(str(count)) or len(hi) > len(str(count)) or not 1 <= int(lo) <= int(hi) <= count:
            valid = '1' if count == 1 else f'1–{count}' if count else '无可用页面'
            raise ValueError(f'页码超出范围：这份 PDF 共 {count} 页，{label} 不在有效范围或起止倒置。有效页码：{valid}')
        yield int(lo) - 1, int(hi)


def export_count(selection, count):
    total = 0
    for start, stop in page_intervals(selection, count):
        total += stop - start
        if total > MAX_EXPORTS:
            raise ValueError('每份 PDF 一次最多导出 10000 张图片，重复页也计入，请分段选择页码')
    return total


def selected_pages(selection, count, skip=0):
    for start, stop in page_intervals(selection, count):
        if skip >= stop - start:
            skip -= stop - start
            continue
        yield from range(start + skip, stop)
        skip = 0


def selection_count(mode, selection, count):
    if mode == 'image':
        if count != 1 or selection:
            raise ValueError('工作台图片预览只接受单帧图片')
        return 1
    if mode == 'duplicate':
        if selection or not 1 <= count <= DUPLICATE_LIMIT:
            raise ValueError('PDF 需包含 1–500 页')
        return count
    if isinstance(mode, dict):
        limit = mode.get('thumbnails')
        if type(limit) is not int or not 1 <= limit <= 300 or count > limit or selection:
            raise ValueError('工作台最多容纳 300 页')
        return count
    if mode in PRINT_MODES:
        # Enforce the inspection budget before expanding even one large range.
        seen = set()
        for start, stop in page_intervals(selection, count):
            if len(seen) + stop - start > 150 or any(i in seen for i in range(start, stop)):
                raise ValueError('请选择 1–150 个互不重复的源页')
            seen.update(range(start, stop))
        if not seen:
            raise ValueError('请选择 1–150 个互不重复的源页')
        return len(seen)
    if type(mode) is not int or not 36 <= mode <= 300:
        raise ValueError('DPI 范围为 36–300')
    return export_count(selection, count)


def print_geometry(width, height, unit, rotation, high_resolution):
    # PDFium applies crop and rotation but leaves dimensions in PDF user space.
    if (type(rotation) is not int or rotation not in (0, 90, 180, 270)
            or not all(type(v) in (int, float) and 0 < v <= 1e100 for v in (width, height, unit))):
        raise ValueError('PDF 页面尺寸或方向无效')
    physical = width * unit, height * unit
    if not all(isfinite(v) and v > 0 for v in physical):
        raise ValueError('PDF 纸张尺寸无效')
    scale = min(1.2, 1024 / max(width, height))
    preview = max(1, round(width * scale)), max(1, round(height * scale))
    return scale * (2 if high_resolution else 1), (rotation, *physical, preview)


def sample_geometry(mode, meta, position):
    scale, info = print_geometry(*meta, mode == 'osd' and position < 20)
    if mode == 'duplicate':
        width, height, unit, _ = meta
        if unit > 75000 or max(width, height, info[1], info[2]) > 100000:
            raise ValueError('PDF 页尺寸或旋转无效')
        # PDFium rounds up. Keep even the longest edge within the signature budget.
        scale = nextafter(DUPLICATE_EDGE / max(width, height), 0.0)
    return scale, info


def print_metadata(page, source_page):
    unit = source_page['/UserUnit'] if '/UserUnit' in source_page else 1
    if not isinstance(unit, (int, float)) or isinstance(unit, bool):
        raise ValueError('PDF 页面尺寸无效')
    rotation = source_page.rotation
    if not isinstance(rotation, int) or rotation % 90:
        raise ValueError('PDF 旋转角度无效')
    return [*page.get_size(), float(unit), int(rotation) % 360]


def thumbnail_scale(page):
    width, height = page.get_size()
    if not all(isfinite(v) and v > 0 for v in (width, height)):
        raise ValueError('PDF 页面尺寸无效')
    return min(160 / width, 210 / height)


class OversizedPage(ValueError):
    pass


def dimensions(page, scale):
    width, height = page.get_size()
    if not all(isfinite(x) and x > 0 for x in (width, height)):
        raise ValueError('PDF 页面尺寸无效')
    width, height = ceil(width * scale), ceil(height * scale)
    if width * height > MAX_PIXELS:
        raise OversizedPage('页面渲染像素过大，请降低 DPI')
    return width, height


def staged_render(source):
    """Return only fixed status codes, page metadata and packed RGB, never paths."""
    import pypdfium2 as pdfium
    try:
        with source.open('rb') as pdf, closing(pdfium.PdfDocument(pdf)) as doc, ExitStack() as stack:
            count = len(doc)
            mode, selection, offset = json.loads(Path('request.json').read_text('utf-8'))
            if mode is None:
                return [count, []]
            if type(offset) is not int or offset < 0:
                return 'invalid'
            try:
                selection_count(mode, selection, count)
            except ValueError:
                # The parent reports the precise range error without trusting child text.
                return [count, []]
            if mode in METADATA_MODES:
                from pypdf import PdfReader
                original = PdfReader(stack.enter_context(source.open('rb')))
                if mode == 'duplicate':
                    if original.is_encrypted:
                        return 'encrypted'
                    declared = original.trailer['/Root']['/Pages'].get('/Count')
                    if not isinstance(declared, int) or declared != count:
                        return 'invalid'
                if len(original.pages) != count:
                    return 'invalid'
            rows = []
            with Path('out/pages.rgb').open('xb') as pixels:
                for index in selected_pages(selection, count, offset):
                    with closing(doc[index]) as page:
                        meta = []
                        if mode in METADATA_MODES:
                            meta = print_metadata(page, original.pages[index])
                            scale, _ = sample_geometry(mode, meta, offset + len(rows))
                        elif isinstance(mode, dict):
                            scale = thumbnail_scale(page)
                        else:
                            scale = mode / 72
                        width, height = dimensions(page, scale)
                        size = width * height * 3
                        if pixels.tell() + size > MAX_BATCH:
                            break
                        with closing(page.render(scale=scale, rev_byteorder=True, may_draw_forms=mode != 'duplicate')) as bitmap:
                            if (bitmap.width, bitmap.height, bitmap.stride) != (width, height, width * 3):
                                return 'invalid'
                            if pixels.write(bitmap.buffer) != size:
                                return 'invalid'
                    rows.append([index, width, height, *meta])
                    if len(rows) == MAX_PAGES:
                        break
            return [count, rows]
    except pdfium.PdfiumError as exc:
        return 'encrypted' if getattr(exc, 'err_code', None) == pdfium.raw.FPDF_ERR_PASSWORD else 'invalid'
    except OversizedPage:
        return 'oversized'
    except OSError as exc:
        return 'space' if exc.errno == errno.ENOSPC else 'invalid'
    except (ValueError, OverflowError, IndexError):
        return 'invalid'
