"""Real, passive local previews with bounded cross-tab matches and fresh anchors."""
import hashlib
import json
import os
import re
import socket
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from formabox import viewer_collection_search as reader
from formabox.document_viewer import _local_file, read_document


def _put(tmp, name, data):
    path = tmp / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    return path


def _search(query, *paths):
    return reader.search_collection(dict(paths=list(map(str, paths)), query=query))


def _reopen(path, result, query):
    hit = result['hit']
    request = dict(path=str(path))
    if hit['kind'] == 'stream':
        request.update(mode='text', offset=0, encoding='auto', revision=hit['streamRevision'], query=query)
    doc = read_document(request)
    _, stat = _local_file(str(path))
    assert re.fullmatch('[0-9a-f]{64}', hit['matchToken'])
    assert reader.preview_token(doc, stat) == hit['matchToken']
    section = doc['sections'][hit['part']]
    source = section['rows'][hit['row']][hit['column']] if hit['kind'] == 'table' else section['text']
    text = source.replace('\r\n', '\n').replace('\r', '\n')
    assert text.encode('utf-16-le')[hit['start'] * 2:].decode('utf-16-le').startswith(query)
    return doc


def test_real_literal_order_duplicate_names_offsets_no_paths_or_effects(tmp_path, monkeypatch):
    first = _put(tmp_path, 'private 北/标题.txt', '🧭\r\n查找[1] 首处\r另外查找[1]')
    second = _put(tmp_path, 'private 南/标题.txt', '查找1 (不是字面量)')
    table = _put(tmp_path, '表格.csv', '甲,乙\n1,"🎁\r\n查找[1] 所在"')
    directory = tmp_path / 'directory.pdf'
    directory.mkdir()
    paths = (first, second, table)
    old = {p: (hashlib.sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns) for p in paths}
    monkeypatch.setattr(socket, 'socket', lambda *_a, **_k: pytest.fail('no network'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *_a, **_k: pytest.fail('no helper process'))
    result = _search('查找[1]', first, second, table, first, directory)
    assert result['query'] == '查找[1]' and result['matchCount'] == result['skipCount'] == 2
    a, b, c, repeat, unavailable = result['files']
    assert [r['index'] for r in result['files']] == [0, 1, 2, 3, 4]
    assert a['name'] == b['name'] == '标题.txt'
    assert a['status'] == c['status'] == 'match' and b['status'] == 'miss'
    assert a['scope'] == c['scope'] == b['scope'] == 'preview' and not b['limited']
    assert repeat['reason'] == 'duplicate' and unavailable['reason'] == 'unreadable'
    assert a['hit']['kind'] == 'text' and a['hit']['start'] == 3
    assert c['hit']['kind'] == 'table' and (c['hit']['row'], c['hit']['column'], c['hit']['start']) == (1, 1, 3)
    assert '首处' in a['hit']['snippet'] and '查找[1]' in c['hit']['snippet']
    _reopen(first, a, result['query'])
    _reopen(table, c, result['query'])
    raw_reply = json.dumps(result, ensure_ascii=False)
    assert 'private 北' not in raw_reply and 'private 南' not in raw_reply and str(tmp_path) not in raw_reply
    assert all('path' not in entry for entry in result['files'])
    assert {p: (hashlib.sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns) for p in paths} == old
    assert set(p for p in tmp_path.rglob('*') if p.is_file()) == set(paths)


def test_query_case_sensitive_and_spaces_literal(tmp_path):
    path = _put(tmp_path, '笔记.MD', '# Case 名称\n前缀 A 词  后缀')
    assert _search('case', path)['matchCount'] == 0
    result = _search(' A 词 ', path)
    assert result['query'] == ' A 词 ' and result['matchCount'] == 1
    assert result['files'][0]['hit']['part'] == 0
    _reopen(path, result['files'][0], result['query'])


def test_real_xlsx_coordinates_and_hidden_does_not_match(tmp_path):
    path = tmp_path / '教学.xlsx'
    book = Workbook()
    book.active.title = '第一张表'
    book.active['B2'] = '不含检索词'
    other = book.create_sheet('第二张表')
    other['A1'] = '范围'
    other['C3'] = '🧭准确■命中'
    book.create_sheet('未显示')['A1'] = '密封文字'
    book['未显示'].sheet_state = 'hidden'
    book.save(path)
    found = _search('■命中', path)['files'][0]
    assert found['status'] == 'match' and found['hit']['title'] == '第二张表'
    assert (found['hit']['part'], found['hit']['row'], found['hit']['column'], found['hit']['start']) == (1, 2, 2, 4)
    _reopen(path, found, '■命中')
    hidden = _search('密封文字', path)['files'][0]
    assert hidden['status'] == 'miss' and hidden['scope'] == 'preview'


def test_real_epub_book_and_html_remain_inert(tmp_path, monkeypatch):
    html = _put(tmp_path, '网页.html',
                '<base href="https://example.invalid"><script src="https://example.invalid/run.js">never()</script>'
                '<h1>阅读样本 ✨</h1><p>真词汇</p>')
    book = tmp_path / '书.epub'
    with ZipFile(book, 'w') as package:
        package.writestr('mimetype', 'application/epub+zip')
        package.writestr('META-INF/container.xml',
                         '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                         '<rootfile media-type="application/oebps-package+xml" full-path="book.opf"/>'
                         '</rootfiles></container>')
        package.writestr('book.opf', '<package xmlns="http://www.idpf.org/2007/opf"><manifest>'
                         '<item id="chapter" href="文.xhtml" media-type="application/xhtml+xml"/>'
                         '</manifest><spine><itemref idref="chapter"/></spine></package>')
        package.writestr('文.xhtml', '<html><head><title>真章节</title></head><body><h1>读者</h1>'
                         '<p>真词汇</p><script>never()</script></body></html>')
    monkeypatch.setattr(socket, 'socket', lambda *_a, **_k: pytest.fail('no network'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *_a, **_k: pytest.fail('no helper process'))
    matches = _search('真词汇', html, book)
    assert matches['matchCount'] == 2
    for path, match in zip((html, book), matches['files']):
        assert 'never()' not in match['hit']['snippet']
        _reopen(path, match, matches['query'])
    assert set(tmp_path.iterdir()) == {html, book}


def test_real_stream_token_crosses_boundary_and_reopens(tmp_path):
    needle = '🧭查询!'
    # Cross a 64 KiB nominal byte boundary after the 2 MiB preview threshold.
    raw = b'x' * ((2 * 1024**2) + 65536 - 3) + needle.encode() + b' more'
    path = _put(tmp_path, '巨文.log', raw)
    row = _search(needle, path)['files'][0]
    hit = row['hit']
    assert row['scope'] == hit['kind'] == 'stream'
    assert hit['byteOffset'] == len(raw) - len(needle.encode()) - len(b' more')
    assert re.fullmatch('[0-9a-f]{64}', hit['streamRevision'])
    reopened = _reopen(path, row, needle)
    assert reopened['stream']['hitOffset'] == hit['byteOffset']
    assert _search('不存在值', path)['files'][0]['status'] == 'miss'
    source_unknown = _put(tmp_path, '资料.unknown', '未知后缀仍是 🧭查询!')
    row_unknown = _search(needle, source_unknown)['files'][0]
    assert row_unknown['scope'] == 'stream'
    _reopen(source_unknown, row_unknown, needle)


def test_late_bad_encoding_does_not_claim_full_stream_miss(tmp_path):
    path = _put(tmp_path, '尾字.log', b'a' * (2 * 1024**2 + 16) + b'\x00\xff')
    reply = _search('no match', path)['files'][0]
    assert reply['status'] == 'skipped' and reply['limited'] and reply['reason'] == 'hex'


def test_explicit_skips_no_fake_matches_pdf_hex_old_encrypted_or_false_full(tmp_path, monkeypatch):
    pdf = _put(tmp_path, '说明.pdf', '%PDF-1.7\nKEYWORD')
    old = _put(tmp_path, '说明.doc', 'KEYWORD')
    encrypted = tmp_path / '有加密标记.epub'
    with ZipFile(encrypted, 'w') as package:
        package.writestr('mimetype', 'application/epub+zip')
        package.writestr('META-INF/encryption.xml', '<encryption/>')
    hex_input = _put(tmp_path, '不能读.bin', b'\x00KEYWORD\0')
    large = tmp_path / '太大.txt'
    with large.open('wb') as stream:
        stream.truncate(reader.MAX_FILE_BYTES + 1)
    truncated = _put(tmp_path, '截断.txt', '可' * 250_000 + '\nKEYWORD')
    original = reader._preview

    def inspect(path, *args):
        assert path.name not in {pdf.name, old.name, large.name}
        return original(path, *args)

    monkeypatch.setattr(reader, '_preview', inspect)
    reply = _search('KEYWORD', pdf, old, encrypted, hex_input, large, truncated)
    assert reply['matchCount'] == 0 and reply['limited']
    assert [row.get('reason') for row in reply['files']] == ['pdf', 'legacy', 'encrypted', 'hex', 'single_limit', None]
    final = reply['files'][-1]
    assert final['scope'] == 'preview' and final['status'] == 'miss' and final['limited']


def test_raw_total_cap_and_deadline_do_not_hide_remaining_tabs(tmp_path, monkeypatch):
    files = [_put(tmp_path, f'{i}.txt', rows) for i, rows in enumerate(('n' * 30, 'x' * 20, 'hit'))]
    monkeypatch.setattr(reader, 'MAX_TOTAL_BYTES', 33)
    record = _search('hit', *files)
    assert [row['status'] for row in record['files']] == ['miss', 'skipped', 'match']
    assert record['files'][1]['reason'] == 'total_limit'
    # Once the elapsed budget is reached, no later item is passed to a reader.
    ticks = iter((0, 1, 20, 20, 20))
    monkeypatch.setattr(reader, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    record = _search('hit', *files)
    assert all(row['reason'] == 'time_limit' for row in record['files'])


def test_fresh_token_and_refuse_mutation_even_when_search_target_appears(tmp_path, monkeypatch):
    left = _put(tmp_path, '原文.txt', '出现 查找结果')
    right = _put(tmp_path, '下一份.txt', '也出现 查找结果')
    match = _search('查找', left)['files'][0]
    original = read_document(dict(path=str(left)))
    old = left.stat()
    os.utime(left, ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
    assert original['sections'] == read_document(dict(path=str(left)))['sections']
    assert reader.preview_token(original, left.stat()) != match['hit']['matchToken']

    worker = reader._preview

    def mutate(path, *args):
        assert path.name == left.name, 'must stop if source changes during search'
        doc = worker(path, *args)
        _put(tmp_path, left.name, '同样命中 查找 但文件不同')
        return doc

    monkeypatch.setattr(reader, '_preview', mutate)
    response = _search('查找', left, right)
    assert response['matchCount'] == 0
    assert [r['reason'] for r in response['files']] == ['changed', 'not_scanned_after_change']


def test_reject_paths_and_untrusted_errors_without_internal_information(tmp_path, monkeypatch):
    options = ['https://example.invalid/no.txt', '/missing', 'relative.txt', '//host/share/example.txt',
               'file:///any/thing', 'a\0b']
    readable = _put(tmp_path, '正在阅读.txt', b'hit')

    def fail(*args):
        raise ValueError('private path and parser details ' + str(tmp_path))

    monkeypatch.setattr(reader, '_preview', fail)
    found = _search('hit', *options, readable)
    assert found['matchCount'] == 0 and found['skipCount'] == len(options) + 1
    assert all(row['reason'] == 'unreadable' for row in found['files'])
    assert 'private path' not in json.dumps(found) and str(tmp_path) not in json.dumps(found)


@pytest.mark.parametrize('query', [False, '', '  ', '\tquery', 'query\n', '\ud800', 'a'*257])
def test_bad_queries_rejected_before_file_reads(tmp_path, monkeypatch, query):
    monkeypatch.setattr(reader, '_local_file', lambda _: pytest.fail('malformed query still opened file'))
    with pytest.raises(ValueError, match='查找词'):
        _search(query, tmp_path / 'nonexistent.txt')


@pytest.mark.parametrize('paths', [[], '/one.txt', [3], ['/one.txt'] * 33, ['x' * 32768]])
def test_bad_collection_paths_shape(paths, monkeypatch):
    monkeypatch.setattr(reader, '_local_file', lambda _: pytest.fail('malformed request still opened file'))
    with pytest.raises(ValueError, match='1–32'):
        reader.search_collection(dict(paths=paths, query='hit'))


def test_32_tabs_are_bounded_to_one_first_hit_each(tmp_path):
    # A very common literal would return an unreasonably large result if the
    # collection accidentally materialized every occurrence.
    files = [_put(tmp_path, f'{i:02d}.txt', '中文 ' * 10_000) for i in range(reader.MAX_FILES)]
    result = _search('中文', *files)
    assert result['matchCount'] == len(files) == 32 and not result['skipCount']
    assert [r['index'] for r in result['files']] == list(range(32))
    assert all(r['hit']['start'] == 0 for r in result['files'])
    assert len(json.dumps(result, ensure_ascii=False).encode('utf-8')) < 24_000
