"""OpenDocument plain-text, slide and grid projection without executing fields."""
import re

from .viewer_office import PreviewError
from .viewer_semantics import table_text

_PREFIX = '{urn:oasis:names:tc:opendocument:xmlns:'
_O, _T, _B, _D, _P, _S, _M = (
    _PREFIX + family + ':1.0}' for family in ('office', 'text', 'table', 'drawing',
                                             'presentation', 'style', 'manifest'))
_KINDS = {'.odt': 'text', '.ods': 'spreadsheet', '.odp': 'presentation'}


def _repeat(value):
    if not re.fullmatch('[1-9][0-9]{0,9}', value):
        raise PreviewError('OpenDocument 的重复次数无效')
    return int(value)


def _text(node, preview, inline=False):
    if node.tag in (_O + 'annotation', _O + 'binary-data', _P + 'notes', _T + 'tracked-changes',
                    _T + 'hidden-text', _T + 'hidden-paragraph', _O + 'scripts'):
        return
    block = node.tag in (_T + 'p', _T + 'h')
    if node.tag == _T + 's':
        count = _repeat(node.get(_T + 'c', '1'))
        preview.limited |= count > 256
        yield ' ' * min(256, count)
    elif node.tag in (_T + 'tab', _T + 'line-break'):
        yield '\t' if node.tag == _T + 'tab' else '\n'
    elif (inline or block) and node.text:
        yield node.text
    for child in node:
        yield from _text(child, preview, inline or block)
        if (inline or block) and child.tail:
            yield child.tail
    if block:
        yield '\n'


def _items(parent, name):
    # Stop at actual rows/columns; a nested table isn't a second sheet grid.
    for child in parent:
        if child.tag == _B + 'table-' + name:
            yield child
        elif child.tag in (_B + 'table-' + name + 's', _B + 'table-header-' + name + 's',
                           _B + 'table-' + name + '-group'):
            yield from _items(child, name)


def _value(cell, preview):
    formula = cell.get(_B + 'formula')
    if formula:
        return formula.removeprefix('of:')[:8193]
    pieces = []
    remaining = 8193
    for text in _text(cell, preview):
        pieces.append(text[:remaining])
        remaining -= len(pieces[-1])
        if not remaining:
            preview.limited = True
            break
    value = ''.join(pieces).rstrip('\n')
    if value:
        return value
    for attr in ('string-value', 'date-value', 'time-value', 'boolean-value', 'value'):
        if _O + attr in cell.attrib:
            return cell.get(_O + attr)
    return ''


def _cells(table, preview):
    hidden = set()
    column = 1
    for definition in _items(table, 'column'):
        count = _repeat(definition.get(_B + 'number-columns-repeated', '1'))
        if definition.get(_B + 'visibility', 'visible') != 'visible':
            preview.skipped = True
            hidden.update(range(column, min(column + count, 101)))
        column += count
    row_number = 1
    for row in _items(table, 'row'):
        copies = _repeat(row.get(_B + 'number-rows-repeated', '1'))
        start = row_number
        row_number += copies
        if row.get(_B + 'visibility', 'visible') != 'visible':
            preview.skipped = True
            continue
        if start > 5000:
            preview.limited = True
            break
        values = []
        c = 1
        for cell in row:
            if cell.tag not in (_B + 'table-cell', _B + 'covered-table-cell'):
                continue
            count = _repeat(cell.get(_B + 'number-columns-repeated', '1'))
            if cell.tag == _B + 'table-cell' and (value := _value(cell, preview)):
                preview.limited |= c + count > 101
                for column in range(c, min(c + count, 101)):
                    if column not in hidden:
                        values.append((column, value))
            c += count
        if values:
            preview.limited |= row_number > 5001
            for number in range(start, min(5001, row_number)):
                for column, value in values:
                    yield number, column, value


def _document_rows(table, preview):
    """Bound document/slide tables more tightly than a spreadsheet."""
    last, row = 1, []
    for r, c, value in _cells(table, preview):
        if c > 32 or r > 150:
            preview.limited = True
            if r > 150:
                break
            continue
        if r != last:
            yield row
            for _ in range(r - last - 1):
                yield []
            row = []
            last = r
        row.extend([''] * (c - len(row) - 1))
        row.append(value)
    if row:
        yield row


def _odf_blocks(container, preview, layout, level=1, role=None):
    skip = (_O + 'annotation', _P + 'notes', _T + 'tracked-changes', _T + 'hidden-paragraph',
            _T + 'hidden-text', _O + 'binary-data', _O + 'scripts', _D + 'image')
    for child in container:
        if not layout.available:
            layout.limited = True
            break
        tag = child.tag
        if tag in skip:
            continue
        if tag in (_T + 'p', _T + 'h'):
            text = ''.join(_text(child, preview))
            if tag == _T + 'h' or role == 'heading':
                num = child.get(_T + 'outline-level', '1')
                heading = min(6, int(num)) if re.fullmatch('[1-9][0-9]?', num) else 1
                layout.add(text, 'heading', heading)
            elif role == 'listItem' and text.strip():
                layout.add('  ' * (level - 1) + '• ' + text.strip(), role, level)
                role = None  # subsequent paragraphs belong to the same item
            else:
                layout.add(text, role or 'paragraph')
        elif tag == _T + 'list':
            for item in child.findall(_T + 'list-item'):
                if not layout.available:
                    layout.limited = True
                    break
                _odf_blocks(item, preview, layout, min(6, level + (1 if role == 'listItem' else 0)),
                            'listItem')
        elif tag == _B + 'table':
            table_text(_document_rows(child, preview), layout)
        else:
            frame_role = 'heading' if child.get(_P + 'class') in ('title', 'subtitle') else role
            _odf_blocks(child, preview, layout, level, frame_role)


def extract(package, suffix, preview):
    kind = _KINDS[suffix]
    mime = 'application/vnd.oasis.opendocument.' + kind
    entry = package.archive.getinfo('mimetype')
    manifest = package.xml('META-INF/manifest.xml')
    root_types = [part.get(_M + 'media-type') for part in manifest.findall(_M + 'file-entry')
                  if part.get(_M + 'full-path') == '/']
    if (entry.file_size != len(mime) or package.archive.read(entry) != mime.encode('ascii')
            or manifest.tag != _M + 'manifest' or root_types != [mime]):
        raise PreviewError('OpenDocument 文档类型与扩展名不符')
    if manifest.find('.//' + _M + 'encryption-data') is not None:
        raise PreviewError('不支持预览加密的 OpenDocument 文档')
    contents = package.xml('content.xml')
    body = contents.find(_O + 'body/' + _O + kind)
    if contents.tag != _O + 'document-content' or body is None:
        raise PreviewError('缺少 OpenDocument 文档正文')
    if suffix == '.odt':
        layout = preview.layout()
        _odf_blocks(body, preview, layout)
        preview.add('文档正文', layout)
    elif suffix == '.odp':
        for index, page in enumerate(body.findall(_D + 'page'), 1):
            if preview.full():
                break
            if page.get(_P + 'visibility') == 'hidden':
                preview.skipped = True
                continue
            layout = preview.layout()
            _odf_blocks(page, preview, layout)
            preview.add(f'幻灯片 {index}', layout)
    else:
        hidden_styles = {style.get(_S + 'name') for style in contents.findall(_O + 'automatic-styles/' + _S + 'style')
                         if style.find(_S + 'table-properties[@' + _B + 'display="false"]') is not None}
        for position, sheet in enumerate(body.findall(_B + 'table'), 1):
            if preview.full():
                break
            if sheet.get(_B + 'display') == 'false' or sheet.get(_B + 'style-name') in hidden_styles:
                preview.skipped = True
                continue
            preview.sheet(sheet.get(_B + 'name') or f'工作表 {position}', _cells(sheet, preview))
