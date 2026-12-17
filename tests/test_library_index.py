from contextlib import closing
import os
from pathlib import Path
import sqlite3

from formabox import local_index


def test_library_index_matches_direct_search_and_reuses_current_scope(tmp_path, monkeypatch):
    sources = [tmp_path / '甲.txt', tmp_path / '乙.txt']
    sources[0].write_text('课程资料 "lecture" Straße', encoding='utf-8')
    sources[1].write_text('课程资料 essay', encoding='utf-8')
    cache = tmp_path / 'library.sqlite'
    roots = [str(file) for file in sources]
    reads = []
    read_passages = local_index.read_passages

    def counted(ctx, file, *args, **kwargs):
        reads.append(file.name)
        return read_passages(ctx, file, *args, **kwargs)

    monkeypatch.setattr(local_index, 'read_passages', counted)

    def find(term, paths=roots):
        return local_index.search_project({'paths': paths, 'query': term}, library_index_path=cache)

    assert find('课程资料')['reused'] == 0
    assert set(reads) == {file.name for file in sources}
    reads.clear()
    for term in ('课程资料', '资料', '"lecture"', 'STRASSE', '课程资 OR essay', '0*'):
        direct = local_index.search_project({'paths': roots, 'query': term})
        reads.clear()
        warm = find(term)
        assert warm['matches'] == direct['matches'] and warm['reused'] == 2 and not reads
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute("SELECT count(*) FROM search WHERE search MATCH ?", ('"课程资料"',)).fetchone() == (2,)

    sources[1].write_text('更新后的独有材料', encoding='utf-8')
    assert [Path(hit['path']) for hit in find('独有材料')['matches']] == [sources[1]]
    assert reads == [sources[1].name]
    assert find('课程资料', [roots[1]])['matches'] == []
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT count(*) FROM documents').fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM search WHERE search MATCH ?", ('"课程资料"',)).fetchone() == (0,)
    assert find('独有材料', [])['matches'] == []
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT count(*) FROM search').fetchone() == (0,)


def test_fts_refreshes_same_size_same_mtime_edit_even_outside_cached_candidates(tmp_path):
    source = tmp_path / '笔记.txt'
    source.write_bytes(b'hidden')
    before = source.stat()
    cache = tmp_path / 'library.sqlite'

    def search(term):
        return local_index.search_project({'paths': [str(source)], 'query': term}, library_index_path=cache)

    assert not search('needle')['matches']
    with source.open('r+b') as stream:
        stream.write(b'needle')
    os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = source.stat()
    assert (after.st_size, after.st_mtime_ns, after.st_ino) == (before.st_size, before.st_mtime_ns, before.st_ino)
    refreshed = search('needle')
    assert refreshed['reused'] == 0 and [hit['excerpt'] for hit in refreshed['matches']] == ['needle']
    old = search('hidden')
    assert old['reused'] == 1 and not old['matches'] and not old['issues']
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute("SELECT count(*) FROM search WHERE search MATCH 'hidden'").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM search WHERE search MATCH 'needle'").fetchone() == (1,)


def test_han_excerpt_offsets_keep_original_text_and_mixed_casefold():
    before = 'Aßİ\u0301' * 80
    text = before + '积分法Straße' + '结论' * 160
    for word in ('积', '积分', '积分法', '积分法STRASSE', 'STRASSE', '不存在', '未', '㐀', '豈'):
        query = word.casefold()
        found = local_index.project_excerpt(text, query)
        if word in ('不存在', '未', '㐀', '豈'):
            assert found is None
        else:
            offset = len(before) + (3 if word == 'STRASSE' else 0)
            assert found == text[offset - 45:offset + 135]
    assert local_index.project_excerpt('㐀豈A', '㐀豈') == '㐀豈A'
    assert local_index.scan_text('ABC \tX\nY') == 'ABC \tX\nY'


def test_han_search_cached_direct_timed_and_same_stamp_rewrite(tmp_path):
    text = tmp_path / '讲 义.txt'
    captions = tmp_path / '视频.srt'
    text.write_text('ß' * 90 + '积 \n分 页', encoding='utf-8')
    captions.write_text('1\n00:00:02,500 --> 00:00:03,500\n积分例题\n', encoding='utf-8')
    request = {'paths': [str(text), str(captions)], 'timedPaths': [str(captions)], 'query': '积 分'}
    cache = tmp_path / '复习.sqlite'
    direct = local_index.search_project(request)
    first = local_index.search_project(request, library_index_path=cache)
    warm = local_index.search_project(request, library_index_path=cache)
    assert first['reused'] == 0 and warm['reused'] == 2
    assert first['matches'] == direct['matches'] == warm['matches']
    note, cue = warm['matches']
    assert note['excerpt'] == 'ß' * 45 + '积分页'
    assert cue['start_ms'] == 2500 and cue['end_ms'] == 3500
    old = text.stat()
    text.write_text('ß' * 90 + '导 \n数 页', encoding='utf-8')
    os.utime(text, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert text.stat().st_size == old.st_size
    changed = local_index.search_project(request, library_index_path=cache)
    assert changed['matches'] == [cue] and changed['reused'] == 1
    request['query'] = '导'
    assert [hit['name'] for hit in local_index.search_project(request, library_index_path=cache)['matches']] == [text.name]
