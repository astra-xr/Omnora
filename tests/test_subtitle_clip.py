"""Offline CLI and transaction regressions for precise subtitle clipping."""

import json
from pathlib import Path
import subprocess
import sys

import pytest


def cli(tmp, source, start, end, *, rebase='false', output='out'):
    process = subprocess.run(
        [sys.executable, '-B', '-m', 'formabox', 'apply', 'subtitle.clip_range', '-i', str(source),
         '-o', str(tmp / output), '--param', f'start={start}', '--param', f'end={end}',
         '--param', f'rebase_to_zero={rebase}'],
        capture_output=True, encoding='utf-8', timeout=20,
    )
    final = json.loads(process.stdout.splitlines()[-1])
    if process.returncode:
        assert final['event'] == 'error'
        assert not list((tmp / output).glob('*'))
        return None, final['message']
    assert final['event'] == 'result' and len(final['files']) == 1
    return Path(final['files'][0]), final['details'][0]['subtitle_clip']


def cues(path):
    from formabox.subtitles import Cue, read_subtitles

    class Scope:
        def check(self):
            pass

    document = read_subtitles(Scope(), path)
    return (document.header, [block for block in document.blocks if not isinstance(block, Cue)],
            [block for block in document.blocks if isinstance(block, Cue)])


@pytest.mark.parametrize(('rebase', 'delta'), [('false', 0), ('true', -1_200)])
def test_cli_srt_half_open_selection_boundary_only_cues_and_optional_rebase(tmp_path, rebase, delta):
    source = tmp_path / '课程.srt'
    original = """1
00:00:00,000 --> 00:00:01,200
结束恰在左边界，不保留

2
00:00:00,750 --> 00:00:02,500 X1:13
<b>跨左</b>
双行

3
00:00:03,125 --> 00:00:04,000
区间内，不改时间

4
00:00:05,000 --> 00:00:08,000
跨右

5
00:00:06,125 --> 00:00:08,500
开始恰在右边界，不保留
""".encode('utf-16')
    source.write_bytes(original)
    output, details = cli(tmp_path, source, '00:00:01,200', '6.125', rebase=rebase)
    assert details == dict(source_start_ms=1200, source_end_ms=6125, rebased=rebase == 'true',
                           cue_count=3, clipped_boundary_count=2)
    assert output.suffix == '.srt'
    _, _, retained = cues(output)
    assert [(cue.start, cue.end, cue.text, cue.settings) for cue in retained] == [
        (1200 + delta, 2500 + delta, '<b>跨左</b>\n双行', 'X1:13'),
        (3125 + delta, 4000 + delta, '区间内，不改时间', ''),
        (5000 + delta, 6125 + delta, '跨右', ''),
    ]
    assert source.read_bytes() == original


@pytest.mark.parametrize(('rebase', 'inline'), [
    ('false', '<00:03.250>'), ('true', '<00:00:02.250>'),
])
def test_real_webvtt_keeps_identifiers_regions_styles_notes_and_timed_tags(tmp_path, rebase, inline):
    source = tmp_path / '多语言.vtt'
    content = """WEBVTT sample
Kind: captions
Language: zh

STYLE
::cue { color: green }

REGION
id:top
lines:3

cue-left
00:00.500 --> 00:02.500 region:top
<v 宋>普通字幕</v>

NOTE 保留备注

cue-timed
00:02.500 --> 00:04.500 align:start
甲<00:03.250>乙

cue-beyond
00:05.000 --> 00:07.000
不在选区
"""
    source.write_bytes(content.replace('\n', '\r\n').encode('utf-8-sig'))
    output, details = cli(tmp_path, source, '1', '00:05.000', rebase=rebase)
    assert output.suffix == '.vtt'
    before_header, before_metadata, _ = cues(source)
    header, metadata, retained = cues(output)
    assert header == before_header and metadata == before_metadata
    assert [cue.identifier for cue in retained] == ['cue-left', 'cue-timed']
    assert [cue.settings for cue in retained] == ['region:top', 'align:start']
    assert retained[1].text == f'甲{inline}乙'
    assert retained[0].text == '<v 宋>普通字幕</v>'
    delta = -1000 if rebase == 'true' else 0
    assert [(cue.start, cue.end) for cue in retained] == [(1000 + delta, 2500 + delta), (2500 + delta, 4500 + delta)]
    assert details['clipped_boundary_count'] == 1 and details['cue_count'] == 2
    assert source.read_bytes() == content.replace('\n', '\r\n').encode('utf-8-sig')


@pytest.mark.parametrize(('source_text', 'start', 'end', 'error'), [
    ('WEBVTT\nX-TIMESTAMP-MAP=LOCAL:00:00.000,MPEGTS:90000\n\n00:00.000 --> 00:03.000\n甲\n',
     '0', '3', 'X-TIMESTAMP-MAP'),
    ('WEBVTT\n\n00:00.000 --> 00:03.000\n甲<00:01.000>乙\n',
     '0.5', '3', '跨过含内部时间码'),
    ('WEBVTT\n\n00:00.000 --> 00:03.000\n甲<00:01.000>乙\n',
     '0', '2', '跨过含内部时间码'),
    ('WEBVTT\n\n00:00.000 --> 00:03.000\n甲<00:04.000>乙\n',
     '0', '3', '须严格递增并位于字幕'),
    ('WEBVTT\n\n00:00.000 --> 00:03.000\n甲\n',
     '3', '4', '范围内没有字幕'),
])
def test_cli_timed_and_hls_constraints_fail_without_partial_output(tmp_path, source_text, start, end, error):
    source = tmp_path / 'source.vtt'
    source.write_text(source_text, encoding='utf-8')
    output, message = cli(tmp_path, source, start, end)
    assert output is None and error in message


@pytest.mark.parametrize(('start', 'end'), [('3', '2'), ('2', '2'), ('-1', '1'), ('0', ''),
                                           ('0', 'NaN'), ('0.0001', '2'), ('0', '9999999999')])
def test_invalid_boundaries_never_publish(tmp_path, start, end):
    source = tmp_path / 'source.srt'
    source.write_text('1\n00:00:00,000 --> 00:00:04,000\n甲\n', encoding='utf-8')
    output, message = cli(tmp_path, source, start, end)
    assert output is None and ('时间' in message or '秒' in message)


def test_limits_cancellation_and_changed_source_rollback(tmp_path, monkeypatch):
    from formabox import subtitle_clip as module
    from formabox.core import Cancelled, execute

    source = tmp_path / 'source.srt'
    source.write_text('1\n00:00:00,000 --> 00:00:04,000\n甲\n', encoding='utf-8')
    out = tmp_path / 'out'
    request = dict(tool='subtitle.clip_range', inputs=[str(source)], output=str(out), params={'end': '3'})
    for field, value, expected in [('MAX_BLOCKS', 0, '10 万'), ('MAX_OUTPUT_BYTES', 1, '16 MiB')]:
        with monkeypatch.context() as patch:
            patch.setattr(module, field, value)
            with pytest.raises(ValueError, match=expected):
                execute(request, lambda *args, **kw: None)
        assert not list(out.glob('*'))

    cancelled = tmp_path / 'cancel'
    write = module.write_subtitles

    def cancel_after_write(*args, **kwargs):
        write(*args, **kwargs)
        cancelled.touch()

    with monkeypatch.context() as patch:
        patch.setattr(module, 'write_subtitles', cancel_after_write)
        with pytest.raises(Cancelled):
            execute(dict(request, cancel=str(cancelled)), lambda *args, **kw: None)
    assert not list(out.glob('*'))

    def modify(_, **fields):
        if fields['current'] == 2:
            with source.open('ab') as stream:
                stream.write(b'\n')

    with pytest.raises(ValueError, match='原字幕在处理期间发生变化'):
        execute(request, modify)
    assert not list(out.glob('*'))
