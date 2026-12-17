"""Local text previews. Everything returned here is literal text, never rich text."""

import csv
import io
import json
import re
from pathlib import Path

from .core import extended_path
from .file_snapshot import read_stable_file
from .viewer_encoding import decode_text


# The same catalog drives the picker and dispatcher. No arbitrary extension
# fallback, and exact names are separate from the recognized suffix count.
_FORMATS = json.loads(Path(__file__).with_name('viewer_formats.json').read_text(encoding='utf-8'))
_TEXT_GROUPS = tuple(group for group in _FORMATS.values() if group['kind'] == 'text')
TEXT_EXTENSIONS = tuple(ext for group in _TEXT_GROUPS for ext in group['extensions'])
TEXT_FILENAMES = tuple(name for group in _TEXT_GROUPS for name in group.get('filenames', ()))
_TEXT_EXTENSIONS = frozenset(TEXT_EXTENSIONS)
_TEXT_FILENAMES = {name.casefold(): name for name in TEXT_FILENAMES}
_MARKDOWN_EXTENSIONS = frozenset(_FORMATS['markdown']['extensions'])
MAX_BYTES = 2 * 1024**2
MAX_CHARS = 250_000
MAX_ROWS = 5_000
MAX_COLUMNS = 100
MAX_CELLS = 30_000
MAX_HEADINGS = 128
MAX_HEADING_CHARS = 160
_CHANGED = '读取期间文件发生变化，请重新打开'


def _pretty_json(source):
    # Validate without converting numbers to binary floats. Indent the original
    # tokens instead of dumping a dict, which would drop duplicate keys.
    def invalid(_token):
        raise ValueError('非标准 JSON 数字')

    json.loads(source, parse_float=str, parse_int=str, parse_constant=invalid)
    parts = []
    depth = used = 0
    quoted = escaped = False
    last = ''
    for char in source:
        if quoted:
            token = char
            if not escaped and char == '"':
                quoted = False
            escaped = not escaped and char == '\\'
        elif char.isspace():
            continue
        elif char in '}]':
            depth -= 1
            token = ('' if last in '{[' else '\n' + '  ' * depth) + char
        else:
            token = ('\n' + '  ' * depth if last and last in '{[,' else '') + char
            if char == '"':
                quoted = True
            elif char in '{[':
                depth += 1
                if depth > 64:
                    raise ValueError('JSON 嵌套超过 64 层')
            elif char == ':':
                token += ' '
        used += len(token)
        if used > MAX_CHARS:
            raise ValueError('缩进后过长')
        parts.append(token)
        last = char
    return ''.join(parts)


# A deliberately small reading mode. No HTML/Markdown renderer, resource
# resolver, or link activation. Unrecognized syntax remains readable as text.
_INLINE = re.compile(r'`([^`]+)`|\*\*([^*]+)\*\*|(!?)\[([^\[\]]*)\]\([^()]*\)')
_BULLET = re.compile(r'^(\s*)[-+*]\s+(?:\[([ xX])\]\s+)?(.*)$')
_HEADING = re.compile(r'^ {0,3}(#{1,6})[ \t]+(.+)$')
_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')


def _literal(match):
    if match[1] is not None or match[2] is not None:
        return match[1] or match[2]
    if match[3]:
        return f'〔图片：{match[4]}〕' if match[4] else '〔图片〕'
    return match[4] or '〔链接〕'


def _markdown(source):
    fence = None
    result = []
    outline = []
    chars = units = 0

    def append(line):
        nonlocal chars, units
        result.append(line)
        chars += len(line) + 1
        units += (len(line) if line.isascii() else len(line.encode('utf-16-le')) // 2) + 1

    for line in source.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        marker = _FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
                append('')
            else:
                append('    ' + line)
            continue
        if marker:
            fence = marker[1]
            append('')
            continue
        if heading := _HEADING.match(line):
            if result and result[-1]:
                append('')
            title = heading[2].rstrip(' \t')
            before_hash = title.rstrip('#')
            if before_hash != title and before_hash.endswith((' ', '\t')):
                title = before_hash.rstrip(' \t')
            title = _INLINE.sub(_literal, title).strip()
            if title and len(outline) < MAX_HEADINGS and chars < MAX_CHARS:
                visible = title[:min(MAX_HEADING_CHARS, MAX_CHARS - chars - 1)]
                if visible:
                    outline.append({'title': visible, 'offset': units, 'level': len(heading[1])})
            append('▍' + title)
            continue
        elif bullet := _BULLET.match(line):
            icon = {None: '•', ' ': '☐', 'x': '☑', 'X': '☑'}[bullet[2]]
            line = f'{bullet[1]}{icon} {bullet[3]}'
        elif line.startswith('> '):
            line = '│ ' + line[2:]
        append(_INLINE.sub(_literal, line))
    return '\n'.join(result), outline


def _table(source, label, notices):
    rows = []
    width = used = 0
    delimiter = ',' if label == 'CSV' else '\t'
    columns_cut = rows_cut = False
    try:
        for record in csv.reader(io.StringIO(source, newline=''), delimiter=delimiter, strict=True):
            row = record[:MAX_COLUMNS] or ['']
            width = max(width, len(row))
            used += sum(map(len, row))
            if len(rows) >= MAX_ROWS or (len(rows) + 1) * width > MAX_CELLS or used > MAX_CHARS:
                if not rows:
                    notices.append('首行过长，仅显示原文')
                    return None, True
                notices.append(f'已截断，仅显示前 {len(rows)} 行')
                rows_cut = True
                break
            columns_cut |= len(record) > MAX_COLUMNS
            rows.append(row)
    except csv.Error:
        notices.append('引号不完整或字段过长，仅显示原文')
        return None, False
    if not rows:
        return None, False
    if columns_cut:
        notices.append(f'仅显示前 {MAX_COLUMNS} 列')
    return {'title': label + ' 表格', 'rows': rows}, rows_cut or columns_cut


def read_text(path: Path, *, encoding: str = 'auto') -> dict:
    suffix = path.suffix.casefold()
    label = suffix[1:].upper() if suffix in _TEXT_EXTENSIONS else _TEXT_FILENAMES.get(path.name.casefold())
    if not label:
        raise ValueError('不支持该文本格式')
    with read_stable_file(extended_path(path), _CHANGED) as (stream, size):
        if size > MAX_BYTES:
            raise ValueError('文本查看器支持最大 2 MiB 的文件')
        data = stream.read(size + 1)
        if len(data) != size:
            raise ValueError(_CHANGED)
    source, detected = decode_text(data, encoding)
    notices = [detected.label]
    source_limited = len(source) > MAX_CHARS
    limited = source_limited
    if suffix in ('.csv', '.tsv'):
        table, table_limited = _table(source, label, notices)
        limited = limited or table_limited
        if table:
            return dict(kind='table', sections=[table], notice=' · '.join(notices),
                        limited=table_limited, sourceLimited=source_limited, **detected.metadata())
    text = source[:MAX_CHARS]
    sections = []
    if not text:
        notices.append('文件为空')
    elif suffix in _MARKDOWN_EXTENSIONS:
        reading, outline = _markdown(text)
        section = {'title': 'Markdown 阅读', 'text': reading[:MAX_CHARS]}
        if outline:
            section['outline'] = outline
        sections.append(section)
        notices.append('简化阅读，不加载图片或链接')
        if len(reading) > MAX_CHARS:
            notices.append('阅读视图已截断')
            limited = True
    elif suffix == '.json' and not source_limited:
        try:
            sections.append({'title': 'JSON 缩进', 'text': _pretty_json(text)})
        except json.JSONDecodeError as error:
            notices.append(f'第 {error.lineno} 行第 {error.colno} 列格式有误，仅显示原文')
        except (ValueError, RecursionError):
            notices.append('不是标准 JSON、嵌套过深或缩进后过长，仅显示原文')
    if source_limited:
        notices.append(f'原文已截断，仅显示前 {MAX_CHARS} 字符')
    sections.append({'title': label + ' 原文', 'text': text})
    return dict(kind='text', sections=sections, notice=' · '.join(notices),
                limited=limited, sourceLimited=source_limited, **detected.metadata())
