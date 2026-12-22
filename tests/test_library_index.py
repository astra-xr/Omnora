from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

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


def test_sparse_warm_query_keeps_exact_unicode_budget(tmp_path, monkeypatch):
    from formabox.library_index import LibraryIndex

    files = [tmp_path / f'{n}.txt' for n in range(3)]
    for file, text in zip(files, ('', '😀ß中\x00', 'needle at the end')):
        file.write_text(text, encoding='utf-8')
    cache = tmp_path / 'library.sqlite'
    request = {'paths': list(map(str, files)), 'query': 'needle'}
    assert local_index.search_project(request, library_index_path=cache)['scanned'] == 3
    fetched = []
    original = LibraryIndex.read

    def bodies(self, key, digest):
        fetched.append(Path(key).name)
        return original(self, key, digest)

    monkeypatch.setattr(LibraryIndex, 'read', bodies)
    monkeypatch.setattr(local_index, 'MAX_TEXT', 9)
    warm = local_index.search_project(request, library_index_path=cache)
    assert warm['limited'] and warm['scanned'] == warm['reused'] == 3
    assert [hit['excerpt'] for hit in warm['matches']] == ['needle']
    assert fetched == [files[-1].name]
    # The third (partially counted) document must be evicted. With a smaller
    # budget even the second, FTS-excluded document must not be retained.
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT count(*) FROM documents').fetchone() == (2,)
    monkeypatch.setattr(local_index, 'MAX_TEXT', 2)
    fetched.clear()
    limited = local_index.search_project(request, library_index_path=cache)
    assert limited['limited'] and limited['scanned'] == limited['reused'] == 2
    assert not limited['matches'] and not fetched
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT path FROM documents').fetchall() == [(os.path.normcase(str(files[0])),)]


def test_warm_result_overflow_still_hashes_and_refreshes_later_files(tmp_path):
    captions, tail = tmp_path / '讲座.srt', tmp_path / '补充.txt'
    cache = tmp_path / 'project.sqlite'
    request = {'paths': [str(captions), str(tail)], 'timedPaths': [str(captions)], 'query': 'note'}

    def cues(count):
        return ''.join(f'{i + 1}\n00:00:00,000 --> 00:00:01,000\nNote {i}\n\n' for i in range(count))

    captions.write_text(cues(100), encoding='utf-8')
    tail.write_bytes(b'past')
    before = tail.stat()
    exactly = local_index.search_project(request, index_path=cache)
    assert len(exactly['matches']) == 100 and not exactly['limited']
    captions.write_text(cues(101), encoding='utf-8')
    overflow = local_index.search_project(request, index_path=cache)
    assert overflow['limited'] and len(overflow['matches']) == 100
    tail.write_bytes(b'next')
    os.utime(tail, ns=(before.st_atime_ns, before.st_mtime_ns))
    changed = local_index.search_project(request, index_path=cache)
    assert changed['scanned'] == 2 and changed['reused'] == 1 and changed['limited']
    assert changed['matches'] == overflow['matches']
    refreshed = local_index.search_project(dict(request, query='next'), index_path=cache)
    assert refreshed['reused'] == 2 and [hit['name'] for hit in refreshed['matches']] == [tail.name]


def test_casefold_excerpt_around_and_inside_expansions_across_blocks():
    for padding in (0, 1, 4094, 4095, 4096, 8193):
        prefix = 'ß' * (padding // 2) + 'a' * (padding - padding // 2)
        # "i" is the final character in the fold of the single ligature.
        text = prefix + 'ﬃTARGET' + '后' * 200
        expected = max(0, len(prefix) - 45)
        assert local_index.project_excerpt(text, 'itarget') == text[expected:expected + 180]
        expected = max(0, len(prefix) + 1 - 45)
        assert local_index.project_excerpt(text, 'target') == text[expected:expected + 180]


def test_real_plain_search_worker_needs_no_image_or_office_modules(tmp_path):
    worker = Path(local_index.__file__).resolve().parents[1]
    note = tmp_path / '笔记.txt'
    note.write_text('第 一 章：Straße', encoding='utf-16')
    payload = json.dumps({'paths': [str(note)], 'query': 'strasse', 'libraryId': 'test'}).encode()
    env = {**os.environ, 'PYTHONPATH': str(worker)}
    env.pop('FORMABOX_PROJECT_INDEX', None)
    env.pop('FORMABOX_LIBRARY_INDEX', None)

    def query():
        # -S also prevents installed image/Office site packages being found.
        completed = subprocess.run([sys.executable, '-S', '-B', '-X', 'utf8', '-m', 'formabox', 'search-project'],
                                   cwd=tmp_path, env=env, input=payload, capture_output=True, timeout=30, check=True)
        return json.loads(completed.stdout)['result']

    direct = query()
    env['FORMABOX_LIBRARY_INDEX'] = str(tmp_path / '索引.sqlite')
    first, warm = query(), query()
    assert not direct['indexed'] and first['indexed'] and first['reused'] == 0 and warm['reused'] == 1
    assert direct['matches'] == first['matches'] == warm['matches']
    assert [hit['excerpt'] for hit in warm['matches']] == ['第一章：Straße']
