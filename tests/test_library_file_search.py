from datetime import datetime
import os
from pathlib import Path

import pytest

from formabox import local_index


def test_library_files_match_metadata_without_reading_contents(tmp_path, monkeypatch):
    first, second = tmp_path / '课程甲', tmp_path / '课程乙'
    first.mkdir()
    second.mkdir()
    notes = [folder / '讲义.TxT' for folder in (first, second)]
    no_suffix = first / 'README'
    binary = first / '讲义.BIN'
    for file in [*notes, no_suffix, binary]:
        file.write_bytes(b'content-only keyword')
    roots = [str(first), str(notes[0]), str(second)]
    monkeypatch.setattr(Path, 'open', lambda *args, **kwargs: pytest.fail('metadata search opened file content'))

    def find(**fields):
        return local_index.search_library_files({'paths': roots, **fields})

    result = find(name='讲义', extension=' .tXt ')
    assert {Path(hit['path']) for hit in result['matches']} == set(notes)
    assert result['scanned'] == 4 and not result['limited']
    hit, = find(name='讲义', pathFragment='课程乙\\讲', extension='TxT')['matches']
    assert Path(hit['path']) == notes[1] and hit['bytes'] == len(b'content-only keyword')
    assert hit['modified_ms'] == notes[1].stat().st_mtime_ns // 1_000_000
    assert [hit['name'] for hit in find(noExtension=True)['matches']] == ['README']
    assert [hit['name'] for hit in find(extension='.bin')['matches']] == ['讲义.BIN']
    assert not find(name='content-only')['matches']


def test_library_file_search_limits_and_unavailable_references(tmp_path, monkeypatch):
    for n in range(102):
        (tmp_path / f'{n}.txt').touch()
    missing = tmp_path / 'missing'
    request = {'paths': [str(missing), str(tmp_path)], 'extension': '.TXT'}
    result = local_index.search_library_files(request)
    assert len(result['matches']) == 100 and result['limited']
    assert result['skipped'] == 1 and result['issues'][0]['path'] == str(missing)
    monkeypatch.setattr(local_index, 'MAX_FILES', 2)
    result = local_index.search_library_files(dict(request, extension='pdf'))
    assert result['scanned'] == 2 and result['limited'] and not result['matches']


def test_library_file_search_rejects_empty_or_ambiguous_conditions(tmp_path):
    for fields in ({}, {'name': ' '}, {'extension': '.'}, {'extension': 'tar.gz'},
                   {'extension': 'pdf', 'noExtension': True}, {'extension': ['txt']},
                   {'noExtension': 'false'}, {'pathFragment': 'a' * 1025}):
        with pytest.raises(ValueError):
            local_index.search_library_files({'paths': [str(tmp_path)], **fields})
    with pytest.raises(ValueError, match='绝对路径'):
        local_index.search_library_files({'paths': ['relative'], 'name': 'a'})


def test_library_file_search_size_and_local_date_ranges(tmp_path):
    fixtures = [
        ('empty.txt', 0, datetime(2024, 6, 1, 18)),
        ('lower.txt', 5, datetime(2024, 6, 1, 23, 59, 59)),
        ('upper.TXT', 10, datetime(2024, 6, 2, 0, 0, 0)),
        ('too-large.txt', 11, datetime(2024, 6, 2, 12)),
        ('later.bin', 10, datetime(2024, 6, 3, 0, 0, 0)),
    ]
    for name, size, local in fixtures:
        path = tmp_path / name
        path.write_bytes(b'x' * size)
        stamp = int(local.timestamp()) * 10**9 + (999_999_900 if name == 'lower.txt' else 0)
        os.utime(path, ns=(stamp, stamp))

    def names(**options):
        result = local_index.search_library_files({'paths': [str(tmp_path)], **options})
        return {item['name'] for item in result['matches']}

    assert names(maxBytes='0') == {'empty.txt'}
    assert names(minBytes='10') == {'upper.TXT', 'too-large.txt', 'later.bin'}
    assert names(startDate='2024-06-03') == {'later.bin'}
    assert names(endDate='2024-06-01') == {'empty.txt', 'lower.txt'}
    assert names(minBytes='5', maxBytes='10', startDate='2024-06-01', endDate='2024-06-02', extension='txt') == {
        'lower.txt', 'upper.TXT'}
    assert names(startDate='2024-06-02', endDate='2024-06-02', maxBytes='10') == {'upper.TXT'}
    assert names(maxBytes='0', startDate='2024-06-02') == set()

    for options in ({'minBytes': '-1'}, {'maxBytes': 0}, {'maxBytes': '1.25'}, {'maxBytes': '9223372036854775808'},
                    {'minBytes': '10', 'maxBytes': '5'}, {'startDate': '2024-02-30'}, {'endDate': '20240602'},
                    {'startDate': '2024-06-03', 'endDate': '2024-06-01'}):
        with pytest.raises(ValueError, match='大小|日期'):
            names(**options)
