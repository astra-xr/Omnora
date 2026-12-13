"""Real subtitle CLI and metadata regressions for adjacent cue cleanup."""

import json
from pathlib import Path
import subprocess
import sys

import pytest


def cli(tmp, source, gap='0', output='out'):
    proc = subprocess.run(
        [sys.executable, '-B', '-m', 'formabox', 'apply', 'subtitle.merge_duplicates',
         '--param', f'gap_ms={gap}', '-i', str(source), '-o', str(tmp / output)],
        capture_output=True, encoding='utf-8', timeout=20,
    )
    final = json.loads(proc.stdout.splitlines()[-1])
    if proc.returncode:
        assert final['event'] == 'error'
        assert not list((tmp / output).glob('*'))
        return None, final['message']
    assert final['event'] == 'result' and len(final['files']) == 1
    return Path(final['files'][0]), final['details'][0]['subtitle_duplicate_merge']


def srt(*rows):
    return ''.join(f'{index}\n00:00:{start} --> 00:00:{end}\n{text}\n\n'
                   for index, (start, end, text) in enumerate(rows, 1))


def test_real_srt_cli_merges_overlap_and_touch_only_by_default(tmp_path):
    from formabox.subtitles import Cue, read_subtitles

    source = tmp_path / '课程.srt'
    raw = srt(('00,000', '01,000', '同文'), ('00,900', '01,200', '同文'),
              ('01,200', '02,000', '同文'), ('02,050', '02,700 X1:10', '同文'),
              ('02,700', '03,100', '同文'), ('03,100', '03,400', '同文 '),
              ('03,400', '04,000', '另一句'), ('04,000', '05,000', '同文')).encode('utf-8')
    source.write_bytes(raw)
    output, counts = cli(tmp_path, source)
    assert counts == {'input_cues': 8, 'output_cues': 6, 'merged_away': 2}
    doc = read_subtitles(type('Ctx', (), {'check': lambda self: None})(), output)
    cues = [cue for cue in doc.blocks if isinstance(cue, Cue)]
    assert [(cue.start, cue.end, cue.text, cue.settings) for cue in cues] == [
        (0, 2000, '同文', ''), (2050, 2700, '同文', 'X1:10'), (2700, 3100, '同文', ''),
        (3100, 3400, '同文 ', ''), (3400, 4000, '另一句', ''), (4000, 5000, '同文', ''),
    ]
    assert source.read_bytes() == raw


def test_srt_gap_explicit_and_file_order_barrier(tmp_path):
    source = tmp_path / 'captions.srt'
    original = srt(('00,000', '01,000', 'same'), ('01,050', '02,000', 'same'),
                   ('01,040', '01,060', 'same'), ('03,000', '03,200', 'end')).encode('utf-16')
    source.write_bytes(original)
    untouched, counts = cli(tmp_path, source, '49', 'strict')
    assert untouched.read_bytes() == original and counts['merged_away'] == 0
    relaxed, counts = cli(tmp_path, source, '50')
    assert counts == {'input_cues': 4, 'output_cues': 3, 'merged_away': 1}
    assert relaxed.read_text(encoding='utf8') == srt(
        ('00,000', '02,000', 'same'), ('01,040', '01,060', 'same'), ('03,000', '03,200', 'end'))
    assert source.read_bytes() == original


def test_vtt_preserves_headers_notes_regions_ids_and_karaoke_timing(tmp_path):
    from formabox.subtitles import Cue, read_subtitles

    source = tmp_path / 'metadata.vtt'
    text = """WEBVTT sample
Kind: captions
Language: zh
X-TIMESTAMP-MAP=LOCAL:00:00:00.000,MPEGTS:90000

STYLE
::cue { color: green }

REGION
id:top
lines:3

00:00.000 --> 00:01.000 region:top
<c.example>同一句</c>

00:01.000 --> 00:02.000 region:top
<c.example>同一句</c>

NOTE keep this barrier

00:02.000 --> 00:03.000 region:top
<c.example>同一句</c>

named-1
00:03.000 --> 00:04.000 region:top
<c.example>同一句</c>

named-2
00:04.000 --> 00:05.000 region:top
<c.example>同一句</c>

00:05.000 --> 00:07.000
甲<00:06.000>乙

00:05.500 --> 00:07.500
甲<00:06.000>乙
"""
    source.write_bytes(text.replace('\n', '\r\n').encode('utf-8-sig'))
    ctx = type('Ctx', (), {'check': lambda self: None})()
    baseline = read_subtitles(ctx, source)
    output, counts = cli(tmp_path, source)
    changed = read_subtitles(ctx, output)
    assert changed.header == baseline.header
    assert counts == {'input_cues': 7, 'output_cues': 6, 'merged_away': 1}
    assert [b for b in changed.blocks if not isinstance(b, Cue)] == [
        b for b in baseline.blocks if not isinstance(b, Cue)]
    before = [b for b in baseline.blocks if isinstance(b, Cue)]
    after = [b for b in changed.blocks if isinstance(b, Cue)]
    assert after[0] == Cue(0, 2000, before[0].text, settings='region:top')
    assert after[1:] == before[2:]
    assert source.read_bytes() == text.replace('\n', '\r\n').encode('utf-8-sig')


@pytest.mark.parametrize('gap', ['-1', '1001', '1.5'])
def test_invalid_gap_does_not_publish(tmp_path, gap):
    source = tmp_path / 'valid.srt'
    source.write_text(srt(('00,000', '01,000', 'same')), encoding='utf-8')
    output, error = cli(tmp_path, source, gap)
    assert output is None and 'gap_ms' in error


def test_invalid_subtitle_limit_cancel_and_changed_source_fail_closed(tmp_path, monkeypatch):
    from formabox import subtitle_merge_duplicates as module
    from formabox.core import Cancelled, execute

    source = tmp_path / 'source.srt'
    source.write_text('1\n00:00:00,000 --> 00:00:00,000\nempty\n', encoding='utf-8')
    out, error = cli(tmp_path, source)
    assert out is None and '结束时间须晚于开始时间' in error
    source.write_text(srt(('00,000', '01,000', 'same'), ('01,000', '02,000', 'same')), encoding='utf-8')
    req = dict(tool='subtitle.merge_duplicates', inputs=[str(source)], output=str(tmp_path / 'out'))
    with monkeypatch.context() as patch:
        patch.setattr(module, 'MAX_FILE_BYTES', 1)
        with pytest.raises(ValueError, match='8 MiB'):
            execute(req, lambda *args, **kw: None)
    with monkeypatch.context() as patch:
        patch.setattr(module, 'MAX_BLOCKS', 1)
        with pytest.raises(ValueError, match='10 万条'):
            execute(req, lambda *args, **kw: None)

    marker = tmp_path / 'cancel'
    write = module.write_subtitles

    def cancel_after_writing(*args, **kwargs):
        write(*args, **kwargs)
        marker.touch()

    with monkeypatch.context() as patch:
        patch.setattr(module, 'write_subtitles', cancel_after_writing)
        with pytest.raises(Cancelled):
            execute(dict(req, cancel=str(marker)), lambda *args, **kw: None)
    assert not list((tmp_path / 'out').glob('*'))

    def change_at_write(_, **fields):
        if fields['current'] == 2:
            with source.open('ab') as handle:
                handle.write(b'\n')

    with pytest.raises(ValueError, match='处理期间发生变化'):
        execute(req, change_at_write)
    assert not list((tmp_path / 'out').glob('*'))
