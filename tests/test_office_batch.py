"""Office intake, private batch diagnostics and the actual folder preview/execution route."""
import errno
import json
from pathlib import Path
from xml.etree import ElementTree as XML

from pypdf import PdfReader, PdfWriter
import pytest

from formabox import textops
from formabox.core import Cancelled, Context, EngineFailed, execute
from formabox.input_contract import contracts
from formabox.pdfconversion import WORD, write_word_package
from formabox.protocol import error_code
from formabox.studio_preview import preview_tool


def request(tmp_path, tool, *paths, **params):
    return dict(tool=tool, inputs=list(map(str, paths)), output=str(tmp_path / '导出'), params=params)


def preview(tmp_path, folder, **params):
    job = request(tmp_path, 'folder.batch', folder, operation='Office 转 PDF', **params)
    return preview_tool(dict(job, output=str(tmp_path)))


def test_folder_rule_matches_pdf_catalog_and_honors_saved_filters(tmp_path):
    folder = tmp_path / '原件'
    nested = folder / '子目录'
    nested.mkdir(parents=True)
    extensions = {'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp', 'rtf'}
    assert set(contracts()['doc.pdf']['suffixes']) == extensions
    for ext in extensions | {'png', 'pdf'}:
        (nested if ext == 'odp' else folder).joinpath('资料.' + ext.upper()).touch()
    rows = preview(tmp_path, folder)['rows']
    assert {Path(row['name']).suffix[1:].lower() for row in rows} == extensions
    assert preview(tmp_path, folder, suffixes='.OdP,ODS')['rows'] == [
        {'name': '资料.ODS', 'bytes': 0}, {'name': '子目录/资料.ODP', 'bytes': 0}]
    old = 'doc,docx,odt,xls,xlsx,ppt,pptx,rtf'
    filtered = preview(tmp_path, folder, suffixes=old)
    assert {row['name'] for row in filtered['rows']} == {'资料.' + ext.upper() for ext in old.split(',')}
    # A preview made when the default rule didn't include ODP/ODS cannot
    # silently authorize a different file list.
    with pytest.raises(ValueError, match='重新预览'):
        execute(request(tmp_path, 'folder.batch', folder, operation='Office 转 PDF',
                        fingerprint=filtered['fingerprint']))
    assert not list((tmp_path / '导出').iterdir())


@pytest.mark.parametrize('tool,ext,reason', [
    ('doc.pdf', 'docx', '0 字节'), ('doc.pdf', '目录.docx', '普通文件'),
    ('doc.pdf', 'ods', '0 字节'), ('doc.pdf', 'txt', '不支持'),
    ('doc.office_convert', 'rtf', '0 字节'), ('doc.office_convert', 'xlsx', '文档类别'),
])
def test_invalid_later_input_prevents_engine_start(tmp_path, monkeypatch, tool, ext, reason):
    first = tmp_path / '先处理.rtf'
    first.write_bytes(br'{\rtf1\ansi Test}')
    bad = tmp_path / ('保密.' + ext)
    bad.mkdir() if ext.startswith('目录') else bad.touch()
    monkeypatch.setattr(textops, 'office_engine', lambda: pytest.fail('unexpected engine lookup'))
    with pytest.raises(ValueError, match='2/2.*输入检查.*' + reason) as caught:
        execute(request(tmp_path, tool, first, bad))
    assert bad.stem not in str(caught.value)
    assert not list((tmp_path / '导出').iterdir())


def test_empty_after_preflight_is_still_rejected(tmp_path, monkeypatch):
    source = tmp_path / '保密.docx'
    source.write_bytes(b'pending save')
    monkeypatch.setattr(textops, 'office_engine', lambda: 'fixture')
    monkeypatch.setattr(Context, 'run', lambda *_a, **_kw: pytest.fail('empty file reached engine'))

    def truncate_after_preflight(_, message, **_kw):
        if '读取原件' in message:
            source.write_bytes(b'')

    with pytest.raises(ValueError, match='读取原件.*0 字节'):
        execute(request(tmp_path, 'doc.pdf', source), truncate_after_preflight)
    assert not list((tmp_path / '导出').iterdir())


@pytest.mark.parametrize('failure,expected,code', [
    (EngineFailed('外部工具失败 (137): 机密内容 /tmp/机密引擎配置'), '引擎转换.*137', 'engine_failed'),
    (PermissionError(errno.EACCES, '机密内容', '机密路径'), '引擎转换', 'permission_denied'),
    (TimeoutError('机密内容'), '引擎转换.*超时', 'timeout'),
    (OSError(errno.ENOSPC, '机密内容'), '空间不足', 'insufficient_space'),
    (None, '核验.*PDF', 'engine_failed'),
])
def test_second_failure_keeps_position_and_code_without_leaking_raw_output(
        tmp_path, monkeypatch, failure, expected, code):
    originals = [tmp_path / name / '机密.rtf' for name in ('乙', '甲')]
    for index, source in enumerate(originals):
        source.parent.mkdir()
        source.write_text(r'{\rtf1\ansi Test ' + str(index) + '}', encoding='ascii')
    snapshots = [path.read_bytes() for path in originals]
    calls, events = [], []

    def run(_ctx, args, **_kw):
        calls.append(Path(args[-1]).read_bytes())
        if len(calls) == 2:
            if failure:
                raise failure
            return  # Engine exited without generating the requested PDF.
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=120)
        pdf.write(Path(args[args.index('--outdir') + 1]) / 'document.pdf')

    monkeypatch.setattr(textops, 'office_engine', lambda: 'fixture')
    monkeypatch.setattr(Context, 'run', run)
    with pytest.raises((EngineFailed, OSError), match='2/2.*' + expected) as caught:
        execute(request(tmp_path, 'doc.pdf', *originals), lambda _, **fields: events.append(fields))
    assert error_code(caught.value) == code
    assert all(secret not in str(caught.value) + repr(events) for secret in ('机密', str(tmp_path)))
    assert [event['current'] for event in events] == sorted(event['current'] for event in events)
    assert calls == snapshots == [path.read_bytes() for path in originals]
    assert not list((tmp_path / '导出').iterdir())


def test_cancel_between_engine_and_validation_preserves_cancel_event(tmp_path, monkeypatch):
    source = tmp_path / '校验.rtf'
    source.write_bytes(br'{\rtf1\ansi Cancel}')
    marker = tmp_path / 'cancel'
    monkeypatch.setattr(textops, 'office_engine', lambda: 'fixture')
    monkeypatch.setattr(Context, 'run', lambda *_a, **_kw: marker.touch())
    with pytest.raises(Cancelled):
        execute(dict(request(tmp_path, 'doc.pdf', source), cancel=str(marker)))
    assert not list((tmp_path / '导出').iterdir())


@pytest.mark.skipif(textops.office_engine() is None, reason='LibreOffice unavailable')
def test_folder_keeps_valid_blank_docx_but_identifies_zero_byte_file(tmp_path):
    folder = tmp_path / '收集'
    folder.mkdir()
    blank = folder / 'A.有效空白.docx'
    root = XML.Element(f'{{{WORD}}}document')
    XML.SubElement(XML.SubElement(root, f'{{{WORD}}}body'), f'{{{WORD}}}p')
    write_word_package(blank, root)
    original = blank.read_bytes()
    empty = folder / 'B.保密.docx'
    empty.touch()
    planned = preview(tmp_path, folder)
    job = request(tmp_path, 'folder.batch', folder, operation='Office 转 PDF',
                  fingerprint=planned['fingerprint'], session='1' * 32)
    events = []
    with pytest.raises(ValueError, match='2/2.*1 份失败') as caught:
        execute(job, lambda _, **fields: events.append(fields))
    assert [event['current'] for event in events] == [0, 1]
    assert all(x not in repr(events) + str(caught.value) for x in ('保密', '有效空白', str(tmp_path)))
    output = Path(job['output'])
    pdf, = output.rglob('*.pdf')
    reader = PdfReader(pdf, strict=True)
    assert len(reader.pages) == 1 and not reader.pages[0].extract_text().strip()
    report, = output.rglob('批处理报告.json')
    status = json.loads(report.read_text(encoding='utf-8'))
    assert status['completed'] == 1 and len(status['failures']) == 1
    assert status['failures'][0]['file'] == empty.name and '0 字节' in status['failures'][0]['error']
    assert blank.read_bytes() == original and empty.stat().st_size == 0
