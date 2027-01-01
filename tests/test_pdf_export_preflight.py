
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link, Popup, Rectangle, Text
from pypdf.generic import NameObject, TextStringObject

from formabox.pdfreader import read_pdf


@pytest.fixture
def document(tmp_path):
    path = tmp_path / '原稿.pdf'
    writer = PdfWriter()
    writer.add_blank_page(320, 240)
    writer.add_blank_page(320, 240)
    area = (10, 20, 30, 40)
    first = writer.add_annotation(0, Text(rect=area, text='待删除'))
    writer.add_annotation(0, Popup(rect=area, parent=first))
    second = writer.add_annotation(0, Text(rect=area, text='待修改'))
    second[NameObject('/RC')] = TextStringObject('<body>旧格式</body>')
    writer.add_annotation(0, Link(rect=area, target_page_index=1))
    writer.add_annotation(0, Rectangle(area))
    writer.add_outline_item(title='原书签', page_number=0)
    writer.write(path)
    request = dict(path=str(path), signature=read_pdf(dict(path=str(path), action='open'))['signature'],
                   annotations=[dict(kind='note', page=1, text='新增便签', rect=[100, 200, 800, 900])],
                   bookmarks=[dict(page=1, title=' 我的书签 ')],
                   existing_edits=[dict(page=0, index=0, operation='remove'),
                                   dict(page=0, index=2, operation='text', text='新便签😀')])
    return path, request


def test_pdf_export_preflight_is_read_only_and_matches_real_output(tmp_path, document):
    path, request = document
    original = path.read_bytes()
    output = tmp_path / '导出'
    output.mkdir()
    previous = output / 'annotated.pdf'
    previous.write_bytes(b'prior preview')
    first = read_pdf(dict(request, action='preflight'))  # No output directory is required
    assert read_pdf(dict(request, action='preflight', output=str(output))) == first
    assert first == dict(signature=request['signature'], annotations_added=1, bookmarks_added=1,
                         existing_edited=1, existing_removed=1)
    assert path.read_bytes() == original and previous.read_bytes() == b'prior preview'

    result = read_pdf(dict(request, action='export', output=str(output)))
    assert result == dict(signature=request['signature'], export=previous.name, size=previous.stat().st_size)
    assert path.read_bytes() == original
    with previous.open('rb') as handle:
        written = PdfReader(handle)
        annots = [ref.get_object() for ref in written.pages[0]['/Annots']]
        assert [item['/Subtype'] for item in annots] == ['/Text', '/Link', '/Square']
        assert annots[0]['/Contents'] == '新便签😀' and '/RC' not in annots[0]
        assert written.pages[1]['/Annots'][0].get_object()['/Contents'] == '新增便签'
        assert written.outline[0].title == '原书签'
        assert written.outline[-1][0].title == '我的书签'


@pytest.mark.parametrize(('changes', 'error'), [
    (dict(annotations=[dict(page=9, kind='note', rect=[100, 200, 800, 900])]), '页码超出范围'),
    (dict(annotations=[dict(page=1, kind='box', rect=[100, 200, 80, 90])]), '批注区域无效'),
    (dict(annotations=[dict(page=1, kind='note', rect=[100, 200, 800, 900], text='  ')]), '批注类型或内容无效'),
    (dict(bookmarks=[dict(page=1, title=' ')]), '书签名称'),
    (dict(bookmarks=[dict(page=False, title='不接受布尔页码')]), '页码超出范围'),
    (dict(existing_edits=[dict(page=0, index=0, operation='remove')] * 2), '无效或重复'),
    (dict(existing_edits=[dict(page=0, index=1, operation='remove')]), '不能作为普通批注编辑'),
    (dict(existing_edits=[dict(page=0, index=3, operation='remove')]), '不能作为普通批注编辑'),
    (dict(existing_edits=[dict(page=0, index=4, operation='text', text='不允许')]), '不支持此项修改'),
    (dict(existing_edits=[dict(page=0, index=2, operation='text', text='\ud800')]), '便签最多'),
    (dict(existing_edits=[dict(page=0, index=2, operation='text', text='内含\0NUL')]), '便签最多'),
    (dict(annotations=[], bookmarks=[], existing_edits=[]), '请选择要保存'),
])
def test_preflight_and_export_reject_the_same_invalid_changes(tmp_path, document, changes, error):
    path, request = document
    original = path.read_bytes()
    requests = dict(request, **changes)
    for action in ('preflight', 'export'):
        with pytest.raises(ValueError, match=error):
            read_pdf(dict(requests, action=action, output=str(tmp_path)))
    assert not (tmp_path / 'annotated.pdf').exists()
    assert path.read_bytes() == original


def test_export_revalidates_fresh_request_and_revision_after_preflight(tmp_path, document):
    path, request = document
    assert read_pdf(dict(request, action='preflight'))['existing_removed'] == 1
    with pytest.raises(ValueError, match='编号无效'):
        bad_edits = [dict(page=0, index=99, operation='remove')]
        read_pdf(dict(request, action='export', output=str(tmp_path), existing_edits=bad_edits))
    path.write_bytes(path.read_bytes() + b'\n')
    for action in ('preflight', 'export'):
        with pytest.raises(ValueError, match='源 PDF 已变化'):
            read_pdf(dict(request, action=action, output=str(tmp_path)))
    assert not (tmp_path / 'annotated.pdf').exists()


def test_export_never_overwrites_source_if_named_like_the_workbench_output(tmp_path, document):
    original_path, request = document
    source = tmp_path / 'annotated.pdf'
    original = original_path.read_bytes()
    source.write_bytes(original)
    request['path'] = str(source)
    request['signature'] = read_pdf(dict(path=str(source), action='open'))['signature']
    assert read_pdf(dict(request, action='preflight'))['existing_removed'] == 1
    with pytest.raises(ValueError, match='不能覆盖原始 PDF'):
        read_pdf(dict(request, action='export', output=str(tmp_path)))
    assert source.read_bytes() == original
