"""Read selected OOXML body text only. Never follow file or network references."""
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile

from .delivery_verify import BoundedZipReader
from .file_snapshot import read_stable_file

BASE = 'http://schemas.openxmlformats.org/'
W = '{' + BASE + 'wordprocessingml/2006/main}'
P = '{' + BASE + 'presentationml/2006/main}'
A = '{' + BASE + 'drawingml/2006/main}'
X = '{' + BASE + 'spreadsheetml/2006/main}'
RID = '{' + BASE + 'officeDocument/2006/relationships}id'
REL = '{' + BASE + 'package/2006/relationships}Relationship'
MAX_FILE = 32 * 1024**2
COUNTERS = ('hidden', 'revisions', 'formulas', 'attachments', 'notes', 'sections')
REJECT = '文档结构不受支持、已损坏或超出安全上限，请另存标准 Office 文件再试'


def active(value):
    return value not in ('false', 'off', '0')


def hidden_properties(props):
    return props is not None and any(p.tag in (W+'vanish', W+'webHidden', W+'specVanish')
                                     and active(p.get(W+'val')) for p in props)


class WordVisibility:
    """Conservatively omit hidden runs. An explicit show cannot unhide a hidden base."""
    def __init__(self, reader):
        self.styles = {}
        self.defaults = {}
        self.cache = {}
        self.hidden_default = False
        if 'word/styles.xml' not in reader.archive.namelist():
            return
        root = reader.xml('word/styles.xml', W+'styles')
        self.hidden_default = any(hidden_properties(props) for props in root.findall(
            f'{W}docDefaults/{W}rPrDefault/{W}rPr'))
        for style in root.findall(W+'style'):
            key = style.attrib[W+'styleId']
            if not key or key in self.styles:
                raise ValueError(REJECT)
            parent = style.find(W+'basedOn')
            hidden = any(hidden_properties(props) for props in style.findall(W+'rPr'))
            self.styles[key] = (parent.attrib[W+'val'] if parent is not None else None, hidden)
            if active(style.get(W+'default', '0')):
                kind = style.get(W+'type', 'paragraph')
                if kind in self.defaults:
                    raise ValueError(REJECT)
                self.defaults[kind] = key

    def inherited(self, key):
        chain = set()
        while key in self.styles and key not in self.cache:
            if key in chain or len(chain) >= 64:
                raise ValueError(REJECT)
            chain.add(key)
            parent, hidden = self.styles[key]
            if hidden:
                self.cache[key] = True
                break
            key = parent
        result = self.cache.get(key, False)
        for item in chain:
            self.cache[item] = result
        return result

    def hidden(self, node, kind):
        prop, name = {'paragraph': ('pPr', 'pStyle'), 'character': ('rPr', 'rStyle'),
                      'table': ('tblPr', 'tblStyle')}[kind]
        if self.hidden_default:
            return True
        refs = []
        for props in node.findall(W+prop):
            if hidden_properties(props) or any(hidden_properties(r) for r in props.findall(W+'rPr')):
                return True
            refs.extend(ref.attrib[W+'val'] for ref in props.findall(W+name))
        return any(self.inherited(ref) for ref in refs or [self.defaults.get(kind)])


class BodyReader:
    def __init__(self, ctx, archive):
        self.ctx = ctx
        self.archive = archive
        self.stats = dict.fromkeys(COUNTERS, 0)
        self.blocks = []
        self.nodes = 0
        self.chars = 0
        self.read_parts = set()
        self.removed_ranges = set()
        self.removed_runs = set()
        items = archive.infolist()
        if len(items) > 4000 or sum(i.file_size for i in items) > 96 * 1024**2:
            raise ValueError(REJECT)
        names = set()
        for item in items:
            name = item.filename.casefold()
            if (item.orig_filename != item.filename or name in names or name.startswith('/')
                    or '\\' in name or '..' in name.split('/') or item.flag_bits & 1):
                raise ValueError(REJECT)
            names.add(name)
            if '/embeddings/' in name and not item.is_dir():
                self.stats['attachments'] += 1
            if re.fullmatch(r'ppt/notesslides/notesslide\d+\.xml', name):
                self.stats['notes'] += 1

    def removed(self, node):
        for prefix in (W+'moveFromRange', W+'customXmlDelRange', W+'customXmlMoveFromRange'):
            if node.tag == prefix+'Start':
                key = (prefix, node.attrib[W+'id'])
                if key in self.removed_ranges:
                    raise ValueError(REJECT)
                self.removed_ranges.add(key)
                self.stats['revisions'] += 1
                return True
            if node.tag == prefix+'End':
                self.removed_ranges.remove((prefix, node.attrib[W+'id']))
                return True
        return False

    def xml(self, name, expected):
        self.ctx.check()
        if name in self.read_parts or self.archive.getinfo(name).file_size > 16 * 1024**2:
            raise ValueError(REJECT)
        self.read_parts.add(name)
        data = self.archive.read(name)
        if b'\0' in data or b'<!DOCTYPE' in data or b'<!ENTITY' in data:
            raise ValueError(REJECT)
        # Only UTF-8. Limit tree construction before a large part is fully parsed.
        data.decode('utf-8')
        parser = ET.XMLPullParser(events=('start', 'end'))
        depth = 0
        root = None
        for offset in range(0, len(data), 32768):
            self.ctx.check()
            parser.feed(data[offset:offset + 32768])
            for event, element in parser.read_events():
                if event == 'end':
                    depth -= 1
                    continue
                if root is None:
                    root = element
                depth += 1
                self.nodes += 1
                if depth > 96 or self.nodes > 400000:
                    raise ValueError(REJECT)
        parser.close()
        if root is None or root.tag != expected:
            raise ValueError(REJECT)
        return root

    def emit(self, text):
        text = ''.join(c if c.isprintable() else ' ' for c in text).strip()
        if text:
            self.chars += len(text)
            if self.chars > 1_000_000 or len(self.blocks) >= 100_000:
                raise ValueError(REJECT)
            self.blocks.append(text)

    def parts(self, slides):
        base, filename, ns, group, item, pattern = (
            ('ppt', 'presentation', P, 'sldIdLst', 'sldId', r'slides/slide\d+\.xml')
            if slides else ('xl', 'workbook', X, 'sheets', 'sheet', r'worksheets/sheet\d+\.xml'))
        doc = self.xml(f'{base}/{filename}.xml', ns + filename)
        rels = self.xml(f'{base}/_rels/{filename}.xml.rels', REL + 's')
        targets = {}
        for rel in rels.findall(REL):
            key = rel.attrib['Id']
            if key in targets:
                raise ValueError(REJECT)
            targets[key] = rel
        for entry in doc.findall(f'{ns}{group}/{ns}{item}'):
            if entry.get('state', 'visible') != 'visible':
                self.stats['hidden'] += 1
                continue
            rel = targets[entry.attrib[RID]]
            target = rel.attrib['Target'].removeprefix('/' + base + '/')
            if rel.get('TargetMode', 'Internal') != 'Internal' or not re.fullmatch(pattern, target):
                raise ValueError(REJECT)
            yield self.xml(base + '/' + target, ns + ('sld' if slides else 'worksheet'))

    def word(self, node):
        if node is None:
            raise ValueError(REJECT)
        if node.tag in (W+'del', W+'moveFrom'):
            self.stats['revisions'] += 1
        elif node.tag == W+'tbl' and self.visibility.hidden(node, 'table'):
            self.stats['hidden'] += 1
        elif node.tag == W+'p':
            if self.visibility.hidden(node, 'paragraph'):
                self.stats['hidden'] += 1
                return
            chunks = []
            def collect(element):
                if element.tag in (W+'del', W+'moveFrom'):
                    self.stats['revisions'] += 1
                elif element.tag == W+'r':
                    if element in self.removed_runs:
                        return
                    if self.visibility.hidden(element, 'character'):
                        self.stats['hidden'] += 1
                        return
                    chunks.extend(t.text or '' for t in element.findall(W+'t'))
                elif element.tag in (W+'p', W+'ins', W+'moveTo', W+'hyperlink', W+'sdt', W+'sdtContent'):
                    for child in element:
                        collect(child)
            collect(node)
            self.emit(''.join(chunks))
        elif node.tag in (W+'body', W+'tbl', W+'tr', W+'tc', W+'sdt', W+'sdtContent', W+'ins', W+'moveTo'):
            for child in node:
                self.word(child)

    def shapes(self, node):
        if node is None:
            raise ValueError(REJECT)
        for shape in node:
            if shape.tag not in (P+'sp', P+'grpSp', P+'graphicFrame'):
                continue
            props = shape.find('*/' + P+'cNvPr')
            if props is not None and active(props.get('hidden', '0')):
                self.stats['hidden'] += 1
                continue
            if shape.tag == P+'grpSp':
                self.shapes(shape)
                continue
            # Only visible text frames and table cells, never extension payloads,
            # embedded objects or alternative rendering branches.
            paragraphs = (shape.findall(P+'txBody/'+A+'p') if shape.tag == P+'sp' else
                          shape.findall(f'{A}graphic/{A}graphicData/{A}tbl/{A}tr/{A}tc/{A}txBody/{A}p'))
            for para in paragraphs:
                self.emit(''.join(t.text or '' for t in para.findall(A+'r/'+A+'t')))

    def workbook(self):
        def string(item):
            return ''.join((node.text or '') if node.tag == X+'t' else node.findtext(X+'t', '')
                           for node in item if node.tag in (X+'r', X+'t'))
        strings = []
        invisible = set()
        if 'xl/styles.xml' in self.archive.namelist():
            styles = self.xml('xl/styles.xml', X+'styleSheet')
            hidden_formats = {int(fmt.attrib['numFmtId']) for fmt in styles.findall(X+'numFmts/'+X+'numFmt')
                              if re.sub(r'\s|\[[^\]]*\]', '', fmt.attrib['formatCode']) == ';;;'}
            bases = {i for i, style in enumerate(styles.findall(X+'cellStyleXfs/'+X+'xf'))
                     if int(style.get('numFmtId', '0')) in hidden_formats}
            invisible = {i for i, style in enumerate(styles.findall(X+'cellXfs/'+X+'xf'))
                         if int(style.get('numFmtId', '0')) in hidden_formats
                         or int(style.get('xfId', '-1')) in bases}
        if 'xl/sharedStrings.xml' in self.archive.namelist():
            strings = [string(i) for i in self.xml('xl/sharedStrings.xml', X+'sst').findall(X+'si')]
        for sheet in self.parts(False):
            self.stats['sections'] += 1
            # Difference array avoids repeatedly expanding large overlapping ranges.
            cols = [0] * 16386
            defaults = sheet.find(X+'sheetFormatPr')
            zero = '0' if defaults is None else defaults.get('zeroHeight', '0')
            for col in sheet.findall(X+'cols/'+X+'col'):
                if (active(col.get('hidden', '0')) or float(col.get('width', '1')) == 0
                        or int(col.get('style', '-1')) in invisible):
                    lo, hi = int(col.attrib['min']), int(col.attrib['max'])
                    if not 1 <= lo <= hi <= 16384:
                        raise ValueError(REJECT)
                    cols[lo] += 1
                    cols[hi+1] -= 1
            for i in range(1, len(cols)):
                cols[i] += cols[i-1]
            for row in sheet.findall(X+'sheetData/'+X+'row'):
                if (active(row.get('hidden', zero)) or float(row.get('ht', '1')) == 0
                        or int(row.get('s', '-1')) in invisible):
                    self.stats['hidden'] += 1
                    continue
                for cell in row.findall(X+'c'):
                    match = re.fullmatch(r'([A-Z]{1,3})[1-9][0-9]*', cell.attrib['r'])
                    if not match:
                        raise ValueError(REJECT)
                    col = 0
                    for char in match[1]:
                        col = col * 26 + ord(char) - 64
                    if col > 16384:
                        raise ValueError(REJECT)
                    if cols[col] or int(cell.get('s', '0')) in invisible:
                        self.stats['hidden'] += 1
                    elif cell.find(X+'f') is not None:
                        self.stats['formulas'] += 1
                    elif cell.get('t') == 'inlineStr':
                        item = cell.find(X+'is')
                        if item is not None:
                            self.emit(string(item))
                    elif cell.get('t') == 's':
                        index = int(cell.findtext(X+'v', '-1'))
                        if index < 0:
                            raise ValueError(REJECT)
                        self.emit(strings[index])
                    elif cell.get('t', 'n') in ('n', 'str', 'd', 'b'):
                        self.emit(cell.findtext(X+'v', ''))


ALIGNMENTS = ('left', 'right', 'center', 'both', 'start', 'end')


def valid_layout(layout, count):
    if not isinstance(layout, list) or len(layout) != 2 or not 1 <= count <= 4096:
        return False
    page, paragraphs = layout
    if (not isinstance(page, list) or len(page) != 6
            or not all(type(n) is int and 0 <= n <= 31680 for n in page)
            or page[0] <= page[2] + page[3] or page[1] <= page[4] + page[5]
            or not isinstance(paragraphs, list) or len(paragraphs) != count):
        return False
    return all(isinstance(p, list) and len(p) == 4 and p[0] in ALIGNMENTS and type(p[1]) is bool
               and all(type(n) is int and 0 <= n <= 31680 for n in p[2:]) for p in paragraphs)


def simple_layout(body, count):
    # Bounded scalar hints only. Never pass XML, styles, properties, links,
    # identifiers or objects from the source to the document writer.
    if (not 1 <= count <= 4096 or len(body.findall(W+'p')) != count
            or len(body.findall(W+'sectPr')) > 1
            or any(node.tag not in (W+'p', W+'sectPr') for node in body)):
        return None
    def number(node, key, default):
        if node is None:
            return default
        raw = node.get(W+key)
        if raw is None:
            return default
        return int(raw) if re.fullmatch('[0-9]{1,5}', raw) else -1

    size = body.find(W+'sectPr/'+W+'pgSz')
    margins = body.find(W+'sectPr/'+W+'pgMar')
    page = [number(size, 'w', 12240), number(size, 'h', 15840)]
    page.extend(number(margins, key, 1440) for key in ('left', 'right', 'top', 'bottom'))
    paragraphs = []
    for para in body.findall(W+'p'):
        if (any(child.tag not in (W+'pPr', W+'r') for child in para)
                or any(child.tag not in (W+'rPr', W+'t') for run in para.findall(W+'r') for child in run)
                or para.find(W+'pPr/'+W+'sectPr') is not None or para.find(W+'pPr/'+W+'numPr') is not None):
            return None
        align = para.find(W+'pPr/'+W+'jc')
        page_break = para.find(W+'pPr/'+W+'pageBreakBefore')
        space = para.find(W+'pPr/'+W+'spacing')
        paragraphs.append(['left' if align is None else align.get(W+'val'),
                           page_break is not None and active(page_break.get(W+'val')),
                           number(space, 'before', 0), number(space, 'after', 0)])
    layout = [page, paragraphs]
    return layout if valid_layout(layout, count) else None


def extract(ctx, path, *, staged=False, include_layout=False):
    layout = None
    try:
        # The private process has no access to the user's parent directories.
        # Its one fixed, read-only input still gets link and handle checks.
        if staged and path != type(path)('document' + path.suffix):
            raise ValueError(REJECT)
        validate = (lambda _: None) if staged else None
        with read_stable_file(path, '文档读取期间已变化', validate=validate) as (stream, size):
            if size > MAX_FILE:
                raise ValueError(REJECT)
            with ZipFile(BoundedZipReader(stream)) as archive:
                reader = BodyReader(ctx, archive)
                if path.suffix.lower() == '.docx':
                    reader.stats['sections'] = 1
                    reader.visibility = WordVisibility(reader)
                    body = reader.xml('word/document.xml', W+'document').find(W+'body')
                    if body is None:
                        raise ValueError(REJECT)
                    # Delimiters can live inside an otherwise skipped paragraph.
                    for node in body.iter():
                        if not reader.removed(node) and reader.removed_ranges and node.tag == W+'r':
                            reader.removed_runs.add(node)
                    if reader.removed_ranges:
                        raise ValueError(REJECT)
                    reader.word(body)
                    if staged or include_layout:
                        layout = simple_layout(body, len(reader.blocks))
                elif path.suffix.lower() == '.xlsx':
                    reader.workbook()
                elif path.suffix.lower() == '.pptx':
                    for slide in reader.parts(True):
                        if active(slide.get('show', '1')):
                            reader.stats['sections'] += 1
                            reader.shapes(slide.find(P+'cSld/'+P+'spTree'))
                        else:
                            reader.stats['hidden'] += 1
                else:
                    raise ValueError(REJECT)
        if staged or include_layout:
            return reader.stats, reader.blocks, layout
        return reader.stats, reader.blocks
    except (BadZipFile, ET.ParseError, KeyError, IndexError, TypeError, ValueError,
            EOFError, NotImplementedError, LookupError, OverflowError):
        raise ValueError(REJECT) from None
