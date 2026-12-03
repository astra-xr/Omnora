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
    with sqlite3.connect(cache) as db:
        assert db.execute("SELECT count(*) FROM search WHERE search MATCH ?", ('"课程资料"',)).fetchone() == (2,)

    sources[1].write_text('更新后的独有材料', encoding='utf-8')
    assert [Path(hit['path']) for hit in find('独有材料')['matches']] == [sources[1]]
    assert reads == [sources[1].name]
    assert find('课程资料', [roots[1]])['matches'] == []
    with sqlite3.connect(cache) as db:
        assert db.execute('SELECT count(*) FROM documents').fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM search WHERE search MATCH ?", ('"课程资料"',)).fetchone() == (0,)
    assert find('独有材料', [])['matches'] == []
    with sqlite3.connect(cache) as db:
        assert db.execute('SELECT count(*) FROM search').fetchone() == (0,)
