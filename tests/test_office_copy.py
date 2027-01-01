import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from openpyxl.comments import Comment

from formabox.core import EngineFailed, execute
from formabox.office_extract import BASE, W, P, A, REL, RID
from formabox.office_sandbox import _body_reply


def go(path, preview=False, terms='机密|密文'):
    result = execute(dict(tool='privacy.office_copy', inputs=[str(path)], output=str(path.parent / 'out'),
                          params=dict(preview=preview, terms=terms)), lambda *_a, **_kw: None)
    files = list(map(Path, result['files']))
    assert len(files) == (1 if preview else 2)
    report = files[-1].read_text(encoding='utf-8')
    assert all(x not in report for x in ['机密', '密文', '13800138000', '秘密', path.name])
    return '' if preview else files[0].read_text(encoding='utf-8'), json.loads(report)


def test_multi_sheet_hidden_and_formula(tmp_path):
    path = tmp_path / '机密.xlsx'
    book = Workbook()
    page = book.active
    page.append(['机密文保留', '秘密列', '=1+1', 13800138000])
    page['A1'].comment = Comment('秘密内容', '秘密')
    page.column_dimensions['B'].hidden = True
    page.append(['秘密行'])
    page.row_dimensions[2].hidden = True
    for state in ('hidden', 'veryHidden', 'visible'):
        sheet = book.create_sheet()
        sheet.sheet_state = state
        sheet.append(['秘密' if state != 'visible' else '末页'])
    book.save(path)
    data = path.read_bytes()
    _, stats = go(path, True)
    assert stats['preview'] and stats['changed_blocks'] == 2 and stats['sections'] == 2
    assert stats['skipped']['hidden'] == 4 and stats['skipped']['formulas'] == 1
    assert go(path)[0].splitlines() == ['████保留', '████', '末页']
    assert path.read_bytes() == data


def test_word_revisions_fields_and_runs(tmp_path):
    path = tmp_path / '修订.docx'
    with ZipFile(path, 'w') as z:
        z.writestr('word/document.xml', f'''<document xmlns="{W[1:-1]}"><body><p>
        <r><t>保留机</t></r><ins><r><t>密文</t></r></ins>
        <del><r><delText>秘密</delText></r></del><moveFrom><r><t>秘密</t></r></moveFrom>
        <r><rPr><vanish/></rPr><t>秘密</t></r><r><instrText>秘密</instrText></r>
        </p></body></document>''')
        z.writestr('word/embeddings/data.bin', b'bad')
        z.writestr('word/comments.xml', '秘密')
    text, stats = go(path)
    assert text.strip() == '保留████'
    assert stats['skipped']['revisions'] == 2 and stats['skipped']['attachments'] == 1


def slides(path, target='slides/slide1.xml'):
    with ZipFile(path, 'w') as z:
        z.writestr('ppt/presentation.xml', f'''<presentation xmlns="{P[1:-1]}" xmlns:r="{RID[1:-3]}">
        <sldIdLst><sldId r:id="s1"/><sldId r:id="s2"/></sldIdLst></presentation>''')
        z.writestr('ppt/_rels/presentation.xml.rels', f'''<Relationships xmlns="{REL.split('}')[0][1:]}">
        <Relationship Id="s1" Target="{target}"/><Relationship Id="s2" Target="/ppt/slides/slide2.xml"/>
        </Relationships>''')
        for i in range(1, 4):
            z.writestr(f'ppt/slides/slide{i}.xml', f'''<sld xmlns="{P[1:-1]}" xmlns:a="{A[1:-1]}" show="{int(i!=2)}">
            <cSld><spTree><sp><txBody><a:p><a:r><a:t>机</a:t></a:r>
            <a:r><a:t>密文{i}</a:t></a:r></a:p></txBody></sp>
            <sp><nvSpPr><cNvPr hidden="1"/></nvSpPr><txBody><a:p><a:r><a:t>秘密</a:t></a:r></a:p></txBody></sp>
            </spTree></cSld></sld>''')
        z.writestr('ppt/notesSlides/notesSlide1.xml', '秘密')


def test_slide_order_notes_hidden_and_unreferenced(tmp_path):
    path = tmp_path / '演示.pptx'
    slides(path)
    text, stats = go(path)
    assert text.strip() == '████1' and stats['sections'] == 1
    assert stats['skipped']['notes'] == 1 and stats['skipped']['hidden'] == 2


@pytest.mark.parametrize('target', ['../slides/slide1.xml', 'file:///slides/slide1.xml', 'https://invalid/'])
def test_refuse_nonlocal_parts(tmp_path, target):
    path = tmp_path / '错误.pptx'
    slides(path, target)
    with pytest.raises((ValueError, EngineFailed)):
        go(path)
    assert not list(tmp_path.rglob('*.txt'))


@pytest.mark.parametrize('data', ['<!DOCTYPE x><x/>', '<x>' * 97 + '</x>' * 97, 'broken'])
def test_bad_xml(tmp_path, data):
    path = tmp_path / '错误.docx'
    with ZipFile(path, 'w') as z:
        z.writestr('word/document.xml', data)
    with pytest.raises((ValueError, EngineFailed)):
        go(path)


@pytest.mark.parametrize('data', [b'[]', b'{"error":"sensitive"}', b'[{},[42]]', b'bad'])
def test_parser_output_validation(data):
    with pytest.raises(EngineFailed):
        _body_reply(io.BytesIO(data))


def word_sample(path, paragraphs, styles=''):
    with ZipFile(path, 'w') as z:
        z.writestr('word/document.xml', f'<document xmlns="{W[1:-1]}"><body>{paragraphs}</body></document>')
        if styles:
            z.writestr('word/styles.xml', f'<styles xmlns="{W[1:-1]}" xmlns:w="{W[1:-1]}">{styles}</styles>')
        z.writestr('docProps/core.xml', '秘密属性')
        z.writestr('word/comments.xml', '秘密批注')
        z.writestr('word/embeddings/object.bin', '秘密附件')


def test_across_paragraphs_and_full_width_text(tmp_path):
    path = tmp_path / '段落.docx'
    word_sample(path, ''.join(f'<p><r><t>{s}</t></r></p>' for s in
                              ['保留机', '密', '文', '号码１３８', '00 13', '8000结束']))
    text, stats = go(path)
    assert text.splitlines() == ['保留████', '████', '████', '号码████', '████', '████结束']
    assert stats['changed_blocks'] == 6
    assert go(path, True)[1]['changed_blocks'] == 6


def test_hidden_style_chains_and_nested_revisions(tmp_path):
    path = tmp_path / '继承.docx'
    word_sample(path, f'''<p xmlns:w="{W[1:-1]}"><pPr><pStyle w:val="derived"/></pPr>
        <r><t>秘密段落</t></r></p>
        <p xmlns:w="{W[1:-1]}"><r><rPr><rStyle w:val="derived"/><vanish w:val="0"/></rPr>
        <t>秘密字符</t></r><ins><del><ins><r><t>秘密修订</t></r></ins></del></ins>
        <moveFromRangeStart w:id="1"/><r><t>秘密移动</t></r></p>
        <p xmlns:w="{W[1:-1]}"><customXmlDelRangeStart w:id="2"/><moveFromRangeEnd w:id="1"/>
        <r><t>秘密嵌套</t></r><customXmlDelRangeEnd w:id="2"/><r><t>保留</t></r></p>''',
        '''<style w:styleId="base"><rPr><vanish/></rPr></style>
           <style w:styleId="nested"><basedOn w:val="base"/></style>
           <style w:styleId="derived"><basedOn w:val="nested"/></style>''')
    text, stats = go(path)
    assert text.strip() == '保留'
    assert stats['skipped']['hidden'] == 2 and stats['skipped']['revisions'] == 3


@pytest.mark.parametrize('cycle', [True, False])
def test_invalid_style_or_revision_range_fails_closed(tmp_path, cycle):
    path = tmp_path / '无效.docx'
    node = '<pPr><pStyle w:val="loop"/></pPr>' if cycle else '<moveFromRangeStart w:id="2"/>'
    word_sample(path, f'<p xmlns:w="{W[1:-1]}">{node}<r><t>秘密</t></r></p>',
                '<style w:styleId="loop"><basedOn w:val="loop"/></style>')
    with pytest.raises((ValueError, EngineFailed)):
        go(path)


def test_hidden_custom_format_and_split_number(tmp_path):
    path = tmp_path / '样例.xlsx'
    book = Workbook()
    page = book.active
    page.append(['秘密', '号码1380', '0138000', '保留'])
    page['A1'].number_format = ';;;'
    book.save(path)
    text, stats = go(path)
    assert text.splitlines() == ['号码████', '████', '保留']
    assert stats['skipped']['hidden'] == 1


def test_layout_rebuild_drops_source_parts_and_keeps_geometry(tmp_path):
    path = tmp_path / '布局.docx'
    word_sample(path, f'''<p xmlns:w="{W[1:-1]}"><pPr><jc w:val="center"/>
        <spacing w:before="120" w:after="240"/><pageBreakBefore/></pPr>
        <r><t>保留 &amp; 机</t></r></p><p><r><t>密文</t></r></p>
        <sectPr xmlns:w="{W[1:-1]}"><pgSz w:w="12000" w:h="16000"/>
        <pgMar w:top="1000" w:left="1100"/></sectPr>''')
    original = path.read_bytes()
    job = dict(tool='privacy.office_copy', inputs=[str(path)], output=str(tmp_path / 'out'),
               params=dict(preview=False, terms='机密文', layout=True))
    files = execute(job, lambda *_a, **_kw: None)['files']
    assert path.read_bytes() == original and Path(files[0]).suffix == '.docx'
    with ZipFile(files[0]) as z:
        assert set(z.namelist()) == {'[Content_Types].xml', '_rels/.rels', 'word/document.xml'}
        for name in z.namelist():
            data = z.read(name).decode()
            assert all(s not in data for s in ('秘密', '机密', '密文', '附件', '批注', '属性'))
        from xml.etree import ElementTree as ET
        root = ET.fromstring(z.read('word/document.xml'))
        assert [t.text for t in root.iter(W+'t')] == ['保留 & ████', '████']
        assert next(root.iter(W+'jc')).get(W+'val') == 'center'
        assert next(root.iter(W+'spacing')).get(W+'before') == '120'
        assert len(list(root.iter(W+'pageBreakBefore'))) == 1
        assert next(root.iter(W+'pgSz')).get(W+'w') == '12000'
        assert next(root.iter(W+'pgMar')).get(W+'left') == '1100'
    assert go(Path(files[0]))[0].splitlines() == ['保留 & ████', '████']


def test_layout_rejects_unsupported_tables(tmp_path):
    path = tmp_path / '表格.docx'
    word_sample(path, '<tbl><tr><tc><p><r><t>内容</t></r></p></tc></tr></tbl>')
    with pytest.raises(ValueError, match='版式重建'):
        execute(dict(tool='privacy.office_copy', inputs=[str(path)], output=str(tmp_path / 'out'),
                     params=dict(preview=False, layout=True)), lambda *_a, **_kw: None)
    assert go(path)[0].strip() == '内容'


@pytest.mark.parametrize('value', ['center" onclick="bad', 17, True])
def test_reject_untrusted_layout_scalar(value):
    from formabox.office_extract import COUNTERS
    reply = [dict.fromkeys(COUNTERS, 0), ['保留'], [[1000, 1200, 1, 1, 1, 1], [[value, False, 0, 0]]]]
    with pytest.raises(EngineFailed):
        _body_reply(io.BytesIO(json.dumps(reply).encode()), include_layout=True)
