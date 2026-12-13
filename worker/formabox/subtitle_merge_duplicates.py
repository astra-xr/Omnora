"""Merge identical adjacent subtitle cues without changing unrelated timing."""

from dataclasses import replace
import re

from .core import extended_path, integer, param, tool
from .subtitles import Cue, MAX_FILE_BYTES, read_subtitles, write_subtitles

MAX_BLOCKS = 100_000
MAX_GAP_MS = 1_000
# A WebVTT cue with an internal timestamp can reveal different fragments
# across its interval, so sharing text doesn't make display identical.
VTT_TIMED_TAG = re.compile(r'<[0-9]')


def stamp(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def can_share_interval(cue, format):
    if not cue.text.strip():
        return False
    return format != 'vtt' or not (cue.identifier or VTT_TIMED_TAG.search(cue.text))


def merge_duplicates(ctx, document, gap_ms):
    if len(document.blocks) > MAX_BLOCKS:
        raise ValueError('字幕及元数据块超过 10 万条')
    blocks = []
    retained = removed = 0
    previous = None
    previous_start = -1
    for block in document.blocks:
        ctx.check()
        if not isinstance(block, Cue):
            blocks.append(block)
            previous = None  # Do not cross NOTE, STYLE or REGION.
            continue
        if (previous is not None and block.start >= previous_start
                and block.start - previous.end <= gap_ms
                and block.text == previous.text and block.settings == previous.settings
                and can_share_interval(block, document.format)):
            previous = replace(previous, end=max(previous.end, block.end))
            blocks[-1] = previous
            removed += 1
        else:
            blocks.append(block)
            retained += 1
            previous = block if can_share_interval(block, document.format) else None
        previous_start = block.start
    return replace(document, blocks=tuple(blocks)), retained, removed


@tool('subtitle.merge_duplicates', '字幕', '合并相邻同文字幕', [
    param('gap_ms', '可填补的最大间隔（毫秒）', '0', 'number'),
], maximum=1,
      description='正文及显示设置相同、相邻且相接或重叠时才合并。可指定最多 1000 毫秒的空档，合并后会连续显示。'
                  '保留 WebVTT 标识、逐字时间码和元数据；有改动时 SRT 重新编号，其他字幕时间不变。')
def merge_subtitle_duplicates(ctx, inputs, params):
    gap_ms = integer(params, 'gap_ms', 0, MAX_GAP_MS)
    [source] = inputs
    src = extended_path(source)
    ctx.tick(0, 3, '读取字幕')
    if not src.is_file() or src.suffix.lower() not in ('.srt', '.vtt'):
        raise ValueError('请选择 SRT 或 WebVTT 字幕文件')
    version = stamp(src)
    if version[2] > MAX_FILE_BYTES:
        raise ValueError('原字幕不能超过 8 MiB')
    document = read_subtitles(ctx, src)
    ctx.tick(1, 3, '检查相邻同文字幕')
    merged, retained, removed = merge_duplicates(ctx, document, gap_ms)
    ctx.tick(2, 3, '写入字幕副本')
    target = ctx.path(f'merged-duplicates.{document.format}')
    if removed:
        write_subtitles(ctx, merged, extended_path(target), document.format)
    else:
        # A real no-op preserves original encoding, timecode spelling,
        # separators and numbered cues instead of reserializing them.
        with src.open('rb') as input_stream, extended_path(target).open('xb') as output_stream:
            remaining = version[2]
            while block := input_stream.read(min(1024**2, remaining + 1)):
                ctx.check()
                if len(block) > remaining:
                    raise ValueError('原字幕在处理期间发生变化，请重试')
                remaining -= len(block)
                output_stream.write(block)
            if remaining:
                raise ValueError('原字幕在处理期间发生变化，请重试')
    if version != stamp(src):
        raise ValueError('原字幕在处理期间发生变化，请重试')
    ctx.result_details[target] = {'subtitle_duplicate_merge': {
        'input_cues': retained + removed, 'output_cues': retained, 'merged_away': removed,
    }}
    ctx.tick(3, 3, '已生成字幕副本')
    return [target]
