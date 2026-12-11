from contextlib import closing
import json
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, FloatObject, NameObject, NumberObject, RectangleObject

from formabox import pdf_print_checks  # noqa: F401
from formabox.core import execute


def run(tool, inputs, out, **params):
    return [Path(p) for p in execute(dict(tool=tool, inputs=list(map(str, inputs)), output=str(out),
                                          params=params), lambda *a, **kw: None)['files']]


def test_binding_checks_left_and_mirrored_right_without_writing_pdf(tmp_path):
    source = tmp_path / 'binding.pdf'
    writer = PdfWriter()
    for w,h,shape in [(595,842,b'0 200 14 500 re f'), (595,842,b'580 200 14 450 re f'),
                      (792,612,b'300 200 14 150 re f')]:
        page = writer.add_blank_page(w,h)
        paint = DecodedStreamObject()
        paint.set_data(shape)
        page[NameObject('/Contents')] = writer._add_object(paint)
    writer.write(source)
    before = source.read_bytes()
    report, = run('pdf.binding_check',[source],tmp_path/'out')
    rows = json.loads(report.read_bytes())['pages']
    assert [r['paper'] for r in rows]==['A4','A4','Letter']
    assert [r['edge'] for r in rows]==['left','right','left']
    assert [r['suspected_binding_conflict'] for r in rows]==[True,True,False]
    assert rows[2]['orientation']=='landscape'
    assert source.read_bytes()==before


def test_print_checks_use_physical_user_units_after_cropping_and_rotation(tmp_path):
    source = tmp_path / 'scaled-paper.pdf'
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.6'
    for x in (21, 12):
        page = writer.add_blank_page(297.5, 421)
        page[NameObject('/UserUnit')] = NumberObject(2)
        paint = DecodedStreamObject()
        paint.set_data(f'{x} 100 5 200 re f'.encode('ascii'))
        page[NameObject('/Contents')] = writer._add_object(paint)
    page = writer.add_blank_page(600, 800)
    page.cropbox = RectangleObject((20, 30, 496, 703.6))
    page[NameObject('/UserUnit')] = writer._add_object(FloatObject(1.25))
    page.rotate(90)
    writer.write(source)
    before = source.read_bytes()

    binding, = run('pdf.binding_check', [source], tmp_path/'binding', duplex=False)
    rows = json.loads(binding.read_bytes())['pages']
    assert [row['paper'] for row in rows] == ['A4', 'A4', 'A4']
    assert [row['size_pt'] for row in rows] == [[595, 842], [595, 842], [842, 595]]
    assert [row['suspected_binding_conflict'] for row in rows] == [False, True, False]

    scan, = run('pdf.scan_quality', [source], tmp_path/'scan')
    rows = json.loads(scan.read_bytes())['pages']
    assert [(row['width_pt'], row['height_pt'], row['rotation']) for row in rows] == [
        (595, 842, 0), (595, 842, 0), (842, 595, 90)]
    assert source.read_bytes() == before


def test_scan_quality_flags_actual_dark_bright_smooth_and_orientation(tmp_path):
    source = tmp_path / 'scan.pdf'
    writer = PdfWriter()
    for w,h,shape in [(595,842,b'0 0 595 842 re f'), (595,842,b''),
                      (842,595,b'.48 g 200 200 200 200 re f')]:
        page = writer.add_blank_page(w,h)
        paint=DecodedStreamObject(); paint.set_data(shape)
        page[NameObject('/Contents')]=writer._add_object(paint)
    writer.write(source)
    report,=run('pdf.scan_quality',[source],tmp_path/'out')
    rows=json.loads(report.read_bytes())['pages']
    assert 'suspected_dark_exposure' in rows[0]['flags']
    assert 'blank_or_suspected_bright_exposure' in rows[1]['flags']
    assert 'orientation_outlier' in rows[2]['flags']
    assert 'low_detail_or_suspected_blur' in rows[2]['flags']


def test_tiff_frames_and_mixed_image_order_retain_distinct_page_dimensions(tmp_path):
    png = tmp_path / '首页.png'
    tiff = tmp_path / '试卷.tiff'
    with Image.new('RGBA',(23,31), (0,0,0,0)) as first:
        first.save(png)
    with Image.new('RGB',(11,17),'red') as first, Image.new('RGB',(37,19),'blue') as second:
        first.save(tiff,save_all=True,append_images=[second])
    before=tiff.read_bytes()
    pdf,mapping=run('pdf.from_images',[png,tiff,png],tmp_path/'out',page_map=True)
    pages=PdfReader(pdf).pages
    assert [(int(p.mediabox.width), int(p.mediabox.height)) for p in pages]==[(23,31),(11,17),(37,19),(23,31)]
    entries=json.loads(mapping.read_bytes())['pages']
    assert [(x['pdf_page'],x['input'],x['frame']) for x in entries]==[(1,1,1),(2,2,1),(3,2,2),(4,3,1)]
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(str(pdf)) as doc:
        pixels = []
        for index in range(len(doc)):
            with closing(doc[index]) as page, closing(page.render(scale=1)) as bitmap, bitmap.to_pil() as raster:
                pixels.append(raster.convert('RGB').getpixel((raster.width//2, raster.height//2)))
    assert all(channel >= 250 for channel in pixels[0])
    assert pixels[1][0] >= 240 and max(pixels[1][1:]) <= 10
    assert pixels[2][2] >= 240 and max(pixels[2][:2]) <= 10
    assert pixels[0] == pixels[3]
    assert tiff.read_bytes()==before


def test_optional_osd_detects_real_upside_down_text_and_leaves_blank_unknown(tmp_path):
    import shutil
    import subprocess

    import pytest
    from pypdf.generic import DictionaryObject

    tess = shutil.which('tesseract')
    if not tess or b'osd' not in subprocess.check_output([tess, '--list-langs'], timeout=10):
        pytest.skip('Tesseract with the OSD language pack is required')
    source = tmp_path / 'rotated.pdf'
    writer = PdfWriter()
    page = writer.add_blank_page(595,842)
    writer.add_blank_page(595,842)
    n = NameObject
    page[n('/Resources')] = DictionaryObject({n('/Font'): DictionaryObject({
        n('/F1'): DictionaryObject({n('/Type'): n('/Font'), n('/Subtype'): n('/Type1'),
                                  n('/BaseFont'): n('/Helvetica')})})})
    stream = DecodedStreamObject()
    content = ('Electronic text orientation detects printed examples reliably. ',
               'Quirky typography provides shapes with deliberate variations. ',
               'Language examples make it possible to see page direction. ')
    stream.set_data('\n'.join(f'BT /F1 13 Tf 40 {770-i*20} Td ({content[i%3]}) Tj ET'
                              for i in range(34)).encode())
    page[n('/Contents')] = writer._add_object(stream)
    page.rotate(180)
    writer.write(source)
    report, = run('pdf.scan_quality', [source], tmp_path/'out', osd=True)
    rows = json.loads(report.read_bytes())['pages']
    assert rows[0]['text_orientation']['rotate_clockwise'] == 180
    assert 'suspected_upside_down' in rows[0]['flags']
    assert rows[1]['text_orientation'] == {'status':'unknown'}
