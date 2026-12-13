"""Join local SRT clips at explicitly provided timeline offsets."""

from dataclasses import replace

from .core import extended_path, param, tool
from .subtitle_clip import parse_boundary, source_stamp
from .subtitle_split import CUT_SEPARATOR
from .subtitles import MAX_FILE_BYTES, MAX_TIMESTAMP, Subtitles, read_subtitles, write_subtitles

MAX_FILES = 16
MAX_INPUT_BYTES = 32 * 1024**2
MAX_OUTPUT_BYTES = 48 * 1024**2
MAX_CUES = 100_000


def parse_offsets(raw, count):
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 800:
        raise ValueError('请按输入顺序填写每个片段的起点，例如 0,12.5,00:01:10.125')
    values = CUT_SEPARATOR.split(raw.strip())
    if len(values) != count or any(not value for value in values):
        raise ValueError(f'须按输入顺序填写 {count} 个起点；使用秒数或带小数点的时间码，并以逗号分隔')
    offsets = [parse_boundary(value, f'第 {index} 份起点') for index, value in enumerate(values, 1)]
    if any(left >= right for left, right in zip(offsets, offsets[1:])):
        raise ValueError('片段起点须按输入顺序严格递增')
    return offsets


def verify_sources(ctx, versions):
    for ordinal, (path, expected) in enumerate(versions, 1):
        ctx.check()
        try:
            current = source_stamp(path)
        except OSError:
            current = None
        if current != expected:
            raise ValueError(f'第 {ordinal} 份字幕已变化，请重试')


def append_segment(ctx, path, ordinal, start, next_start, target):
    document = read_subtitles(ctx, path)
    previous_start = -1
    for cue in document.blocks:
        ctx.check()
        if len(target) >= MAX_CUES:
            raise ValueError('合并字幕超过 10 万条上限')
        if cue.start < previous_start:
            raise ValueError(f'第 {ordinal} 份 SRT 的条目没有按起始时间排序')
        previous_start = cue.start
        shifted_end = cue.end + start
        if shifted_end > MAX_TIMESTAMP:
            raise ValueError(f'第 {ordinal} 份 SRT 移位后超出时间码范围')
        if next_start is not None and shifted_end > next_start:
            raise ValueError(f'第 {ordinal} 份 SRT 有字幕延伸到下一片段起点之后；请核对起点或先裁剪片段')
        # Keep authored overlaps within this clip (for example dual speakers)
        # and preserve each cue's settings, text, and exact duration.
        target.append(replace(cue, start=cue.start + start, end=shifted_end))
    return len(document.blocks)


@tool('subtitle.join_segments', '字幕', '按起点拼接 SRT', [
    param('offsets', '每份起点（秒或时间码，例如 0,12.5）'),
], minimum=2, maximum=MAX_FILES,
      description='按所选文件顺序，为每份 SRT 指定绝对起点并平移原时间码。'
                  '起点须严格递增，上一份字幕不能越过下一份起点。保留片内空白和重叠，不自动估算片长。')
def join_subtitle_segments(ctx, inputs, params):
    offsets = parse_offsets(params['offsets'], len(inputs))
    versioned = []
    total_bytes = 0
    for ordinal, source in enumerate(inputs, 1):
        ctx.check()
        path = extended_path(source)
        if path.suffix.lower() != '.srt' or not path.is_file():
            raise ValueError(f'第 {ordinal} 份输入须为 SRT 文件')
        version = source_stamp(path)
        total_bytes += version[2]
        if version[2] > MAX_FILE_BYTES or total_bytes > MAX_INPUT_BYTES:
            raise ValueError('SRT 输入每份不得超过 8 MiB，全部不得超过 32 MiB')
        versioned.append((path, version))
    blocks = []
    timeline = []
    total_steps = len(inputs) + 1
    for index, ((path, _), start) in enumerate(zip(versioned, offsets)):
        ctx.tick(index, total_steps, f'处理第 {index + 1} 份 SRT')
        next_start = offsets[index + 1] if index + 1 < len(offsets) else None
        count = append_segment(ctx, path, index + 1, start, next_start, blocks)
        timeline.append(dict(offset_ms=start, cue_count=count))
    verify_sources(ctx, versioned)
    ctx.tick(len(inputs), total_steps, '写入拼接字幕')
    output = ctx.path('joined-segments.srt')
    write_subtitles(ctx, Subtitles('srt', (), tuple(blocks)), extended_path(output), 'srt')
    if output.stat().st_size > MAX_OUTPUT_BYTES:
        raise ValueError('拼接结果超过 48 MiB 上限')
    verify_sources(ctx, versioned)
    ctx.result_details[output] = {'subtitle_join': dict(parts=timeline, cue_count=len(blocks))}
    ctx.tick(total_steps, total_steps, '已生成拼接字幕')
    return [output]
