"""Audio timelines, editable captions and subtitle tracks in local media."""

from array import array
import json
import os
import re
import sys
import tempfile

from .core import choice, exe, integer, number, param, tool, truth
from .mediaops import AUDIO, ff, ffmpeg_input
from .media_sandbox import run_ffmpeg
from .subtitles import Cue, MAX_TIMESTAMP, Subtitles, convert_text, read_subtitles, write_subtitles

STREAM = re.compile(r'^\s*Stream #0:(\d+)(?:\[[^\]]*\])?(?:\(([^)]*)\))?: (Video|Audio|Subtitle): (\w+)([^\n]*)',
                    re.MULTILINE)
TEXT_CODECS = {'ass', 'ssa', 'subrip', 'mov_text', 'webvtt', 'text', 'srt', 'ttml'}


def media_info(ctx, path):
    log = run_ffmpeg(ctx, [*ffmpeg_input(path)[:2], '-loglevel', 'info', '-nostdin', '-protocol_whitelist', 'file,pipe',
                   '-i', path, '-map', '0:v?', '-map', '0:a?', '-t', '0', '-f', 'null', '-'], source=path, timeout=20)
    source = log.partition('Stream mapping:')[0]
    match = re.search(r'^  Duration: (\d+):(\d+):(\d+(?:\.\d+)?)', source, re.MULTILINE)
    if not match:
        raise ValueError('无法读取媒体时长')
    hours, minutes, seconds = map(float, match.groups())
    duration = hours * 3600 + minutes * 60 + seconds
    if not .03 <= duration <= 8 * 3600:
        raise ValueError('媒体时长应为 0.03 秒至 8 小时')
    tracks = {'Video': [], 'Audio': [], 'Subtitle': []}
    for stream, lang, kind, codec, details in STREAM.findall(source):
        group = tracks[kind]
        frame_rate = re.search(r'([\d.]+) fps\b', details)
        group.append(dict(index=len(group), stream=int(stream), codec=codec, language=(lang or '')[:32],
                          fps=float(frame_rate[1]) if frame_rate else 0))
    if not (tracks['Video'] or tracks['Audio']):
        raise ValueError('没有找到可读音轨或画面')
    return duration, tracks


def audio_range(params, duration):
    start = number(params, 'start', 0, duration)
    end = duration if str(params.get('end', '')) == '' else number(params, 'end', 0, duration)
    if end - start < .02:
        raise ValueError('至少选择 0.02 秒音频')
    return start, end - start


def waveform(ctx, path, track, duration):
    if duration > 7200:
        raise ValueError('波形支持最长 2 小时')
    rate = min(8000, max(1000, int(2_000_000 / duration)))
    with tempfile.TemporaryFile() as pcm:
        run_ffmpeg(ctx, [*ffmpeg_input(path), '-map', f'0:a:{track}', '-vn', '-ac', '1',
                 '-ar', str(rate), '-acodec', 'pcm_s16le', '-f', 's16le', 'pipe:1'],
                source=path, stdout_file=pcm, timeout=240)
        pcm.seek(0, os.SEEK_END)
        count = pcm.tell() // 2
        pcm.seek(0)
        if not count:
            raise ValueError('音轨没有可读取的样本')
        step = max(1, (count + 799) // 800)
        peaks = []
        while block := pcm.read(step * 2):
            ctx.check()
            samples = array('h', block)
            if sys.byteorder != 'little':
                samples.byteswap()
            peaks.append(round(max(abs(min(samples)), abs(max(samples))) / 32768, 4))
    return peaks


@tool('audio.timeline', '音频', '音轨波形与选段',
      [param('track', '音轨索引（从 0 开始）', '0', 'number'), param('start', '起点秒', '0', 'number'),
       param('end', '终点秒（空为结尾）', ''), param('format', '输出格式', 'wav', 'choice', ['wav', 'flac', 'mp3']),
       param('gain', '增益 dB', '0', 'number')], maximum=1, engines=['ffmpeg'],
      description='按实际音轨显示波形，试听、剪切所选区域并另存音频。')
def audio_timeline(ctx, inputs, params):
    source = inputs[0]
    duration, tracks = media_info(ctx, source)
    track = integer(params, 'track', 0, len(tracks['Audio'])-1)
    start, length = audio_range(params, duration)
    fmt = choice(params, 'format', ('wav', 'flac', 'mp3'))
    gain = number(params, 'gain', -36, 18)
    return [ff(ctx, source, ctx.path(f'选段.{fmt}'), ['-map', f'0:a:{track}', '-vn', '-ss', str(start),
               '-t', str(length), '-af', f'volume={gain}dB', *AUDIO[fmt]])]


@tool('subtitle.extract', '视频', '提取视频内嵌字幕',
      [param('track', '字幕轨索引（从 0 开始）', '0', 'number'),
       param('format', '字幕格式', 'srt', 'choice', ['srt', 'vtt'])], maximum=1, engines=['ffmpeg'],
      description='提取选择的文字字幕轨。图像字幕需要单独 OCR。')
def extract_subtitle(ctx, inputs, params):
    source = inputs[0]
    _, tracks = media_info(ctx, source)
    target = choice(params, 'format', ('srt', 'vtt'))
    if not tracks['Subtitle']:
        raise ValueError('文件没有内嵌字幕')
    index = integer(params, 'track', 0, len(tracks['Subtitle'])-1)
    if tracks['Subtitle'][index]['codec'] not in TEXT_CODECS:
        raise ValueError('所选字幕是图像或当前无法转换的格式')
    return [ff(ctx, source, ctx.path(f'字幕轨-{index+1}.{target}'), ['-map', f'0:s:{index}',
               '-c:s', 'srt' if target == 'srt' else 'webvtt'])]


@tool('subtitle.embed', '视频', '写入内嵌字幕轨',
      [param('format', '容器', 'mkv', 'choice', ['mkv', 'mp4']),
       param('language', '字幕语言', 'zho', 'choice', ['zho', 'eng', 'jpn', 'kor', 'und'])],
      minimum=2, maximum=2, engines=['ffmpeg'], description='输入一段视频和一个 SRT 或 WebVTT，追加可开关的字幕轨。')
def embed_subtitle(ctx, inputs, params):
    paths = [item for item in inputs if item.suffix.lower() in ('.srt', '.vtt')]
    if len(paths) != 1:
        raise ValueError('请选择一段视频和一份 SRT 或 WebVTT')
    captions = paths[0]
    source = next(item for item in inputs if item != captions)
    read_subtitles(ctx, captions)
    _, tracks = media_info(ctx, source)
    if not tracks['Video']:
        raise ValueError('请选择包含视频轨的文件')
    target = choice(params, 'format', ('mkv', 'mp4'))
    language = choice(params, 'language', ('zho', 'eng', 'jpn', 'kor', 'und'))
    if target == 'mp4' and any(item['codec'] not in TEXT_CODECS for item in tracks['Subtitle']):
        raise ValueError('原视频含图像字幕，请选择 MKV 保留字幕轨')
    path = ctx.path(f'已写入字幕.{target}')
    run_ffmpeg(ctx, [*ffmpeg_input(source), '-protocol_whitelist', 'file,pipe', '-f',
             'srt' if captions.suffix.lower() == '.srt' else 'webvtt', '-i', captions,
             '-map', '0:v', '-map', '0:a?', '-map', '0:s?', '-map', '1:s:0', '-c', 'copy',
             *(['-c:s', 'mov_text'] if target == 'mp4' else ['-c:s:' + str(len(tracks['Subtitle'])), 'srt']),
             '-metadata:s:s:' + str(len(tracks['Subtitle'])), 'language=' + language, path],
             source=[source, captions], target=path)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('字幕封装未生成有效文件')
    return [path]


def caption_rows(ctx, path):
    document = read_subtitles(ctx, path)
    cues = [dict(start=cue.start, end=cue.end, text=convert_text(cue.text, 'txt')) for cue in document.blocks
            if isinstance(cue, Cue)]
    if len(cues) > 2500 or sum(len(cue['text']) for cue in cues) > 250000:
        raise ValueError('字幕编辑支持最多 2500 条、25 万字，可先拆分文件')
    return cues


@tool('subtitle.edit', '音频', '字幕时间轴编辑',
      [param('format', '输出字幕格式', 'srt', 'choice', ['srt', 'vtt']),
       param('cues', '编辑稿', '', 'internal')], maximum=1,
      description='逐条修改字幕文字和毫秒时间码，支持已有 SRT、WebVTT 或离线转写生成的 SRT。')
def edit_subtitle(ctx, inputs, params):
    target = choice(params, 'format', ('srt', 'vtt'))
    raw = params['cues']
    if not isinstance(raw, str) or len(raw) > 1_500_000:
        raise ValueError('字幕编辑稿过大')
    rows = json.loads(raw) if raw else caption_rows(ctx, inputs[0])
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2500:
        raise ValueError('请输入 1–2500 条字幕')
    entries = []
    for row in rows:
        ctx.check()
        if not isinstance(row, dict) or not isinstance(row.get('text'), str):
            raise ValueError('字幕条目无效')
        start, end = row.get('start'), row.get('end')
        text = row['text'].strip()
        if (type(start) is not int or type(end) is not int or not 0 <= start < end <= MAX_TIMESTAMP or
                not 1 <= len(text) <= 4096 or '\0' in text):
            raise ValueError('字幕需包含正文和有效毫秒时间码，结束点应晚于起点')
        # Source format is plain text, so the writer escapes any markup for WebVTT.
        entries.append(Cue(start, end, text))
    result = ctx.path(f'已编辑字幕.{target}')
    write_subtitles(ctx, Subtitles('plain', (), tuple(sorted(entries, key=lambda item: item.start))), result, target)
    return [result]
