"""Read-only production preflight; all tools are checked for admission, not claimed to be executed."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import wave
import pytest
from PIL import Image
from pypdf import PdfWriter
from formabox.core import TOOLS, register_tools
from formabox.independent_batch import INDEPENDENT_TOOLS
from formabox.preflight_media import Rejected
from formabox.preflight_numeric import BOUNDS
from formabox.tool_preflight import inspect_request, parameters

register_tools()


def req(root,tool,files=(),params=None,**options):
    return {'steps':[{'tool':tool,'params':params or {}}],'inputs':list(map(str,files)),
            'output':str(root/'absent'/'out'),**options}


def pdf(path,pages=1,password=None):
    doc=PdfWriter()
    for _ in range(pages): doc.add_blank_page(90,90)
    if password: doc.encrypt(password)
    doc.write(path)
    return path


@pytest.mark.parametrize('tool',sorted(TOOLS))
def test_every_registered_tool_rejects_an_unknown_parameter_before_dispatch(tool,tmp_path):
    answer=inspect_request(req(tmp_path,tool,params={'__unknown_checkbox__':True}))
    assert answer['field']=='params' and answer['code']=='invalid_argument' and answer['suggestion']
    assert not (tmp_path/'absent').exists()


def test_catalog_choices_and_number_boundaries_track_real_fields():
    for tool,(spec,_) in TOOLS.items():
        # Two schemas have intentionally non-runnable defaults. Supply explicit harmless values.
        base={'password':'valid input'} if tool=='pdf.encrypt' else {'end':'3'} if tool=='subtitle.clip_range' else {}
        parameters(spec,base)
        for item in spec['params']:
            if item['kind']=='choice':
                with pytest.raises(Rejected) as caught: parameters(spec,dict(base,**{item['key']:'☁ not a choice'}))
                assert caught.value.field==item['key']
            if item['kind']=='bool':
                with pytest.raises(Rejected) as caught: parameters(spec,dict(base,**{item['key']:'not-a-toggle'}))
                assert caught.value.field==item['key']
        for key,(_,lo,hi) in BOUNDS.get(tool,{}).items():
            active=base.copy()
            if tool=='image.id_photo': active['size']='自定义'
            if tool=='audio.silence' and key=='keep': active['mode']='缩短选中'
            assert any(f['key']==key and f['kind']=='number' for f in spec['params'])
            for invalid in (lo-1,hi+1,'not-a-number','NaN','Infinity'):
                with pytest.raises(Rejected) as caught: parameters(spec,dict(active,**{key:invalid}))
                assert caught.value.field==key


def test_split_one_page_rejects_page_two_before_writing_then_accepts_correction(tmp_path):
    source=pdf(tmp_path/'private-title.pdf')
    before=source.read_bytes()
    request=req(tmp_path,'pdf.split',[source],{'pages':'2'})
    result=inspect_request(request)
    assert result['field']=='pages' and result['code']=='page_out_of_range' and '页码超出范围' in result['error']
    assert '共 1 页' in result['error'] and '2' in result['error'] and '1' in result['suggestion']
    assert str(source) not in str(result) and 'private-title' not in str(result)
    request['steps'][0]['params']['pages']='1'
    assert not inspect_request(request).get('error')
    assert not (tmp_path/'absent').exists() and source.read_bytes()==before


@pytest.mark.parametrize('tool,p,key',[('pdf.split',{'pages':'1,,2'},'pages'),('pdf.select',{'pages':'2-1'},'pages'),
                                       ('pdf.split_groups',{'groups':'1|'},'groups'),('pdf.table_xlsx',{'page':'4'},'page')])
def test_pdf_syntax_and_boundaries(tmp_path,tool,p,key):
    source=pdf(tmp_path/'source.pdf',2)
    assert inspect_request(req(tmp_path,tool,[source],p))['field']==key


def test_bad_pdf_encryption_missing_permission_and_no_file_disclosure(tmp_path):
    locked=pdf(tmp_path/'kept-private.pdf',1,'demo-known')
    for tool,options in [('pdf.split',{'pages':'1'}),('pdf.decrypt',{'password':'wrong-private-fixture'})]:
        answer=inspect_request(req(tmp_path,tool,[locked],options))
        assert '加密' in answer['error'] and answer['code']=='pdf_encrypted'
        assert 'private' not in str(answer) and 'demo-known' not in str(answer)
    assert not inspect_request(req(tmp_path,'pdf.decrypt',[locked],{'password':'demo-known'})).get('error')
    broken=tmp_path/'broken.pdf'; broken.write_bytes(b'not a PDF')
    assert inspect_request(req(tmp_path,'pdf.split',[broken]))['code']=='invalid_pdf'
    assert inspect_request(req(tmp_path,'pdf.split',[tmp_path/'not-here.pdf']))['code']=='file_not_found'
    if os.name!='nt' and os.geteuid()!=0:
        broken.chmod(0)
        try: assert inspect_request(req(tmp_path,'pdf.split',[broken]))['code']=='permission_denied'
        finally: broken.chmod(0o600)


def test_output_storage_engine_and_formats_without_writing(tmp_path,monkeypatch):
    source=tmp_path/'sample.pdf';source.write_bytes(b'example')
    query=req(tmp_path,'pdf.merge',[source,source]);query['output']=str(source)
    assert inspect_request(query)['field']=='output'
    query['output']=str(tmp_path)
    assert inspect_request(query,{'pypdf':False})['code']=='missing_dependency'
    assert inspect_request(req(tmp_path,'data.csv_compare',[source,source]))['field']=='inputs'
    assert inspect_request(req(tmp_path,'pdf.merge',[source]))['field']=='inputs'
    assert inspect_request(req(tmp_path,'data.json',[tmp_path]))['field'] in {'inputs','output'}
    monkeypatch.setattr(shutil,'disk_usage',lambda p: type('Storage',(),{'free':0})())
    assert inspect_request(query)['code']=='insufficient_space'
    assert not (tmp_path/'absent').exists()


def test_image_crop_dimensions_after_exif_and_opus_conflicts(tmp_path):
    source=tmp_path/'image.jpg'; im=Image.new('RGB',(80,30)); exif=Image.Exif();exif[274]=6;im.save(source,exif=exif)
    assert not inspect_request(req(tmp_path,'image.crop',[source],{'width':30,'height':80})).get('error')
    assert '宽 30、高 80' in inspect_request(req(tmp_path,'image.crop',[source],{'width':80,'height':30}))['error']
    result=inspect_request(req(tmp_path,'image.resize',[source],{'width':20000,'height':20000}))
    assert result['field']=='width' and '8000 万' in result['error']
    for fmt,rate in [('opus','44100'),('OpUs','44100'),('mp3','96000'),('MP3','96000')]:
        assert inspect_request(req(tmp_path,'audio.convert',[source],{'format':fmt,'sample_rate':rate}))['field']=='sample_rate'


def test_independent_mixed_failed_inputs_do_not_throw_good_ones_away(tmp_path):
    good=tmp_path/'good.png';Image.new('RGB',(8,8)).save(good)
    bad=tmp_path/'bad.png';bad.write_bytes(b'not an image')
    mixed=req(tmp_path,'image.convert',[bad,good],independent_batch=True)
    r=inspect_request(mixed)
    assert 'error' not in r and r['failedInputs']==1 and '其余继续' in r['warning']
    r=inspect_request(req(tmp_path,'image.convert',[bad,bad],independent_batch=True))
    assert '全部 2 项' in r['error']
    assert [(x['index'],x['code']) for x in r['failures']]==[(0,'invalid_image'),(1,'invalid_image')]
    assert inspect_request(req(tmp_path,'image.convert',[bad,good]))['code']=='invalid_image'
    assert 'pdf.merge' not in INDEPENDENT_TOOLS
    assert inspect_request(req(tmp_path,'pdf.merge',[bad,bad],independent_batch=True))['code']=='invalid_pdf'
    assert not (tmp_path/'absent').exists()


def test_later_step_validates_parameters_not_speculative_files(tmp_path):
    first=tmp_path/'page.png';Image.new('RGB',(8,8)).save(first)
    request=req(tmp_path,'image.convert',[first]);request['steps'].append({'tool':'pdf.select','params':{'rotate':'bad'}})
    assert inspect_request(request)['field']=='rotate'
    request['steps'][1]['params']={'rotate':'90'}
    assert not inspect_request(request).get('error')  # The first-stage source is not a PDF.


def test_unc_deferred_not_confirmed(tmp_path):
    if os.name=='nt': raw=r'\\server.invalid\share\p.pdf'
    else: raw='//server.invalid/share/p.pdf'
    r=inspect_request(req(tmp_path,'pdf.split',[raw],{'pages':'2'}))
    assert 'error' not in r and r['deferred']==1 and not r['estimateKnown']


def test_pdf_budget_defers_no_false_rejection(tmp_path):
    source=tmp_path/'large.pdf'
    with source.open('wb') as f: f.truncate(65*1024**2)
    r=inspect_request(req(tmp_path,'pdf.split',[source],{'pages':'2'}))
    assert 'error' not in r and r['deferred']==1 and '延至执行' in r['warning']


def test_real_wave_checked_for_time_range(tmp_path):
    from formabox.core import find_executable
    if not find_executable('ffmpeg'): pytest.skip('FFmpeg unavailable')
    wav=tmp_path/'tone.wav'
    with wave.open(str(wav),'wb') as w:
        w.setparams((1,2,8000,0,'NONE',''));w.writeframes(b'\0\0'*8000)
    assert inspect_request(req(tmp_path,'audio.trim',[wav],{'start':2}))['field']=='start'
    assert 'error' not in inspect_request(req(tmp_path,'audio.trim',[wav],{'start':0,'duration':2}))
    assert inspect_request(req(tmp_path,'audio.timeline',[wav],{'start':2}))['field']=='start'
    assert inspect_request(req(tmp_path,'audio.timeline',[wav],{'track':1}))['field']=='track'
    assert inspect_request(req(tmp_path,'subtitle.extract',[wav]))['field']=='inputs'
    assert inspect_request(req(tmp_path,'subtitle.clip_range',[wav],{'start':'20','end':'10'}))['field']=='end'
    assert not (tmp_path/'absent').exists()


def test_inspection_protocol_real_subprocess_no_task_or_output(tmp_path):
    source=pdf(tmp_path/'original.pdf')
    request=req(tmp_path,'pdf.split',[source],{'pages':'2'})
    env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1]/'worker'),PYTHONDONTWRITEBYTECODE='1')
    proc=subprocess.run([sys.executable,'-B','-m','formabox','check-tool-inputs'],input=json.dumps(request),
                        capture_output=True,text=True,encoding='utf-8',env=env,timeout=20)
    assert proc.returncode==0 and json.loads(proc.stdout)['result']['code']=='page_out_of_range'
    assert list(tmp_path.iterdir())==[source]
