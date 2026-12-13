"""Extract one local, half-open interval from an SRT or WebVTT track."""

from dataclasses import replace

from .core import extended_path, param, tool, truth
from .subtitle_split import SECONDS, TIME_MAP, vtt_cue_text
from .subtitles import Cue, MAX_TIMESTAMP, parse_time, read_subtitles, write_subtitles

MAX_BLOCKS = 100_000
MAX_OUTPUT_BYTES = 16 * 1024**2


def parse_boundary(raw, label):
    message = f'{label}须填写秒数或 HH:MM:SS.mmm 时间码，精度为毫秒'
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 48:
        raise ValueError(message)
    value = raw.strip()
    if SECONDS.fullmatch(value):
        whole, _, fraction = value.partition('.')
        result = int(whole) * 1000 + int(fraction.ljust(3, '0'))
    else:
        try:
            result = parse_time(value, 'srt' if ',' in value else 'vtt')
        except ValueError:
            raise ValueError(message) from None
    if not 0 <= result <= MAX_TIMESTAMP:
        raise ValueError(f'{label}超出字幕时间码范围')
    return result


def source_stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def clip_document(ctx, document, start, end, rebase):
    if len(document.blocks) > MAX_BLOCKS:
        raise ValueError('字幕及元数据块超过 10 万条')
    webvtt = document.format == 'vtt'
    if webvtt and any(TIME_MAP.match(line) for line in document.header[1:]):
        raise ValueError('不支持含 X-TIMESTAMP-MAP 的分段 WebVTT；请先使用独立字幕文件')
    offset = start if rebase else 0
    blocks = []
    seen_cue = False
    retained = trimmed = 0
    for block in document.blocks:
        ctx.check()
        if not isinstance(block, Cue):
            if seen_cue and block[0].strip() == 'STYLE':
                raise ValueError('WebVTT STYLE 块必须位于首条字幕前')
            blocks.append(block)
            continue
        seen_cue = True
        left, right = max(block.start, start), min(block.end, end)
        if left >= right:
            continue
        boundary_cut = left != block.start or right != block.end
        text = block.text
        if webvtt:
            # Validate retained internal marks even without a rebase but
            # preserve their original spelling when the time axis stays put.
            shifted = vtt_cue_text(block, offset, boundary_cut)
            if offset:
                text = shifted
        blocks.append(replace(block, start=left - offset, end=right - offset, text=text))
        retained += 1
        trimmed += boundary_cut
    if not retained:
        raise ValueError('所选时间范围内没有字幕')
    return replace(document, blocks=tuple(blocks)), retained, trimmed


@tool('subtitle.clip_range', '字幕', '截取字幕时间段', [
    param('start', '开始时间（秒或时间码）', '0'),
    param('end', '结束时间（秒或时间码）'),
    param('rebase_to_zero', '将截取起点移到 0 秒', 'false', 'bool'),
], maximum=1,
      description='保留 SRT/WebVTT 一个时间段内的字幕，跨界普通字幕裁到边界。默认保留原时间轴；'
                  '可把选区起点移到 0 秒。含 HLS 映射或跨边界逐字时间码的 WebVTT 不处理。')
def clip_subtitle_range(ctx, inputs, params):
    start = parse_boundary(params['start'], '开始时间')
    end = parse_boundary(params['end'], '结束时间')
    if end <= start:
        raise ValueError('结束时间必须晚于开始时间')
    rebase = truth(params['rebase_to_zero'])
    [source] = inputs
    path = extended_path(source)
    ctx.tick(0, 3, '读取源字幕')
    if path.suffix.lower() not in ('.srt', '.vtt') or not path.is_file():
        raise ValueError('请选择 SRT 或 WebVTT 字幕文件')
    stamp = source_stamp(path)
    document = read_subtitles(ctx, path)
    ctx.tick(1, 3, '截取指定时间段')
    result, retained, trimmed = clip_document(ctx, document, start, end, rebase)
    ctx.tick(2, 3, '写入字幕副本')
    target = ctx.path(f'clipped-subtitles.{document.format}')
    write_subtitles(ctx, result, extended_path(target), document.format)
    if target.stat().st_size > MAX_OUTPUT_BYTES:
        raise ValueError('字幕输出超过 16 MiB')
    try:
        unchanged = source_stamp(path) == stamp
    except OSError:
        unchanged = False
    if not unchanged:
        raise ValueError('原字幕在处理期间发生变化，请重试')
    ctx.result_details[target] = {'subtitle_clip': dict(source_start_ms=start, source_end_ms=end,
                                                         rebased=rebase, cue_count=retained,
                                                         clipped_boundary_count=trimmed)}
    ctx.tick(3, 3, '已生成截取字幕')
    return [target]
