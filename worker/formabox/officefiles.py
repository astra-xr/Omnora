"""Checks for LibreOffice's staging files, not an engine sandbox."""
from math import isfinite
from urllib.parse import unquote, urlsplit
from xml.parsers import expat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError

from .core import EngineFailed
from .office_batch import EMPTY_INPUT
from .file_snapshot import transfer_stable_file


_OOXML = {'docx': 'word/document.xml', 'xlsx': 'xl/workbook.xml', 'pptx': 'ppt/presentation.xml'}
_ODF = {'odt': 'text', 'ods': 'spreadsheet', 'odp': 'presentation'}
_XML_ROOTS = {
    '[Content_Types].xml': 'Types', '_rels/.rels': 'Relationships',
    'word/document.xml': 'document', 'xl/workbook.xml': 'workbook',
    'ppt/presentation.xml': 'presentation', 'META-INF/manifest.xml': 'manifest',
    'content.xml': 'document-content',
}
_MAX_ENTRIES = 20_000
_MAX_EXPANDED = 2 * 1024**3
_MAX_CORE_XML = 256 * 1024**2
_CHUNK = 256 * 1024


def copy_office_input(ctx, source, destination):
    """Stage a single stable original; neither the engine nor the copy writes to it."""
    with destination.open('xb') as copied:
        size, _ = transfer_stable_file(ctx, source, 'Office 输入不是普通文件，或在复制期间已变化，请重新选择',
                                       sink=copied)
        # The file may have been truncated after the batch preflight.
        if not size:
            raise ValueError(EMPTY_INPUT)


def _external_resource(target):
    target = unquote(target).strip().replace('\\', '/')
    return target.startswith('//') or bool(urlsplit(target).scheme)


def _inspect_reference(name, attrs):
    local = name.rsplit('|', 1)[-1].lower()
    fields = {k.rsplit('|', 1)[-1].lower(): v for k, v in attrs.items()}
    if local == 'relationship':
        kind = fields.get('type', '').rsplit('/', 1)[-1].lower()
        target = fields.get('target', '')
        if kind in ('vbaproject', 'control', 'externallink', 'externallinkpath', 'attachedtemplate'):
            raise EngineFailed('发现宏、活动控件或外部数据依赖，请先另存不含这些内容的副本')
        external = fields.get('targetmode', '').strip().lower() == 'external' or _external_resource(target)
        # A plain, user-activated web hyperlink is not a linked image or data source.
        if external and not (kind == 'hyperlink' and urlsplit(target.strip()).scheme.lower() in ('http', 'https', 'mailto')):
            raise EngineFailed('发现外部资源引用，请先将链接的资源嵌入文档或移除引用')
    if local not in ('a', 'bookmark-ref') and 'href' in fields and _external_resource(fields['href']):
        raise EngineFailed('发现外部资源引用，请先将链接的资源嵌入文档或移除引用')


def inspect_office_input(ctx, source):
    """Bounded check of staged package references, not isolation of LibreOffice."""
    from .delivery_verify import BoundedZipReader
    ext = source.suffix.lower().lstrip('.')
    if ext not in _OOXML and ext not in _ODF:
        return  # Binary Office and RTF are not ZIP packages.
    try:
        with source.open('rb') as stream, ZipFile(BoundedZipReader(stream)) as archive:
            entries = archive.infolist()
            if len(entries) > _MAX_ENTRIES or sum(part.file_size for part in entries) > _MAX_EXPANDED:
                raise EngineFailed('文档展开后超过 2 GiB 或 20,000 项，请先拆分')
            seen = set()
            budget = 64 * 1024**2
            for part in entries:
                ctx.check()
                name = unquote(part.filename).replace('\\', '/').casefold()
                if (name in seen or name.startswith('/') or '..' in name.split('/') or
                        part.filename != part.orig_filename or part.flag_bits & 1):
                    raise ValueError
                seen.add(name)
                if (name.endswith(('vbaproject.bin', 'vbadata.xml')) or
                        any(piece in name.split('/') for piece in ('activex', 'externallinks', 'basic', 'scripts'))):
                    raise EngineFailed('发现宏、活动控件或外部数据依赖，请先另存不含这些内容的副本')
                if not (name.endswith('.rels') or (ext in _ODF and name in ('content.xml', 'styles.xml'))):
                    continue
                budget -= part.file_size
                if budget < 0:
                    raise EngineFailed('文档引用检查超过 64 MiB，请先拆分')
                parser = expat.ParserCreate(namespace_separator='|')
                parser.StartElementHandler = _inspect_reference
                parser.StartDoctypeDeclHandler = _reject_doctype
                with archive.open(part) as xml:
                    while block := xml.read(_CHUNK):
                        ctx.check()
                        parser.Parse(block, False)
                    parser.Parse(b'', True)
            main = _OOXML.get(ext, 'content.xml')
            if main not in seen:
                raise ValueError
    except (BadZipFile, EOFError, NotImplementedError, ValueError, ZlibError, expat.ExpatError, LookupError):
        raise EngineFailed('无法安全读取文档结构，请核对文件格式或先另存未加密副本') from None


def _reject_doctype(*_args):
    raise ValueError


def _verify_pdf(stream, size, check):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if stream.read(5) != b'%PDF-':
        raise EngineFailed('LibreOffice 未生成有效的 PDF 文件头')
    stream.seek(max(0, size - 1024))
    if not stream.read(1024).rstrip(b'\x00\t\n\x0c\r ').endswith(b'%%EOF'):
        raise EngineFailed('LibreOffice 生成的 PDF 缺少结束标记')
    # A header and footer alone don't guarantee a readable cross-reference
    # table or page tree. Don't render pages or load their content streams.
    stream.seek(0)
    check()
    try:
        reader = PdfReader(stream, strict=True)
        if reader.is_encrypted or not len(reader.pages):
            raise ValueError
        for page in reader.pages:
            check()
            for value in (page.mediabox.width, page.mediabox.height):
                if not isfinite(value) or value <= 0:
                    raise ValueError
    except (PyPdfError, KeyError, IndexError, TypeError, AttributeError, ValueError,
            OverflowError, RecursionError, OSError):
        raise EngineFailed('LibreOffice 生成的 PDF 无法读取有效页面，请检查源文件后重试') from None


def _xml_parser(expected):
    # Stream only the required XML parts. No DOM, external references or DTDs.
    parser = expat.ParserCreate(namespace_separator='|')

    def root(name, _attrs):
        if name.rsplit('|', 1)[-1] != expected:
            raise ValueError
        parser.StartElementHandler = None

    parser.StartDoctypeDeclHandler = _reject_doctype
    parser.StartElementHandler = root
    return parser


def _verify_parts(archive, expected, mime, check):
    entries = archive.infolist()
    if len(entries) > _MAX_ENTRIES or sum(i.file_size for i in entries) > _MAX_EXPANDED:
        raise EngineFailed('LibreOffice 输出超出校验上限（20,000 项或展开后 2 GiB），请拆分文档')
    names = set()
    for info in entries:
        check()
        name = info.filename
        if (not name or name in names or name != info.orig_filename or info.flag_bits & 1
                or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
            raise ValueError
        names.add(name)
        if info.is_dir() and info.file_size:
            raise ValueError
        if name in expected and name != 'mimetype' and info.file_size > _MAX_CORE_XML:
            raise EngineFailed('LibreOffice 输出的关键 XML 超过 256 MiB，请拆分文档')
    if not names.issuperset(expected):
        raise ValueError

    # Reaching EOF on every member (including images, slides and worksheets)
    # checks its CRC. ZipFile.testzip() would not allow mid-member cancellation.
    for info in entries:
        check()
        name = info.filename
        with archive.open(info) as part:
            if name == 'mimetype' and mime is not None:
                if info.file_size != len(mime) or part.read(len(mime) + 1) != mime:
                    raise ValueError
                continue
            parser = _xml_parser(_XML_ROOTS[name]) if name in expected else None
            count = 0
            while block := part.read(_CHUNK):
                check()
                count += len(block)
                if parser is not None:
                    parser.Parse(block, False)
            if count != info.file_size:
                raise ValueError
            if parser is not None:
                parser.Parse(b'', True)


def verify_office_format(stream, size, target, *, check=lambda: None):
    """Validate the engine output in place; no extraction or document rendering."""
    if target == 'pdf':
        return _verify_pdf(stream, size, check)

    if target in _OOXML:
        expected = ('[Content_Types].xml', '_rels/.rels', _OOXML[target])
        mime = None
    elif target in _ODF:
        expected = ('mimetype', 'META-INF/manifest.xml', 'content.xml')
        mime = ('application/vnd.oasis.opendocument.' + _ODF[target]).encode('ascii')
    else:
        raise EngineFailed('LibreOffice 未知输出格式')

    from .delivery_verify import BoundedZipReader
    try:
        with ZipFile(BoundedZipReader(stream)) as archive:
            _verify_parts(archive, expected, mime, check)
    except EngineFailed:
        raise
    except (BadZipFile, EOFError, NotImplementedError, RuntimeError, ValueError, OSError,
            ZlibError, expat.ExpatError, LookupError):
        raise EngineFailed(f'LibreOffice 未生成有效的 {target.upper()} 文档容器，请检查源文件后重试') from None
