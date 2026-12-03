from contextlib import closing
import errno
import os
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
import pytest

from formabox import local_index
from formabox.core import Cancelled
from formabox.local_index import search_project


def test_project_search_reads_current_files_and_reports_missing_references(tmp_path):
    project = tmp_path / '项目甲'
    project.mkdir()
    note = project / '备忘.txt'
    note.write_text('常规内容\n' * 50_000 + 'ß' * 200 + '计划：档案编号 A-31', encoding='utf-16')
    document = project / '正文.docx'
    with ZipFile(document, 'w') as archive:
        archive.writestr('word/document.xml',
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:body><w:p><w:r><w:t>档案编号 A-31</w:t></w:r></w:p></w:body></w:document>')
    outside = tmp_path / '项目乙.txt'
    outside.write_text('档案编号 A-31', encoding='utf-8')
    missing = project / '已移动.txt'
    request = {'paths': list(map(str, [project, note, missing])), 'query': '档案编号 a-31'}

    result = search_project(request)
    assert {Path(hit['path']).name for hit in result['matches']} == {note.name, document.name}
    assert all('档案编号 A-31' in hit['excerpt'] for hit in result['matches'])
    assert result['scanned'] == 2 and result['skipped'] == 1
    assert result['issues'][0]['path'] == str(missing)
    assert not result['limited']

    note.write_text('更新后的正文包含 A-32', encoding='utf-8')
    assert [hit['name'] for hit in search_project(request)['matches']] == [document.name]
    assert outside.read_text(encoding='utf-8') == '档案编号 A-31'


def test_project_search_returns_pdf_page_and_rejects_relative_scope(tmp_path):
    pdf = tmp_path / '带文字层.pdf'
    writer = PdfWriter()
    writer.add_blank_page(width=220, height=140)
    page = writer.add_blank_page(width=220, height=140)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                             NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    marks = DecodedStreamObject()
    marks.set_data(b'BT /F1 12 Tf 20 45 Td (Project folio) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(marks)
    writer.write(pdf)

    result = search_project({'paths': [str(pdf)], 'query': 'project folio'})
    hit, = result['matches']
    assert hit['page'] == 2 and hit['excerpt'] == 'Project folio'
    assert hit['bytes'] == pdf.stat().st_size
    with pytest.raises(ValueError, match='绝对路径'):
        search_project({'paths': [pdf.name], 'query': 'Project folio'})
    request = {'paths': [str(pdf)], 'query': 'project folio'}
    cache = tmp_path / '索引.sqlite'
    assert search_project(request, index_path=cache)['reused'] == 0
    warm = search_project(request, index_path=cache)
    assert warm['reused'] == 1 and warm['matches'] == result['matches']


def test_incremental_project_folder_changes_and_relocation(tmp_path, monkeypatch):
    folder = tmp_path / '资料'
    folder.mkdir()
    cache = tmp_path / 'cache.sqlite'
    note = folder / '笔记.txt'
    note.write_bytes(b'alpha')
    new = folder / '补充.md'
    decoded = []
    original = local_index.read_passages

    def counted(ctx, source, *args, **kwargs):
        decoded.append(source.name)
        return original(ctx, source, *args, **kwargs)

    monkeypatch.setattr(local_index, 'read_passages', counted)

    def search(query, roots):
        decoded.clear()
        return search_project({'paths': list(map(str, roots)), 'query': query}, index_path=cache)

    assert search('alpha', [folder])['scanned'] == 1 and decoded == [note.name]
    new.write_bytes(b'alpha supplement')
    warm = search('alpha', [folder, note])
    assert {hit['name'] for hit in warm['matches']} == {note.name, new.name}
    assert warm['reused'] == 1 and decoded == [new.name]
    old = note.stat()
    note.write_bytes(b'bravo')
    os.utime(note, ns=(old.st_atime_ns, old.st_mtime_ns))
    assert [hit['name'] for hit in search('alpha', [folder])['matches']] == [new.name]
    assert decoded == [note.name]
    assert search('bravo', [folder])['reused'] == 2 and not decoded
    new.unlink()
    assert not search('supplement', [folder])['matches'] and not decoded
    moved = folder.rename(tmp_path / '迁移目录')
    assert not search('bravo', [folder])['matches']
    relocated = search('bravo', [moved])
    assert [Path(hit['path']) for hit in relocated['matches']] == [moved / note.name]
    assert decoded == [note.name]
    # An empty saved scope discards all previously indexed references.
    assert not search('bravo', [])['matches']
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT count(*) FROM sections').fetchone() == (0,)
        assert db.execute('SELECT count(*) FROM documents').fetchone() == (0,)


def test_incremental_project_rollback_and_invalid_database(tmp_path, monkeypatch):
    cache = tmp_path / 'cache.sqlite'
    one, two = tmp_path / 'a.txt', tmp_path / 'b.txt'
    one.write_bytes(b'old text')
    two.write_bytes(b'old text')
    request = {'paths': [str(one), str(two)], 'query': 'text'}
    search_project(request, index_path=cache)
    one.write_bytes(b'new text')
    two.write_bytes(b'new text')
    original = local_index.read_passages

    def cancel_second(ctx, source, *args, **kwargs):
        if source.name == two.name:
            raise Cancelled()
        return original(ctx, source, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(local_index, 'read_passages', cancel_second)
        with pytest.raises(Cancelled):
            search_project(request, index_path=cache)
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT DISTINCT body FROM sections').fetchall() == [('old text',)]
    assert search_project(request, index_path=cache)['reused'] == 0
    foreign = tmp_path / 'other.sqlite'
    with closing(sqlite3.connect(foreign)) as db:
        db.execute('CREATE TABLE elsewhere (name TEXT)')
    contents = foreign.read_bytes()
    with pytest.raises(ValueError, match='无法识别'):
        search_project(request, index_path=foreign)
    assert foreign.read_bytes() == contents


def test_incremental_project_refuses_orphan_journal(tmp_path):
    cache = tmp_path / 'cache.sqlite'
    journal = tmp_path / 'cache.sqlite-journal'
    note = tmp_path / '正文.txt'
    note.write_bytes(b'sample')
    request = {'paths': [str(note)], 'query': 'sample'}
    journal.write_bytes(b'leftover')
    with pytest.raises(ValueError, match='索引文件无效'):
        search_project(request, index_path=cache)
    assert not cache.exists() and journal.read_bytes() == b'leftover'


def test_incremental_project_refuses_linked_database(tmp_path):
    cache = tmp_path / 'cache.sqlite'
    note = tmp_path / '正文.txt'
    note.write_bytes(b'sample')
    try:
        os.link(note, cache)
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EPERM, errno.ENOTSUP) or getattr(error, 'winerror', 0) in (1, 50):
            pytest.skip(f'测试目录无法创建硬链接：{error}')
        raise
    request = {'paths': [str(note)], 'query': 'sample'}
    with pytest.raises(ValueError, match='索引文件无效'):
        search_project(request, index_path=cache)
    assert note.read_bytes() == b'sample'


def test_incremental_project_budget_and_unreadable_files(tmp_path, monkeypatch):
    cache = tmp_path / 'cache.sqlite'
    first, second = tmp_path / 'a.txt', tmp_path / 'b.txt'
    first.write_bytes(b'apple')
    second.write_bytes(b'pear')
    request = {'paths': [str(first), str(second)], 'query': 'pear'}
    assert len(search_project(request, index_path=cache)['matches']) == 1
    with monkeypatch.context() as patch:
        patch.setattr(local_index, 'MAX_TEXT', 7)
        partial = search_project(request, index_path=cache)
        assert partial['limited'] and not partial['matches']
    assert search_project(request, index_path=cache)['reused'] == 1
    original = local_index.read_passages
    second.write_bytes(b'changed pear')

    def deny(ctx, source, *args, **kwargs):
        if source.name == second.name:
            raise PermissionError('fixture')
        return original(ctx, source, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(local_index, 'read_passages', deny)
        failed = search_project(request, index_path=cache)
        assert not failed['matches'] and failed['skipped'] == 1 and failed['reused'] == 1
    with closing(sqlite3.connect(cache)) as db:
        assert db.execute('SELECT body FROM sections').fetchall() == [('apple',)]
