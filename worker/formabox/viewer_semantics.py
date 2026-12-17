"""A bounded plain-text projection with inert structural ranges for the reader."""

import re

MAX_SECTION_CHARS = 250_000
MAX_TOTAL_CHARS = 500_000
MAX_OUTLINE = 120  # per section; caller also caps aggregate structural data
MAX_BLOCKS = 600


def utf16_length(text):
    return len(text.encode('utf-16-le')) // 2


def safe_text(text):
    # Normalize once here so Qt selection offsets match across all renderers.
    return text.replace('\r\n', '\n').replace('\r', '\n').translate(_CONTROL)


_CONTROL = dict.fromkeys([*(n for n in range(32) if n not in (9, 10)),
                          127, *range(0x202a, 0x202f), *range(0x2066, 0x206a)])


def one_line(text, limit=200):
    return ' '.join(safe_text(text[:limit * 4]).split())[:limit]


class Layout:
    def __init__(self, limit=MAX_SECTION_CHARS):
        self.available = min(limit, MAX_SECTION_CHARS)
        self.offset = 0
        self.limited = False
        self.parts = []
        self.outline = []
        self.blocks = []
        self.title = ''

    def add(self, value, kind='paragraph', level=None):
        """Record one paragraph-like block, including table TSV and preformatted text."""
        value = safe_text(value)
        if kind == 'pre':
            value = value.strip('\n')  # Preserve visible indentation.
        elif kind == 'table':
            value = value.strip('\n')  # Preserve leading empty columns.
        else:
            value = value.strip()
        if not value:
            return
        separator = '\n' if self.parts else ''
        take = max(0, self.available - len(separator))
        self.limited |= len(value) > take
        if not take:
            return
        value = value[:take]
        start = self.offset + len(separator)
        end = start + utf16_length(value)
        self.offset = end
        self.available -= len(value) + len(separator)
        self.parts += [separator, value]
        if len(self.blocks) < MAX_BLOCKS:
            block = dict(kind=kind, start=start, end=end)
            if level is not None:
                block['level'] = level
            self.blocks.append(block)
        if kind == 'heading':
            title = one_line(value, 120)
            if title:
                self.title = self.title or title
                if len(self.outline) < MAX_OUTLINE:
                    self.outline.append(dict(offset=start, title=title, level=level or 1))

    def fields(self):
        return dict(text=''.join(self.parts), outline=self.outline, blocks=self.blocks)


_SPACE = re.compile(r'[^\S\n]+')
_FILL_LINES = re.compile(r' *\n *')


def table_text(rows, layout, row_max=150, col_max=32):
    """Convert real cell rows into bounded, inert TSV for text search and copy."""
    out = []
    remaining = layout.available
    for i, row in enumerate(rows):
        if i >= row_max or remaining <= 0:
            layout.limited = True
            break
        values = []
        for j, cell in enumerate(row):
            if j >= col_max or remaining <= 0:
                layout.limited = True
                break
            # Cell line/column breaks cannot masquerade as boundaries.
            single = _SPACE.sub(' ', _FILL_LINES.sub(' ', safe_text(cell)))[:2049]
            clipped = single[:min(2048, remaining)]
            layout.limited |= len(single) > len(clipped)
            values.append(clipped)
            remaining -= len(clipped) + 1
        out.append('\t'.join(values))
        if not values:
            remaining -= 1
    layout.add('\n'.join(out), 'table')
