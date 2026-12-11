import shutil
import struct
import subprocess
from io import BytesIO

import pytest
from PIL import Image, ImageDraw, ImageFont

from formabox.core import Context
from formabox.pgs_ocr import decode_pixels, displays, pgs_ocr


def fixture():
    w,h = 240, 66
    im = Image.new('L',(w,h))
    try:
        font = ImageFont.truetype('DejaVuSans.ttf',36)
    except OSError:
        pytest.skip('DejaVu Sans required for synthetic OCR fixture')
    ImageDraw.Draw(im).text((5,5),'HELLO',font=font,fill=1)
    raw = b''.join(b''.join(b'\x01' if p else b'\x00\x01' for p in im.crop((0,i,w,i+1)).tobytes()) + b'\x00\x00'
                   for i in range(h))
    def seg(t,k,value=b''):
        return struct.pack('>2sIIBH',b'PG',t*90,t*90,k,len(value))+value
    def pcs(n):
        return struct.pack('>HHBHBBBB',320,180,16,0,128 if n else 0,0,0,n)
    return (seg(1000,22,pcs(1)+struct.pack('>HBBHH',1,0,0,20,100))
          + seg(1000,20,bytes([0,0,0,16,128,128,0,1,235,128,128,255]))
          + seg(1000,21,struct.pack('>HBB',1,0,192)+(len(raw)+4).to_bytes(3,'big')+struct.pack('>HH',w,h)+raw)
          + seg(1000,128)+seg(3000,22,pcs(0))+seg(3000,128))


def test_pgs_parser():
    result=list(displays(BytesIO(fixture()),lambda:None))
    assert [t for t,_ in result] == [1000,3000]
    assert result[0][1].getextrema() == (0,255)
    assert result[1][1] is None
    with pytest.raises(ValueError):
        decode_pixels(b'\0\x40',1,1)
    with pytest.raises(ValueError):
        list(displays(BytesIO(fixture()[:-1]),lambda:None))


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('tesseract'),reason='needs FFmpeg and Tesseract')
def test_real_embedded_pgs_ocr(tmp_path):
    source=tmp_path/'track.sup'
    source.write_bytes(fixture())
    movie=tmp_path/'movie.mkv'
    subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=size=320x180:d=4',
                    '-copyts','-i',str(source),'-map','0:v','-map','1:s','-c:v','ffv1','-c:s','copy',str(movie)],check=True)
    ctx=Context(tmp_path,progress=lambda *a,**k:None)
    dest,=pgs_ocr(ctx,[movie],{'stream':'0','language':'eng'})
    srt=dest.read_text(encoding='utf-8')
    assert 'HELLO' in srt
    assert '00:00:01,000 --> 00:00:03,000' in srt
