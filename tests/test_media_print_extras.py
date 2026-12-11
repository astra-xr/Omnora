import shutil
import subprocess
import wave

import pytest
from PIL import Image
from pypdf import PdfReader

from formabox.core import Context
from formabox.media_print_extras import dual_subtitles, podcast_chapters, print_proof


def context(tmp): return Context(tmp,progress=lambda *a,**k:None)


def test_actual_subtitle_parse_and_overlaps(tmp_path):
    a,b=tmp_path/'en.srt',tmp_path/'zh.vtt'
    a.write_text('1\n00:00:01,000 --> 00:00:03,000\nHello\nworld\n\n2\n00:00:05,000 --> 00:00:06,000\nAlone\n',encoding='utf-8')
    b.write_text('WEBVTT\n\n00:00:02.000 --> 00:00:04.000\n你好\n\n00:00:07.000 --> 00:00:08.000\n中文\n',encoding='utf-8')
    aligned,missed=dual_subtitles(context(tmp_path),[a,b],{'minimum_ms':'250'})
    got=aligned.read_text(encoding='utf-8')
    assert '00:00:02,000 --> 00:00:03,000\nHello world\n你好' in got
    report=missed.read_text(encoding='utf-8')
    assert 'Alone' in report and '中文' in report and '未对齐：2' in report


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg/ffprobe for media validation')
def test_actual_audio_metadata_no_reencode(tmp_path):
    audio=tmp_path/'podcast.wav'
    with wave.open(str(audio),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        f.writeframes(b'\x00\x00'*48000)
    before=audio.read_bytes()
    with pytest.raises(ValueError,match='超出'):
        podcast_chapters(context(tmp_path),[audio],{'markers':'0 intro; 3 No'})
    text,metadata=podcast_chapters(context(tmp_path),[audio],{'markers':'0 Intro\n0:01.250 Q&A #1'})
    assert audio.read_bytes()==before
    assert '00:00:01.250 Q&A' in text.read_text(encoding='utf-8')
    assert 'START=1250\nEND=3000' in metadata.read_text(encoding='utf-8')
    result=subprocess.run(['ffprobe','-v','error','-show_chapters',str(metadata)],capture_output=True,text=True,check=True)
    assert result.stdout.count('[CHAPTER]')==2


def test_real_pdf_exact_sizes_and_marks(tmp_path):
    source=tmp_path/'art.png'
    with Image.new('RGB',(300,300),'tomato') as art: art.save(source)
    output,=print_proof(context(tmp_path),[source],{'width_mm':'101.2','height_mm':'62.7','dpi':'197'})
    p=PdfReader(output).pages[0]
    mm=lambda points:float(points)*25.4/72
    assert mm(p.mediabox.width)==pytest.approx(121.2,abs=.001)
    assert mm(p.mediabox.height)==pytest.approx(82.7,abs=.001)
    assert mm(p.trimbox.width)==pytest.approx(101.2,abs=.001)
    assert mm(p.trimbox.height)==pytest.approx(62.7,abs=.001)
    operations=p.get_contents().operations
    moves=[args for args,op in operations if op==b'm']
    lines=[args for args,op in operations if op==b'l']
    assert len(moves)==len(lines)==20  # 8 trim marks, one ruler, 11 ticks
    assert mm(lines[8][0]-moves[8][0])==pytest.approx(10,abs=.001)
    assert all(mm(lines[9+i][0]-lines[9][0])==pytest.approx(i,abs=.001) for i in range(11))
