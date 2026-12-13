import json
from pathlib import Path

import pytest

from formabox.core import execute


def make_srt(path, intervals):
    def timestamp(total):
        seconds, ms = divmod(total, 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'
    text = '\n\n'.join(
        f'{i}\n{timestamp(start)} --> {timestamp(end)}\n字幕'
        for i, (start, end) in enumerate(intervals, 1)
    )
    path.write_bytes((text + '\n').replace('\n', '\r\n').encode('utf-8-sig'))
    return path


def audit(out, files, **params):
    result = execute({'tool': 'subtitle.audit_health', 'inputs': [str(p) for p in files],
                      'output': str(out), 'params': {'max_cps': 100, **params}}, lambda *_: None)
    return json.loads(Path(result['files'][0]).read_text(encoding='utf-8'))


def test_timing_thresholds_sort_and_ignore_overlaps_for_gap(tmp_path):
    src = make_srt(tmp_path / '讲义.srt', [(4000, 4600), (0, 2000), (500, 700),
                                           (2010, 2510), (2610, 3010), (3010, 3510),
                                           (6000, 6000)])
    vtt = tmp_path / '第二份.vtt'
    vtt.write_text('WEBVTT\n\n00:01.000 --> 00:01.500 align:start\n测试\n', encoding='utf-8')
    before = (src.read_bytes(), vtt.read_bytes())
    options = {'min_duration_ms': 500, 'max_duration_ms': 600, 'min_gap_ms': 100}
    result = audit(tmp_path / 'result', [src, vtt], **options)
    assert result['timing_limits_ms'] == options
    first, second = result['files']
    assert first['counts'] == {'backward_order': 1, 'duration_too_long': 1, 'duration_too_short': 2,
                               'overlap': 1, 'gap_too_short': 2, 'nonpositive_duration': 1}
    assert [(i['cue'], i['with_cue'], i['gap_ms'], i['line'])
            for i in first['issues'] if i['code'] == 'gap_too_short'] == [(4, 2, 10, 14), (6, 5, 0, 22)]
    assert [(i['cue'], i['duration_ms']) for i in first['issues'] if i['code'] == 'duration_too_short'] == [(3, 200), (5, 400)]
    assert second['counts'] == {}
    assert before == (src.read_bytes(), vtt.read_bytes())


def test_zero_defaults_keep_existing_report_shape(tmp_path):
    src = make_srt(tmp_path / 'source.srt', [(0, 100), (100, 200)])
    legacy = audit(tmp_path / 'result', [src])
    assert legacy == audit(tmp_path / 'result', [src], min_duration_ms=0, max_duration_ms=0, min_gap_ms=0)
    assert 'timing_limits_ms' not in legacy
    assert legacy['files'][0]['counts'] == {}


@pytest.mark.parametrize('params,error', [
    ({'min_duration_ms': -1}, '范围'),
    ({'max_duration_ms': 1.5}, '整数'),
    ({'min_gap_ms': True}, '整数'),
    ({'min_gap_ms': 600001}, '范围'),
    ({'min_duration_ms': 400, 'max_duration_ms': 399}, '最短显示时长'),
])
def test_bad_limits_do_not_publish_report(tmp_path, params, error):
    src = make_srt(tmp_path / 'source.srt', [(0, 100)])
    out = tmp_path / 'result'
    with pytest.raises(ValueError, match=error):
        audit(out, [src], **params)
    assert not out.exists() or not list(out.iterdir())
