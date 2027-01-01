import json
from contextlib import closing
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw
import pypdfium2
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from formabox.core import Cancelled, execute
from formabox import pdf_duplex_interleave as duplex


def make_pdf(path, rows, *, encrypted=False):
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.7'
    font = writer._add_object(DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')}))
    for label, width, height, rotation in rows:
        page = writer.add_blank_page(width, height)
        page.rotation = rotation
        page.cropbox.lower_left = (2, 3)
        page.cropbox.upper_right = (width - 5, height - 7)
        page[NameObject('/UserUnit')] = NumberObject(2)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
            DictionaryObject({NameObject('/Annots'): font})})  # A valid nested alias.
        stream = DecodedStreamObject()
        stream.set_data(b'BT /Annots 12 Tf 10 80 Td (' + label.encode('ascii') + b') Tj ET')
        page[NameObject('/Contents')] = writer._add_object(stream)
    if len(rows) > 1:
        writer.add_annotation(0, Link(rect=(1, 1, 2, 2), target_page_index=1))
        writer.add_outline_item(title='PRIVATE-SOURCE-OUTLINE', page_number=1)
    writer.add_metadata({'/Title': 'PRIVATE-SOURCE-TITLE'})
    writer.add_attachment('source-private.txt', b'PRIVATE-SOURCE-ATTACHMENT')
    if encrypted:
        writer.encrypt('password')
    writer.write(path)
    return path


def req(front, back, output, **params):
    return dict(tool='pdf.duplex_interleave', inputs=[str(front), str(back)], output=str(output), params=params)


def run(request):
    return execute(request, lambda *a, **k: None)


def test_real_duplex_worker_cli_reorders_rotates_and_preserves_page_boxes(tmp_path):
    front = make_pdf(tmp_path / '正面.pdf', [('F1',300,400,0),('F2',420,595,90),('F3',350,560,0)])
    back = make_pdf(tmp_path / '反面.pdf', [('B2',600,200,270),('B1',290,420,90)])
    original = [front.read_bytes(), back.read_bytes()]
    process = subprocess.run([sys.executable,'-m','formabox','run','--request','-'], input=json.dumps(req(
        back, front, tmp_path/'输出', swap_inputs=True, reverse_back=True, rotate_back=True), ensure_ascii=False),
        timeout=30, capture_output=True, encoding='utf-8')
    assert process.returncode == 0, process.stdout + process.stderr
    event = json.loads(process.stdout.splitlines()[-1])
    assert event['event'] == 'result'
    output = Path(event['files'][0])
    assert output.name == 'duplex-interleaved.pdf'
    f,b = PdfReader(front),PdfReader(back)
    parsed = PdfReader(output)
    assert parsed.pdf_header == '%PDF-1.7'
    assert [page.extract_text() for page in parsed.pages] == ['F1','B1','F2','B2','F3']
    assert [page.rotation for page in parsed.pages] == [0,270,90,90,0]
    for page, source in zip(parsed.pages, [f.pages[0],b.pages[1],f.pages[1],b.pages[0],f.pages[2]]):
        assert page.mediabox == source.mediabox and page.cropbox == source.cropbox and page.user_unit == source.user_unit
        assert '/Annots' not in page
    assert not parsed.outline and not parsed.attachments and '/Title' not in parsed.metadata
    assert b'PRIVATE-SOURCE-' not in output.read_bytes()
    assert event['details'][0]['duplex_interleave']['total_pages'] == 5
    assert [front.read_bytes(), back.read_bytes()] == original


def test_rotation_is_visible_in_a_real_image_only_scan(tmp_path):
    front = make_pdf(tmp_path/'front.pdf',[('F1',64,64,0)])
    back = tmp_path/'scan.pdf'
    with Image.new('RGB',(64,64),'red') as photo:
        ImageDraw.Draw(photo).rectangle((32,0,63,63),fill='blue')
        photo.save(back,'PDF')
    out = run(req(front,back,tmp_path/'out',rotate_back=True))['files'][0]
    with closing(pypdfium2.PdfDocument(out)) as pdf:
        assert len(pdf) == 2
        with closing(pdf[1]) as page, closing(page.render()) as bitmap, bitmap.to_pil() as rgb:
            x,y = rgb.width // 4, rgb.height // 2
            left,right = rgb.getpixel((x,y)),rgb.getpixel((3*x,y))
            assert left[2] > 160 and left[0] < 100 and right[0] > 160 and right[2] < 100


def test_invalid_inputs_and_mid_batch_cancel_publish_no_files(tmp_path):
    a = make_pdf(tmp_path/'a.pdf',[('F1',300,400,0)])
    b = make_pdf(tmp_path/'b.pdf',[('B1',300,400,0),('B2',300,400,0)])
    locked = make_pdf(tmp_path/'locked.pdf',[('B1',300,400,0)],encrypted=True)
    out = tmp_path/'out'
    for first, second, error in [(a,b,'页数须相同'),(a,a,'两份不同'),(a,locked,'先解密')]:
        with pytest.raises(ValueError,match=error):
            run(req(first,second,out))
        assert not out.exists() or not list(out.iterdir())
    assert all(p.is_file() for p in (a,b,locked))
    marker = tmp_path/'cancel'
    request = dict(req(b,a,out),cancel=str(marker))
    def cancel_at_second_pair(event,current,total,message):
        if current==2:
            marker.touch()
    with pytest.raises(Cancelled):
        execute(request,cancel_at_second_pair)
    assert not list(out.iterdir())


@pytest.mark.parametrize('limit,maximum,error', [
    ('MAX_BYTES',128,'256 MiB'), ('MAX_PAGES',1,'1500 页')
])
def test_limits_do_not_publish_any_output(tmp_path,monkeypatch,limit,maximum,error):
    a=make_pdf(tmp_path/'a.pdf',[('F1',300,400,0)])
    b=make_pdf(tmp_path/'b.pdf',[('B1',300,400,0)])
    out=tmp_path/'out'
    monkeypatch.setattr(duplex,limit,maximum)
    with pytest.raises(ValueError,match=error):
        run(req(a,b,out))
    assert not out.exists() or not list(out.iterdir())
