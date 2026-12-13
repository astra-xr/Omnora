"""Search physical TXT lines and return bounded, de-duplicated context snippets."""

import codecs
from collections import deque
import os
from stat import S_ISREG

from .core import choice, extended_path, integer, param, report, tool
from .text_extract_lines import ENCODINGS, LINEBREAK, MAX_BYTES, MAX_LINES, file_stamp

MAX_QUERY = 256
MAX_CONTEXT = 20
MAX_SAMPLES = 1000
SNIPPET_CHARS = 320


def read_text(ctx, source, encoding):
    if source.suffix.lower() != '.txt' or not source.is_file():
        raise ValueError('请选择普通 TXT 文件')
    ctx.check()
    with source.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if not S_ISREG(opened.st_mode) or opened.st_size > MAX_BYTES:
            raise ValueError('请输入不超过 16 MiB 的普通 TXT 文件')
        raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('源文本超过 16 MiB')
        stamp = file_stamp(opened)
        if file_stamp(os.fstat(stream.fileno())) != stamp:
            raise ValueError('源文本在读取期间发生变化，请重试')
    if encoding == 'gb18030' and raw.startswith(codecs.BOM_UTF8):
        raise ValueError('文件含 UTF-8 BOM，请选择 utf-8')
    if encoding == 'utf-16' and not raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        raise ValueError('UTF-16 文本需要 BOM')
    try:
        text = raw.decode(encoding)
    except UnicodeError:
        raise ValueError('源文本不符合所选编码') from None
    if '\0' in text:
        raise ValueError('源文本含 NUL 空字符')
    return text, stamp


def physical_lines(text):
    start = 0
    for end in LINEBREAK.finditer(text):
        yield text[start:end.start()], end[0]
        start = end.end()
    if start < len(text):
        yield text[start:], ''


def match_position(body, needle, ignore_case):
    if not ignore_case:
        return body.find(needle)
    folded = body.casefold()
    position = folded.find(needle)
    if position < 0 or len(folded) == len(body):
        return position
    # Unicode case folding can expand a code point (for example, ß to ss).
    # Convert the first match back to its column in the original line.
    consumed = 0
    for column, char in enumerate(body):
        consumed += len(char.casefold())
        if consumed > position:
            return column
    return -1


def search(ctx, text, query, context, ignore_case):
    needle = query.casefold() if ignore_case else query
    previous = deque(maxlen=context)
    blocks = []
    scanned = matched = displayed = selected = last_selected = line_end = 0

    def add(n, body, ending, match):
        nonlocal selected, displayed, last_selected
        if n <= last_selected:
            return
        last_selected = n
        selected += 1
        if displayed >= MAX_SAMPLES:
            return
        if not blocks or n > blocks[-1]['lines'][-1]['line'] + 1:
            blocks.append({'lines': []})
        start = min(max(0, match - 32), max(0, len(body) - SNIPPET_CHARS))
        # A match's first character is always present, even when a very
        # long case-folded match does not fit entirely inside the snippet.
        blocks[-1]['lines'].append(dict(line=n, match=match >= 0, column_start=start + 1,
                                       text=body[start:start + SNIPPET_CHARS], ending=ending,
                                       clipped=bool(start or len(body) > SNIPPET_CHARS)))
        displayed += 1

    for scanned, (body, ending) in enumerate(physical_lines(text), 1):
        if scanned > MAX_LINES:
            raise ValueError('源文本最多支持 100 万行')
        if scanned % 512 == 0:
            ctx.check()
        location = match_position(body, needle, ignore_case)
        if location >= 0:
            matched += 1
            if previous and previous[-1][0] > last_selected:
                for line, earlier, separator in previous:
                    add(line, earlier, separator, -1)
            line_end = scanned + context
        if scanned <= line_end:
            add(scanned, body, ending, location)
        previous.append((scanned, body, ending))
    return dict(schema_version=1, lines_read=scanned, matching_lines=matched,
                selected_lines=selected, shown_lines=displayed, omitted_lines=selected - displayed,
                context=context, ignore_case=ignore_case, blocks=blocks,
                notice='按 CRLF、LF 或 CR 识别物理行。每行只统计一次，合并相邻或重叠的上下文；最多输出 1000 行，'
                       '每行最多 320 个字符。文本片段可能含隐私，不自动附加源文件名、路径或查询词。'
                       '忽略大小写时使用 Unicode casefold，不做 Unicode 规范化。')


@tool('text.find_context', '文档', '文本查找与上下文', [
    param('query', '查找文字（按字面匹配，非正则）'),
    param('context', '前后各保留几行（0–20）', '2', 'number'),
    param('ignore_case', '忽略大小写', 'false', 'bool'),
    param('encoding', '源文件编码（UTF-16 须有 BOM）', 'utf-8', 'choice', list(ENCODINGS)),
], maximum=1, description='在 TXT 中查找文字，输出命中行号和合并后的上下文 JSON。保留原换行类型；'
                           '不附带源路径、文件名或查询词，正文片段可能含有隐私。')
def find_context(ctx, inputs, params):
    query = params['query']
    if not isinstance(query, str) or not 1 <= len(query) <= MAX_QUERY or any(c in query for c in '\r\n\0'):
        raise ValueError('请填写 1–256 个字符的单行查找文字')
    settings = (integer(params, 'context', 0, MAX_CONTEXT),
                choice(params, 'ignore_case', ('true', 'false')) == 'true')
    encoding = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    source = extended_path(inputs[0])
    ctx.tick(0, 2, '读取 TXT')
    text, stamp = read_text(ctx, source, encoding)
    ctx.tick(1, 2, '查找文本及上下文')
    payload = search(ctx, text, query, *settings)
    ctx.check()
    outputs = report(ctx, 'text-find-context.json', payload)
    ctx.tick(2, 2, '已生成文本查找报告')
    try:
        unchanged = file_stamp(source.stat()) == stamp
    except OSError:
        unchanged = False
    if not unchanged:
        raise ValueError('源文本在查找期间发生变化，请重试')
    return outputs
