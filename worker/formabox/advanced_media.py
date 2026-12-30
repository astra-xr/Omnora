"""Container repair, multitrack audio and tags using the installed media engine."""
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from .core import choice, exe, number, param, tool, truth
from .imageops import load
from .mediaops import batch, ff, ffmpeg_input
from .media_sandbox import run_ffmpeg


@tool('video.remux', '视频', '视频容器修复 / 重封装', maximum=12, engines=['ffmpeg'],
      description='尝试重建时间戳和索引，复制可读的音视频与字幕到 MKV。导出前解码校验音视频。')
def remux(ctx, inputs, params):
    def convert(source, output):
        # Put packet handling flags before the input rather than changing encoder options.
        args = ffmpeg_input(source)
        args[-2:-2] = ['-fflags', '+genpts+discardcorrupt']
        run_ffmpeg(ctx, [*args, '-map', '0:V:0', '-map', '0:a?', '-map', '0:s?', '-c', 'copy', str(output)],
                   source=source, target=output)
        run_ffmpeg(ctx, [*ffmpeg_input(output), '-xerror', '-map', '0:V:0', '-map', '0:a?', '-f', 'null', '-'],
                   source=output)
        return output

    return batch(ctx, inputs, 'mkv', convert)


def track_options(value, count, name, default, lower, upper):
    if not isinstance(value, str) or len(value) > 256:
        raise ValueError(f'{name}需要用逗号分隔，每条音轨一个数字')
    if not value.strip():
        return [default] * count
    entries = value.split(',')
    if len(entries) != count:
        raise ValueError(f'{name}的数量应与输入音轨数量一致')
    return [number({name: entry}, name, lower, upper) for entry in entries]


@tool('audio.mix', '音频', '多轨音频混音', [
    param('delays', '各轨延迟秒数（逗号分隔，留空为 0）', ''),
    param('gains', '各轨增益 dB（逗号分隔，留空为 0）', ''),
    param('sample_rate', '采样率 Hz', '48000', 'choice', ['16000', '22050', '32000', '44100', '48000']),
    param('channels', '声道数', '2', 'choice', ['1', '2']),
], minimum=2, maximum=16, engines=['ffmpeg'],
      description='按输入顺序将各文件首条音轨叠加，支持独立增益与起始延迟，输出最长两小时的 PCM WAV。')
def mix_audio(ctx, inputs, params):
    channels = choice(params, 'channels', ('1', '2'))
    rate = choice(params, 'sample_rate', ('16000', '22050', '32000', '44100', '48000'))
    layout = 'mono' if channels == '1' else 'stereo'
    delays = track_options(params['delays'], len(inputs), '延迟', 0, 0, 3600)
    gains = track_options(params['gains'], len(inputs), '增益', 0, -60, 18)
    arguments = [exe('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', '-xerror',
                 '-abort_on', 'empty_output']
    filters, labels = [], []
    for index, (source, delay, gain) in enumerate(zip(inputs, delays, gains)):
        ctx.check()
        if not source.is_file():
            raise ValueError('混音输入必须是音频或视频文件')
        arguments.extend(['-protocol_whitelist', 'file,pipe', '-i', str(source)])
        label = f'[track{index}]'
        filters.append(f'[{index}:a:0]aresample={rate},aformat=channel_layouts={layout},'
                       f'asetpts=N/SR/TB,volume={gain}dB,adelay={round(delay * 1000)}:all=1{label}')
        labels.append(label)
    ctx.tick(0, 0, '混音中')
    filters.append(''.join(labels) + f'amix=inputs={len(inputs)}:duration=longest:normalize=1:dropout_transition=0[mixed]')
    output = ctx.path('混音.wav')
    run_ffmpeg(ctx, [*arguments, '-filter_complex', ';'.join(filters), '-map', '[mixed]', '-map_metadata', '-1',
             '-c:a', 'pcm_s16le', '-t', '7201', str(output)], source=inputs, target=output)
    with wave.open(str(output), 'rb') as stream:
        if not 0 < stream.getnframes() <= 7200 * int(rate):
            raise ValueError('混音不能为空或超过两小时')
    return [output]


TAG_FIELDS = ('title', 'artist', 'album', 'genre', 'date', 'track')


@tool('audio.tags', '音频', '音频标签与封面', [
    param('title', '标题'),
    param('artist', '艺术家'),
    param('album', '专辑'),
    param('genre', '类型'),
    param('date', '日期'),
    param('track', '曲目号'),
    param('clear_tags', '先清除原有标签', 'false', 'bool'),
    param('clear_cover', '移除原有封面', 'false', 'bool'),
], maximum=2, engines=['ffmpeg', 'Pillow'],
      description='选一个 MP3、FLAC 或 M4A，可同时选一张封面图。标签留空时保留原值。复制音轨生成新文件。')
def edit_tags(ctx, inputs, params):
    audio = [path for path in inputs if path.suffix.lower() in ('.mp3', '.flac', '.m4a')]
    if len(audio) != 1:
        raise ValueError('请选择一份 MP3、FLAC 或 M4A')
    source = audio[0]
    cover = next((path for path in inputs if path != source), None)
    if cover and truth(params['clear_cover']):
        raise ValueError('更换封面和移除封面只能选择其一')
    tags = []
    for key in TAG_FIELDS:
        value = params[key]
        if not isinstance(value, str) or len(value) > 512 or any(ord(char) < 32 for char in value):
            raise ValueError('标签最多 512 个字符，使用单行文字')
        if value:
            tags.extend(['-metadata', f'{key}={value}'])
    if not (cover or tags or truth(params['clear_cover']) or truth(params['clear_tags'])):
        raise ValueError('请填写标签、选择封面或启用清除选项')
    with TemporaryDirectory(dir=ctx.root) as scratch:
        args = ffmpeg_input(source)
        streams = ['-map', '0:a:0']
        if cover:
            picture = Path(scratch) / 'cover.jpg'
            with load(cover) as image:
                image.thumbnail((1600, 1600))
                image.convert('RGB').save(picture, format='JPEG', quality=90)
            args += ['-protocol_whitelist', 'file,pipe', '-i', str(picture)]
            streams += ['-map', '1:v:0', '-disposition:v:0', 'attached_pic']
        elif not truth(params['clear_cover']):
            streams += ['-map', '0:v:disp:attached_pic?']
        if truth(params['clear_tags']):
            tags = ['-map_metadata', '-1', *tags]
        output = ctx.path(f'{source.stem}-标签{source.suffix.lower()}')
        run_ffmpeg(ctx, [*args, *streams, '-c', 'copy', *tags, str(output)],
                   source=[source, picture] if cover else source, target=output)
        if not output.is_file() or not output.stat().st_size:
            raise RuntimeError('未生成音频副本')
    return [output]


@tool('audio.center_cut', '音频', '立体声中央消除', maximum=16, engines=['ffmpeg'],
      description='用左右声道差分降低两声道里相同的居中成分。原音频须为双声道，输出 WAV。')
def center_cut(ctx, inputs, params):
    def convert(source, output):
        with TemporaryDirectory(dir=ctx.root) as scratch:
            probe = Path(scratch) / 'source.wav'
            ff(ctx, source, probe, ['-xerror', '-map', '0:a:0', '-t', '0.1', '-c:a', 'pcm_s16le'])
            with wave.open(str(probe), 'rb') as stream:
                if stream.getnchannels() != 2:
                    raise ValueError('中央消除需要双声道输入')
        return ff(ctx, source, output, ['-xerror', '-map', '0:a:0', '-af', 'pan=stereo|c0=0.5*c0-0.5*c1|c1=0.5*c1-0.5*c0',
                                        '-c:a', 'pcm_s16le'])

    return batch(ctx, inputs, 'wav', convert)

# Embedded PGS OCR registers with the existing media tools.
from . import pgs_ocr as _pgs_ocr

# Optional, explicitly supplied ONNX model inference.
from . import vocal_onnx as _vocal_onnx
