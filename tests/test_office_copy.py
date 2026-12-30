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
