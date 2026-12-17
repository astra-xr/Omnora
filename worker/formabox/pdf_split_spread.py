"""Split the visible left/right halves of a two-page PDF spread."""

import json

from pypdf import PdfWriter
from pypdf.generic import FloatObject, NameObject

from .core import choice, extended_path, number, param, tool, truth
from .pdf_print_forms import (MAX_BYTES, DrawingLimits, draw_surface, drawing_version, fit_matrix,
                              page_form, read_print_pdf, visible_geometry, write_print_pdf)


MAX_PAGES = 750  # No more than 1500 output pages, matching the PDF reader limit.


def _parts(width, height, cut, order, non_landscape):
    if width <= height:
        if non_landscape == 'reject':
            raise ValueError('可见页面不是横向展开页；如是封面或独立页，可选择保留非横向页')
        return (('whole', 0, width),)
    stop = width * cut / 100
    parts = (('left', 0, stop), ('right', stop, width - stop))
    return parts if order == 'left_first' else parts[::-1]


@tool('pdf.split_spread', 'PDF', 'PDF 双页展开拆分', [
    param('cut_percent', '从可见左边缘起的切线位置（%）', '50', 'number'),
    param('order', '输出顺序（left_first 左先，right_first 右先）', 'left_first',
          'choice', ['left_first', 'right_first']),
    param('non_landscape', '竖向／方形页（reject 停止，keep 整页保留）', 'reject',
          'choice', ['reject', 'keep']),
    param('page_map', '同时导出拆分页码对照 JSON', 'false', 'bool'),
], minimum=1, maximum=1, engines=['pypdf'],
      description='把横向 PDF 中并排扫描或排版的左右两页拆开阅读。按原页显示方向和可见区域切分，'
                  '可选保留竖向或方形封面；原 PDF 不改。')
def pdf_split_spread(ctx, inputs, params):
    if isinstance(params['cut_percent'], bool):
        raise ValueError('切线位置需要百分比数值')
    cut = number(params, 'cut_percent', 10, 90)
    order = choice(params, 'order', ('left_first', 'right_first'))
    non_landscape = choice(params, 'non_landscape', ('reject', 'keep'))

    output = ctx.path('split-spread.pdf')
    limits = DrawingLimits()
    rows = []
    split_pages = 0
    with read_print_pdf(ctx, inputs[0], MAX_PAGES, MAX_BYTES) as (reader, count):
        writer = PdfWriter()
        writer.pdf_header = drawing_version(reader)
        for index in range(count):
            ctx.tick(index, count, f'拆分原第 {index + 1} 页')
            source = reader.pages[index]
            try:
                bounds, rotation, unit = visible_geometry(source)
                width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
                if rotation % 180:
                    width, height = height, width
                parts = _parts(width, height, cut, order, non_landscape)
                # Both pages reference one compressed drawing surface, with no raster conversion.
                form = page_form(ctx, writer, source, bounds, limits)
            except ValueError as error:
                raise ValueError(f'原第 {index + 1} 页：{error}') from error
            split_pages += len(parts) == 2
            for part, start, extent in parts:
                ctx.check()
                page = writer.add_blank_page(extent, height)
                if unit != 1:
                    writer.pdf_header = max(writer.pdf_header, '%PDF-1.6')
                    page[NameObject('/UserUnit')] = FloatObject(unit)
                # One-to-one scale; translate the right viewport to the new origin.
                # MediaBox clips drawing, but is not removal of underlying text/pixels.
                placement = fit_matrix(bounds, rotation, (-start, 0, width, height))
                draw_surface(writer, page, (('/Spread', form, placement),))
                rows.append({'output_page': len(rows) + 1, 'source_page': index + 1, 'part': part})
        if not split_pages:
            raise ValueError('没有可拆分的横向展开页，请检查原 PDF 的页面方向')
        ctx.tick(count, count, '正在写入拆分 PDF')
        write_print_pdf(ctx, writer, output, len(rows), MAX_BYTES, '拆分')

    summary = {'source_pages': count, 'split_source_pages': split_pages,
               'kept_source_pages': count - split_pages, 'output_pages': len(rows),
               'cut_percent': cut, 'order': order, 'non_landscape': non_landscape}
    ctx.result_details[output] = {'pdf_split_spread': summary}
    results = [output]
    if truth(params['page_map']):
        report = ctx.path('split-spread-page-map.json')
        with extended_path(report).open('x', encoding='utf-8') as dest:
            json.dump({'version': 1, **summary, 'pages': rows}, dest, ensure_ascii=False, indent=2)
        results.append(report)
    return results
