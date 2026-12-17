"""Offline ebook & rich document projection, without invoking installed viewers."""

import codecs
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
from zlib import error as DeflateError

from .delivery_verify import BoundedZipReader
from .file_snapshot import read_stable_file
from .viewer_office import PreviewError, _Package, _Preview, _read_xml
from .viewer_markup import elements, markup_tree, read_tree, visible_label
from .viewer_semantics import one_line, table_text

EBOOK_EXTENSIONS = ('.epub', '.fb2', '.xhtml', '.rtf')
_MIB = 1024 ** 2
_CONTAINER = '{urn:oasis:names:tc:opendocument:xmlns:container}'
_PACKAGE = '{http://www.idpf.org/2007/opf}'
_NCX = '{http://www.daisy.org/z3986/2005/ncx/}'
_FB = '{http://www.gribuser.ru/xml/fictionbook/2.0}'
_XML_DECL = re.compile(br'<\?xml\b[^>]{0,200}\bencoding\s*=\s*["\']([a-z0-9_-]{1,32})', re.I)
_HREF = '%(?![0-9a-fA-F]{2})'


def _decode_markup(payload):
    if payload.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):
        return payload.decode('utf-16')
    if payload.startswith(codecs.BOM_UTF8):
        return payload.decode('utf-8-sig')
    if payload.startswith((b'<\x00', b'\x00<')):
        raise PreviewError('UTF-16 网页文档需要字节顺序标记')
    decl = _XML_DECL.match(payload)
    charset = decl[1].decode('ascii').lower() if decl else 'utf-8'
    if charset in ('utf-8', 'utf8', 'us-ascii', 'ascii', 'gb18030', 'windows-1252', 'iso-8859-1'):
        return payload.decode(charset)
    raise PreviewError('网页文档文字编码不受支持，请另存为 UTF-8')


def _part(base, href):
    """Resolve one package name, not a filesystem or network URI."""
    if len(href) > 1200 or re.search(_HREF, href) or any(c in href for c in '\r\n\t\x00\\'):
        raise PreviewError('电子书章节引用格式无效')
    uri = urlsplit(href)
    if uri.scheme or uri.netloc or uri.query or uri.path.startswith('/'):
        raise PreviewError('不能预览电子书中的外部引用')
    parts = base.split('/')[:-1] if base else []
    if not uri.path and base:
        return base
    # Decode each segment separately: a literal or percent-encoded separator
    # isn't part of a single ZIP component.
    for segment in uri.path.split('/'):
        segment = unquote(segment, encoding='utf-8', errors='strict')
        if segment in ('', '.'):
            continue
        if segment == '..':
            if not parts:
                raise PreviewError('电子书章节不能指向包外文件')
            parts.pop()
        elif any(c in segment for c in '/\\:%') or any(ord(c) < 32 for c in segment):
            raise PreviewError('电子书章节引用格式无效')
        else:
            parts.append(segment)
    if not parts:
        raise PreviewError('电子书章节路径为空')
    return '/'.join(parts)


def _nav(root, path):
    navs = list(elements(root, 'nav'))
    nav = next((node for node in navs if 'toc' in (node.attrs.get('epub:type') or
               node.attrs.get('type') or '').split() or node.attrs.get('role') == 'doc-toc'), None)
    if nav is None:
        return {}
    labels = {}
    for link in elements(nav, 'a'):
        title = visible_label(link)
        if title:
            try:
                labels.setdefault(_part(path, link.attrs.get('href', '')), title)
            except (UnicodeError, ValueError):
                pass  # A non-chapter navigation link never gets fetched.
    return labels


def _ncx(tree, path):
    labels = {}
    if tree.tag != _NCX + 'ncx':
        return labels
    for node in tree.iter(_NCX + 'navPoint'):
        title = one_line(node.findtext(_NCX + 'navLabel/' + _NCX + 'text', ''))
        content = node.find(_NCX + 'content')
        if title and content is not None:
            try:
                labels.setdefault(_part(path, content.get('src', '')), title)
            except (UnicodeError, ValueError):
                pass
    return labels


def _epub(package, preview):
    if package.content('mimetype', 30) != b'application/epub+zip':
        raise PreviewError('文件缺少 EPUB 类型标识')
    # Do not interpret encrypted content or schemes. Font obfuscation is not
    # needed for this mode, but this release rejects encrypted packages.
    if 'META-INF/encryption.xml' in package.archive.NameToInfo:
        raise PreviewError('暂不支持受 DRM 保护或带加密资源的 EPUB')
    container = package.xml('META-INF/container.xml')
    files = container.findall(_CONTAINER + 'rootfiles/' + _CONTAINER + 'rootfile')
    rootfile = next((f for f in files if f.get('media-type') == 'application/oebps-package+xml'), None)
    if container.tag != _CONTAINER + 'container' or rootfile is None:
        raise PreviewError('EPUB 文件没有可识别的目录')
    path = _part('', rootfile.get('full-path', ''))
    opf = package.xml(path)
    manifest = opf.find(_PACKAGE + 'manifest')
    spine = opf.find(_PACKAGE + 'spine')
    if opf.tag != _PACKAGE + 'package' or manifest is None or spine is None:
        raise PreviewError('EPUB 缺少书目或章节顺序')
    items = {}
    for item in manifest.findall(_PACKAGE + 'item'):
        key = item.get('id', '')
        if not key or key in items or len(items) >= 4096:
            raise PreviewError('EPUB 项目清单过长或存在重复条目')
        items[key] = item
    labels = {}
    nav_path = None
    nav = next((item for item in items.values() if 'nav' in item.get('properties', '').split()), None)
    if nav is not None and nav.get('media-type') == 'application/xhtml+xml':
        try:
            nav_path = _part(path, nav.get('href', ''))
            labels = _nav(markup_tree(_decode_markup(package.content(nav_path, 2 * _MIB))), nav_path)
        except (UnicodeError, LookupError, ValueError):
            # Wrong/missing optional navigation: chapter headings still work.
            pass
    ncx = items.get(spine.get('toc'))
    if not labels and ncx is not None and ncx.get('media-type') == 'application/x-dtbncx+xml':
        try:
            ncx_path = _part(path, ncx.get('href', ''))
            labels = _ncx(package.xml(ncx_path), ncx_path)
        except (UnicodeError, LookupError, ValueError, ET.ParseError):
            pass
    visited = set()
    for index, ref in enumerate(spine.findall(_PACKAGE + 'itemref'), 1):
        if preview.full():
            break
        item = items.get(ref.get('idref'))
        if item is None:
            raise PreviewError('EPUB 目录指向缺失的章节')
        if item.get('media-type') != 'application/xhtml+xml':
            preview.skipped = True
            continue
        chapter = _part(path, item.get('href', ''))
        if chapter == nav_path or chapter in visited:
            preview.skipped = True
            continue
        visited.add(chapter)
        html = markup_tree(_decode_markup(package.content(chapter, 8 * _MIB)))
        title, layout = read_tree(html, preview.characters)
        if not layout.parts:
            preview.skipped = True
            continue
        preview.add(labels.get(chapter) or title or f'章节 {index}', layout)


def _fb_literal(node):
    if node.tag == _FB + 'empty-line':
        return '\n'
    if node.tag == _FB + 'image':
        alt = one_line(node.get('alt', ''))
        return f'〔图片：{alt}〕' if alt else '〔图片〕'
    if node.tag in (_FB + 'binary', _FB + 'stylesheet'):
        return ''
    return (node.text or '') + ''.join(_fb_literal(child) + (child.tail or '') for child in node)


def _fb_title(node):
    title = node.find(_FB + 'title')
    return one_line(' '.join(_fb_literal(line) for line in title)) if title is not None else ''


def _fb_content(node, layout, level=1):
    for child in node:
        if not layout.available:
            layout.limited = True
            break
        tag = child.tag
        if tag in (_FB + 'section', _FB + 'title'):
            if tag == _FB + 'section':
                _fb_content(child, layout, min(6, level + 1))
            elif heading := _fb_title(node):
                layout.add(heading, 'heading', level)
        elif tag == _FB + 'table':
            rows = ((_fb_literal(cell) for cell in row if cell.tag in (_FB + 'td', _FB + 'th'))
                    for row in child.findall(_FB + 'tr'))
            table_text(rows, layout)
        elif tag in (_FB + 'poem', _FB + 'stanza', _FB + 'cite', _FB + 'epigraph'):
            _fb_content(child, layout, level)
        elif tag in (_FB + 'p', _FB + 'v', _FB + 'subtitle', _FB + 'image',
                     _FB + 'text-author'):
            role = 'heading' if tag == _FB + 'subtitle' else 'quote' if node.tag in (
                _FB + 'epigraph', _FB + 'cite', _FB + 'stanza') else 'paragraph'
            layout.add(_fb_literal(child), role, level if role == 'heading' else None)


def _fb2(payload, preview):
    document = _read_xml(payload)
    bodies = document.findall(_FB + 'body')
    if document.tag != _FB + 'FictionBook' or not bodies:
        raise PreviewError('文件不是可识别的 FictionBook 2 文档')
    for pos, body in enumerate(bodies, 1):
        if preview.full():
            break
        if body.get('name') in ('notes', 'comments'):
            preview.skipped = True
            continue
        chapters = body.findall(_FB + 'section')
        heading = _fb_title(body)
        for index, chapter in enumerate(chapters or [body], 1):
            if preview.full():
                break
            layout = preview.layout()
            _fb_content(chapter, layout)
            if layout.parts:
                preview.add(_fb_title(chapter) or (heading if index == 1 else '') or f'章节 {pos}.{index}', layout)


def read_ebook(path: Path):
    """Open a known local ebook/XHTML/RTF package as plain safe data."""
    suffix = path.suffix.lower()
    if suffix not in EBOOK_EXTENSIONS:
        raise PreviewError('不是支持的电子书或富文本文档格式')
    preview = _Preview(False)
    notice = '简化阅读，保留可辨识的章节、标题、列表或表格文字。不会执行脚本、跟随链接或加载资源；不还原图片、样式、版心。'
    try:
        with read_stable_file(path, '文档读取期间发生变化，请重新打开') as (stream, size):
            if suffix == '.epub':
                if size > 64 * _MIB:
                    raise PreviewError('电子书超过 64 MiB，请先拆分')
                if stream.read(4) != b'PK\x03\x04':
                    raise PreviewError('EPUB 不是有效的文档包')
                with ZipFile(BoundedZipReader(stream)) as archive:
                    _epub(_Package(archive), preview)
            else:
                limit = 16 * _MIB if suffix in ('.fb2', '.rtf') else 8 * _MIB
                if size > limit:
                    raise PreviewError(f'文档超过 {limit // _MIB} MiB，无法预览')
                payload = stream.read(limit + 1)
                if len(payload) > limit or len(payload) != size:
                    raise PreviewError('文档读取期间发生变化，请重新打开')
                if suffix == '.fb2':
                    _fb2(payload, preview)
                elif suffix == '.xhtml':
                    source = _decode_markup(payload)
                    title, layout = read_tree(markup_tree(source), preview.characters)
                    preview.add(title or 'XHTML 阅读', layout)
                    maximum = min(250_000, preview.characters)
                    preview.sections.append(dict(title='XHTML 原文', text=source[:maximum]))
                    preview.limited |= len(source) > maximum
                else:
                    from .viewer_rtf import read_rtf
                    preview.add('RTF 正文', read_rtf(payload, preview.characters))
                    notice = 'RTF 只读文字预览，读取常见段落、列表、表格和 Unicode；忽略对象、字段、图片与原版式。'
        return preview.result(notice)
    except PreviewError:
        raise
    except (OSError, RuntimeError, UnicodeError, LookupError, ValueError, OverflowError, EOFError,
            ET.ParseError, DeflateError, BadZipFile):
        raise PreviewError('文档格式不匹配、内容受限、损坏或读取时发生变化，请检查文件') from None
