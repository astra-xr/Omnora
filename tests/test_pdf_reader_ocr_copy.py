"""Real English OCR makes an image-only PDF searchable without changing it."""
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from formabox.core import execute
from formabox.pdfreader import read_pdf


@pytest.mark.skipif(not shutil.which('tesseract'), reason='Tesseract unavailable')
def test_reader_ocr_real_scan_en_no_source_write(tmp_path):
    img = Image.new('RGB', (900, 240), 'white')
    ImageDraw.Draw(img).text((56, 55), 'OMNORA REVIEW', fill='black', font=ImageFont.load_default(size=72))
    source = tmp_path / '扫描夹具 English.pdf'
    img.save(source, 'PDF', resolution=120)
    before = source.read_bytes()
    opened = read_pdf(dict(action='open', path=str(source)))
    assert read_pdf(dict(action='text', path=str(source), signature=opened['signature'], page=0))['text'] == ''
    dest = tmp_path / 'OCR output'
    event = execute(dict(tool='pdf.ocr', inputs=[str(source)], params={'language': 'eng'}, output=str(dest)), lambda *a, **k: None)
    filename = event['files'][0]
    assert 'OMNORA' in PdfReader(filename).pages[0].extract_text().upper()
    assert source.read_bytes() == before
