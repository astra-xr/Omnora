"""Simplified HTML/XHTML reading projection. Not a browser or resource loader."""

from html.parser import HTMLParser
import re

from .viewer_semantics import Layout, one_line, table_text

_DROP = frozenset(('script', 'style', 'iframe', 'frame', 'frameset', 'object', 'applet',
                   'form', 'input', 'button', 'textarea', 'select', 'template', 'svg',
                   'math', 'video', 'audio', 'canvas', 'map', 'link', 'meta', 'base',
                   'noscript', 'embed'))
_VOID = frozenset(('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
                   'meta', 'param', 'source', 'track', 'wbr'))
_BLOCKS = frozenset(('address', 'article', 'aside', 'blockquote', 'div', 'dl', 'dt', 'dd',
                     'details', 'figcaption', 'figure', 'footer', 'header', 'hgroup',
                     'main', 'nav', 'p', 'pre', 'section', 'summary', 'table', 'ul', 'ol',
                     'li', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'body'))
_ALLOWED_ATTRS = frozenset(('alt', 'name', 'id', 'type', 'epub:type', 'role', 'href',
                            'hidden', 'aria-hidden', 'style', 'start', 'colspan'))
_WS = re.compile(r'[ \t\f\r\n]+')
_HIDDEN_STYLE = re.compile(r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*'
                           r'(?:!\s*important\s*)?(?:;|$)', re.I)


class _Node:
    __slots__ = ('tag', 'attrs', 'content', 'hidden')

    def __init__(self, tag, attrs=(), hidden=False):
        self.tag = tag
        self.attrs = {k: (v or '') for k, v in attrs if k in _ALLOWED_ATTRS}
        self.content = []
        self.hidden = hidden or (tag in _DROP or 'hidden' in self.attrs
                                 or self.attrs.get('aria-hidden', '').strip().lower() == 'true'
                                 or _HIDDEN_STYLE.search(self.attrs.get('style', '')) is not None)


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node('document')
        self.stack = [self.root]
        self.count = 0

    def _item(self, node):
        self.count += 1
        if self.count > 100_000 or len(self.stack) > 96:
            raise ValueError('网页文档层次或内容片段过多')
        if not self.stack[-1].hidden:
            self.stack[-1].content.append(node)

    def handle_starttag(self, tag, attrs):
        # Common optional end tags, for ordinary HTML as well as XHTML.
        while len(self.stack) > 1 and ((self.stack[-1].tag == 'p' and tag in _BLOCKS)
                or (tag == self.stack[-1].tag and tag in ('li', 'dt', 'dd', 'tr', 'td', 'th'))
                or (tag in ('td', 'th') and self.stack[-1].tag in ('td', 'th'))):
            self.stack.pop()
        self._open(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, True)

    def _open(self, tag, attrs, closed):
        if len(attrs) > 128 or len(tag) > 256:
            raise ValueError('网页文档标签或属性过多')
        node = _Node(tag, attrs, self.stack[-1].hidden)
        self._item(node)
        if not closed and tag not in _VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if tag in _VOID:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self._item(data)

    # HTMLParser does not load DTDs, resolve XML entities or follow attributes.


def markup_tree(text):
    if len(text) > 8 * 1024 * 1024:
        raise ValueError('单个网页章节超过 8 MiB，无法预览')
    parser = _Parser()
    parser.feed(text)
    parser.close()
    return parser.root


def elements(node, tag, *, descend=True):
    for item in node.content:
        if isinstance(item, _Node) and not item.hidden:
            if item.tag == tag:
                yield item
            elif descend:
                yield from elements(item, tag)


def _literal(node, preformatted=False):
    if isinstance(node, str):
        return node if preformatted else _WS.sub(' ', node)
    if node.hidden or node.tag == 'head':
        return ''
    if node.tag == 'br':
        return '\n'
    if node.tag == 'img':
        alt = one_line(node.attrs.get('alt', ''), 200)
        return f'〔图片：{alt}〕' if alt else '〔图片〕'
    return ''.join(_literal(child, preformatted) for child in node.content)


def _html_rows(table):
    for row in _table_rows(table):
        cells = []
        for cell in row.content:
            if not isinstance(cell, _Node) or cell.hidden or cell.tag not in ('td', 'th'):
                continue
            value = cell.attrs.get('colspan', '1')
            span = min(32, int(value)) if re.fullmatch('[1-9][0-9]{0,2}', value) else 1
            cells.append(_literal(cell).strip())
            cells.extend([''] * (span - 1))
        yield cells


def _table_rows(node):
    for item in node.content:
        if not isinstance(item, _Node) or item.hidden:
            continue
        if item.tag == 'tr':
            yield item
        elif item.tag in ('thead', 'tbody', 'tfoot'):
            yield from _table_rows(item)


def _walk(node, layout, level=0, quote=False):
    inline = []
    for item in node.content:
        if layout.available <= 0:
            layout.limited = True
            break
        if isinstance(item, str):
            inline.append(_literal(item))
            continue
        tag = item.tag
        if item.hidden or tag in ('head', 'title'):
            continue
        # Unknown containers are not trusted markup, but may carry visible
        # paragraphs and headings (e.g. epub custom wrapper elements).
        if tag not in _BLOCKS and not any(isinstance(x, _Node) and x.tag in _BLOCKS for x in item.content):
            inline.append(_literal(item))
            continue
        layout.add(''.join(inline), 'quote' if quote else 'paragraph')
        inline.clear()
        if len(tag) == 2 and tag[0] == 'h' and tag[1] in '123456':
            layout.add(_literal(item), 'heading', int(tag[1]))
        elif tag == 'pre':
            layout.add(_literal(item, True), 'pre')
        elif tag == 'hr':
            layout.add('────', 'paragraph')
        elif tag == 'table':
            table_text(_html_rows(item), layout)
        elif tag in ('ol', 'ul'):
            start = item.attrs.get('start', '1')
            start = int(start) if re.fullmatch('[1-9][0-9]{0,5}', start) else 1
            for index, line in enumerate(elements(item, 'li', descend=False), start):
                if layout.available <= 0:
                    layout.limited = True
                    break
                marker = f'{index}. ' if tag == 'ol' else '• '
                # The marker belongs to the item, not to its children.
                contents = [c for c in line.content if not isinstance(c, _Node) or c.tag not in ('ol', 'ul')]
                text = ''.join(_literal(c) for c in contents).strip()
                if text:
                    layout.add('  ' * min(level, 5) + marker + text, 'listItem', min(level + 1, 6))
                for child in line.content:
                    if isinstance(child, _Node) and not child.hidden and child.tag in ('ol', 'ul'):
                        wrapper = _Node('listItem')
                        wrapper.content.append(child)
                        _walk(wrapper, layout, level + 1, quote)
        else:
            _walk(item, layout, level, quote or tag == 'blockquote')
    layout.add(''.join(inline), 'quote' if quote else 'paragraph')


def read_tree(root, limit=250_000):
    layout = Layout(limit)
    html_title = next(elements(root, 'title'), None)
    _walk(next(elements(root, 'body'), root), layout)
    title = one_line(_literal(html_title)) if html_title is not None else ''
    return title or layout.title, layout


def parse_markup(text, limit=250_000):
    """Return (title, layout) for inert reading. Caller selects sections/source."""
    return read_tree(markup_tree(text), limit)


def visible_label(node):
    return one_line(_literal(node))
