import json
from pathlib import Path
import subprocess
import sys

import pytest
from pypdf import PdfWriter
from pypdf.generic import NameObject, NumberObject, DecodedStreamObject

from formabox import pdf_duplicate_page_report as duplicate
from formabox.core import Cancelled, execute
from test_pdf_duplex_interleave import make_pdf


def request(source, output):
    return dict(tool='pdf.duplicate_page_report', inputs=[str(source)], output=str(output), params={})


def test_actual_cli_visual_groups_and_privacy(tmp_path):
    source = tmp_path / 'PRIVATE-资料.pdf'
    rows = [(text, 300, 400, 0) for text in ['SECRET', 'OTHER', 'SECRET', '', '', 'SECRET']]
    make_pdf(source, rows + [('', 400, 300, 90), ('', 600, 800, 0)])
    before = source.read_bytes()
    process = subprocess.run([sys.executable, '-m', 'formabox', 'run', '--request', '-'],
                             input=json.dumps(request(source, tmp_path/'结果'), ensure_ascii=False),
                             encoding='utf-8', capture_output=True, timeout=30)
    assert process.returncode == 0, process.stdout + process.stderr
    result, = map(Path, json.loads(process.stdout.splitlines()[-1])['files'])
    assert result.name == 'duplicate-pages.json' and source.read_bytes() == before
    raw = result.read_text(encoding='utf-8')
    assert not any(secret in raw for secret in ('SECRET', 'PRIVATE', 'OTHER', str(tmp_path), 'hash', 'digest'))
    data = json.loads(raw)
    assert data['groups'] == [{'pages': [1, 3, 6], 'white_thumbnail': False},
                              {'pages': [4, 5], 'white_thumbnail': True}]
    assert data['pages_checked'] == data['page_count'] == 8
    assert data['pages_in_groups'] == 5 and data['group_count'] == 2
    assert data['mode'] == 'report_only' and '不保证' in data['limit']


def test_color_rotation_and_user_unit_are_distinct(tmp_path):
    source = tmp_path / 'colors.pdf'
    writer = PdfWriter()
    for color, unit, angle in [('1 0 0', 1, 0), ('0 0 1', 1, 0), ('1 0 0', 2, 0), ('1 0 0', 1, 180)]:
        page = writer.add_blank_page(595, 842)
        page.rotation = angle
        page[NameObject('/UserUnit')] = NumberObject(unit)
        stream = DecodedStreamObject()
        stream.set_data(f'{color} rg 0 0 595 842 re f'.encode())
        page[NameObject('/Contents')] = writer._add_object(stream)
    writer.write(source)
    result, = execute(request(source, tmp_path/'out'))['files']
    data = json.loads(Path(result).read_text(encoding='utf-8'))
    assert data['groups'] == [] and data['pages_checked'] == 4


def test_invalid_inputs_and_budgets_do_not_publish(tmp_path, monkeypatch):
    source = make_pdf(tmp_path/'pages.pdf', [('A', 300, 400, 0)] * 2)
    locked = make_pdf(tmp_path/'lock.pdf', [('A', 300, 400, 0)], encrypted=True)
    broken = tmp_path/'broken.pdf'
    broken.write_bytes(b'%PDF-1.7')
    out = tmp_path/'out'
    for pdf, message in [(locked, '先解密'), (broken, '无法完整')]:
        with pytest.raises(ValueError, match=message):
            execute(request(pdf, out))
    for key, message in [('MAX_BYTES', 'MiB'), ('MAX_PAGES', '500')]:
        with monkeypatch.context() as bounds:
            bounds.setattr(duplicate, key, 1)
            with pytest.raises(ValueError, match=message):
                execute(request(source, out))
    assert not list(out.iterdir())


@pytest.mark.parametrize('cancel', [True, False])
def test_cancel_or_source_change_rolls_back(tmp_path, cancel):
    source = make_pdf(tmp_path/'pages.pdf', [('A', 300, 400, 0)] * 2)
    out, marker = tmp_path/'out', tmp_path/'stop'

    def progress(event, current, total, message):
        if current == 1 and cancel:
            marker.touch()
        if current == total and not cancel:
            with source.open('ab') as stream:
                stream.write(b'\n')

    with pytest.raises(Cancelled if cancel else ValueError, match='取消' if cancel else '发生变化'):
        execute(dict(request(source, out), cancel=str(marker)), progress)
    assert not list(out.iterdir())
