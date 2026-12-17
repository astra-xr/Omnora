"""Local, read-only Office previews. Never start Office or extract ZIP paths."""
from pathlib import Path
import stat
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZIP_STORED, ZIP_DEFLATED, ZipFile
from zlib import error as DeflateError

from .delivery_verify import BoundedZipReader
from .file_snapshot import read_stable_file
from .viewer_semantics import Layout, MAX_TOTAL_CHARS, one_line

OFFICE_EXTENSIONS = ('.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp')
_MIB = 1024 ** 2
_MAX_XML = 32 * _MIB
_MAX_SECTIONS = 100
_MAX_CELLS = 30_000


class PreviewError(ValueError):
    """Safe message to display. No member names, paths or parser diagnostics."""


class _Builder(ET.TreeBuilder):
    def __init__(self, package):
        super().__init__()
        self.package = package
        self.depth = 0

    def start_ns(self, prefix, uri):
        if len(uri) > 512:
            raise PreviewError('文档 XML 命名空间过长')

    def start(self, tag, attrs):
        self.package.nodes += 1
        self.depth += 1
        if self.depth > 96 or self.package.nodes > 400_000 or len(attrs) > 256:
            raise PreviewError('Office 文档层次或节点过多，请拆分后查看')
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)

    def doctype(self, *args):
        raise PreviewError('不读取含 DTD 的 Office 文档')


class _Package:
    def __init__(self, archive):
        self.archive = archive
        self.remaining = _MAX_XML
        self.nodes = 0
        entries = archive.infolist()
        if len(entries) > 4096 or sum(i.file_size for i in entries) > 256 * _MIB:
            raise PreviewError('文档包超过 4096 个部件或展开后超过 256 MiB')
        seen = set()
        for entry in entries:
            name = entry.filename
            key = name.rstrip('/').casefold()
            if (name != entry.orig_filename or len(name) > 1024 or '\\' in name or ':' in name
                    or any(part in ('', '.', '..') for part in key.split('/')) or key in seen
                    or stat.S_IFMT(entry.external_attr >> 16) not in
                    (0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG)
                    or (entry.create_system == 0 and entry.external_attr & 0x400)
                    or (entry.is_dir() and entry.file_size)
                    or entry.flag_bits & 1 or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                raise PreviewError('文档包包含重复、加密或不支持的部件')
            seen.add(key)

    def _content(self, name, limit):
        info = self.archive.getinfo(name)
        if info.file_size > min(self.remaining, limit):
            raise PreviewError('预览所需的文档内容超过大小上限，请拆分后查看')
        self.remaining -= info.file_size
        with self.archive.open(info) as stream:
            count = 0
            while block := stream.read(128 * 1024):
                count += len(block)
                yield block
            if count != info.file_size:
                raise PreviewError('文档部件不完整')

    def content(self, name, limit):
        return b''.join(self._content(name, limit))

    def xml(self, name):
        parser = ET.XMLParser(target=_Builder(self))
        for block in self._content(name, _MAX_XML):
            parser.feed(block)
        return parser.close()


def _read_xml(content):
    class Budget:
        nodes = 0

    parser = ET.XMLParser(target=_Builder(Budget()))
    for start in range(0, len(content), 128 * 1024):
        parser.feed(content[start:start + 128 * 1024])
    return parser.close()


class _Preview:
    def __init__(self, table):
        self.kind = 'table' if table else 'text'
        self.sections = []
        self.characters = MAX_TOTAL_CHARS
        self.cells = _MAX_CELLS
        self.outlines = 600
        self.blocks = 2400
        self.limited = self.skipped = False

    def full(self):
        if len(self.sections) >= _MAX_SECTIONS or not self.characters or not self.cells:
            self.limited = True
            return True
        return False

    def layout(self):
        return Layout(self.characters)

    def add(self, title, layout):
        fields = layout.fields()
        fields['outline'] = fields['outline'][:self.outlines]
        fields['blocks'] = fields['blocks'][:self.blocks]
        self.outlines -= len(fields['outline'])
        self.blocks -= len(fields['blocks'])
        self.characters -= len(fields['text'])
        self.limited |= layout.limited
        self.sections.append(dict(title=one_line(title) or f'第 {len(self.sections) + 1} 节',
                                  **fields))

    def sheet(self, title, cells):
        # Preserve gaps without allocating according to untrusted dimensions.
        rows = []
        width = 0
        for r, c, value in cells:
            if not value:
                continue
            if r > 5000 or c > 100 or max(width, c) * max(len(rows), r) > self.cells:
                self.limited = True
                continue
            if r < 1 or c < 1:
                raise PreviewError('单元格坐标无效')
            if not self.characters:
                self.limited = True
                break
            width = max(width, c)
            while len(rows) < r:
                rows.append([])
            row = rows[r - 1]
            row.extend([''] * (c - len(row)))
            clipped = value[:min(8192, self.characters)]
            self.limited |= len(value) > len(clipped)
            self.characters -= len(clipped)
            row[c - 1] = clipped
        for row in rows:
            row.extend([''] * (width - len(row)))
        self.cells -= width * len(rows)
        self.limited |= len(title) > 200
        self.sections.append(dict(title=one_line(title) or f'工作表 {len(self.sections) + 1}', rows=rows))

    def result(self, notice=None):
        if not self.sections:
            raise PreviewError('没有可预览的内容')
        if notice is None:
            notice = '只读内容预览，保留可辨识的标题、段落、列表或表格内容，不还原图片和原版式；部分隐藏样式可能失效。'
            if self.kind == 'table':
                notice = '只读表格预览，不还原图片与样式；公式仅显示文本或已有缓存，不计算；日期、数字可能为存储值。'
        if self.skipped:
            notice += '已跳过隐藏或非数据内容。'
        if self.limited:
            notice += '已达上限，仅显示部分内容：最多 100 节、每节 25 万字，总计 50 万字。'
            if self.kind == 'table':
                notice += '每表最多 5000 行、100 列，全册 3 万格，单格 8192 字。'
        return dict(kind=self.kind, sections=self.sections, notice=notice, limited=self.limited)


def read_office(path: Path):
    """Return plain text or a bounded table for a recognized Office package."""
    suffix = path.suffix.lower()
    if suffix not in OFFICE_EXTENSIONS:
        raise PreviewError('请先另存为 DOCX、XLSX、PPTX 或 OpenDocument 格式')
    preview = _Preview(suffix in ('.xlsx', '.ods'))
    if suffix.startswith('.od'):
        from .viewer_office_odf import extract
    else:
        from .viewer_office_ooxml import extract
    try:
        with read_stable_file(path, '文档已更改，请重新打开') as (stream, size):
            if size > 64 * _MIB:
                raise PreviewError('Office 文档预览只支持 64 MiB 以内的文件')
            if stream.read(4) != b'PK\x03\x04':
                raise PreviewError('文档不是有效的 Office 包，可能已加密或扩展名不符')
            with ZipFile(BoundedZipReader(stream)) as archive:
                extract(_Package(archive), suffix, preview)
        return preview.result()
    except PreviewError:
        raise
    except (OSError, ValueError, LookupError, OverflowError, EOFError, RuntimeError,
            ET.ParseError, DeflateError, BadZipFile):
        raise PreviewError('文档不可用、内容损坏或读取时发生变化，请重新选择') from None
