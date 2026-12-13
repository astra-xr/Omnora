import json
from pathlib import Path
import subprocess
import sys

import pytest
from pypdf import PdfReader

from formabox import pdf_split_parity
from formabox.core import Cancelled, execute
from test_pdf_duplex_interleave import make_pdf

ROWS = [(f'PAGE-{i + 1}', 300 + 20 * i, 400 - 10 * i, 90 * (i % 4)) for i in range(5)]


def req(source, out, **extra):
    return dict(tool='pdf.split_parity', inputs=[str(source)], output=str(out), **extra)


def run(request):
    return execute(request, lambda *_args, **_kwargs: None)


def test_actual_cli_preserves_physical_page_order_and_geometry(tmp_path):
    source = make_pdf(tmp_path / '五页 混合纸型.pdf', ROWS)
    original = source.read_bytes()
    proc = subprocess.run([sys.executable, '-m', 'formabox', 'run', '--request', '-'],
                          input=json.dumps(req(source, tmp_path/'输出'), ensure_ascii=False),
                          encoding='utf-8', capture_output=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    event = json.loads(proc.stdout.splitlines()[-1])
    assert event['event'] == 'result'
    paths = list(map(Path, event['files']))
    assert [p.name for p in paths] == ['odd-pages.pdf', 'even-pages.pdf']
    src_pages = PdfReader(source).pages
    for file, indexes in zip(paths, ([0, 2, 4], [1, 3])):
        reader = PdfReader(file)
        assert reader.pdf_header == '%PDF-1.7' and len(reader.pages) == len(indexes)
        assert [page.extract_text() for page in reader.pages] == [f'PAGE-{i+1}' for i in indexes]
        assert not reader.outline and not reader.attachments and b'PRIVATE-' not in file.read_bytes()
        for target, i in zip(reader.pages, indexes):
            current = src_pages[i]
            assert target.rotation == current.rotation and target.user_unit == current.user_unit
            assert target.mediabox == current.mediabox and target.cropbox == current.cropbox and '/Annots' not in target
    assert event['details'] == [{'pdf_parity': {'parity': 'odd', 'page_count': 3}},
                                {'pdf_parity': {'parity': 'even', 'page_count': 2}}]
    assert source.read_bytes() == original


def test_single_page_and_encrypted_file(tmp_path):
    one = make_pdf(tmp_path / 'one.pdf', ROWS[:1])
    result = run(req(one, tmp_path / 'one-out'))
    odd, = list(map(Path, result['files']))
    assert odd.name == 'odd-pages.pdf' and len(PdfReader(odd).pages) == 1
    locked = make_pdf(tmp_path / 'locked.pdf', ROWS[:1], encrypted=True)
    with pytest.raises(ValueError, match='先解密'):
        run(req(locked, tmp_path / 'locked-out'))
    assert not list((tmp_path / 'locked-out').iterdir())


def test_late_cancel_and_source_mutation_clean_every_output(tmp_path):
    source = make_pdf(tmp_path / 'source.pdf', ROWS)
    out = tmp_path / 'out'
    marker = tmp_path / 'cancel'
    def stop(event, current, total, message):
        if current == 3:
            marker.touch()
    with pytest.raises(Cancelled):
        execute(req(source, out, cancel=str(marker)), stop)
    assert not list(out.iterdir())
    def mutate(event, current, total, message):
        if current == 3:
            with source.open('ab') as stream:
                stream.write(b'\n')
    with pytest.raises(ValueError, match='发生变化'):
        execute(req(source, out), mutate)
    assert not list(out.iterdir())


def test_second_output_failure_rolls_back_first(tmp_path, monkeypatch):
    source = make_pdf(tmp_path / 'source.pdf', ROWS)
    out = tmp_path / 'out'
    original_writer = pdf_split_parity.make_parity_writer
    def fail_second(ctx, pages, indexes, header, offset):
        if offset:
            raise OSError('simulated write boundary failure')
        return original_writer(ctx, pages, indexes, header, offset)
    monkeypatch.setattr(pdf_split_parity, 'make_parity_writer', fail_second)
    with pytest.raises(OSError, match='write boundary'):
        run(req(source, out))
    assert not list(out.iterdir())
