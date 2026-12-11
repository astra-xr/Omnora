"""Report-only visual heuristics for paper binding and scanned PDF quality."""
import json
import re
from tempfile import TemporaryFile
from contextlib import closing
from math import isfinite
from statistics import median

from .core import choice, extended_path, integer, param, tool, truth
from .pdfops import pages, reader
from .protocol import EngineFailed, MissingDependency

PAPER = {'A3': (842, 1191), 'A4': (595, 842), 'A5': (420, 595), 'Letter': (612, 792), 'Legal': (612, 1008)}


def write_report(ctx, name, summary):
    file = ctx.path(name)
    file.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    return [file]


def render_samples(ctx, path, range_text, osd=False):
    import pypdfium2 as pdfium

    source = reader(extended_path(path))
    selected = pages(range_text, len(source.pages))
    if not selected or len(selected) > 150 or len(selected) != len(set(selected)):
        raise ValueError('请选择 1–150 个互不重复的源页')
    with closing(pdfium.PdfDocument(str(extended_path(path)))) as document:
        for position, index in enumerate(selected):
            ctx.check()
            source_page = source.pages[index]
            with closing(document[index]) as page:
                raster_width, raster_height = page.get_size()
                # PDFium applies crop and rotation but leaves dimensions in PDF user space.
                unit = source_page['/UserUnit'] if '/UserUnit' in source_page else 1
                size_error = f'第 {index+1} 页尺寸无效'
                if not isinstance(unit, (int, float)):
                    raise ValueError(size_error)
                try:
                    width, height = raster_width * unit, raster_height * unit
                except OverflowError as exc:
                    raise ValueError(size_error) from exc
                if not all(isfinite(v) and v > 0 for v in (raster_width, raster_height, width, height)):
                    raise ValueError(size_error)
                preview_scale = min(1.2, 1024 / max(raster_width, raster_height))
                preview_size = (max(1, round(raster_width * preview_scale)),
                                max(1, round(raster_height * preview_scale)))
                scale = 2 * preview_scale if osd and position < 20 else preview_scale
                with closing(page.render(scale=scale, fill_color=(255, 255, 255, 255))) as bitmap:
                    with bitmap.to_pil() as image, image.convert('L') as gray:
                        yield index+1, source_page.rotation, width, height, preview_size, gray


def paper_name(width, height):
    actual = sorted((width, height))
    return next((name for name, dimensions in PAPER.items()
                 if all(abs(a-b) <= 4 for a, b in zip(actual, dimensions))), 'custom')


@tool('pdf.binding_check', 'PDF', 'PDF 纸张与装订检查',
      [param('pages', '待检查的源页（空=全部，最多150页）', ''),
       param('edge', '首面装订边', 'left', 'choice', ['left','right','top','bottom']),
       param('duplex', '双面印刷偶数页镜像装订边', 'true', 'bool'),
       param('margin_mm', '装订提示范围（毫米）', '12', 'number')],
      maximum=1, engines=['pypdfium2', 'Pillow'],
      description='只报告纸型、方向和疑似贴近装订边的可见内容，不移动或裁切页面。')
def binding_check(ctx, inputs, p):
    edge = choice(p, 'edge', ['left', 'right', 'top', 'bottom'])
    mm = integer(p, 'margin_mm', 1, 50)
    opposite = {'left':'right', 'right':'left', 'top':'bottom', 'bottom':'top'}
    rows = []
    for page, rotation, width, height, _, gray in render_samples(ctx, inputs[0], p['pages']):
        side = opposite[edge] if truth(p['duplex']) and page % 2 == 0 else edge
        sw, sh = gray.size
        margin_pt = mm * 72 / 25.4
        band_x = max(1, round(min(1, margin_pt / width) * sw))
        band_y = max(1, round(min(1, margin_pt / height) * sh))
        box = {'left': (0,0,band_x,sh), 'right': (sw-band_x,0,sw,sh),
               'top': (0,0,sw,band_y), 'bottom': (0,sh-band_y,sw,sh)}[side]
        with gray.crop(box) as region:
            dark = sum(region.histogram()[:145])
            fraction = dark/(region.width * region.height)
        rows.append({'page': page, 'paper': paper_name(width,height), 'size_pt': [round(width,2),round(height,2)],
                     'orientation': 'square' if abs(width-height) < 2 else ('landscape' if width>height else 'portrait'),
                     'rotation': rotation, 'edge': side, 'dark_fraction': round(fraction,5),
                     'suspected_binding_conflict': dark >= 8 and fraction >= .001})
    return write_report(ctx, 'binding-check.json', {'mode':'report_only', 'margin_mm':mm, 'pages':rows,
                        'limit':'装订边像素阈值提示，可能包含底色或边框；轻色细线可能漏检。'})


def frame_metrics(gray):
    from PIL import ImageChops, ImageFilter

    hist = gray.histogram()
    total = gray.width*gray.height
    low = sum(hist[:12])/total
    high = sum(hist[244:])/total
    dark = sum(hist[:155])/total
    with gray.filter(ImageFilter.GaussianBlur(radius=1.25)) as softened:
        with ImageChops.difference(gray, softened) as detail:
            hist_detail = detail.histogram()
    edge_strength = sum(i*n for i,n in enumerate(hist_detail))/total
    return low, high, dark, edge_strength


def osd_orientation(ctx, engine, gray):
    from .imageops import run_tesseract

    try:
        with TemporaryFile() as png, TemporaryFile() as result:
            gray.save(png, 'PNG', dpi=(173, 173))
            png.seek(0)
            run_tesseract(ctx, engine, 'stdin', 'stdout', '-l', 'osd', '--psm', '0',
                          '--dpi', '173', stdin_file=png, stdout_file=result, timeout=8)
            result.seek(0)
            output = result.read(16384).decode('utf-8', errors='replace')
    except (EngineFailed, MissingDependency, OSError, RuntimeError):
        return {'status': 'unknown'}
    rotate = re.search(r'^Rotate:\s*(0|90|180|270)\s*$', output, re.MULTILINE)
    confidence = re.search(r'^Orientation confidence:\s*([0-9]+(?:\.[0-9]+)?)\s*$', output, re.MULTILINE)
    if not rotate or not confidence or float(confidence[1]) < 15:
        return {'status': 'unknown'}
    return {'status': 'suggestion', 'rotate_clockwise': int(rotate[1]),
            'confidence': float(confidence[1])}


@tool('pdf.scan_quality', 'PDF', 'PDF 扫描质量初筛',
      [param('pages', '待检查的源页（空=全部，最多150页）', ''),
       param('osd', '可选：用本地 OCR 估计倒置/侧转（至多20页）', 'false', 'bool')],
      maximum=1, engines=['pypdfium2', 'Pillow'],
      description='报告疑似曝光、低细节和纸面方向异常。可选 OCR 方向建议，不自动修复。')
def scan_quality(ctx, inputs, p):
    source = extended_path(inputs[0])
    snapshot = source.stat()
    enabled = truth(p.get('osd', False))
    engine = None
    if enabled:
        from .imageops import ocr_engine
        try:
            engine = ocr_engine(ctx, 'osd')
        except (EngineFailed, MissingDependency, OSError, RuntimeError):
            pass
    rows = []
    from PIL import Image

    for page, rotation, width, height, preview_size, gray in render_samples(ctx, inputs[0], p['pages'], bool(engine)):
        if engine and len(rows) < 20:
            with gray.resize(preview_size, Image.Resampling.LANCZOS) as visual:
                low, high, dark, detail = frame_metrics(visual)
        else:
            low, high, dark, detail = frame_metrics(gray)
        rows.append({'page':page,'rotation':rotation,'width_pt':round(width,2),'height_pt':round(height,2),
                     'paper_orientation':'landscape' if width>1.12*height else
                                         'portrait' if height>1.12*width else 'square_or_near_square',
                     'near_black_fraction':round(low,5), 'near_white_fraction':round(high,5),
                     'dark_fraction':round(dark,5), 'detail_strength':round(detail,4)})
        if enabled:
            rows[-1]['text_orientation'] = (
                osd_orientation(ctx, engine, gray) if engine and len(rows) <= 20 and .007 <= dark <= .85
                else {'status': 'unknown'})
    normals = [r['paper_orientation'] for r in rows if r['paper_orientation'] in ('landscape','portrait')]
    majority = median([1 if o == 'landscape' else -1 for o in normals]) if len(normals) >= 3 else 0
    for row in rows:
        notes = []
        if row['near_black_fraction'] > .65: notes.append('suspected_dark_exposure')
        if row['near_white_fraction'] > .985: notes.append('blank_or_suspected_bright_exposure')
        if row['detail_strength'] < .45 and .015 <= row['dark_fraction'] <= .8:
            notes.append('low_detail_or_suspected_blur')
        if (majority == 1 and row['paper_orientation'] == 'portrait') or (
            majority == -1 and row['paper_orientation'] == 'landscape'):
            notes.append('orientation_outlier')
        angle = row.get('text_orientation', {}).get('rotate_clockwise')
        if angle == 180: notes.append('suspected_upside_down')
        elif angle in (90, 270): notes.append('suspected_sideways')
        row['flags'] = notes
    report = write_report(ctx, 'scan-quality.json', {'mode':'report_only', 'pages':rows,
          'limit':'基于低分辨率预览，不能量化真实曝光；可选 OCR 方向仅为建议，信心不足、无文字或引擎不可用时记为未知。'})
    current = source.stat()
    if (current.st_size, current.st_mtime_ns) == (snapshot.st_size, snapshot.st_mtime_ns):
        ctx.result_details[report[0]] = {'scan_quality_source': {
            'bytes': snapshot.st_size, 'modified_ms': snapshot.st_mtime_ns // 1_000_000}}
    return report
