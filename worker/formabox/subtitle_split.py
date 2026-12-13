"""Split SRT / WebVTT tracks at explicit video cut points without rereading media."""

from bisect import bisect_left, bisect_right
from dataclasses import replace
import re

from .core import param, tool
from .subtitles import Cue, MAX_TIMESTAMP, format_time, parse_time, read_subtitles, write_subtitles

MAX_CUTS = 31
MAX_OUTPUT_BYTES = 32 * 1024**2
MAX_OUTPUT_BLOCKS = 250000
CUT_SEPARATOR = re.compile(r'\s*[,，、;；]\s*|\s+')
SECONDS = re.compile(r'[0-9]{1,10}(?:\.[0-9]{1,3})?')
VTT_TAG = re.compile(r'<([0-9][^<>\r\n]*)>')
TIME_MAP = re.compile(r'\s*X-TIMESTAMP-MAP(?:\s|=|:|$)', re.IGNORECASE)


def parse_cuts(raw):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 768:
        raise ValueError('请输入 1–31 个切点（秒或 HH:MM:SS.mmm）')
    tokens = CUT_SEPARATOR.split(raw.strip())
    if not 1 <= len(tokens) <= MAX_CUTS or any(not token for token in tokens):
        raise ValueError('请输入 1–31 个切点，用逗号、分号或空白分隔')
    cuts = []
    for token in tokens:
        if SECONDS.fullmatch(token):
            whole, _, fraction = token.partition('.')
            value = int(whole) * 1000 + int(fraction.ljust(3, '0'))
        else:
            value = parse_time(token, 'vtt')
        if not (cuts[-1] if cuts else 0) < value <= MAX_TIMESTAMP:
            raise ValueError('切点应大于 0 秒、严格递增且不重复')
        cuts.append(value)
    return cuts


def vtt_cue_text(cue, offset, crosses_cut):
    if crosses_cut and VTT_TAG.search(cue.text):
        raise ValueError('切点跨过含内部时间码的 WebVTT 字幕；请移开切点，避免改变逐字显示')
    previous = cue.start

    def rebase(match):
        nonlocal previous
        value = parse_time(match[1], 'vtt')
        if not previous < value < cue.end:
            raise ValueError('WebVTT 内部时间码必须严格递增并位于字幕起止时间内')
        previous = value
        return '<' + format_time(value - offset, 'vtt') + '>'

    return VTT_TAG.sub(rebase, cue.text)


def split_document(ctx, document, cuts):
    if document.format == 'vtt' and any(TIME_MAP.match(line) for line in document.header[1:]):
        raise ValueError('不支持含 X-TIMESTAMP-MAP 的分段 WebVTT；请先使用独立字幕文件')
    starts, ends = (0, *cuts), (*cuts, MAX_TIMESTAMP)
    parts = [[] for _ in starts]
    counts = [0] * len(starts)
    output_blocks = 0
    seen_cue = False
    for block in document.blocks:
        ctx.check()
        if not isinstance(block, Cue):
            if seen_cue and block[0].strip() == 'STYLE':
                raise ValueError('WebVTT STYLE 块必须位于首条字幕前')
            output_blocks += len(parts)
            if output_blocks > MAX_OUTPUT_BLOCKS:
                raise ValueError('拆分后的字幕条目过多，请减少切点')
            for part in parts:
                part.append(block)
            continue
        seen_cue = True
        # Half-open intervals: an ending at the cut stays on the left; a start goes right.
        first = bisect_right(cuts, block.start)
        last = bisect_left(cuts, block.end)
        output_blocks += last - first + 1
        if output_blocks > MAX_OUTPUT_BLOCKS:
            raise ValueError('拆分后的字幕条目过多，请减少切点')
        text = vtt_cue_text(block, starts[first], first != last) if document.format == 'vtt' else block.text
        for index in range(first, last + 1):
            start = max(block.start, starts[index]) - starts[index]
            end = min(block.end, ends[index]) - starts[index]
            parts[index].append(replace(block, start=start, end=end, text=text))
            counts[index] += 1
    return starts, ends, parts, counts


@tool('subtitle.split_at', '字幕', '按切点拆字幕',
      [param('cuts', '切点（秒或 HH:MM:SS.mmm，用逗号分隔）')], maximum=1,
      description='将 SRT 或 WebVTT 按 1–31 个递增切点分段。每段以起点为零，跨边界的普通字幕在两侧裁剪保留；空段不生成文件，编号仍对应原分段。')
def split_subtitles_at(ctx, inputs, params):
    cuts = parse_cuts(params['cuts'])
    document = read_subtitles(ctx, inputs[0])
    starts, ends, parts, counts = split_document(ctx, document, cuts)
    outputs = []
    size = 0
    for index, (part, count) in enumerate(zip(parts, counts)):
        ctx.tick(index, len(parts), f'第 {index + 1} 段')
        if not count:
            continue
        destination = ctx.path(f'segment-{index + 1:02d}.{document.format}')
        write_subtitles(ctx, replace(document, blocks=tuple(part)), destination, document.format)
        size += destination.stat().st_size
        if size > MAX_OUTPUT_BYTES:
            raise ValueError('拆分输出超过 32 MiB，请减少切点')
        ctx.result_details[destination] = {'subtitle_segment': {
            'ordinal': index + 1, 'source_start_ms': starts[index],
            'source_end_ms': ends[index] if index < len(cuts) else None,
            'cue_count': count,
        }}
        outputs.append(destination)
    return outputs
