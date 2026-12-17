"""OOXML preview via a fixed set of internal package parts, never an office engine."""
import re

from .viewer_office import PreviewError
from .viewer_semantics import table_text

_SCHEMA = 'http://schemas.openxmlformats.org/'
_STRICT = 'http://purl.oclc.org/ooxml/'
_OFFICE = _SCHEMA + 'officeDocument/2006/relationships'
_REL = '{' + _SCHEMA + 'package/2006/relationships}'
_TYPES = '{' + _SCHEMA + 'package/2006/content-types}'
_MAIN = {
    '.docx': ('word/document.xml', 'wordprocessingml.document', 'document'),
    '.xlsx': ('xl/workbook.xml', 'spreadsheetml.sheet', 'workbook'),
    '.pptx': ('ppt/presentation.xml', 'presentationml.presentation', 'presentation'),
}
_TRUE = ('1', 'true', 'on')


def _namespace(root, family, tag):
    for ns in (_SCHEMA + family + '/2006/main', _STRICT + family + '/main'):
        if root.tag == '{' + ns + '}' + tag:
            return '{' + ns + '}'
    raise PreviewError('Office 文档部件类型不匹配')


def _targets(package, part, kind):
    relations = package.xml(part)
    if relations.tag != _REL + 'Relationships':
        raise PreviewError('无效的 Office 文档目录')
    result = {}
    for rel in relations.findall(_REL + 'Relationship'):
        if rel.get('Type') not in (_OFFICE + '/' + kind, _STRICT + 'officeDocument/relationships/' + kind):
            continue
        key = rel.get('Id')
        if not key or key in result or rel.get('TargetMode', 'Internal') != 'Internal':
            raise PreviewError('文档的工作表、幻灯片或正文引用无效')
        result[key] = rel.get('Target', '')
    return result


def _parts(package, root, ns, book, preview):
    folder, kind, index, parent, part = (
        ('xl', 'worksheet', 'sheets', 'workbook', 'sheet') if book else
        ('ppt', 'slide', 'sldIdLst', 'presentation', 'sldId'))
    targets = _targets(package, f'{folder}/_rels/{parent}.xml.rels', kind)
    ids = root.findall(f'{ns}{index}/{ns}{part}')
    seen = set()
    for number, node in enumerate(ids, 1):
        if preview.full():
            break
        if book and node.get('state', 'visible') != 'visible':
            preview.skipped = True
            continue
        key = node.get('{' + _OFFICE + '}id') or node.get('{' + _STRICT + 'officeDocument/relationships}id')
        if not key or key not in targets:
            raise PreviewError('缺少可读取的工作表或幻灯片引用')
        # Not a filesystem path. Only direct children of the conventional
        # package folder are read, even if a relationship contains a URI.
        target = targets[key].removeprefix('/' + folder + '/')
        if target in seen or not re.fullmatch(kind + r's/[A-Za-z0-9_-]+\.xml', target):
            raise PreviewError('不支持重复或非常规的工作表、幻灯片路径')
        seen.add(target)
        yield number, node, package.xml(folder + '/' + target)


def _word(element, ns):
    """Read one Word paragraph or cell; do not expand fields or embedded objects."""
    if element.tag in (ns + 'del', ns + 'moveFrom', ns + 'drawing', ns + 'pict',
                       ns + 'object', ns + 'sdtPr', ns + 'pPr', ns + 'rPr'):
        return
    if element.tag == ns + 'r':
        props = element.find(ns + 'rPr')
        if props is not None and any(p.tag in (ns + 'vanish', ns + 'webHidden')
                                     and p.get(ns + 'val', '1') in _TRUE for p in props):
            return
    if element.tag == ns + 't':
        yield element.text or ''
    elif element.tag in (ns + 'br', ns + 'cr', ns + 'tab'):
        yield '\t' if element.tag == ns + 'tab' else '\n'
    else:
        for child in element:
            yield from _word(child, ns)
        if element.tag == ns + 'p':
            yield '\n'


def _word_style_meta(package, ns):
    headings, parents = {}, {}
    if 'word/styles.xml' not in package.archive.NameToInfo:
        return headings, parents
    styles = package.xml('word/styles.xml')
    if styles.tag != ns + 'styles':
        return headings, parents
    for style in styles.findall(ns + 'style'):
        if style.get(ns + 'type') != 'paragraph' or not (key := style.get(ns + 'styleId')):
            continue
        outline = style.find(ns + 'pPr/' + ns + 'outlineLvl')
        parent = style.find(ns + 'basedOn')
        name = style.find(ns + 'name')
        if outline is not None:
            headings[key] = _level(outline.get(ns + 'val', ''))
        elif name is not None and (match := re.fullmatch(r'heading[ -]*([1-9])',
                                                        name.get(ns + 'val', ''), re.I)):
            headings[key] = int(match[1])
        if parent is not None:
            parents[key] = parent.get(ns + 'val')
    return headings, parents


def _level(value):
    return int(value) + 1 if value in '012345678' and len(value) == 1 else 0


def _word_role(paragraph, ns, style_meta):
    props = paragraph.find(ns + 'pPr')
    if props is None:
        return 'paragraph', None
    outline = props.find(ns + 'outlineLvl')
    heading = _level(outline.get(ns + 'val', '')) if outline is not None else 0
    style = props.find(ns + 'pStyle')
    if not heading and outline is None and style is not None:
        headings, parents = style_meta
        name = style.get(ns + 'val', '')
        if match := re.fullmatch(r'heading[ -]*([1-9])', name, re.I):
            heading = int(match[1])
        else:
            for _ in range(32):
                if not name or name in headings:
                    heading = headings.get(name, 0)
                    break
                name = parents.get(name)
    if heading:
        return 'heading', min(6, heading)
    number = props.find(ns + 'numPr')
    if number is not None:
        key = number.find(ns + 'numId')
        if key is None or key.get(ns + 'val') != '0':
            level = number.find(ns + 'ilvl')
            depth = _level(level.get(ns + 'val', '')) if level is not None else 1
            return 'listItem', max(1, min(6, depth))
    return 'paragraph', None


def _word_rows(table, ns):
    for row in table.findall(ns + 'tr'):
        props = row.find(ns + 'trPr')
        if props is not None and props.find(ns + 'del') is not None:
            continue
        cells = []
        for cell in row.findall(ns + 'tc'):
            if len(cells) > 32:
                break
            props = cell.find(ns + 'tcPr')
            if props is not None and props.find(ns + 'cellDel') is not None:
                cells.append('')
                continue
            # Text only; no row style evaluation or merge layout engine.
            cells.append(''.join(_word(cell, ns)).strip())
            span = props.find(ns + 'gridSpan') if props is not None else None
            amount = span.get(ns + 'val', '') if span is not None else ''
            if amount.isascii() and amount.isdigit() and len(amount) <= 2:
                cells.extend([''] * max(0, min(32, int(amount)) - 1))
        yield cells


def _word_blocks(container, ns, layout, styles):
    for child in container:
        if not layout.available:
            layout.limited = True
            break
        if child.tag == ns + 'p':
            kind, level = _word_role(child, ns, styles)
            text = ''.join(_word(child, ns)).strip()
            if kind == 'listItem' and text:
                text = '  ' * (level - 1) + '• ' + text
            layout.add(text, kind, level)
        elif child.tag == ns + 'tbl':
            table_text(_word_rows(child, ns), layout)
        elif child.tag in (ns + 'sdt', ns + 'sdtContent', ns + 'customXml', ns + 'ins',
                           ns + 'moveTo'):
            _word_blocks(child, ns, layout, styles)


def _slide_text(node, draw):
    if node.tag == draw + 't':
        yield node.text or ''
    else:
        for child in node:
            yield from _slide_text(child, draw)
        if node.tag in (draw + 'p', draw + 'br'):
            yield '\n'


def _slide_blocks(element, ns, draw, layout):
    if not layout.available:
        layout.limited = True
        return
    if element.tag in (ns + 'sp', ns + 'grpSp', ns + 'graphicFrame', ns + 'cxnSp'):
        for child in element:
            if child.tag.startswith(ns + 'nv'):
                props = child.find(ns + 'cNvPr')
                if props is not None and props.get('hidden') in _TRUE:
                    return
    if element.tag == ns + 'sp':
        placeholder = element.find(ns + 'nvSpPr/' + ns + 'nvPr/' + ns + 'ph')
        heading = placeholder is not None and placeholder.get('type') in ('title', 'ctrTitle')
        for line in element.findall(ns + 'txBody/' + draw + 'p'):
            props = line.find(draw + 'pPr')
            text = ''.join(_slide_text(line, draw))
            if heading:
                layout.add(text, 'heading', 1)
            elif props is not None and any(child.tag in (draw + 'buChar', draw + 'buAutoNum')
                                           for child in props):
                lvl = props.get('lvl', '0')
                level = min(6, _level(lvl) or 1)
                layout.add('  ' * (level - 1) + '• ' + text.strip(), 'listItem', level)
            else:
                layout.add(text)
    elif element.tag == draw + 'tbl':
        rows = ((''.join(_slide_text(cell, draw)).strip() for cell in row.findall(draw + 'tc'))
                for row in element.findall(draw + 'tr'))
        table_text(rows, layout)
    elif element.tag == draw + 'p':
        layout.add(''.join(_slide_text(element, draw)))
    else:
        for child in element:
            _slide_blocks(child, ns, draw, layout)


def _rich(item, ns):
    # Exclude phonetic annotations and formatting.
    pieces = []
    for child in item:
        if child.tag == ns + 't':
            pieces.append(child.text or '')
        elif child.tag == ns + 'r':
            pieces.extend(t.text or '' for t in child.findall(ns + 't'))
    return ''.join(pieces)


def _value(cell, ns, strings):
    formula = cell.find(ns + 'f')
    if formula is not None and formula.text:
        return '=' + formula.text[:8193]
    raw = cell.findtext(ns + 'v', '')
    kind = cell.get('t')
    if kind == 's':
        if not re.fullmatch('[0-9]{1,9}', raw):
            raise PreviewError('工作表共享字符串索引无效')
        return strings[int(raw)]
    if kind == 'inlineStr':
        inline = cell.find(ns + 'is')
        return '' if inline is None else _rich(inline, ns)
    if kind == 'b':
        return {'0': 'FALSE', '1': 'TRUE'}.get(raw, raw)
    return raw or ('[公式无缓存]' if formula is not None else '')


def _cells(sheet, ns, strings, preview):
    if sheet.tag != ns + 'worksheet':
        raise PreviewError('工作表格式不匹配')
    hidden = set()
    for col in sheet.findall(ns + 'cols/' + ns + 'col'):
        if col.get('hidden') in _TRUE:
            preview.skipped = True
            hidden.update(range(max(1, int(col.get('min', '1'))), min(100, int(col.get('max', '100'))) + 1))
    rownum = 0
    for row in sheet.findall(ns + 'sheetData/' + ns + 'row'):
        nextnum = int(row.get('r', rownum + 1))
        if nextnum <= rownum:
            raise PreviewError('工作表行号顺序无效')
        rownum = nextnum
        if row.get('hidden') in _TRUE:
            preview.skipped = True
            continue
        colnum = 0
        for cell in row.findall(ns + 'c'):
            if 'r' not in cell.attrib:
                colnum += 1
            else:
                ref = re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})', cell.get('r'))
                if not ref or int(ref[2]) != rownum:
                    raise PreviewError('工作表的单元格地址无效')
                col = 0
                for digit in ref[1]:
                    col = col * 26 + ord(digit) - 64
                if col <= colnum:
                    raise PreviewError('工作表列号顺序无效')
                colnum = col
            if colnum not in hidden:
                yield rownum, colnum, _value(cell, ns, strings)


def extract(package, suffix, preview):
    path, mime, tag = _MAIN[suffix]
    types = package.xml('[Content_Types].xml')
    main = [n.get('ContentType') for n in types.findall(_TYPES + 'Override') if n.get('PartName') == '/' + path]
    if (types.tag != _TYPES + 'Types' or main != ['application/vnd.openxmlformats-officedocument.' + mime + '.main+xml']
            or list(_targets(package, '_rels/.rels', 'officeDocument').values()) not in ([path], ['/' + path])):
        raise PreviewError('文档类型与扩展名不符，或不支持含宏的 Office 格式')
    root = package.xml(path)
    ns = _namespace(root, mime.split('.')[0], tag)
    if suffix == '.docx':
        body = root.find(ns + 'body')
        if body is None:
            raise PreviewError('缺少 Word 文档正文')
        layout = preview.layout()
        _word_blocks(body, ns, layout, _word_style_meta(package, ns))
        preview.add('Word 正文', layout)
    elif suffix == '.xlsx':
        strings = []
        if 'xl/sharedStrings.xml' in package.archive.NameToInfo:
            values = package.xml('xl/sharedStrings.xml')
            if values.tag != ns + 'sst':
                raise PreviewError('工作簿共享字符串格式无效')
            strings = [_rich(item, ns) for item in values.findall(ns + 'si')]
        for position, node, sheet in _parts(package, root, ns, True, preview):
            preview.sheet(node.get('name') or f'工作表 {position}', _cells(sheet, ns, strings, preview))
    else:
        draw = '{' + (_STRICT + 'drawingml/main}' if _STRICT in ns else _SCHEMA + 'drawingml/2006/main}')
        for position, _, slide in _parts(package, root, ns, False, preview):
            if slide.tag != ns + 'sld':
                raise PreviewError('幻灯片类型不匹配')
            if slide.get('show') in ('false', '0', 'off'):
                preview.skipped = True
                continue
            layout = preview.layout()
            _slide_blocks(slide, ns, draw, layout)
            preview.add(f'幻灯片 {position}', layout)
