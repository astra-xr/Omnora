from io import BytesIO
import logging
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook

from formabox import file_snapshot, officefiles, textops
from formabox.core import Cancelled, Context, EngineFailed, execute


def zip_payload(items):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name, data in items:
            archive.writestr(name, data)
    stream.seek(0)
    return stream


_DOCX = [('[Content_Types].xml', '<Types/>'), ('_rels/.rels', '<Relationships/>'),
         ('word/document.xml', '<document/>')]
_ODS = [('mimetype', 'application/vnd.oasis.opendocument.spreadsheet'),
        ('META-INF/manifest.xml', '<manifest/>'), ('content.xml', '<document-content/>')]


@pytest.mark.parametrize('target,entries', [('docx', _DOCX), ('ods', _ODS)])
def test_expected_office_container(target, entries):
    payload = zip_payload(entries)
    officefiles.verify_office_format(payload, payload.getbuffer().nbytes, target)


@pytest.mark.parametrize('target,entries', [
    ('xlsx', _DOCX), ('docx', _DOCX[1:]), ('docx', _DOCX[:2]+[('word/document.xml', '')]),
    ('odp', _ODS), ('ods', _ODS[:1]), ('ods', _ODS[1:]), ('docx', []),
])
def test_wrong_category_missing_parts_or_empty_office_containers(target, entries):
    payload = zip_payload(entries)
    with pytest.raises(EngineFailed, match=target.upper()):
        officefiles.verify_office_format(payload, payload.getbuffer().nbytes, target)


def test_duplicate_main_part_is_rejected():
    with pytest.warns(UserWarning, match='Duplicate name'):
        payload = zip_payload(_DOCX + [_DOCX[-1]])
    with pytest.raises(EngineFailed, match='DOCX'):
        officefiles.verify_office_format(payload, payload.getbuffer().nbytes, 'docx')


def test_corrupted_office_container_is_rejected():
    raw = zip_payload(_DOCX).getvalue()[:-3]
    with pytest.raises(EngineFailed, match='DOCX'):
        officefiles.verify_office_format(BytesIO(raw), len(raw), 'docx')


def test_original_changed_after_staging_never_reaches_engine(tmp_path, monkeypatch):
    source = tmp_path / '原表.xlsx'
    source.write_bytes(b'original')
    output = tmp_path / 'results'
    original_fstat = file_snapshot.os.fstat
    initial = source.stat()
    edited = False

    def edit_on_post_read(fd):
        nonlocal edited
        info = original_fstat(fd)
        if not edited and file_snapshot.os.path.samestat(initial, info):
            # Return the old descriptor metadata at the first check, then
            # mutate before the real read. The post-read check must catch it.
            edited = True
            source.write_bytes(b'updated by another process')
        return info

    monkeypatch.setattr(file_snapshot.os, 'fstat', edit_on_post_read)
    monkeypatch.setattr(textops, 'office_engine', lambda: 'test-engine')
    monkeypatch.setattr(Context, 'run', lambda *_a, **_kw: pytest.fail('changed input reached the engine'))
    with pytest.raises(ValueError, match='复制期间已变化'):
        execute({'tool': 'doc.office_convert', 'inputs': [str(source)], 'output': str(output),
                 'params': {'format': 'ods'}})
    assert list(output.iterdir()) == []
    assert source.read_bytes() == b'updated by another process'


def test_engine_output_wrong_type_rolls_back_earlier_good_file(tmp_path, monkeypatch):
    documents = [tmp_path / '甲.rtf', tmp_path / '乙.rtf']
    for source in documents:
        source.write_bytes(br'{\rtf1\ansi testing}')
    calls = 0

    def convert(_ctx, command, **_kwargs):
        nonlocal calls
        calls += 1
        result = Path(command[command.index('--outdir') + 1]) / 'document.docx'
        result.write_bytes(zip_payload(_DOCX if calls == 1 else _ODS).getvalue())

    monkeypatch.setattr(textops, 'office_engine', lambda: 'test-engine')
    monkeypatch.setattr(Context, 'run', convert)
    output = tmp_path / 'result'
    with pytest.raises(EngineFailed, match='DOCX'):
        execute({'tool': 'doc.office_convert', 'inputs': list(map(str, documents)), 'output': str(output)})
    assert calls == 2
    assert not any(output.iterdir())
    assert all(source.read_bytes() == br'{\rtf1\ansi testing}' for source in documents)


def locked_error():
    error = PermissionError('do not disclose this path')
    error.winerror = 32
    return error


class TemporaryProbe:
    def __init__(self, temp_path, failures):
        self.name = str(temp_path)
        self.failures = failures
        self.calls = 0

    def cleanup(self):
        self.calls += 1
        if self.calls <= self.failures:
            raise locked_error()


def test_transient_lock_retried_and_cleanup_succeeds(tmp_path, monkeypatch):
    probe = TemporaryProbe(tmp_path, 2)
    seen = []
    monkeypatch.setattr(textops.time, 'sleep', seen.append)
    monkeypatch.setattr(textops.tempfile, 'TemporaryDirectory', lambda **__: probe)
    with textops.office_workspace() as root:
        assert root == tmp_path
    assert probe.calls == 3 and seen == [.1, .3]


@pytest.mark.parametrize('reason, expected', [('success', EngineFailed), ('cancel', Cancelled), ('convert', ValueError)])
def test_persistent_lock_never_fakes_success_or_masks_original(tmp_path, monkeypatch, caplog, reason, expected):
    probe = TemporaryProbe(tmp_path, 5)
    monkeypatch.setattr(textops.time, 'sleep', lambda _: None)
    monkeypatch.setattr(textops.tempfile, 'TemporaryDirectory', lambda **__: probe)
    with caplog.at_level(logging.WARNING), pytest.raises(expected) as error:
        with textops.office_workspace():
            if reason == 'cancel':
                raise Cancelled('用户已取消')
            if reason == 'convert':
                raise ValueError('保留转换错误')
    assert probe.calls == 4
    assert 'do not disclose' not in str(error.value) + caplog.text
    if reason != 'convert':
        assert '未能清理' in str(error.value)
    else:
        assert '未能清理' in caplog.text and str(error.value) == '保留转换错误'


@pytest.mark.skipif(textops.office_engine() is None, reason='LibreOffice unavailable')
def test_real_spreadsheet_roundtrip_keeps_unicode_and_formula(tmp_path):
    original = tmp_path / '中文 原表.xlsx'
    book = Workbook()
    page = book.active
    page.append(['保留文字', 7, '=B1+2'])
    book.save(original)
    saved = original.read_bytes()
    progress = lambda *_args, **_kwargs: None
    to_ods = execute({'tool':'doc.office_convert', 'inputs':[str(original)], 'output':str(tmp_path / 'ODS'),
                      'params':{'format':'ods'}}, progress)
    ods = Path(to_ods['files'][0])
    assert ods.name.endswith('.ods') and original.read_bytes() == saved
    with ZipFile(ods) as archive:
        assert archive.testzip() is None and '保留文字' in archive.read('content.xml').decode('utf-8')
    to_xlsx = execute({'tool':'doc.office_convert', 'inputs':[str(ods)], 'output':str(tmp_path / 'XLSX'),
                       'params':{'format':'xlsx'}}, progress)
    book = load_workbook(to_xlsx['files'][0], read_only=True)
    try:
        assert list(next(book.active.values)) == ['保留文字', 7, '=B1+2']
    finally:
        book.close()


@pytest.mark.skipif(textops.office_engine() is None, reason='LibreOffice unavailable')
def test_real_presentation_roundtrip_keeps_slide_text(tmp_path):
    original = tmp_path / '演示 原稿.odp'
    with ZipFile(original, 'w') as archive:
        archive.writestr('mimetype', 'application/vnd.oasis.opendocument.presentation')
        archive.writestr('META-INF/manifest.xml', '''<manifest:manifest manifest:version="1.2"
 xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">
 <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.presentation"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
 </manifest:manifest>''')
        archive.writestr('content.xml', '''<office:document-content office:version="1.2"
 xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
 <office:body><office:presentation><draw:page draw:name="Test">
 <draw:frame svg:x="1cm" svg:y="1cm" svg:width="15cm" svg:height="3cm">
 <draw:text-box><text:p>万象演示内容</text:p></draw:text-box></draw:frame>
 </draw:page></office:presentation></office:body></office:document-content>''')
    saved = original.read_bytes()
    progress = lambda *_args, **_kwargs: None
    to_pptx = execute({'tool':'doc.office_convert', 'inputs':[str(original)], 'output':str(tmp_path / 'PPTX'),
                       'params':{'format':'pptx'}}, progress)
    pptx = Path(to_pptx['files'][0])
    with ZipFile(pptx) as archive:
        assert archive.testzip() is None and '万象演示内容' in archive.read('ppt/slides/slide1.xml').decode('utf-8')
    restored = execute({'tool':'doc.office_convert', 'inputs':[str(pptx)], 'output':str(tmp_path / 'ODP'),
                        'params':{'format':'odp'}}, progress)
    with ZipFile(restored['files'][0]) as archive:
        assert archive.testzip() is None and '万象演示内容' in archive.read('content.xml').decode('utf-8')
    assert original.read_bytes() == saved


@pytest.mark.parametrize('replace,xml', [
    (0, '<Types>'), (1, '<WrongRoot/>'), (2, '<document></broken>'),
    (2, '<document/>trailing'), (2, '<workbook/>'),
])
def test_rejects_broken_core_xml_even_with_valid_crc(replace, xml):
    entries = _DOCX.copy()
    entries[replace] = (entries[replace][0], xml)
    payload = zip_payload(entries)
    with pytest.raises(EngineFailed, match='DOCX'):
        officefiles.verify_office_format(payload, len(payload.getvalue()), 'docx')


@pytest.mark.parametrize('corrupt_image', [True, False])
def test_crc_checked_to_eof_on_main_part_and_embedded_media(corrupt_image):
    body = b'x' * (officefiles._CHUNK + 1) + b'original-tail'
    if corrupt_image:
        entries = _DOCX + [('word/media/image1.jpeg', body)]
    else:
        entries = _DOCX[:-1] + [('word/document.xml', b'<document>' + body + b'</document>')]
    raw = zip_payload(entries).getvalue().replace(b'original-tail', b'modified-tail')
    with pytest.raises(EngineFailed, match='DOCX'):
        officefiles.verify_office_format(BytesIO(raw), len(raw), 'docx')


def test_duplicate_non_core_member_is_also_rejected():
    extra = ('word/media/figure.jpeg', 'image bytes')
    with pytest.warns(UserWarning, match='Duplicate name'):
        payload = zip_payload(_DOCX + [extra, extra])
    with pytest.raises(EngineFailed, match='DOCX'):
        officefiles.verify_office_format(payload, len(payload.getvalue()), 'docx')


@pytest.mark.parametrize('limit,maximum', [
    ('_MAX_ENTRIES', len(_DOCX)), ('_MAX_EXPANDED', sum(len(xml) for _, xml in _DOCX)),
    ('_MAX_CORE_XML', max(len(xml) for _, xml in _DOCX)),
])
def test_decompression_limits_enforced_before_opening_members(monkeypatch, limit, maximum):
    payload = zip_payload(_DOCX)
    monkeypatch.setattr(officefiles, limit, maximum)
    officefiles.verify_office_format(payload, len(payload.getvalue()), 'docx')
    monkeypatch.setattr(officefiles, limit, maximum - 1)
    monkeypatch.setattr(ZipFile, 'open', lambda *_a, **_kw: pytest.fail('over budget payload opened'))
    with pytest.raises(EngineFailed, match='拆分文档'):
        officefiles.verify_office_format(payload, len(payload.getvalue()), 'docx')


def test_cancellation_during_member_scan_aborts_before_output(tmp_path, monkeypatch):
    from zipfile import ZipExtFile

    original = tmp_path / '来源.rtf'
    original.write_bytes(br'{\rtf1 Original}')
    marker, output = tmp_path / 'cancel', tmp_path / 'out'
    media = 'word/media/figure.jpeg'
    doc = zip_payload(_DOCX + [(media, b'x' * (3 * officefiles._CHUNK))])
    read = ZipExtFile.read
    chunks = []

    def stop_mid_member(part, size=-1):
        data = read(part, size)
        if part.name == media:
            chunks.append(len(data))
            marker.touch()
        return data

    def convert(_ctx, command, **_kwargs):
        target = Path(command[command.index('--outdir') + 1]) / 'document.docx'
        target.write_bytes(doc.getvalue())

    monkeypatch.setattr(textops, 'office_engine', lambda: 'test-engine')
    monkeypatch.setattr(Context, 'run', convert)
    monkeypatch.setattr(ZipExtFile, 'read', stop_mid_member)
    with pytest.raises(Cancelled):
        execute({'tool': 'doc.office_convert', 'inputs': [str(original)],
                 'cancel': str(marker), 'output': str(output)})
    assert chunks == [officefiles._CHUNK]
    assert not any(output.iterdir())
    assert original.read_bytes() == br'{\rtf1 Original}'
