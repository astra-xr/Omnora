import re

from PIL import Image
import pytest
from pypdf import PdfWriter
from pypdf.annotations import Text

from formabox import pdfreader
from formabox.docworkbench import markdown_html


@pytest.fixture
def reading_document(tmp_path):
    scan = tmp_path / 'scanner-temp.pdf'
    with Image.new('RGB', (32, 48), color='white') as image:
        image.save(scan, format='PDF')
    source = tmp_path / 'SOURCE-BASENAME-PRIVATE.pdf'
    writer = PdfWriter(clone_from=scan)
    writer.add_blank_page(320, 240)
    writer.add_blank_page(320, 240)
    writer.add_annotation(0, Text(rect=(10, 11, 30, 40), text='ORIGINAL-NOTE-PRIVATE'))
    writer.add_outline_item(title='ORIGINAL-BOOKMARK-PRIVATE', page_number=0)
    writer.add_metadata({'/Title': 'METADATA-PRIVATE'})
    writer.add_attachment('HIDDEN-ATTACHMENT', b'HIDDEN-ATTACHMENT-PRIVATE')
    writer.write(source)
    signature = pdfreader.read_pdf(dict(path=str(source), action='open'))['signature']
    folder = tmp_path / '阅读导出'
    folder.mkdir()
    request = dict(path=str(source), output=str(folder), signature=signature, action='export-notes',
                   annotations=[], bookmarks=[])
    return source, folder, request


def mark(kind, page, text=''):
    return dict(kind=kind, page=page, text=text, rect=[100, 200, 300, 400])


def test_reading_notes_export_literal_unicode_page_order_and_no_source_data(reading_document):
    source, folder, request = reading_document
    original = source.read_bytes()
    assert pdfreader.read_pdf(dict(request, action='text', page=0))['text'] == ''  # Real image-only page
    malware_like_text = (
        '中国 🇨🇳👩\u200d💻\r\n```\n# 假标题\n'
        '<img src="https://invalid.example/remote">\n![假图](https://invalid.example/md)\n'
        '- [ ] 假任务\nwww.invalid.example\n助\u202e手\x07'
    )
    result = pdfreader.read_pdf(dict(request,
        annotations=[mark('underline', 2), mark('note', 0, malware_like_text), mark('box', 2)],
        bookmarks=[dict(page=1, title='[[书签]] **标题**'), dict(page=0, title='扫描首页')],
        existing_edits=[dict(page=0, index=0, operation='text', text='EDITED-ORIGINAL-PRIVATE')],
    ))
    out = folder / 'reading-notes.md'
    payload = out.read_bytes()
    assert result == dict(export=out.name, signature=request['signature'], size=len(payload),
                          annotations_added=3, bookmarks_added=2)
    body = payload.decode('utf-8')
    assert re.findall(r'^## .*$', body, re.MULTILINE) == ['## 第 1 页', '## 第 2 页', '## 第 3 页']
    assert re.findall(r'^### .*$', body, re.MULTILINE) == ['### 便签', '### 书签', '### 书签', '### 下划线', '### 矩形框']
    assert '    中国 🇨🇳👩\u200d💻\n    ```\n    # 假标题\n' in body
    assert '    [[书签]] **标题**' in body and '    助手' in body
    assert '（无附加文字）' in body and '\r' not in body and '\u202e' not in body and '\x07' not in body
    assert str(source) not in body and source.name not in body and 'PRIVATE' not in body
    # The actual built-in Markdown renderer must not interpret note text.
    rendered = markdown_html(body)
    assert '<pre>' in rendered and '<img' not in rendered and '<a ' not in rendered
    assert '<strong>标题</strong>' not in rendered and '<h1>假标题</h1>' not in rendered
    assert '&lt;img src=' in rendered and '![假图]' in rendered
    assert source.read_bytes() == original and list(folder.iterdir()) == [out]


@pytest.mark.parametrize(('changes', 'reason'), [
    (dict(), '没有本次新增'),  # Empty
    (dict(existing_edits=[{'operation': 'remove'}]), '没有本次新增'),  # Not a new item
    (dict(annotations=None), '最多导出 400'),
    (dict(annotations=[mark('box', 0)] * 401), '最多导出 400'),
    (dict(bookmarks=[dict(page=0, title='书签')] * 201), '最多导出 200'),
    (dict(annotations=[dict(mark('highlight', 0), rect=[0, 0])]), '批注区域'),
    (dict(annotations=[mark('unknown', 0)]), '批注类型'),
    (dict(annotations=[mark('note', 0, 'x' * 1001)]), '最多 1000'),
    (dict(annotations=[mark('note', 0, '\ud800')]), '有效字符'),
    (dict(bookmarks=[dict(page=2, title='含\0空字符')]), '书签名称'),
    (dict(bookmarks=[dict(page=3, title='越界书签')]), '页码超出'),
    (dict(bookmarks=[dict(page=False, title='非整数书签')]), '页码超出'),
])
def test_reading_notes_reject_invalid_requests_without_output(reading_document, changes, reason):
    source, folder, request = reading_document
    original = source.read_bytes()
    with pytest.raises(ValueError, match=reason):
        pdfreader.read_pdf(dict(request, **changes))
    assert source.read_bytes() == original and not list(folder.iterdir())


def test_reading_notes_reject_stale_source_and_leave_previous_output_unchanged(reading_document):
    source, folder, request = reading_document
    previous = folder / 'reading-notes.md'
    previous.write_text('已有导出', encoding='utf-8')
    updated = source.read_bytes() + b'\n'
    source.write_bytes(updated)
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        pdfreader.read_pdf(dict(request, bookmarks=[dict(page=0, title='有效书签')]))
    assert source.read_bytes() == updated
    assert list(folder.iterdir()) == [previous]
    assert previous.read_text(encoding='utf-8') == '已有导出'


def test_reading_notes_revision_check_at_publish_cleans_temp(reading_document, monkeypatch):
    source, folder, request = reading_document
    original = source.read_bytes()
    derive = pdfreader.revision
    checks = 0

    def change_in_flight(path):
        nonlocal checks
        checks += 1
        if checks == 3:
            source.write_bytes(original + b'\n')
        return derive(path)

    monkeypatch.setattr(pdfreader, 'revision', change_in_flight)
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        pdfreader.read_pdf(dict(request, bookmarks=[dict(page=1, title='有效书签')]))
    assert checks == 3 and not list(folder.iterdir())
