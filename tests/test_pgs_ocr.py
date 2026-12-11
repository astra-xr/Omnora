import shutil
import subprocess
from io import BytesIO

import pytest
from formabox.core import Context
from formabox.pgs_ocr import decode_pixels, displays, pgs_ocr
from smoke_tools import pgs_fixture


def test_pgs_parser():
    result=list(displays(BytesIO(pgs_fixture()),lambda:None))
    assert [t for t,_ in result] == [1000,3000]
    assert result[0][1].getextrema() == (0,255)
    assert result[1][1] is None
    with pytest.raises(ValueError):
        decode_pixels(b'\0\x40',1,1)
    with pytest.raises(ValueError):
        list(displays(BytesIO(pgs_fixture()[:-1]),lambda:None))


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('tesseract'),reason='needs FFmpeg and Tesseract')
def test_real_embedded_pgs_ocr(tmp_path):
    source=tmp_path/'track.sup'
    source.write_bytes(pgs_fixture())
    movie=tmp_path/'movie.mkv'
    subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=size=320x180:d=4',
                    '-copyts','-i',str(source),'-map','0:v','-map','1:s','-c:v','ffv1','-c:s','copy',str(movie)],check=True)
    ctx=Context(tmp_path,progress=lambda *a,**k:None)
    dest,=pgs_ocr(ctx,[movie],{'stream':'0','language':'eng'})
    srt=dest.read_text(encoding='utf-8')
    assert 'HELLO' in srt
    assert '00:00:01,000 --> 00:00:03,000' in srt
