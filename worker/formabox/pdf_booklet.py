"""Create folded booklet sides from visible PDF content, not the catalog."""

import json

from pypdf import PdfWriter

from .core import choice, extended_path, number, param, tool, truth
from .pdf_print_forms import (MAX_BYTES, DrawingLimits, draw_surface, drawing_version, fit_matrix,
                              page_form, read_print_pdf, visible_geometry, write_print_pdf)


PAPER_MM = {'a4': (297, 210), 'letter': (279.4, 215.9), 'a3': (420, 297)}
PT_PER_MM = 72 / 25.4
MAX_PAGES = 1500


def _pairs(count, binding):
    """Yield physical PDF sides, each with two 1-based source page numbers."""
    rounded = (count + 3) // 4 * 4

    def pair(left, right):
        if binding == 'right':
            left, right = right, left
        return left if left <= count else None, right if right <= count else None

    for sheet in range(rounded // 4):
        low, high = 2 * sheet + 1, rounded - 2 * sheet
        yield pair(high, low)
        yield pair(low + 1, high - 1)


def _add_side(ctx, writer, pages, pair, paper, boxes, limits):
    sheet = writer.add_blank_page(*paper)
    placements = []
    for alias, page_number, slot in zip(('/Left', '/Right'), pair, boxes):
        if page_number is None:
            continue
        ctx.check()
        try:
            source_page = pages[page_number - 1]
            bounds, rotation, _unit = visible_geometry(source_page)
            form = page_form(ctx, writer, source_page, bounds, limits)
        except ValueError as error:
            raise ValueError(f'原第 {page_number} 页：{error}') from error
        # /UserUnit scales both axes equally and cancels when fitting a fixed slot.
        placements.append((alias, form, fit_matrix(bounds, rotation, slot)))
    draw_surface(writer, sheet, placements)


@tool('pdf.booklet', 'PDF', 'PDF 小册子拼版', [
    param('paper', '横向纸型', 'a4', 'choice', list(PAPER_MM)),
    param('binding', '装订方向（left 左侧，right 右侧）', 'left', 'choice', ['left', 'right']),
    param('margin_mm', '四周外边距（毫米）', '5', 'number'),
    param('gutter_mm', '中缝总间距（毫米）', '0', 'number'),
    param('page_map', '同时生成正反面页码对照 JSON', 'false', 'bool'),
], minimum=1, maximum=1, engines=['pypdf'],
      description='将一份 PDF 重新排列成每面两页、可双面打印对折的小册子。'
                  '按原页可见区域等比排版，不足四的倍数时补空白；原 PDF 不改。')
def pdf_booklet(ctx, inputs, params):
    paper = choice(params, 'paper', tuple(PAPER_MM))
    binding = choice(params, 'binding', ('left', 'right'))
    if any(isinstance(params[key], bool) for key in ('margin_mm', 'gutter_mm')):
        raise ValueError('外边距和中缝间距应填写毫米数值')
    margin_mm = number(params, 'margin_mm', 0, 30)
    gutter_mm = number(params, 'gutter_mm', 0, 30)
    width, height = (mm * PT_PER_MM for mm in PAPER_MM[paper])
    margin, gap = margin_mm * PT_PER_MM, gutter_mm * PT_PER_MM
    usable_width = (width - 2 * margin - gap) / 2
    usable_height = height - 2 * margin
    slots = ((margin, margin, usable_width, usable_height),
             (margin + usable_width + gap, margin, usable_width, usable_height))

    output = ctx.path('booklet.pdf')
    limits = DrawingLimits()
    with read_print_pdf(ctx, inputs[0], MAX_PAGES, MAX_BYTES) as (reader, count):
        pairs = tuple(_pairs(count, binding))
        writer = PdfWriter()
        writer.pdf_header = drawing_version(reader)
        for index, pair in enumerate(pairs):
            side = '正面' if index % 2 == 0 else '背面'
            ctx.tick(index, len(pairs), f'拼版第 {index // 2 + 1} 张纸的{side}')
            _add_side(ctx, writer, reader.pages, pair, (width, height), slots, limits)
        ctx.tick(len(pairs), len(pairs), '正在写入拼版 PDF')
        write_print_pdf(ctx, writer, output, len(pairs), MAX_BYTES, '拼版')

    summary = {'source_pages': count, 'blank_pages': 2 * len(pairs) - count,
               'sheet_count': len(pairs) // 2, 'output_sides': len(pairs),
               'paper': paper, 'binding': binding, 'margin_mm': margin_mm, 'gutter_mm': gutter_mm}
    ctx.result_details[output] = {'pdf_booklet': summary}
    results = [output]
    if truth(params['page_map']):
        report = ctx.path('booklet-page-map.json')
        rows = [{'output_page': i + 1, 'sheet': i // 2 + 1, 'side': 'front' if i % 2 == 0 else 'back',
                 'left': left, 'right': right} for i, (left, right) in enumerate(pairs)]
        with extended_path(report).open('x', encoding='utf-8') as dest:
            json.dump({'version': 1, **summary, 'sides': rows}, dest, ensure_ascii=False, indent=2)
        results.append(report)
    return results
