"""Offline CLI acceptance for manifest-driven SRT segment joins."""

import codecs
import json
from pathlib import Path
import subprocess
import sys

import pytest


def srt(*rows):
    return ''.join(f'{number}\n{start} --> {end}\n{text}\n\n'
                   for number, (start, end, text) in enumerate(rows, 1))


def source(tmp, name, raw):
    target = tmp / name
    target.write_bytes(raw.encode('utf-8') if isinstance(raw, str) else raw)
    return target


def cli(tmp, files, offsets):
    command = [sys.executable, '-B', '-m', 'formabox', 'apply', 'subtitle.join_segments',
               '-o', str(tmp / 'out'), '--param', f'offsets={offsets}']
    for path in files:
        command.extend(['-i', str(path)])
    process = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=15)
    reply = json.loads(process.stdout.splitlines()[-1])
    if process.returncode:
        assert reply['event'] == 'error' and not list((tmp / 'out').glob('*'))
        return None, reply['message']
    assert reply['event'] == 'result' and len(reply['files']) == 1
    return Path(reply['files'][0]), reply['details'][0]['subtitle_join']


def ordinary(tmp, name, line='普通字幕'):
    return source(tmp, name, srt(('00:00:00,000', '00:00:01,000', line)))


def test_real_cli_uses_file_selection_order_explicit_subseconds_and_mixed_bom(tmp_path):
    first = source(tmp_path, 'Z先.srt',
                   srt(('00:00:00,250', '00:00:00,800 X1:22', '<i>原文第一行</i>\n原文第二行'),
                       ('00:00:00,500', '00:00:01,000', '片内重叠')).encode('utf-16'))
    second = source(tmp_path, 'A再.SRT',
                    srt(('00:00:00,375', '00:00:00,875', '中段')).encode('utf-8-sig'))
    third = source(tmp_path, 'B后.srt', codecs.BOM_UTF16_BE +
                   srt(('00:00:00,100', '00:00:00,701', '尾段')).encode('utf-16-be'))
    inputs = [first, second, third]
    original = [file.read_bytes() for file in inputs]
    output, extra = cli(tmp_path, inputs, '0.125，1.125；00:00:03.875')
    assert output.name == 'joined-segments.srt'
    assert output.read_text(encoding='utf-8') == srt(
        ('00:00:00,375', '00:00:00,925 X1:22', '<i>原文第一行</i>\n原文第二行'),
        ('00:00:00,625', '00:00:01,125', '片内重叠'),
        ('00:00:01,500', '00:00:02,000', '中段'),
        ('00:00:03,975', '00:00:04,576', '尾段'),
    )
    assert extra == dict(cue_count=4, parts=[
        dict(offset_ms=125, cue_count=2), dict(offset_ms=1125, cue_count=1), dict(offset_ms=3875, cue_count=1)])
    assert [file.read_bytes() for file in inputs] == original


@pytest.mark.parametrize(('offsets', 'error'), [
    ('0', '须按输入顺序填写 2 个起点'), ('', '请按输入顺序填写'), ('0,,1', '须按输入顺序'),
    ('0,0', '严格递增'), ('1,0', '严格递增'), ('-1,1', '须填写秒数'), ('NaN,1', '须填写秒数'),
    ('0.0001,1', '精度为毫秒'), ('0,00:00:01,000', '带小数点'),
])
def test_invalid_or_ambiguous_offsets_publish_nothing(tmp_path, offsets, error):
    output, message = cli(tmp_path, [ordinary(tmp_path, 'a.srt'), ordinary(tmp_path, 'b.srt')], offsets)
    assert output is None and error in message


def test_cross_segment_windows_are_rejected_even_if_next_cue_is_late(tmp_path):
    a = ordinary(tmp_path, 'a.srt')
    b = source(tmp_path, 'b.srt', srt(('00:00:10,000', '00:00:11,000', '很久之后')))
    output, message = cli(tmp_path, [a, b], '0,0.750')
    assert output is None and '字幕延伸到下一片段起点之后' in message


def test_unsorted_cues_timestamp_overflow_non_srt_and_missing_inputs_fail(tmp_path):
    a = ordinary(tmp_path, 'a.srt')
    unsorted = source(tmp_path, 'unsorted.srt',
                      srt(('00:00:02,000', '00:00:02,500', '后'), ('00:00:00,000', '00:00:00,500', '前')))
    huge = source(tmp_path, 'huge.srt',
                  srt(('999999:59:59,998', '999999:59:59,999', '时间码上限')))
    not_srt = source(tmp_path, 'not-srt.vtt', 'WEBVTT\n')
    cases = [([a, unsorted], '0,1', '没有按起始时间排序'),
             ([huge, a], '0.001,1', '移位后超出时间码范围'),
             ([a, not_srt], '0,1', '须为 SRT 文件'),
             ([a], '0', '输入文件数量')]
    for files, offsets, reason in cases:
        output, message = cli(tmp_path, files, offsets)
        assert output is None and reason in message


def test_limits_cancellation_and_late_source_change_cannot_publish(tmp_path, monkeypatch):
    from formabox import subtitle_join_segments as module
    from formabox.core import Cancelled, execute

    a, b = ordinary(tmp_path, 'a.srt'), ordinary(tmp_path, 'b.srt')
    out = tmp_path / 'out'
    request = dict(tool='subtitle.join_segments', inputs=[str(a), str(b)], output=str(out),
                   params={'offsets': '0,1'})
    for field, value, expected in [('MAX_CUES', 1, '10 万'), ('MAX_FILE_BYTES', 1, '8 MiB'),
                                   ('MAX_INPUT_BYTES', 1, '32 MiB'), ('MAX_OUTPUT_BYTES', 1, '48 MiB')]:
        with monkeypatch.context() as patch:
            patch.setattr(module, field, value)
            with pytest.raises(ValueError, match=expected):
                execute(request, lambda *args, **kw: None)
        assert not list(out.glob('*'))

    cancelled = tmp_path / 'cancel'
    write = module.write_subtitles

    def cancel_during_parse(_, **fields):
        if fields['current'] == 1:
            cancelled.touch()

    with pytest.raises(Cancelled):
        execute(dict(request, cancel=str(cancelled)), cancel_during_parse)
    assert not list(out.glob('*'))
    cancelled.unlink()

    def cancel_after_write(*args, **kwargs):
        write(*args, **kwargs)
        cancelled.touch()

    with monkeypatch.context() as patch:
        patch.setattr(module, 'write_subtitles', cancel_after_write)
        with pytest.raises(Cancelled):
            execute(dict(request, cancel=str(cancelled)), lambda *args, **kwargs: None)
    assert not list(out.glob('*'))

    def modify(_, **fields):
        if fields['current'] == 2:
            with a.open('ab') as stream:
                stream.write(b'\n')

    with pytest.raises(ValueError, match='第 1 份字幕已变化'):
        execute(request, modify)
    assert not list(out.glob('*'))
