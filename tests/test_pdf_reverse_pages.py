import json
from pathlib import Path
import subprocess
import sys

import pytest
from pypdf import PdfReader

from formabox import pdf_reverse_pages
from formabox.core import Cancelled, execute
from test_pdf_duplex_interleave import make_pdf


def request(sources, out, **params):
    return dict(tool='pdf.reverse_pages', inputs=list(map(str,sources)), output=str(out), params=params)


def run(req):
    return execute(req, lambda *a, **kw: None)


def test_actual_cli_batch_reverse_optional_rotation_and_same_names(tmp_path):
    a, b = tmp_path/'甲', tmp_path/'乙'
    a.mkdir()
    b.mkdir()
    first = make_pdf(a/'同名.pdf', [('A1',300,400,0), ('A2',420,595,90), ('A3',350,560,270)])
    second = make_pdf(b/'同名.pdf', [('B1',600,200,180)])
    before = [first.read_bytes(), second.read_bytes()]
    proc = subprocess.run([sys.executable,'-m','formabox','run','--request','-'],
                          input=json.dumps(request([first, second], tmp_path/'输出', rotate='90'), ensure_ascii=False),
                          encoding='utf-8', capture_output=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    evt = json.loads(proc.stdout.splitlines()[-1])
    x, y = map(Path, evt['files'])
    assert [x.name, y.name] == ['0001-reversed.pdf', '0002-reversed.pdf']
    for out, source, labels, rotations in [(x,first,['A3','A2','A1'],[0,180,90]),(y,second,['B1'],[270])]:
        actual, old = PdfReader(out), PdfReader(source)
        assert actual.pdf_header == '%PDF-1.7'
        assert [p.extract_text() for p in actual.pages] == labels
        assert [p.rotation for p in actual.pages] == rotations
        for page, orig in zip(actual.pages, reversed(old.pages)):
            assert (page.mediabox, page.cropbox, page.user_unit) == (orig.mediabox, orig.cropbox, orig.user_unit)
            assert '/Annots' not in page
        assert not actual.outline and not actual.attachments and b'PRIVATE-SOURCE-' not in out.read_bytes()
    assert [first.read_bytes(), second.read_bytes()] == before


def test_preserve_default_rotation_and_reject_incomplete_batch(tmp_path, monkeypatch):
    a = make_pdf(tmp_path/'a.pdf', [('A1',300,400,90), ('A2',500,250,270)])
    b = make_pdf(tmp_path/'b.pdf', [('B1',300,400,0), ('B2',400,300,180)])
    one, = run(request([a],tmp_path/'default'))['files']
    assert [p.rotation for p in PdfReader(one).pages] == [270,90]
    locked = make_pdf(tmp_path/'locked.pdf', [('LOCKED',300,400,0)], encrypted=True)
    out = tmp_path/'out'
    with pytest.raises(ValueError, match='先解密'):
        run(request([a,locked],out))
    assert not list(out.iterdir())
    with monkeypatch.context() as limits:
        limits.setattr(pdf_reverse_pages,'MAX_PAGES',3)
        with pytest.raises(ValueError, match='合计最多'):
            run(request([a,b],out))
    assert not list(out.iterdir())
    marker = tmp_path/'cancel'
    def stop(event,current,total,message):
        if current == 1:
            marker.touch()
    with pytest.raises(Cancelled):
        execute(dict(request([a,b],out),cancel=str(marker)),stop)
    assert not list(out.iterdir())
