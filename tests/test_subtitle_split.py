import json
from pathlib import Path
import subprocess
import sys

import pytest
from formabox.core import Cancelled, Context, execute
from formabox import subtitle_split
from formabox.subtitles import Cue, read_subtitles


def fixture(tmp_path, name, text):
    path = tmp_path / name
    path.write_bytes(text.replace('\n', '\r\n').encode('utf-8-sig'))
    return path


def request(src, output, cuts, **extra):
    return dict(tool='subtitle.split_at', inputs=[str(src)], output=str(output), params={'cuts': cuts}, **extra)


def rows(path):
    return [(b.start, b.end, b.text) for b in read_subtitles(Context(path.parent), path).blocks if isinstance(b, Cue)]


def test_subtitle_split_actual_worker_cli(tmp_path):
    src = fixture(tmp_path, '中文 字幕.srt',
        '1\n00:00:00,500 --> 00:00:02,000\n左边\n\n'
        '2\n00:00:01,000 --> 00:00:04,000\n跨段😀\n第二行\n\n'
        '3\n00:00:04,000 --> 00:00:05,000\n第三段\n\n'
        '4\n00:00:07,000 --> 00:00:08,000\n后面\n')
    original = src.read_bytes()
    out = tmp_path / '输出'
    process = subprocess.run([sys.executable, '-m', 'formabox', 'run', '--request', '-'],
        input=json.dumps(request(src, out, '2，00:03.000; 5 6'), ensure_ascii=False),
        capture_output=True, encoding='utf-8', timeout=30)
    assert process.returncode == 0, process.stdout + process.stderr
    event = json.loads(process.stdout.splitlines()[-1])
    assert event['event'] == 'result'
    files = list(map(Path, event['files']))
    assert [f.name for f in files] == ['segment-01.srt', 'segment-02.srt', 'segment-03.srt', 'segment-05.srt']
    assert [rows(f) for f in files] == [[(500, 2000, '左边'), (1000, 2000, '跨段😀\n第二行')],
        [(0, 1000, '跨段😀\n第二行')], [(0, 1000, '跨段😀\n第二行'), (1000, 2000, '第三段')], [(1000, 2000, '后面')]]
    assert [i['subtitle_segment']['ordinal'] for i in event['details']] == [1, 2, 3, 5]
    assert src.read_bytes() == original and len(list(out.iterdir())) == 1


def test_vtt_preserves_blocks_and_rebases_contained_internal_timestamps(tmp_path):
    src = fixture(tmp_path, '原始.vtt', 'WEBVTT 示例\nLanguage: zh\n\nSTYLE\n::cue(.tag) { color: red; }\n\n'
        'REGION\nid:top\nwidth:75%\n\nNOTE 原注释\n第二行\n\n'
        'one\n00:00.500 --> 00:01.000 align:start\n左\n\n'
        'two\n00:02.000 --> 00:04.000 align:end\n<c.tag>逐<00:03.000>字</c>\n')
    original = src.read_bytes()
    out = tmp_path / 'out'
    result = execute(request(src, out, '2'), lambda *a, **kw: None)
    left, right = map(Path, result['files'])
    for file in (left, right):
        text = file.read_text(encoding='utf-8')
        for kept in ('WEBVTT 示例\nLanguage: zh', 'STYLE\n::cue(.tag)', 'REGION\nid:top', 'NOTE 原注释\n第二行'):
            assert kept in text
    assert 'two\n00:00:00.000 --> 00:00:02.000 align:end' in right.read_text(encoding='utf-8')
    assert rows(right) == [(0, 2000, '<c.tag>逐<00:00:01.000>字</c>')]
    rejected = tmp_path / 'reject'
    with pytest.raises(ValueError, match='跨过含内部时间码'):
        execute(request(src, rejected, '2.5'), lambda *a, **kw: None)
    assert not rejected.exists() or not list(rejected.iterdir())
    assert src.read_bytes() == original


def test_mapped_vtt_bad_file_and_cancel_leave_no_files(tmp_path):
    vtt = fixture(tmp_path, 'mapped.vtt', 'WEBVTT\nX-TIMESTAMP-MAP=LOCAL:00:00:00.000,MPEGTS:900000\n\n'
        '00:00.000 --> 00:04.000\n文字\n')
    bad = fixture(tmp_path, 'bad.srt', '1\n00:00:01,000 --> 00:00:00,500\n坏时间\n')
    out = tmp_path / 'cancelled'
    for src, error in [(vtt, 'X-TIMESTAMP-MAP'), (bad, '结束时间须晚于')]:
        with pytest.raises(ValueError, match=error):
            execute(request(src, out, '2'), lambda *a, **kw: None)
        assert not out.exists() or not list(out.iterdir())
    src = fixture(tmp_path, 'real.srt', '1\n00:00:01,000 --> 00:00:03,000\n跨段保留\n')
    marker = tmp_path/'cancel'

    def stop(event, current, total, message):
        if current == 1:
            marker.touch()

    with pytest.raises(Cancelled):
        execute(request(src, out, '2', cancel=str(marker)), stop)
    assert not list(out.iterdir())


@pytest.mark.parametrize('bad', ['', '0', '2,2', '2;1', 'NaN', '1.1234', '1,,2', '99:99.000',
    ','.join(map(str, range(1, 33))), True])
def test_bad_cuts(bad):
    with pytest.raises(ValueError):
        subtitle_split.parse_cuts(bad)


@pytest.mark.parametrize(('limit', 'cap', 'error'), [
    ('MAX_OUTPUT_BYTES', 50, '输出超过'),
    ('MAX_OUTPUT_BLOCKS', 1, '条目过多'),
])
def test_limits_leave_no_partial_output(tmp_path, monkeypatch, limit, cap, error):
    src = fixture(tmp_path, 'split.srt', '1\n00:00:01,000 --> 00:00:03,000\n跨段测试\n')
    monkeypatch.setattr(subtitle_split, limit, cap)
    out = tmp_path/'limited'
    with pytest.raises(ValueError, match=error):
        execute(request(src, out, '2'), lambda *args, **kwargs: None)
    assert not out.exists() or not list(out.iterdir())
