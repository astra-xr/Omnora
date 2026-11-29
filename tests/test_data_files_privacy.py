import json
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from formabox.core import execute, find_executable
from formabox.studio_preview import preview_tool


def run(tmp, tool, inputs, **params):
    result = execute(dict(tool=tool, inputs=list(map(str, inputs)), params=params, output=str(tmp/'结果')),
                     lambda *a, **kw: None)
    return [Path(path) for path in result['files']]


def preview(tmp, tool, path, **params):
    scratch = tmp/'预览'
    scratch.mkdir(exist_ok=True)
    return preview_tool(dict(tool=tool, inputs=[str(path)], params=params,
                             output=str(scratch), page=1, purpose='evaluate'))


def test_data_xml_roundtrip_and_untrusted_yaml(tmp_path):
    source = tmp_path/'中.xml'
    source.write_text('<root xmlns="urn:local" id="x">前<a/>后</root>', encoding='utf-8')
    yaml, = run(tmp_path, 'data.convert', [source], format='yaml')
    xml, = run(tmp_path, 'data.convert', [yaml], format='xml')
    assert 'id="x">前<' in xml.read_text(encoding='utf-8') and '/>后' in xml.read_text(encoding='utf-8')
    yaml = tmp_path/'坏.yaml'
    yaml.write_text('top: &anchor [3]\nnext: *anchor\n', encoding='utf-8')
    with pytest.raises(ValueError, match='锚点和别名'):
        run(tmp_path, 'data.convert', [yaml])
    source.write_text('<!DOCTYPE x [<!ENTITY y "abc">]><x>&y;</x>', encoding='utf-8')
    with pytest.raises(ValueError, match='DTD'):
        run(tmp_path, 'data.convert', [source])


def test_regex_timeout_and_conflicting_names_do_not_publish(tmp_path):
    source = tmp_path/'0001-picture.txt'
    source.write_text('a'*600+'x', encoding='utf-8')
    with pytest.raises(ValueError, match='超时'):
        run(tmp_path, 'text.regex', [source], pattern='(a|aa)+$')
    source.write_bytes(b'first\r\nabc\r\nlast\n')
    replaced, = run(tmp_path, 'text.regex', [source], pattern=r'(?m)^abc$', replacement='替换')
    assert replaced.read_bytes() == 'first\n替换\nlast\n'.encode('utf-8')
    renamed, = run(tmp_path, 'file.rename', [source], mode='regex', find=r'^\d+-', replacement='')
    assert renamed.name == 'picture.txt' and renamed.read_bytes() == source.read_bytes()
    other = tmp_path/'0002-picture.txt'
    other.write_text('other', encoding='utf-8')
    with pytest.raises(ValueError, match='文件名重复'):
        run(tmp_path, 'file.rename', [source, other], mode='regex', find=r'^\d+-', replacement='')


def test_dedupe_choice_keeps_structure_and_respects_stale_plan(tmp_path):
    folder = tmp_path/'目录'
    folder.mkdir()
    a, b = folder/'a.txt', folder/'b.txt'
    a.write_text('same')
    b.write_text('same')
    view = preview(tmp_path, 'file.dedupe_collection', folder)
    key = view['groups'][0]['key']
    copied, manifest = run(tmp_path, 'file.dedupe_collection', [folder], fingerprint=view['fingerprint'],
                           selection=json.dumps({key: view['groups'][0]['paths'][1]}))
    assert [item.name for item in copied.rglob('*.txt')] == ['b.txt']
    assert a.exists() and b.exists() and json.loads(manifest.read_text(encoding='utf-8'))['duplicates']
    b.write_text('different')
    with pytest.raises(ValueError, match='源文件已变化'):
        run(tmp_path, 'file.dedupe_collection', [folder], fingerprint=view['fingerprint'])


def test_archive_integrity_reads_zip_payload_and_guarded_paths(tmp_path):
    file = tmp_path/'包.zip'
    payload = b'strict verification payload'
    with ZipFile(file, 'w', ZIP_STORED) as archive:
        archive.writestr('folder/a.txt', payload)
    out, = run(tmp_path, 'file.archive', [file], operation='校验')
    assert json.loads(out.read_text(encoding='utf-8')) == dict(members=1, bytes=len(payload))
    from zipfile import BadZipFile
    file.write_bytes(file.read_bytes().replace(payload, b'x'+payload[1:]))
    with pytest.raises(BadZipFile):
        run(tmp_path, 'file.archive', [file], operation='校验')


def test_metadata_clean_removes_pdf_xmp_and_reopens_office(tmp_path):
    pdf = tmp_path/'原件.pdf'
    writer = PdfWriter()
    writer.add_blank_page(230, 240)
    writer.add_metadata({'/Author': 'PRIVATE-INFO'})
    xmp = DecodedStreamObject()
    xmp.set_data(b'<metadata>PRIVATE-XMP</metadata>')
    writer.root_object[NameObject('/Metadata')] = writer._add_object(xmp)
    writer.write(pdf)
    xlsx = tmp_path/'原件.xlsx'
    book = Workbook()
    book.properties.creator = 'PRIVATE-OFFICE'
    book.active['A1'] = '内容保留'
    book.save(xlsx)
    cleaned_pdf, cleaned_xlsx = run(tmp_path, 'privacy.doc_metadata', [pdf, xlsx])
    assert b'PRIVATE' not in cleaned_pdf.read_bytes()
    assert len(PdfReader(cleaned_pdf).pages) == 1 and b'PRIVATE-XMP' in pdf.read_bytes()
    workbook = load_workbook(cleaned_xlsx)
    assert workbook.active['A1'].value == '内容保留'
    workbook.close()
    with ZipFile(cleaned_xlsx) as cleaned, ZipFile(xlsx) as original:
        assert b'PRIVATE-OFFICE' in original.read('docProps/core.xml')
        assert b'PRIVATE-OFFICE' not in cleaned.read('docProps/core.xml')
        assert b'creator' not in cleaned.read('docProps/core.xml')


def test_ocr_proposals_require_confirmation_and_protect_original(tmp_path):
    if not find_executable('tesseract'):
        pytest.skip('requires Tesseract')
    source = tmp_path/'号码.png'
    with Image.new('RGB', (850, 175), 'white') as image:
        ImageDraw.Draw(image).text((70, 30), '13800138000', font=ImageFont.load_default(74), fill='black')
        image.save(source, dpi=(240, 240))
    original = source.read_bytes()
    view = preview(tmp_path, 'privacy.assist', source, detection='号码', language='eng')
    found = next(row for row in view['suggestions'] if row['kind'] == '手机号')
    with pytest.raises(ValueError, match='至少一处'):
        run(tmp_path, 'privacy.assist', [source], fingerprint=view['fingerprint'])
    masked, = run(tmp_path, 'privacy.assist', [source], fingerprint=view['fingerprint'],
                  regions=json.dumps([dict(page=1, region=found['region'])]))
    with Image.open(masked) as image:
        x, y, w, h = found['region']
        assert image.getpixel((int((x+w/2)*image.width), int((y+h/2)*image.height))) == (0, 0, 0)
    assert source.read_bytes() == original
