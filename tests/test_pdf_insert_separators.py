from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys

import pypdfium2
import pytest
from pypdf import PdfReader

from formabox import pdf_insert_separators
from formabox.core import Cancelled, execute
from test_pdf_duplex_interleave import make_pdf

ROWS = [('P1',300,400,0), ('P2',420,595,90), ('P3',500,260,270), ('P4',650,850,180)]


def req(src, out, **params):
    return dict(tool='pdf.insert_separators', inputs=[str(src)], output=str(out), params=params)


def run(request):
    return execute(request,lambda *a, **kw: None)


def test_real_cli_inserts_blank_pages_like_preceding_page(tmp_path):
    src = make_pdf(tmp_path/'原稿 混合尺寸.pdf', ROWS)
    before = src.read_bytes()
    proc = subprocess.run([sys.executable,'-m','formabox','run','--request','-'],
                          input=json.dumps(req(src,tmp_path/'输出',mode='selected',after_pages='4，1;3'),
                                           ensure_ascii=False), capture_output=True,encoding='utf-8',timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    event = json.loads(proc.stdout.splitlines()[-1])
    out, = map(Path,event['files'])
    assert out.name == 'with-separators.pdf'
    actual, original = PdfReader(out), PdfReader(src)
    assert [p.extract_text() for p in actual.pages] == ['P1','','P2','P3','','P4','']
    for target, sample in zip(actual.pages, [original.pages[i] for i in (0,0,1,2,2,3,3)]):
        assert (target.mediabox,target.cropbox,target.rotation,target.user_unit) == (sample.mediabox,sample.cropbox,sample.rotation,sample.user_unit)
        assert '/Annots' not in target
    assert all('/Contents' not in actual.pages[i] and not actual.pages[i]['/Resources'] for i in (1,4,6))
    assert not actual.outline and not actual.attachments and b'PRIVATE-SOURCE-' not in out.read_bytes()
    with closing(pypdfium2.PdfDocument(out)) as doc, closing(doc[4]) as sheet:
        with closing(sheet.render(scale=.25,fill_color=(255,255,255,255))) as bitmap, bitmap.to_pil() as raster:
            assert all(level == (255,255) for level in raster.getextrema()[:3])
    assert event['details'] == [{'pdf_separators':{'source_pages':4,'separator_count':3,'inserted_after':[1,3,4]}}]
    assert src.read_bytes() == before


def test_interval_only_inserts_between_groups_and_cancels(tmp_path,monkeypatch):
    src = make_pdf(tmp_path/'four.pdf',ROWS)
    out, = run(req(src,tmp_path/'ok',every_pages=2))['files']
    assert [p.extract_text() for p in PdfReader(out).pages] == ['P1','P2','','P3','P4']
    reject = tmp_path/'reject'
    invalid = [(dict(every_pages=4),'没有可插入'),(dict(every_pages=0),'范围'),
               (dict(mode='selected',after_pages='1-2,2'),'重复'),
               (dict(mode='selected',after_pages='2,5'),'超出'),
               (dict(mode='selected',after_pages=''),'请指定')]
    for params, error in invalid:
        with pytest.raises(ValueError,match=error):
            run(req(src,reject,**params))
        assert not list(reject.iterdir())
    with monkeypatch.context() as limits:
        limits.setattr(pdf_insert_separators,'MAX_PAGES',5)
        with pytest.raises(ValueError,match='插入后的 PDF'):
            run(req(src,reject,mode='selected',after_pages='1,2'))
    marker = tmp_path/'cancel'
    def stop(event,current,total,message):
        if current == 1:
            marker.touch()
    with pytest.raises(Cancelled):
        execute(dict(req(src,reject,every_pages=2),cancel=str(marker)),stop)
    assert not list(reject.iterdir())
