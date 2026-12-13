"""Report candidate duplicate PDF pages without keeping thumbnails or altering pages."""

from contextlib import closing
from hashlib import sha256
from math import isfinite, nextafter

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .core import extended_path, report, tool
from .pdf_duplex_interleave import file_token

MAX_BYTES = 128 * 1024**2
MAX_PAGES = 500
EDGE = 256


def _signature(page, original):
    # PDFium's visible dimensions already reflect cropping and rotation, but not UserUnit.
    width, height = page.get_size()
    unit = original.user_unit
    rotation = original.rotation
    if (not isinstance(unit, (float, int)) or not 0 < unit <= 75000
            or not isinstance(rotation, int) or rotation % 90
            or not all(isfinite(v) and 0 < v <= 100000 for v in
                       (width, height, width * unit, height * unit))):
        raise ValueError('PDF 页尺寸或旋转无效')
    # PDFium rounds both output dimensions up. Keep the longest side within EDGE.
    scale = nextafter(EDGE / max(width, height), 0.0)
    with closing(page.render(scale=scale, fill_color=(255, 255, 255, 255),
                             draw_annots=True, may_draw_forms=False)) as bitmap:
        with bitmap.to_pil() as image, image.convert('RGB') as rgb:
            signature = (width * unit, height * unit, rotation % 360, rgb.size,
                         sha256(rgb.tobytes()).digest())
            return signature, all(channel == (255, 255) for channel in rgb.getextrema())


@tool('pdf.duplicate_page_report', 'PDF', 'PDF 疑似重复页检查', maximum=1,
      engines=['pypdf', 'pypdfium2', 'Pillow'],
      description='比较同一 PDF 内尺寸、旋转和缩略图像素一致的页面，标记全白缩略图组。'
                  '仅生成待复核页码报告，不删页。最多 500 页、128 MiB。')
def duplicate_page_report(ctx, inputs, params):
    import pypdfium2 as pdfium

    source = extended_path(inputs[0])
    if source.suffix.lower() != '.pdf' or not source.is_file():
        raise ValueError('请选择一份 PDF 文件')
    token = file_token(source)
    if not 0 < token[2] <= MAX_BYTES:
        raise ValueError('PDF 不能为空或超过 128 MiB')
    buckets = {}
    try:
        with source.open('rb') as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise ValueError('PDF 已加密，请先解密')
            declared = reader.trailer['/Root']['/Pages'].get('/Count')
            if not isinstance(declared, int) or not 1 <= declared <= MAX_PAGES:
                raise ValueError('PDF 需包含 1–500 页')
            with closing(pdfium.PdfDocument(str(source))) as document:
                if len(document) != declared or len(reader.pages) != declared:
                    raise ValueError('PDF 页数不一致，无法完整检查')
                for index, original in enumerate(reader.pages):
                    ctx.check()
                    with closing(document[index]) as page:
                        key, white = _signature(page, original)
                    buckets.setdefault(key, {'pages': [], 'white_thumbnail': white})['pages'].append(index + 1)
                    ctx.tick(index + 1, declared, '检查疑似重复页')
    except (PdfReadError, pdfium.PdfiumError) as error:
        raise ValueError('无法完整读取或渲染 PDF，请检查文件') from error

    ctx.check()
    if token != file_token(source):
        raise ValueError('检查期间源 PDF 发生变化，请重试')
    groups = [group for group in buckets.values() if len(group['pages']) > 1]
    return report(ctx, 'duplicate-pages.json', {
        'mode': 'report_only', 'page_count': declared, 'pages_checked': declared,
        'thumbnail_max_edge_px': EDGE, 'group_count': len(groups),
        'pages_in_groups': sum(len(group['pages']) for group in groups), 'groups': groups,
        'limit': '页码从 1 起按物理页计。仅尺寸、旋转与白底 RGB 缩略图像素一致，不保证原页完全相同。'
                 '全白缩略图可能是有意留白；细小内容、隐藏文字或表单差异可能漏检，扫描噪声也会导致未分组。请人工复核。',
    })
