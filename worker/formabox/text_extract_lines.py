"""Select exact physical TXT lines without loading or rewriting the source."""

import codecs
import io
import os
import re

from .core import choice, extended_path, param, tool

MAX_BYTES = 16 * 1024**2
MAX_OUTPUT = 32 * 1024**2
MAX_LINES = 1_000_000
MAX_RANGES = 200
CHUNK_BYTES = 64 * 1024
ENCODINGS = {'utf-8': 'utf-8-sig', 'gb18030': 'gb18030', 'utf-16': 'utf-16'}
LINEBREAK = re.compile(r'\r\n|[\r\n]')
RANGE = re.compile(r'([0-9]{1,7})(?:\s*-\s*([0-9]{1,7}))?')
TRANSLATION = str.maketrans('，、；;－–—~～０１２３４５６７８９',
                            ',,,,' + '-' * 5 + '0123456789')


def parse_ranges(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise ValueError('请填写行号范围，例如 2,5-8；最多 200 段')
    entries = value.translate(TRANSLATION).split(',')
    if len(entries) > MAX_RANGES:
        raise ValueError('每次最多选择 200 段行号')
    intervals = []
    for entry in entries:
        match = RANGE.fullmatch(entry.strip())
        if not match:
            raise ValueError('行号范围无效，请使用 2,5-8 这样的格式')
        first = int(match[1])
        last = int(match[2]) if match[2] is not None else first
        if not 1 <= first <= last <= MAX_LINES:
            raise ValueError('行号必须在 1 至 1000000 之间，范围不能倒序')
        intervals.append((first, last))
    selected = []
    for first, last in sorted(intervals):
        if selected and first <= selected[-1][1] + 1:
            previous_start, previous_end = selected[-1]
            selected[-1] = previous_start, max(previous_end, last)
        else:
            selected.append((first, last))
    return selected


def file_stamp(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


class LineSelection:
    def __init__(self, ctx, intervals, stream):
        self.ctx = ctx
        self.intervals = intervals
        self.stream = stream
        self.line = 1
        self.has_unterminated_line = False
        self.interval = 0
        self.written = len(codecs.BOM_UTF8)

    def _part(self, text, start, end):
        if self.line > MAX_LINES:
            raise ValueError('源文本超过 100 万行上限')
        while self.interval < len(self.intervals) and self.intervals[self.interval][1] < self.line:
            self.interval += 1
        if self.interval < len(self.intervals) and self.intervals[self.interval][0] <= self.line:
            data = text[start:end].encode('utf-8')
            self.written += len(data)
            if self.written > MAX_OUTPUT:
                raise ValueError('提取结果超过 32 MiB 上限')
            self.stream.write(data)

    def consume(self, text):
        if '\0' in text:
            raise ValueError('源文件含 NUL，不是支持的纯文本')
        position = 0
        for match in LINEBREAK.finditer(text):
            if self.line % 512 == 0:
                self.ctx.check()
            self._part(text, position, match.end())
            position = match.end()
            self.line += 1
            self.has_unterminated_line = False
        if position < len(text):
            self._part(text, position, len(text))
            self.has_unterminated_line = True

    def finish(self):
        actual = self.line - 1 + self.has_unterminated_line
        if self.intervals[-1][1] > actual:
            raise ValueError(f'所选行号超出源文本范围（实际 {actual} 行）')


@tool('text.extract_lines', '文档', '按行号提取文本', [
    param('ranges', '行号或范围，例如 2,5-8'),
    param('encoding', '源文件编码（UTF-16 须有 BOM）', 'utf-8', 'choice', list(ENCODINGS)),
], minimum=1, maximum=1,
      description='从 TXT 中提取选定行，按源文件顺序输出并去除重复范围。保留所选行及原换行，存为新 UTF-8 BOM 文本。')
def extract_lines(ctx, inputs, params):
    intervals = parse_ranges(params['ranges'])
    encoding = ENCODINGS[choice(params, 'encoding', tuple(ENCODINGS))]
    [source] = inputs
    source = extended_path(source)
    if source.suffix.lower() != '.txt' or not source.is_file():
        raise ValueError('请选择 TXT 文件')
    target = ctx.path('extracted-lines.txt')
    # With translation disabled the incremental reader defers a trailing CR
    # until it sees whether the next chunk starts with LF, retaining the exact
    # line ending instead of inventing a new logical row at a chunk boundary.
    decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder(encoding)(), False)
    with source.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if opened.st_size > MAX_BYTES:
            raise ValueError('源文件超过 16 MiB 上限')
        if encoding == 'gb18030' and stream.peek(3)[:3].startswith(codecs.BOM_UTF8):
            raise ValueError('源文件含 UTF-8 BOM，请选择 utf-8')
        total = max(1, opened.st_size)
        ctx.tick(0, total, '正在读取 TXT')
        processed = 0
        progress_mark = 1024**2
        with extended_path(target).open('xb') as output:
            output.write(codecs.BOM_UTF8)
            selection = LineSelection(ctx, intervals, output)
            while True:
                ctx.check()
                block = stream.read(min(CHUNK_BYTES, MAX_BYTES - processed + 1))
                processed += len(block)
                if processed > MAX_BYTES:
                    raise ValueError('源文件超过 16 MiB 上限')
                try:
                    text = decoder.decode(block, final=not block)
                except UnicodeError:
                    raise ValueError('源文本不是所选编码（UTF-16 需有 BOM）') from None
                selection.consume(text)
                if not block:
                    break
                if processed >= progress_mark:
                    ctx.tick(min(processed, total), total, '正在提取指定行')
                    progress_mark = processed + 1024**2
            selection.finish()
        if file_stamp(os.fstat(stream.fileno())) != file_stamp(opened):
            raise ValueError('源文本在提取期间发生变化，请重试')
    try:
        unchanged = file_stamp(source.stat()) == file_stamp(opened)
    except OSError:
        unchanged = False
    if not unchanged:
        raise ValueError('源文本在提取期间发生变化，请重试')
    ctx.tick(total, total, '已提取指定行')
    return [target]
