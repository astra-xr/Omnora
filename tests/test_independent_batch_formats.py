"""Real mixed-input route coverage for every opted-in tool; local optional engines are explicitly skipped."""
from pathlib import Path
import json
import shutil
import subprocess
import wave
import pytest
from formabox.core import execute
from formabox.independent_batch import INDEPENDENT_TOOLS


@pytest.fixture(scope='module')
def small_inputs(tmp_path_factory):
    from PIL import Image, ImageDraw
    from pypdf import PdfWriter
    from pypdf.generic import (DictionaryObject, NameObject, DecodedStreamObject)
    root=tmp_path_factory.mktemp('independent-formats')
    with Image.new('RGB',(140,140),'white') as image:
        ImageDraw.Draw(image).text((12,40),'Omnora fixture',fill='black')
        image.save(root/'image.png')
        with Image.new('RGB',(140,140),'red') as second:
            image.save(root/'animation.gif',save_all=True,append_images=[second],duration=200,loop=0)
    writer=PdfWriter(); page=writer.add_blank_page(300,300)
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({
        NameObject('/F1'):DictionaryObject({NameObject('/Type'):NameObject('/Font'),
        NameObject('/Subtype'):NameObject('/Type1'), NameObject('/BaseFont'):NameObject('/Helvetica')})})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 14 Tf 32 150 Td (Omnora document fixture) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(stream)
    with (root/'document.pdf').open('wb') as f: writer.write(f)
    (root/'object.json').write_text('[{"a": 5, "b": "letter"}]',encoding='utf-8')
    (root/'table.csv').write_text('a,b\n5,letter\n',encoding='utf-8')
    (root/'text.txt').write_text('some words\n',encoding='utf-8')
    (root/'office.rtf').write_bytes(br'{\rtf1\ansi Omnora fixture}')
    (root/'captions.srt').write_text('1\n00:00:00,000 --> 00:00:00,800\nOmnora fixture\n',encoding='utf-8')
    with wave.open(str(root/'stereo.wav'),'wb') as wav:
        wav.setparams((2,2,48000,0,'NONE','NONE'));wav.writeframes(b'\x05\x00\xf6\xff'*48000)
    if shutil.which('ffmpeg'):
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=96x96:d=1:r=8',
                        '-threads','1','-c:v','mpeg4',str(root/'video.mp4')],check=True,timeout=25)
    return root


@pytest.mark.parametrize('tool', sorted(INDEPENDENT_TOOLS))
def test_each_declared_tool_completes_valid_after_bad_file(tool,small_inputs,tmp_path):
    from formabox.__main__ import engine_availability
    from formabox.core import register_tools, TOOLS
    register_tools()
    for engine in TOOLS[tool][0]['engines']:
        if not engine_availability().get(engine):
            pytest.skip('本机缺少引擎：'+engine)
    src=small_inputs
    kind=tool.split('.')[0]
    key={'image':'image.png','privacy':'image.png','pdf':'document.pdf','video':'video.mp4',
         'audio':'stereo.wav','data':'object.json','text':'text.txt','doc':'office.rtf','subtitle':'captions.srt'}[kind]
    key={'image.animation':'animation.gif','privacy.doc_metadata':'document.pdf','data.csv_json':'table.csv'}.get(tool,key)
    params={'image.ocr':{'language':'eng'},'pdf.ocr':{'language':'eng'},'video.contact_sheet':{'frames':'2','columns':'2'},
            'video.frames':{'interval':'.5','limit':'2','max_side':'64'},'pdf.compress_target':{'target_kib':128},
            'doc.office_convert':{'format':'odt'}}.get(tool,{})
    if key.endswith('.mp4') or key.endswith('.wav'):
        if not shutil.which('ffmpeg'): pytest.skip('本机缺少 FFmpeg')
    if tool in ('image.ocr','pdf.ocr'):
        # Use the worker's Unicode-safe tessdata directory and executable selection.
        from formabox.core import Context, find_executable
        from formabox.imageops import run_tesseract
        languages = run_tesseract(Context(tmp_path), find_executable('tesseract'),
                                  '--list-langs', timeout=15).splitlines()
        if 'eng' not in languages:
            pytest.skip('未安装英文 OCR 语言包')
    good=src/key
    # Item 1 disappeared between selection and run; item 2 must *still execute* the real tool.
    req=dict(tool=tool,params=params,inputs=[str(tmp_path/good.name),str(good)],
             output=str(tmp_path/'out'), independent_batch=True)
    result=execute(req,lambda *args,**kwargs:None)
    assert result['batch']['succeeded']==1 and result['batch']['failed']==1
    assert result['batch']['failures'][0]['index']==0
    assert result['batch']['failures'][0]['code']=='file_not_found'
    assert all(Path(p).is_file() and Path(p).stat().st_size>0 for p in result['files'])
    assert not (Path(result['directory'])/'0001').exists() and (Path(result['directory'])/'0002').is_dir()
