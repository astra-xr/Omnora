"""Read-only native previews, including malformed and partial Office packages."""
import json
import socket
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook

from formabox import viewer_office
from formabox.viewer_office import PreviewError, read_office


_SCHEMA = 'http://schemas.openxmlformats.org/'
_REL = _SCHEMA + 'officeDocument/2006/relationships'
_W = _SCHEMA + 'wordprocessingml/2006/main'
_X = _SCHEMA + 'spreadsheetml/2006/main'
_P = _SCHEMA + 'presentationml/2006/main'
_A = _SCHEMA + 'drawingml/2006/main'


def _save(path, parts):
    with ZipFile(path, 'w', ZIP_DEFLATED) as package:
        for name, data in parts.items():
            package.writestr(name, data)
    return path


def _rels(*parts):
    items = ''.join(f'<Relationship Id="{key}" Type="{_REL}/{kind}" Target="{target}"/>'
                    for key, kind, target in parts)
    return f'<Relationships xmlns="{_SCHEMA}package/2006/relationships">{items}</Relationships>'


def _ooxml(path, kind, root):
    return {
        '[Content_Types].xml': f'<Types xmlns="{_SCHEMA}package/2006/content-types">'
        f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.'
        f'{kind}.main+xml"/></Types>',
        '_rels/.rels': _rels(('id1', 'officeDocument', path)), path: root,
    }


def _word(contents):
    return _ooxml('word/document.xml', 'wordprocessingml.document',
                  f'<w:document xmlns:w="{_W}"><w:body>{contents}</w:body></w:document>')


def _odf(kind, body, styles=''):
    mime = 'application/vnd.oasis.opendocument.' + kind
    base = 'urn:oasis:names:tc:opendocument:xmlns:'
    declarations = ' '.join(f'xmlns:{name}="{base}{name}:1.0"' for name in
                            ('office', 'text', 'table', 'drawing', 'style', 'presentation'))
    return {
        'mimetype': mime,
        'META-INF/manifest.xml': f'<m:manifest xmlns:m="{base}manifest:1.0">'
        f'<m:file-entry m:full-path="/" m:media-type="{mime}"/></m:manifest>',
        'content.xml': f'<office:document-content {declarations}>{styles}'
        f'<office:body><office:{kind}>{body}</office:{kind}></office:body></office:document-content>',
    }


def test_word_text_only_and_no_side_effects(tmp_path, monkeypatch):
    parts = _word('<w:p><w:r><w:t>公式</w:t><w:tab/><w:t>结果</w:t><w:br/></w:r>'
                  '<w:hyperlink><w:r><w:t>说明</w:t></w:r></w:hyperlink>'
                  '<w:r><w:rPr><w:vanish/></w:rPr><w:t>秘密</w:t></w:r>'
                  '<w:del><w:r><w:t>旧文</w:t></w:r></w:del><w:r><w:instrText>URL</w:instrText></w:r></w:p>'
                  '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>表格</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
    parts['word/_rels/document.xml.rels'] = _rels(('link', 'hyperlink', 'https://example.invalid'))
    path = _save(tmp_path / '只读 1.DOCX', parts)
    source = path.read_bytes()
    monkeypatch.setattr(socket, 'socket', lambda *a, **k: pytest.fail('unexpected network'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('unexpected process'))
    reply = read_office(path)
    assert reply['kind'] == 'text'
    section, = reply['sections']
    assert section['title'] == 'Word 正文' and section['text'] == '公式\t结果\n说明\n表格'
    assert [b['kind'] for b in section['blocks']] == ['paragraph', 'table']
    assert list(tmp_path.iterdir()) == [path] and path.read_bytes() == source


def test_xlsx_real_multisheet_coordinates_and_formula(tmp_path):
    path = tmp_path / '测试.xlsx'
    book = Workbook()
    data = book.active
    data.title = '资料'
    data['B1'] = '换行\n✓'
    data['C1'] = '隐藏列'
    data.column_dimensions['C'].hidden = True
    data['A2'] = '隐藏行'
    data.row_dimensions[2].hidden = True
    data['A3'] = False
    data['D3'] = '=B1+1'
    book.create_sheet('空表')
    book.create_sheet('秘密').sheet_state = 'veryHidden'
    book.save(path)
    reply = read_office(path)
    assert reply['kind'] == 'table'
    assert reply['sections'] == [
        dict(title='资料', rows=[['', '换行\n✓', '', ''], ['', '', '', ''], ['FALSE', '', '', '=B1+1']]),
        dict(title='空表', rows=[])]
    assert '不计算' in reply['notice'] and '隐藏' in reply['notice']


def _xlsx():
    parts = _ooxml('xl/workbook.xml', 'spreadsheetml.sheet',
                   f'<workbook xmlns="{_X}" xmlns:r="{_REL}"><sheets>'
                   '<sheet name="一" r:id="r1"/></sheets></workbook>')
    parts['xl/_rels/workbook.xml.rels'] = _rels(('r1', 'worksheet', 'worksheets/sheet2.xml'))
    parts['xl/sharedStrings.xml'] = (f'<sst xmlns="{_X}"><si><r><t>拼</t></r><r><t>接</t></r>'
                                     '<rPh><t>不显示拼音</t></rPh></si></sst>')
    parts['xl/worksheets/sheet2.xml'] = (f'<worksheet xmlns="{_X}"><sheetData><row r="2">'
                                        '<c r="A2" t="s"><v>0</v></c><c r="D2"><f t="shared"/><v>26</v></c>'
                                        '</row></sheetData></worksheet>')
    return parts


def test_xlsx_rich_shared_strings_cached_formula(tmp_path):
    path = _save(tmp_path / '数据.xlsx', _xlsx())
    assert read_office(path)['sections'][0]['rows'] == [['', '', '', ''], ['拼接', '', '', '26']]


@pytest.mark.parametrize('target', ['../sheet.xml', 'file:///a.xml', 'https://example.invalid/data.xml'])
def test_sheet_must_be_a_known_internal_part(tmp_path, target):
    parts = _xlsx()
    parts['xl/_rels/workbook.xml.rels'] = _rels(('r1', 'worksheet', target))
    with pytest.raises(PreviewError):
        read_office(_save(tmp_path / '外链.xlsx', parts))


def test_powerpoint_relationship_order_and_hidden_slide(tmp_path):
    parts = _ooxml('ppt/presentation.xml', 'presentationml.presentation',
                   f'<p:presentation xmlns:p="{_P}" xmlns:r="{_REL}"><p:sldIdLst>'
                   '<p:sldId r:id="r3"/><p:sldId r:id="r1"/><p:sldId r:id="r2"/>'
                   '</p:sldIdLst></p:presentation>')
    parts['ppt/_rels/presentation.xml.rels'] = _rels(*[(f'r{n}', 'slide', f'slides/slide{n}.xml')
                                                       for n in (1, 2, 3)])
    for n in (1, 2, 3):
        parts[f'ppt/slides/slide{n}.xml'] = (
            f'<p:sld xmlns:p="{_P}" xmlns:a="{_A}" show="{int(n != 1)}"><p:cSld><p:spTree>'
            f'<p:sp><p:txBody><a:p><a:r><a:t>内容 {n}</a:t></a:r></a:p></p:txBody></p:sp>'
            '<p:sp><p:nvSpPr><p:cNvPr hidden="true"/></p:nvSpPr><p:txBody><a:p><a:r>'
            '<a:t>隐藏</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
    parts['ppt/notesSlides/notesSlide3.xml'] = '<notes>备注</notes>'
    sections = read_office(_save(tmp_path / '演示.pptx', parts))['sections']
    assert [(part['title'], part['text']) for part in sections] == [
        ('幻灯片 1', '内容 3'), ('幻灯片 3', '内容 2')]


def test_odt_visible_text_whitespace_and_notes(tmp_path):
    parts = _odf('text', '<text:h>标题</text:h><text:p>正<text:s text:c="2"/>文<text:line-break/>'
                 '<text:span>内容</text:span><office:annotation><text:p>批注</text:p></office:annotation>'
                 '末尾</text:p>')
    assert read_office(_save(tmp_path / '文档.odt', parts))['sections'][0]['text'] == '标题\n正  文\n内容末尾'


def test_ods_repeated_columns_hidden_sheet_and_formula(tmp_path):
    parts = _odf('spreadsheet',
                 '<table:table table:name="正常"><table:table-row table:number-rows-repeated="2">'
                 '<table:table-cell table:number-columns-repeated="2"><text:p>表</text:p></table:table-cell>'
                 '<table:covered-table-cell/><table:table-cell table:formula="of:=1+2" office:value="3"/>'
                 '</table:table-row></table:table><table:table table:name="私密" table:style-name="hd"/>',
                 '<office:automatic-styles><style:style style:name="hd"><style:table-properties '
                 'table:display="false"/></style:style></office:automatic-styles>')
    assert read_office(_save(tmp_path / '测试.ods', parts))['sections'] == [
        dict(title='正常', rows=[['表', '表', '', '=1+2']] * 2)]


def test_odp_skip_hidden_and_notes(tmp_path):
    parts = _odf('presentation', '<drawing:page presentation:visibility="hidden"><text:p>隐藏</text:p>'
                 '</drawing:page><drawing:page><text:p>显示</text:p><presentation:notes>'
                 '<text:p>讲稿</text:p></presentation:notes></drawing:page>')
    section, = read_office(_save(tmp_path / '幻灯片.odp', parts))['sections']
    assert (section['title'], section['text']) == ('幻灯片 2', '显示')


@pytest.mark.parametrize('mutation', ['type', 'dtd', 'depth', 'duplicate', 'traversal', 'limit', 'alias'])
def test_unsafe_or_misnamed_packages_rejected_without_leaking_path(tmp_path, monkeypatch, mutation):
    data = _word('<w:p/>')
    if mutation == 'type':
        data['[Content_Types].xml'] = data['[Content_Types].xml'].replace('document.main', 'macroEnabled.main')
    elif mutation == 'dtd':
        data['word/document.xml'] = ('<!DOCTYPE doc>' + data['word/document.xml']).encode('utf-16')
    elif mutation == 'depth':
        data = _word('<w:p>' * 100 + '</w:p>' * 100)
    elif mutation == 'duplicate':
        data['WORD/DOCUMENT.xml'] = data['word/document.xml']
    elif mutation == 'traversal':
        data['../不能释放'] = '只读'
    elif mutation == 'limit':
        monkeypatch.setattr(viewer_office, '_MAX_XML', 256)
    elif mutation == 'alias':
        data = _odf('text', '<text:p/>')
    with pytest.raises(PreviewError) as exc:
        read_office(_save(tmp_path / '不能泄露.docx', data))
    assert '不能泄露' not in str(exc.value)
    assert not (tmp_path.parent / '不能释放').exists()


def test_large_repeated_grid_is_bounded(tmp_path):
    data = _odf('spreadsheet', '<table:table><table:table-row table:number-rows-repeated="9999999">'
                '<table:table-cell table:number-columns-repeated="9999999"><text:p>大</text:p>'
                '</table:table-cell></table:table-row></table:table>')
    reply = read_office(_save(tmp_path / '大表.ods', data))
    rows = reply['sections'][0]['rows']
    assert len(rows) == 300 and len(rows[-1]) == 100 and rows[-1][-1] == '大'
    assert '仅显示部分' in reply['notice']
    assert len(json.dumps(reply, ensure_ascii=False).encode()) < 4 * 1024 * 1024


def test_long_word_document_has_visible_truncation(tmp_path):
    data = _word('<w:p><w:r><w:t>' + '字' * 260_000 + '</w:t></w:r></w:p>')
    reply = read_office(_save(tmp_path / '长文.docx', data))
    assert reply['sections'][0]['text'] == '字' * 250_000
    assert '仅显示部分' in reply['notice']


def test_word_heading_offsets_after_non_bmp_and_table_ranges(tmp_path):
    parts = _word('<w:p><w:r><w:t>🧭测</w:t></w:r></w:p>'
                  '<w:p><w:pPr><w:pStyle w:val="CustomHeading"/></w:pPr>'
                  '<w:r><w:t>正文标题</w:t></w:r></w:p>'
                  '<w:p><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/>'
                  '</w:numPr></w:pPr><w:r><w:t>清单</w:t></w:r></w:p>'
                  '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>格一</w:t></w:r></w:p></w:tc>'
                  '<w:tc><w:p><w:r><w:t>格二</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
    parts['word/styles.xml'] = (f'<w:styles xmlns:w="{_W}">'
                                '<w:style w:type="paragraph" w:styleId="CustomHeading">'
                                '<w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style></w:styles>')
    section, = read_office(_save(tmp_path / '结构.docx', parts))['sections']
    assert section['outline'] == [dict(offset=4, title='正文标题', level=2)]
    assert '• 清单' in section['text']
    block = next(b for b in section['blocks'] if b['kind'] == 'table')
    assert section['text'].encode('utf-16-le')[block['start'] * 2:block['end'] * 2].decode('utf-16-le') == '格一\t格二'


def test_odt_outline_and_rows(tmp_path):
    parts = _odf('text', '<text:h text:outline-level="2">资料</text:h><table:table>'
                 '<table:table-row><table:table-cell><text:p>格一</text:p></table:table-cell>'
                 '<table:table-cell><text:p>格二</text:p></table:table-cell></table:table-row>'
                 '</table:table><text:list><text:list-item><text:p>提纲</text:p></text:list-item></text:list>')
    section, = read_office(_save(tmp_path / '表格.odt', parts))['sections']
    assert section['text'] == '资料\n格一\t格二\n• 提纲'
    assert section['outline'] == [{'offset': 0, 'level': 2, 'title': '资料'}]
    assert [b['kind'] for b in section['blocks']] == ['heading', 'table', 'listItem']


def test_odp_has_outline_for_title_frame(tmp_path):
    parts = _odf('presentation', '<drawing:page><drawing:frame presentation:class="title">'
                 '<drawing:text-box><text:p>标题</text:p></drawing:text-box>'
                 '</drawing:frame><text:p>内容</text:p></drawing:page>')
    section, = read_office(_save(tmp_path / '幻灯片.odp', parts))['sections']
    assert section['outline'] == [dict(offset=0, level=1, title='标题')]
    assert section['text'] == '标题\n内容'
