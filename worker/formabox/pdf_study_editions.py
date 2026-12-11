"""Study-copy tools. Split suggestions are review artifacts, not PDFs."""
import json
from math import isfinite

from pypdf import PdfWriter

from .core import integer, param, tool
from .pdfops import pages, reader, save


MAX_PAGES = 1000


def study_source(path):
    source = reader(path)
    count = len(source.pages)
    if not 1 <= count <= MAX_PAGES:
        raise ValueError(f'本工具仅处理 1–{MAX_PAGES} 页 PDF')
    return source, count


def copy_pages(ctx, source, selected, name):
    writer = PdfWriter()
    for index in selected:
        ctx.check()
        writer.add_page(source.pages[index])
    return save(writer, ctx, name)


@tool('pdf.study_editions', 'PDF', 'PDF 练习版与答案版',
      [param('answer_pages', '明确填写答案原页，如 3,5-6', '')],
      maximum=1, engines=['pypdf'],
      description='按明确填写的整页页码分出答案版，其余原页为练习版。不会识别页内答案、删除或修改原件。')
def study_editions(ctx, inputs, params):
    source, count = study_source(inputs[0])
    raw = str(params['answer_pages']).strip()
    if not raw or len(raw) > 4000:
        raise ValueError('请明确填写答案原页，不能留空')
    answers = pages(raw, count)
    if len(answers) != len(set(answers)):
        raise ValueError('答案页重复，请检查范围')
    selected = set(answers)
    practice = [i for i in range(count) if i not in selected]
    if not practice:
        raise ValueError('至少保留一页练习页')
    return [copy_pages(ctx, source, practice, 'practice.pdf'),
            copy_pages(ctx, source, sorted(answers), 'answers.pdf')]


def sheet_size(page):
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    unit = float(page.user_unit)
    width, height = width * unit, height * unit
    if not all(isfinite(v) and v > 0 for v in (width, height)):
        raise ValueError('源 PDF 页面尺寸无效')
    return sorted((width, height))  # portrait/landscape alone is not a paper-size change


def structural_blank(page):
    # No raster or text guessing: only a page with no paint operators,
    # annotations or form widgets is a blank candidate.
    if '/Annots' in page:
        return False
    content = page.get_contents()
    if content is None:
        return True
    if len(content.get_data()) > 256 * 1024:
        return False
    return all(op in (b'q', b'Q', b'cm') for _, op in content.operations)


def report(ctx, name, count, boundaries):
    starts = sorted({1, *(p['start_page'] for p in boundaries)})
    segments = [{'start': start, 'end': end - 1} for start, end in zip(starts, starts[1:] + [count + 1])]
    groups = '|'.join(str(s['start']) if s['start'] == s['end'] else f"{s['start']}-{s['end']}"
                      for s in segments) if len(segments) > 1 else ''
    path = ctx.path(name)
    path.write_text(json.dumps({'mode': 'preview_only', 'source_pages': count,
                                'boundaries': boundaries, 'ranges': segments,
                                'confirmed_groups': groups,
                                'next_step': '核对原件和范围后，手动将页码组粘贴到 PDF 按组拆分并确认运行。'},
                               ensure_ascii=False, indent=2), encoding='utf-8')
    return [path]


@tool('pdf.study_split_suggest', 'PDF', 'PDF 空白页与纸张变化拆分预览', [], maximum=1, engines=['pypdf'],
      description='只生成 JSON 建议。空白判断是结构判断，不识别扫描白纸。核对后可手动将页码组用于 PDF 按组拆分。')
def suggest_split(ctx, inputs, _params):
    source, count = study_source(inputs[0])
    boundaries = []
    previous_size = None
    previous_blank = False
    for index, page in enumerate(source.pages):
        ctx.check()
        size = sheet_size(page)
        blank = structural_blank(page)
        reasons = []
        if index and any(abs(a-b) > 2 for a, b in zip(previous_size, size)):
            reasons.append('paper_size_change')
        if index and previous_blank and not blank:
            reasons.append('after_structurally_blank_page')
        if reasons:
            boundaries.append({'start_page': index + 1, 'reasons': reasons, 'paper_pt': size})
        previous_size, previous_blank = size, blank
    return report(ctx, 'split-suggestions.json', count, boundaries)


@tool('pdf.study_outline_suggest', 'PDF', 'PDF 按书签层级拆分预览',
      [param('depth', '仅使用这一层书签（顶层 = 1）', '1', 'number')],
      maximum=1, engines=['pypdf'],
      description='只生成 JSON 预览，保留书签前置页。核对后可手动将页码组用于 PDF 按组拆分。')
def suggest_outline(ctx, inputs, params):
    source, count = study_source(inputs[0])
    depth = integer(params, 'depth', 1, 8)
    boundaries = []
    last_page = 0
    seen = 0
    end = object()
    try:
        outline = source.outline
        stack = [(iter(outline), 1)]
        while stack:
            iterator, level = stack[-1]
            item = next(iterator, end)
            if item is end:
                stack.pop()
                continue
            ctx.check()
            seen += 1
            if seen > 4000 or level > 32:
                raise ValueError('PDF 书签结构过深或过大')
            if isinstance(item, list):
                stack.append((iter(item), level + 1))
                continue
            if level != depth:
                continue
            page = source.get_destination_page_number(item)
            if not isinstance(page, int) or not 0 <= page < count:
                raise ValueError('所选层级存在无效书签页码')
            page += 1
            if page < last_page:
                raise ValueError('所选书签页码未按原页递增，不能可靠建议拆分')
            title = str(item.title).replace('\n', ' ')[:160]
            if page == last_page:
                boundaries[-1]['titles'].append(title)
            else:
                boundaries.append({'start_page': page, 'titles': [title]})
            last_page = page
    except (AttributeError, KeyError, TypeError, RecursionError, IndexError) as exc:
        raise ValueError('PDF 书签格式无效，不能可靠建议拆分') from exc
    if not boundaries:
        raise ValueError('选定层级没有有效书签')
    return report(ctx, 'outline-suggestions.json', count, boundaries)
