import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pypdf import PdfWriter

from formabox import engines
from formabox.core import Context
from formabox.subtitle_health import audit_subtitles


def test_real_subtitles_audited_without_rewrite(tmp_path):
    p=tmp_path/'sample.srt'
    raw=('1\n00:00:03,000 --> 00:00:04,000\n你好世界\n\n'
         '2\n00:00:01,000 --> 00:00:04,500\n\n'
         '3\n00:00:04,500 --> 00:00:05,000\n<i>hello world</i>\n\n'
         '4\n00:00:06,000 --> 00:00:05,000\nno\n').encode()
    p.write_bytes(raw)
    result,=audit_subtitles(Context(tmp_path,progress=lambda *a,**k:None),[p],{'max_cps':'8'})
    report=json.loads(result.read_text(encoding='utf-8'))['files'][0]
    assert report['counts']=={'backward_order':1,'empty':1,'reading_speed':1,'nonpositive_duration':1,'overlap':1}
    assert [i for i in report['issues'] if i['code']=='reading_speed'][0]['chars_per_second']==20
    assert [i for i in report['issues'] if i['code']=='overlap'][0]['timing']=='00:00:03,000 --> 00:00:04,000'
    assert p.read_bytes()==raw


def test_bundled_never_uses_autodetection(monkeypatch):
    monkeypatch.setattr(engines,'bundled_engine',lambda name:None)
    def fail(*a): raise AssertionError('must not fall back')
    monkeypatch.setattr(engines,'find_executable',fail)
    monkeypatch.setattr(engines,'office_engine',fail)
    assert {v['status'] for v in engines.check_bundled_engines().values()}=={'missing'}


def test_actual_short_probe_with_fixture_resolver(monkeypatch):
    hosts={engine:shutil.which(engine) for engine in ('ffmpeg','tesseract')}
    if not any(hosts.values()): pytest.skip('no host sample executables')
    monkeypatch.setattr(engines,'bundled_engine',hosts.get)
    result=engines.check_bundled_engines()
    for engine,path in hosts.items():
        if path is not None:
            assert result[engine]['status']=='exercised',result[engine]
            assert result[engine]['version']
    assert result['whisper-cli']['status']=='missing'


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows cold start')
def test_office_probe_allows_cold_start_but_rejects_blank_pdf(tmp_path, monkeypatch):
    def blank_export(ctx, inputs, target_format, *, timeout, executable):
        assert 30 < timeout <= 60
        assert target_format == 'pdf' and inputs[0].is_file()
        blank = ctx.path('blank.pdf')
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.write(blank)
        return [blank]

    monkeypatch.setattr(engines, 'office_export', blank_export)
    with pytest.raises(RuntimeError, match='缺少测试文档正文'):
        engines.test_office(Context(tmp_path, progress=lambda *a, **k: None), 'soffice.com')


def test_actual_worker_bundled_command():
    p=subprocess.run([sys.executable,'-m','formabox','check-bundled-engines'],
                     capture_output=True,encoding='utf-8',check=True,timeout=180)
    states=json.loads(p.stdout)['result']
    assert all(v['bundled'] for v in states.values())
    if sys.platform!='win32': assert {v['status'] for v in states.values()}=={'missing'}
