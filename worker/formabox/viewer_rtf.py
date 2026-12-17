"""Limited RTF text projection. Object/field destinations are never interpreted."""

from dataclasses import dataclass, replace
import re

from .viewer_office import PreviewError
from .viewer_semantics import Layout, table_text

_CONTROL = re.compile(rb'[a-zA-Z]{1,64}(-?[0-9]{1,10})? ?')
_LITERAL = re.compile(rb'[^{}\\]+')
_HEX = re.compile(rb'[0-9A-Fa-f]{2}')
_PREAMBLE = re.compile(rb'{\\rtf1(?=[^0-9a-zA-Z]|$)')
_DESTINATIONS = frozenset((
    b'fonttbl', b'colortbl', b'listtable', b'listoverridetable', b'rsidtbl',
    b'filetbl', b'info', b'header', b'headerl', b'headerr', b'headerf', b'footer',
    b'footerl', b'footerr', b'footerf', b'annotation', b'footnote', b'endnote',
    b'pict', b'shp', b'nonshppict', b'shppict', b'shptxt', b'object', b'objdata',
    b'file', b'field', b'fldinst', b'fldrslt', b'datafield', b'xmlopen', b'xmlclose',
    b'xmlattrname', b'xmlattrvalue', b'listtext', b'pntext', b'pn', b'generator',
    b'do', b'txe', b'rxe', b'xe', b'tc', b'pntxta', b'pntxtb', b'private', b'upr',
))
_SYMBOLS = {126: '\u00a0', 45: '\u00ad', 95: '\u2011', 123: '{', 125: '}', 92: '\\'}
_WORDS = dict(tab='\t', line='\n', emdash='—', endash='–', emspace='\u2003', enspace='\u2002',
              qmspace='\u2005', bullet='•', lquote='‘', rquote='’', ldblquote='“', rdblquote='”')
_WORDS = {name.encode(): value for name, value in _WORDS.items()}
_CP = {
    **{n: f'cp{n}' for n in [*range(1250, 1259), 437, 850, 874, 932, 936, 949, 950]},
    65001: 'utf-8',
}


@dataclass
class _State:
    destination: bool = False
    hidden: bool = False
    encoding: str = 'cp1252'
    fallback: int = 1
    heading: int = 0
    list_level: int = 0


class _Rtf:
    def __init__(self, limit):
        self.layout = Layout(limit)
        self.stack = []
        self.state = _State()
        self.heading = self.list_level = 0
        self.fallback = 0
        self.content = []
        self.raw = bytearray()
        self.cells = []
        self.buffered = 0
        self.table_rows = []
        self.style_depth = None
        self.styles = {}
        self.style_key = self.style_level = None
        self.style_name = bytearray()
        # Bound cumulative text before final paragraph formatting + decoded
        # surrogate normalization; a 16 MiB unbroken paragraph stays cheap.
        self.budget = self.layout.available + 8192

    def flush_raw(self):
        if self.raw:
            self.content.append(self.raw.decode(self.state.encoding, errors='replace'))
            self.raw.clear()

    def _visible(self):
        return not self.state.destination and not self.state.hidden

    def _in_style(self):
        return self.style_depth is not None and len(self.stack) == self.style_depth + 1

    def _append(self, value):
        if self._in_style() and isinstance(value, bytes) and len(self.style_name) < 120:
            self.style_name.extend(value[:120 - len(self.style_name)])
        if self.fallback:
            if isinstance(value, str):
                self.fallback -= 1
                return
            discard = min(self.fallback, len(value))
            self.fallback -= discard
            value = value[discard:]
        if not value or not self._visible():
            return
        take = self.budget - self.buffered
        if len(value) > take:
            self.layout.limited = True
            value = value[:max(0, take)]
        if not value:
            return
        self.heading = self.state.heading or self.heading
        self.list_level = self.state.list_level or self.list_level
        self.buffered += len(value)
        if isinstance(value, bytes):
            self.raw.extend(value)
        else:
            self.flush_raw()
            self.content.append(value)

    def _finish(self):
        self.flush_raw()
        s = ''.join(self.content)
        self.content.clear()
        self.buffered = 0
        # RTF \uN uses signed UTF-16 values; recognize surrogate pairs
        # across Unicode escapes without exposing lone surrogates to Qt.
        return s.encode('utf-16-le', errors='surrogatepass').decode('utf-16-le', errors='replace')

    def _flush_table(self):
        if self.table_rows:
            table_text(self.table_rows, self.layout)
            self.table_rows.clear()

    def _paragraph(self):
        self.fallback = 0
        text = self._finish()
        self._flush_table()
        if self.heading:
            self.layout.add(text, 'heading', self.heading)
        elif self.list_level and text.strip():
            self.layout.add('  ' * (self.list_level - 1) + '• ' + text.strip(), 'listItem', self.list_level)
        else:
            self.layout.add(text)
        self.heading = self.list_level = 0

    def start(self):
        if len(self.stack) >= 96:
            raise PreviewError('RTF 嵌套超过 96 层')
        self.flush_raw()
        self.stack.append(self.state)
        self.state = replace(self.state)

    def end(self):
        if not self.stack:
            raise PreviewError('RTF 分组不完整')
        self.flush_raw()
        if self._in_style():
            level = self.style_level
            if level is None:
                name = self.style_name.strip()
                match = re.fullmatch(rb'heading[ -]*([1-9]);?', name, flags=re.I)
                level = int(match[1]) if match else 0
            if self.style_key is not None and level and len(self.styles) < 4096:
                self.styles[self.style_key] = min(6, level)
            self.style_level = self.style_key = None
            self.style_name.clear()
        if len(self.stack) == self.style_depth:
            self.style_depth = None
        self.state = self.stack.pop()

    def control(self, word, number):
        if word == b'stylesheet' and not self.state.destination:
            self.flush_raw()
            self.state.destination = True
            self.style_depth = len(self.stack)
            return
        if self._in_style():
            if word == b's' and number is not None and 0 <= number <= 65535:
                self.style_key = number
            elif word == b'outlinelevel':
                self.style_level = number + 1 if number is not None and 0 <= number < 9 else 0
            return
        if word in _DESTINATIONS:
            self.flush_raw()
            self.state.destination = True
        if self.state.destination:
            return
        if word in (b'ansi', b'mac', b'pc', b'pca', b'ansicpg'):
            self.flush_raw()
            if word == b'ansicpg':
                if number not in _CP:
                    raise PreviewError('不支持该 RTF 字符编码，请另存为 DOCX 或 PDF')
                self.state.encoding = _CP[number]
            else:
                self.state.encoding = {b'ansi': 'cp1252', b'mac': 'mac_roman',
                                       b'pc': 'cp437', b'pca': 'cp850'}[word]
        elif word == b'uc':
            if number is None or not 0 <= number <= 16:
                raise PreviewError('RTF Unicode 回退字符数量超出支持范围')
            self.state.fallback = number
        elif word == b'u':
            if number is None or not -32768 <= number <= 65535:
                raise PreviewError('RTF Unicode 字符编码无效')
            self.fallback = 0
            self._append(chr(number & 0xffff))
            self.fallback = self.state.fallback
        elif word == b'v':
            self.flush_raw()
            self.state.hidden = number != 0
        elif word == b'plain':
            # Character formatting reset, including hidden text.
            self.state.hidden = False
        elif word in _WORDS:
            self._append(_WORDS[word])
        elif word in (b'par', b'page', b'sect') and self._visible():
            self._paragraph()
        elif word == b'cell' and self._visible():
            if len(self.cells) < 33:
                self.cells.append(self._finish()[:2049])
            else:
                self._finish()
                self.layout.limited = True
        elif word == b'row' and self._visible():
            if self.content or self.raw:
                self.cells.append(self._finish()[:2049])
            if len(self.table_rows) < 151:
                self.table_rows.append(self.cells)
            else:
                self.layout.limited = True
            self.cells = []
            self.fallback = 0
            self.heading = self.list_level = 0
        elif word == b's':
            self.state.heading = self.styles.get(number, 0)
        elif word == b'outlinelevel':
            self.state.heading = min(6, number + 1) if number is not None and 0 <= number < 9 else 0
        elif word == b'ls':
            self.state.list_level = int(number not in (None, 0))
        elif word == b'ilvl':
            if number is not None and 0 <= number <= 5:
                self.state.list_level = number + 1
        elif word == b'pard':
            self.state.heading = self.state.list_level = 0

    def symbol(self, code):
        if code == 42:  # \* indicates an ignored destination
            self.flush_raw()
            self.state.destination = True
        elif code in _SYMBOLS:
            self._append(_SYMBOLS[code])
        elif code in (10, 13) and self._visible():
            self._paragraph()

    def result(self):
        self._paragraph()
        return self.layout


def read_rtf(data, limit):
    data = data.lstrip()
    if not _PREAMBLE.match(data):
        raise PreviewError('文件不是可识别的 RTF 1 文档')
    reader = _Rtf(limit)
    i = tokens = 0
    size = len(data)
    while i < size:
        tokens += 1
        if tokens > 600_000:
            raise PreviewError('RTF 文档结构过于复杂，请拆分后阅读')
        ch = data[i]
        if ch == 123:
            reader.start()
            i += 1
        elif ch == 125:
            reader.end()
            i += 1
            if not reader.stack:
                if data[i:].strip():
                    raise PreviewError('RTF 正文结束后含有未知数据')
                return reader.result()
        elif ch == 92:
            i += 1
            if i >= size:
                break
            symbol = data[i]
            if symbol == 39:  # \'xx
                code = _HEX.match(data, i + 1)
                if code is None:
                    raise PreviewError('RTF 转义字符不完整')
                reader._append(bytes.fromhex(code[0].decode('ascii')))
                i = code.end()
            elif control := _CONTROL.match(data, i):
                number = int(control[1]) if control[1] else None
                word = data[i:control.start(1) if number is not None else control.end()].rstrip()
                i = control.end()
                if not control[0].endswith(b' ') and i < size and (
                        65 <= data[i] <= 90 or 97 <= data[i] <= 122 or 48 <= data[i] <= 57):
                    raise PreviewError('RTF 控制参数过长')
                if word == b'bin':
                    if number is None or number < 0 or number > size - i:
                        raise PreviewError('RTF 二进制段不完整')
                    i += number  # never parse these bytes as controls
                else:
                    reader.control(word, number)
            else:
                reader.symbol(symbol)
                i += 1
                if symbol == 13 and i < size and data[i] == 10:
                    i += 1
        else:
            text = _LITERAL.match(data, i)
            reader._append(text[0].replace(b'\r', b'').replace(b'\n', b''))
            i = text.end()
    raise PreviewError('RTF 文档不完整')
