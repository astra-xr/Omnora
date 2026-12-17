"""Partition UTF-8 Markdown by physical ATX headings without rewriting any bytes."""

import codecs
import json
import re

from .core import choice, extended_path, param, tool
from .file_snapshot import read_stable_file
from .text_source import BINARY_CONTROLS, NON_TEXT_SIGNATURES, local_text_path


EXTENSIONS = frozenset({'.md', '.markdown', '.mdown', '.mkd'})
MAX_BYTES = 16 * 1024**2
MAX_LINES = 1_000_000
MAX_PARTS = 200
BLOCK = 256 * 1024
LEVELS = ('1', '2', '3', '4', '5', '6')
LOCAL_ONLY = 'Markdown 按标题拆分只接受本机文件及输出目录，不支持网址、设备或网络共享'
CHANGED = 'Markdown 文件在读取期间发生变化或不是普通文件，请重新选择'
_END = re.compile(rb'\r\n|\r|\n|\Z')
_ATX = re.compile(rb' {0,3}(#{1,6})(?=[ \t]|\Z)')
_FENCE = re.compile(rb' {0,3}(`{3,}|~{3,})')
_SPACE = re.compile(rb'[ \t]*')


def local_path(value, *, allow_missing=False):
    return local_text_path(value, allow_missing=allow_missing, message=LOCAL_ONLY)


def check_markdown(raw):
    # UTF-8 guarantees ASCII delimiters cannot hide in multibyte sequences.
    # Skip only an initial BOM for syntax recognition, never for slicing.
    start = len(codecs.BOM_UTF8) if raw.startswith(codecs.BOM_UTF8) else 0
    if raw.startswith(NON_TEXT_SIGNATURES, start):
        raise ValueError('文件内容不是可处理的 Markdown 纯文本')
    try:
        if BINARY_CONTROLS.search(raw.decode('utf-8')):
            raise ValueError('文件包含二进制内容或不支持的控制字符')
    except UnicodeDecodeError:
        raise ValueError('请输入 UTF-8 编码的 Markdown，可带 BOM') from None

    return start


def _sections(ctx, raw, level, higher):
    start = check_markdown(raw)
    parts = []
    fence = None
    line = 0
    for boundary in _END.finditer(raw, start):
        if start == len(raw):
            break  # No extra physical line after a terminal line break.
        line += 1
        if line > MAX_LINES:
            raise ValueError('源文件超过 100 万物理行')
        if line % 1024 == 0:
            ctx.check()
        end = boundary.start()
        marker = _FENCE.match(raw, start, end)
        if marker:
            token = raw[marker.start(1)]
            width = marker.end(1) - marker.start(1)
            if fence:
                if token == fence[0] and width >= fence[1] and _SPACE.fullmatch(raw, marker.end(), end):
                    fence = None
            elif token != ord('`') or raw.find(b'`', marker.end(), end) < 0:
                # A backtick opener cannot have another backtick in its info string.
                fence = (token, width)
        elif not fence and (heading := _ATX.match(raw, start, end)):
            depth = len(heading[1])
            if depth == level or (higher and depth < level):
                if not parts and line > 1:
                    parts.append((0, 1, 0))  # A separate, lossless preamble.
                parts.append((start if line > 1 else 0, line, depth))
                if len(parts) > MAX_PARTS:
                    raise ValueError('含前言最多拆分 200 份，请选择更高层的标题')
        start = boundary.end()

    if not parts:
        raise ValueError('未找到所选级别的 ATX 标题，请核对级别和 # 后的空格')
    if len(parts) == 1:
        raise ValueError('所选级别只能得到一份，无法拆分；请选择其他标题级别')
    parts.append((len(raw), line + 1, 0))  # Exclusive end of the final section.
    return parts


def check_section_boundaries(ctx, raw, offsets):
    """Replay the splitter, not just a filename check. The first part may be a preamble."""
    levels = set()
    for start in offsets[1:]:
        if raw[start - 1] not in (10, 13):
            raise ValueError('编号章节之间缺少原始换行，请核对后重试')
        end = _END.search(raw, start).start()
        heading = _ATX.match(raw, start, end)
        if not heading:
            raise ValueError('除首份外，每一份都应直接以 # 标题开头，不应另加 BOM')
        levels.add(len(heading[1]))

    # Mixed levels imply include_higher. With just one level, exact
    # splitting works even if the first part starts with a higher title.
    parts = _sections(ctx, raw, max(levels), len(levels) > 1)
    if [part[0] for part in parts[:-1]] != offsets:
        raise ValueError('编号文件与标题拆分边界不符，请核对标题、围栏和章节顺序')


def _write(ctx, name, content):
    output = ctx.path(name)
    view = memoryview(content)
    with extended_path(output).open('xb') as dest:
        for offset in range(0, len(view), BLOCK):
            ctx.check()
            chunk = view[offset:offset + BLOCK]
            if dest.write(chunk) != len(chunk):
                raise OSError('Markdown 拆分结果未写入完整')
    return output


@tool('doc.split_markdown', '文档', 'Markdown 按标题拆分', [
    param('level', '标题级别（1 为 #，2 为 ##）', '2', 'choice', list(LEVELS)),
    param('include_higher', '遇到更高层标题也拆分', 'false', 'bool'),
    param('include_index', '另存匿名行号索引 JSON', 'false', 'bool'),
], maximum=1, description='把一份 UTF-8 Markdown 讲义按指定级别的 # 标题拆成编号副本。'
                          '保留前言、原换行与围栏代码块，不改写相对链接。')
def split_markdown(ctx, inputs, params):
    level = int(choice(params, 'level', LEVELS))
    higher = choice(params, 'include_higher', ('true', 'false')) == 'true'
    index = choice(params, 'include_index', ('true', 'false')) == 'true'
    source = local_path(str(inputs[0]))
    if source.suffix.lower() not in EXTENSIONS:
        raise ValueError('请选择 Markdown 文件（MD、MARKDOWN、MDOWN、MKD）')
    local_path(str(ctx.root))
    ctx.tick(0, 1, '正在检查 Markdown 标题和代码围栏')
    outputs, rows = [], []
    with read_stable_file(source, CHANGED, validate=local_path) as (stream, size):
        if size > MAX_BYTES:
            raise ValueError('单份 Markdown 不得超过 16 MiB')
        raw = stream.read(size)
        if len(raw) != size:
            raise ValueError(CHANGED)
        parts = _sections(ctx, raw, level, higher)
        view = memoryview(raw)
        count = len(parts) - 1
        total = count + int(index) + 1
        for ordinal, ((start, first, depth), (end, following, _)) in enumerate(zip(parts, parts[1:]), 1):
            ctx.tick(ordinal - 1, total, f'正在写入第 {ordinal}/{count} 份 Markdown')
            outputs.append(_write(ctx, f'section-{ordinal:03d}.md', view[start:end]))
            if index:
                rows.append(dict(part=ordinal, level=depth, start_line=first, end_line=following - 1))
        if index:
            ctx.tick(count, total, '正在写入匿名行号索引')
            data = json.dumps({'sections': rows}, indent=2).encode('utf-8')
            outputs.append(_write(ctx, 'section-index.json', data))

        # Recheck content too: restoring file size and mtime can hide edits.
        ctx.tick(total - 1, total, '正在核对源文件')
        stream.seek(0)
        for offset in range(0, size, BLOCK):
            ctx.check()
            if stream.read(min(BLOCK, size - offset)) != view[offset:offset + BLOCK]:
                raise ValueError(CHANGED)
    ctx.tick(total, total, f'已按标题拆分为 {count} 份 Markdown')
    return outputs
