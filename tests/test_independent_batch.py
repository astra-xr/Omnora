"""Exercise real standalone worker JSONL, staged outputs, bounded opt-in and cancellation."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import wave
import pytest

from formabox.core import Cancelled, execute, find_executable, register_tools, TOOLS
from formabox.independent_batch import INDEPENDENT_TOOLS, MAX_ITEMS
from formabox.protocol import InvalidRequest


def wire(req):
    proc = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'run', '--request', '-'],
                          input=json.dumps(req), text=True, encoding='utf-8', capture_output=True,
                          check=False, timeout=30)
    events = [json.loads(x) for x in proc.stdout.splitlines()]
    return proc.returncode, events[-1]


def request(tmp, *names, tool='data.json'):
    return dict(tool=tool, params={'compact': 'true'} if tool=='data.json' else {},
                independent_batch=True, inputs=[str(tmp/n) for n in names],
                output=str(tmp/'out'), output_commit_id='d'*32)


def test_worker_keeps_good_siblings_and_safe_reason(tmp_path):
    content = {'first.json': b'{"a": 1}', 'middle.json': b'{"secret-row-dont-copy": }', 'third.json': b'[1, 2]'}
    for name, data in content.items():
        (tmp_path/name).write_bytes(data)
    req = request(tmp_path, 'first.json', 'middle.json', 'third.json','missing.json')
    rc, event = wire(req)
    assert rc == 0 and event['event']=='result'
    batch=event['batch']
    assert (batch['succeeded'],batch['failed'],batch['total']) == (2,2,4)
    assert [v['index'] for v in batch['failures']]==[1,3]
    assert '第 1 行' in batch['failures'][0]['message'] and batch['failures'][1]['code']=='file_not_found'
    assert str(tmp_path) not in json.dumps(batch,ensure_ascii=False) and 'secret-row' not in json.dumps(batch)
    root=Path(event['directory'])
    assert [p.name for p in sorted(root.iterdir())]==['.omnora-commit.json','0001','0003']
    assert json.loads((root/'.omnora-commit.json').read_text(encoding='utf-8'))['batch']==batch
    files=[Path(f) for f in event['files']]
    assert [p.read_bytes() for p in files]==[b'{"a":1}',b'[1,2]']
    before=[(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest()) for p in files]
    assert all((tmp_path/n).read_bytes()==d for n,d in content.items())
    # Independent retry gets a fresh destination and only the failed inputs.
    (tmp_path/'middle.json').write_text('{"b": 2}')
    (tmp_path/'missing.json').write_text('{"d": 4}')
    retry=dict(req, inputs=[req['inputs'][r['index']] for r in batch['failures']],output_commit_id='e'*32)
    rc, second=wire(retry)
    assert rc == 0 and second['batch']['succeeded']==2 and second['batch']['failed']==0
    assert [Path(p).read_bytes() for p in second['files']]==[b'{"b":2}',b'{"d":4}']
    assert [(p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest()) for p in files]==before
    assert (tmp_path/'out' / ('Omnora-'+'d'*32)).is_dir()


def test_worker_all_failed_and_independent_maximum(tmp_path):
    req=request(tmp_path, 'a.json','b.json')
    rc,event=wire(req)
    assert rc==1 and event['event']=='error' and event['error_code']=='batch_failed'
    assert '找不到' in event['message'] and event['batch']['failed']==2
    assert not list((tmp_path/'out').iterdir())
    register_tools()
    assert {tool for tool,(spec, _) in TOOLS.items() if spec.get('independentBatch')}==INDEPENDENT_TOOLS
    assert all(TOOLS[tool][0]['minimum']<=1 and TOOLS[tool][0]['maximum']!=1 for tool in INDEPENDENT_TOOLS)
    for tool in ('pdf.merge','text.diff','image.stitch','file.rename','image.tiff_pages'):
        assert tool not in INDEPENDENT_TOOLS
    for bad in [dict(req,tool='pdf.merge'),dict(req,inputs=req['inputs'][:1]),
                dict(req, independent_batch='yes'),dict(req,inputs=req['inputs']*(MAX_ITEMS//2+1)),
                dict(req,tool='subtitle.shift',inputs=req['inputs']*17)]:
        with pytest.raises(InvalidRequest):
            execute(bad)


def test_cancel_rolls_back_prepared_success_but_remembers_seen_failures(tmp_path):
    (tmp_path/'a.json').write_text(']')
    (tmp_path/'b.json').write_text('{"b": 2}')
    (tmp_path/'c.json').write_text('{"c": 3}')
    req=request(tmp_path,'a.json','b.json','c.json')
    marker=tmp_path/'cancel'
    def progress(event,**v):
        if v['current']==2:
            marker.touch()
    with pytest.raises(Cancelled) as caught:
        execute(dict(req,cancel=str(marker)),progress)
    batch=caught.value.omnora_batch_rollback
    assert batch['cancelled'] and batch['succeeded']==0 and batch['failed']==1 and batch['uncommitted']==2
    assert not list((tmp_path/'out').iterdir())
    assert (tmp_path/'b.json').read_text()=='{"b": 2}'


def test_independent_conflict_and_legacy_atomic_remain_safe(tmp_path):
    (tmp_path/'a.json').write_text('{"a":1}')
    (tmp_path/'b.json').write_text(']')
    req=request(tmp_path,'a.json','b.json')
    rc,_=wire({k:v for k,v in req.items() if k!='independent_batch'})
    assert rc==1 and not list((tmp_path/'out').iterdir())
    existing=tmp_path/'out'/('Omnora-'+'d'*32)
    existing.mkdir()
    (existing/'keep.txt').write_bytes(b'do not replace')
    rc,event=wire(req)
    assert rc==1 and event['error_code']=='file_conflict' and (existing/'keep.txt').read_bytes()==b'do not replace'
    assert list(existing.iterdir())==[existing/'keep.txt']


def test_invalid_utf8_failure_never_publishes_partly_written_file(tmp_path):
    big=b'q'*1024**2+b'\xff'
    (tmp_path/'bad.txt').write_bytes(big)
    (tmp_path/'good.txt').write_bytes('万象'.encode())
    rc,event=wire(dict(request(tmp_path,'bad.txt','good.txt',tool='text.encoding'),
                       params={'source':'utf-8','target':'utf-16'}))
    assert rc==0 and event['batch']['failed']==1 and event['batch']['failures'][0]['code']=='invalid_encoding'
    assert not (Path(event['directory'])/'0001').exists()
    assert Path(event['files'][0]).read_bytes()=='万象'.encode('utf-16') and (tmp_path/'bad.txt').read_bytes()==big


@pytest.mark.parametrize('boundary', ['cancel', 'conflict'])
def test_after_receipt_before_final_publish_still_rolls_back(tmp_path, monkeypatch, boundary):
    (tmp_path/'good.json').write_text('{"ok": 1}')
    (tmp_path/'bad.json').write_text(']')
    req = request(tmp_path,'good.json','bad.json')
    root = tmp_path/'out'
    final = root/('Omnora-'+req['output_commit_id'])
    cancel = tmp_path/'cancel'
    once=[]
    original = os.fsync

    def committed(fd):
        original(fd)
        marker,=root.glob('.formabox-*/.omnora-commit.json')
        assert json.loads(marker.read_text('utf-8'))['batch']['succeeded']==1
        if boundary=='cancel':
            cancel.touch()
        else:
            final.mkdir()
            (final/'good.json').write_bytes(b'do not touch')
        once.append(True)

    monkeypatch.setattr(os, 'fsync', committed)
    if boundary=='cancel':
        with pytest.raises(Cancelled) as caught:
            execute(dict(req,cancel=str(cancel)))
        batch=caught.value.omnora_batch_rollback
        assert (batch['succeeded'],batch['failed'],batch['uncommitted'])==(0,1,1)
        assert not list(root.iterdir())
    else:
        with pytest.raises(FileExistsError):
            execute(req)
        assert list(root.iterdir())==[final]
        assert list(final.iterdir())==[final/'good.json']
        assert (final/'good.json').read_bytes()==b'do not touch'
    assert once==[True]


@pytest.mark.parametrize('format,rate,reason,detail', [('OPUS','44100','Opus','采样率'),('Mp3','96000','MP3','96000 Hz')])
def test_shared_audio_format_mismatch_rejected_once_without_staging(tmp_path,format,rate,reason,detail):
    req=request(tmp_path,'one.wav','two.wav',tool='audio.convert')
    rc,event=wire(dict(req,params=dict(format=format,sample_rate=rate)))
    assert rc==1 and event['event']=='error' and event['error_code']=='invalid_request' and 'batch' not in event
    assert reason in event['message'] and detail in event['message']
    assert not (tmp_path/'out').exists()


@pytest.mark.skipif(not find_executable('ffmpeg'), reason='FFmpeg unavailable')
def test_one_short_clip_explained_and_long_clip_contains_frames(tmp_path):
    for name,duration in [('short.wav',1),('long.wav',3)]:
        with wave.open(str(tmp_path/name),'wb') as f:
            f.setparams((1,2,8000,0,'NONE','not compressed'))
            f.writeframes(b'\xc8\x00' * 8000 * duration)
    req=request(tmp_path,'short.wav','long.wav',tool='audio.trim')
    rc,event=wire(dict(req,params=dict(start='2',duration='.5')))
    assert rc==0 and len(event['files'])==1 and event['batch']['succeeded']==1
    failure,=event['batch']['failures']
    assert failure['index']==0 and '起始时间超出媒体时长' in failure['message']
    with wave.open(event['files'][0],'rb') as f:
        assert f.getnframes()==4000 and f.readframes(1)==b'\xc8\x00'


def test_failure_event_and_release_receipt_do_not_keep_document_fragments(tmp_path):
    (tmp_path/'private.json').write_text('{"personal-test-field":1,"personal-test-field":2}')
    (tmp_path/'valid.json').write_text('{"ok":1}')
    req=request(tmp_path,'private.json','valid.json',tool='data.convert')
    rc,event=wire(req)
    assert rc==0 and len(event['files'])==1 and '重复字段' in event['batch']['failures'][0]['message']
    assert 'personal-test-field' not in json.dumps(event,ensure_ascii=False)
    marker=Path(event['directory'])/'.omnora-commit.json'
    assert 'personal-test-field' not in marker.read_text('utf-8')


def test_single_unrepresentable_path_does_not_break_utf8_jsonl(tmp_path):
    (tmp_path/'a.json').write_text('{"a":1}')
    req=request(tmp_path,'a.json','invalid-\ud800-name.json')
    rc,event=wire(req)
    assert rc==0 and event['batch']['failed']==1 and event['batch']['succeeded']==1
    assert event['batch']['failures'][0]['name']=='invalid--name.json'
    assert Path(event['files'][0]).read_bytes()==b'{"a":1}'
