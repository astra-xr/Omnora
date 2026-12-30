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


class BodyReader:
    def __init__(self, ctx, archive):
        self.ctx = ctx
        self.archive = archive
        self.stats = dict.fromkeys(COUNTERS, 0)
        self.blocks = []
        self.nodes = 0
        self.chars = 0
        self.read_parts = set()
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
        elif node.tag == W+'p':
            chunks = []
            def collect(element):
                if element.tag in (W+'del', W+'moveFrom'):
                    self.stats['revisions'] += 1
                elif element.tag == W+'r':
                    props = element.find(W+'rPr')
                    if props is not None and any(p.tag in (W+'vanish', W+'webHidden', W+'specVanish')
                                                 and active(p.get(W+'val')) for p in props):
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
            for para in shape.iter(A+'p'):
                self.emit(''.join(t.text or '' for t in para.findall(A+'r/'+A+'t')))

    def workbook(self):
        def string(item):
            return ''.join((node.text or '') if node.tag == X+'t' else node.findtext(X+'t', '')
                           for node in item if node.tag in (X+'r', X+'t'))
        strings = []
        if 'xl/sharedStrings.xml' in self.archive.namelist():
            strings = [string(i) for i in self.xml('xl/sharedStrings.xml', X+'sst').findall(X+'si')]
        for sheet in self.parts(False):
            self.stats['sections'] += 1
            # Difference array avoids repeatedly expanding large overlapping ranges.
            cols = [0] * 16386
            for col in sheet.findall(X+'cols/'+X+'col'):
                if active(col.get('hidden', '0')) or float(col.get('width', '1')) == 0:
                    lo, hi = int(col.attrib['min']), int(col.attrib['max'])
                    if not 1 <= lo <= hi <= 16384:
                        raise ValueError(REJECT)
                    cols[lo] += 1
                    cols[hi+1] -= 1
            for i in range(1, len(cols)):
                cols[i] += cols[i-1]
            for row in sheet.findall(X+'sheetData/'+X+'row'):
                if active(row.get('hidden', '0')) or float(row.get('ht', '1')) == 0:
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
                    if cols[col]:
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


def extract(ctx, path, *, staged=False):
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
                    reader.word(reader.xml('word/document.xml', W+'document').find(W+'body'))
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
        return reader.stats, reader.blocks
    except (BadZipFile, ET.ParseError, KeyError, IndexError, TypeError, ValueError,
            EOFError, NotImplementedError, LookupError, OverflowError):
        raise ValueError(REJECT) from None
