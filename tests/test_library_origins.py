from pathlib import Path

import pytest

from formabox.core import Context, record_search_origin, search_origin
from formabox.local_index import search_project


def test_timed_library_hit_reused_with_existing_fts_cache(tmp_path):
    cue_path = tmp_path / '字幕.srt'
    cache = tmp_path / '索引.sqlite'
    cue_path.write_text('1\n00:00:00,000 --> 00:00:01,000\nCover\n\n'
                        '2\n00:00:03,250 --> 00:00:05,000\nStudy Archive 錄音資料\n\n'
                        '3\n00:00:05,500 --> 00:00:07,000\nStudy Archive followup\n', encoding='utf-8')
    request = {'paths': [str(cue_path)], 'query': 'study archive'}
    plain = search_project(request, library_index_path=cache)
    assert len(plain['matches']) == 1 and 'start_ms' not in plain['matches'][0]
    request['timedPaths'] = request['paths']
    result = search_project(request, library_index_path=cache)
    assert result['reused'] == 1
    assert [(row['start_ms'], row['end_ms']) for row in result['matches']] == [(3250, 5000), (5500, 7000)]
    assert all(Path(row['path']) == cue_path for row in result['matches'])
    assert not search_project(dict(request, query='00:00:03'), library_index_path=cache)['matches']
    assert search_project(dict(request, query='資料'), library_index_path=cache)['matches'][0]['start_ms'] == 3250
    with pytest.raises(ValueError, match='搜索范围'):
        search_project(dict(request, timedPaths=[str(tmp_path / 'outside.srt')]))

    cue_path.write_text('Malformed subtitle with Study Archive', encoding='utf-8')
    fallback = search_project(request, library_index_path=cache)
    assert fallback['reused'] == 0 and len(fallback['matches']) == 1
    assert 'start_ms' not in fallback['matches'][0]


def test_origin_record_requires_original_snapshot(tmp_path):
    original = tmp_path / '录音.wav'
    original.write_bytes(b'fixture')
    output = tmp_path / '字幕.srt'
    origin = search_origin(original, 'transcript', track=1)
    ctx = Context(tmp_path)
    record_search_origin(ctx, output, original, origin)
    assert ctx.result_details[output]['search_origin'] == origin
    changed = tmp_path / 'changed.srt'
    original.write_bytes(b'modified fixture')
    record_search_origin(ctx, changed, original, origin)
    assert changed not in ctx.result_details
