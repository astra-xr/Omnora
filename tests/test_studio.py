"""Regressions for previews, verified size limits and durable results."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import tarfile
import wave

from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFont
from openpyxl import load_workbook
import pypdfium2
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.core import Cancelled, Context, execute, find_executable
from formabox.__main__ import engine_availability
from formabox.imageworkbench import preview_image_workbench
from formabox.pdfreader import read_pdf
from formabox import studio_speech
from formabox.studio_preview import preview_tool


def run(tmp, tool, inputs, **params):
    result = execute(dict(tool=tool, inputs=[str(p) for p in inputs], params=params, output=str(tmp/'导出')),
                     lambda *a, **k: None)
    return [Path(p) for p in result['files']]


def preview(tmp, tool, inputs, params=None, **options):
    output = tmp/'预览'
    output.mkdir(exist_ok=True)
    return preview_tool(dict(tool=tool, inputs=list(map(str, inputs)), output=str(output),
                             params=params or {}, **options))


def pdf_with_rows(path):
    writer = PdfWriter()
    page = writer.add_blank_page(400, 280)
    font = writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica')
    }))
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})
    })
    data = DecodedStreamObject()
    data.set_data(b'BT /F1 15 Tf 35 235 Td (Name) Tj 140 0 Td (Score) Tj ET\n'
                  b'BT /F1 15 Tf 35 200 Td (ALICESECRET) Tj 140 0 Td (=1+9) Tj ET\n')
    page[NameObject('/Contents')] = writer._add_object(data)
    writer.add_attachment('secret.txt', b'ATTACHMENT-SECRET')
    writer.add_metadata({'/Title': 'PRIVATE-DATA'})
    writer.write(path)


def test_image_editor_uses_exported_pixels_and_keeps_original(tmp_path):
    source = tmp_path / '透明原图.png'
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    with Image.new('RGBA', (240, 160), (40, 110, 185, 89)) as image:
        image.save(source, icc_profile=icc)
    before = source.read_bytes()
    folder = tmp_path / '预览'
    folder.mkdir()
    edits = dict(format='png', quality=85, target_kib=0, frame=0, rotation=90,
                 brightness=110, contrast=100, saturation=120, flip_horizontal=True,
                 crop=dict(x=2500, y=0, right=10000, bottom=5000))
    request = dict(path=str(source), output=str(folder), edits=edits)
    result = preview_image_workbench(request)
    export = folder / result['export']
    assert (result['width'], result['height']) == (80, 180)
    assert result['size'] == export.stat().st_size
    with Image.open(export) as actual, Image.open(folder / result['after']) as preview:
        assert preview.tobytes() == actual.tobytes()
        assert actual.getpixel((25, 25))[3] == 89
        assert actual.info['icc_profile']
    logo = tmp_path / '透明水印.png'
    Image.new('RGBA', (40, 40), (255, 0, 0, 255)).save(logo)
    marked = preview_image_workbench(dict(request, edits=dict(edits, watermark=str(logo), opacity=75, text='万象')))
    with Image.open(folder / marked['export']) as actual:
        red, _, _, alpha = actual.getpixel((8, 8))
        assert red > 130 and alpha > 89
    assert source.read_bytes() == before
    with pytest.raises(ValueError, match='裁剪区域无效'):
        preview_image_workbench(dict(request, edits=dict(edits, crop='bad')))


def test_image_editor_selects_animated_frame_and_measures_target(tmp_path):
    source = tmp_path / '动态图.gif'
    frame = Image.new('RGB', (110, 70), 'blue')
    Image.new('RGB', frame.size, 'red').save(source, save_all=True, append_images=[frame], duration=100)
    folder = tmp_path / '预览'
    folder.mkdir()
    result = preview_image_workbench(dict(path=str(source), output=str(folder),
        edits=dict(format='webp', quality=90, target_kib=2, frame=1, rotation=0,
                   brightness=100, contrast=100, saturation=100)))
    assert result['frames'] == 2
    assert result['size'] == (folder / result['export']).stat().st_size <= 2048
    with Image.open(folder / result['export']) as image:
        red, green, blue = image.getpixel((35, 35))
        assert blue > 220 and red < 30 and green < 30
    with Image.open(source) as image:
        assert image.n_frames == 2


def test_pdf_reader_searches_and_writes_portable_annotations(tmp_path):
    fixture = tmp_path / '检索内容.pdf'
    pdf_with_rows(fixture)
    source = tmp_path / '阅读 样本.pdf'
    writer = PdfWriter(clone_from=fixture)
    writer.pages[0].rotate(90)
    writer.pages[0].cropbox.lower_left = (10, 12)
    writer.pages[0].cropbox.upper_right = (385, 268)
    writer.add_blank_page(240, 320)
    writer.add_outline_item(title='原目录', page_number=0)
    writer.write(source)
    original = source.read_bytes()
    folder = tmp_path / '预览'
    folder.mkdir()
    initial = read_pdf(dict(path=str(source), action='open'))
    request = dict(path=str(source), output=str(folder), signature=initial['signature'])
    assert initial['outline'] == [dict(title='原目录', level=0, page=0)]
    assert initial['sizes'][0] == [256, 375]
    assert 'ALICESECRET' in read_pdf(dict(request, action='text', page=0))['text']
    hits = read_pdf(dict(request, action='search', query='alice'))
    box, = hits['matches'][0]['boxes']
    assert hits['matches'][0]['page'] == 0 and box[2] > box[0] and box[3] > box[1]
    assert not read_pdf(dict(request, action='search', query='alice', match_case=True))['matches']
    baseline = read_pdf(dict(request, action='pages', pages=[0, 1]))
    assert len(baseline['pages']) == 2
    annotations = [dict(kind=kind, page=0, rect=box, color='yellow')
                   for kind in ('highlight', 'underline', 'strike', 'box')]
    annotations.append(dict(kind='note', page=1, rect=[500, 500, 900, 1000], color='pink', text='本地便签'))
    copy = read_pdf(dict(request, action='export', annotations=annotations, bookmarks=[dict(title='我的第二页', page=1)]))
    destination = folder / copy['export']
    written = PdfReader(destination)
    assert '/Annots' not in PdfReader(source).pages[0]
    assert [x.get_object()['/Subtype'] for x in written.pages[0]['/Annots']] == [
        '/Highlight', '/Underline', '/StrikeOut', '/Square']
    assert written.pages[1]['/Annots'][0].get_object()['/Contents'] == '本地便签'
    assert written.outline[0].title == '原目录' and written.outline[-1][0].title == '我的第二页'
    assert written.attachments['secret.txt'] == [b'ATTACHMENT-SECRET']
    assert source.read_bytes() == original
    reopened = read_pdf(dict(path=str(destination), action='open'))
    old_marks = read_pdf(dict(path=str(destination), action='pages', pages=[1], output=str(folder),
                              signature=reopened['signature']))['pages'][0]['annotations']
    assert old_marks == [dict(kind='便签', text='本地便签', index=0, editable=True)]
    with closing(pypdfium2.PdfDocument(destination)) as pdf, closing(pdf[0]) as page, \
            closing(page.render(scale=3, draw_annots=True)) as bitmap, bitmap.to_pil() as after, \
            Image.open(folder / 'page-0.png') as before:
        assert before.size == after.size
        assert ImageChops.difference(before.convert('RGB'), after.convert('RGB')).getbbox()
    source.write_bytes(original + b'\n')
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        read_pdf(dict(request, action='pages', pages=[0]))


def test_photo_preview_and_output(tmp_path):
    source = tmp_path/'证件照片.png'
    Image.new('RGB', (600, 740), '#124789').save(source)
    prepared = preview(tmp_path, 'image.id_photo', [source], {'target_kib': '97'}, purpose='evaluate')
    assert prepared['photoSize'] == [295, 413] and prepared['jpegBytes'] <= 97*1024
    photo, paper = run(tmp_path, 'image.id_photo', [source], region='0.1,0.1,0.8,0.8')
    assert Image.open(photo).size == (295, 413)
    assert tuple(PdfReader(paper).pages[0].mediabox)[2:] == (432, 288)


def test_pdf_tables_and_redaction(tmp_path):
    source = tmp_path/'带附件的表格.pdf'
    pdf_with_rows(source)
    settings = {'region': '0.04,0.08,0.71,0.30'}
    shown = preview(tmp_path, 'pdf.table_xlsx', [source], settings, purpose='evaluate')
    assert shown['cells'] == [['Name', 'Score'], ['ALICESECRET', '=1+9']]
    table, = run(tmp_path, 'pdf.table_xlsx', [source], **settings)
    book = load_workbook(table, read_only=True)
    try:
        assert [list(row) for row in book.active.values] == shown['cells']
        assert book.active['B2'].data_type == 's'
    finally:
        book.close()
    redacted, = run(tmp_path, 'pdf.redact', [source], regions='[{"page":1,"region":[0.07,0.20,0.35,0.12]}]')
    assert not PdfReader(redacted).pages[0].extract_text()
    assert not PdfReader(redacted).attachments
    assert b'ALICESECRET' not in redacted.read_bytes() and b'PRIVATE-DATA' not in redacted.read_bytes()
    with closing(pypdfium2.PdfDocument(str(redacted))) as doc, closing(doc[0]) as page, closing(page.render()) as bitmap:
        assert bitmap.to_pil().convert('RGB').getpixel((50, 75)) == (0, 0, 0)
    report, = run(tmp_path, 'pdf.compare', [source, redacted])
    assert 'href="#d1"' in report.read_text(encoding='utf-8')


def test_blank_scan_confirmation(tmp_path):
    paper = tmp_path/'讲义.png'
    blank = tmp_path/'空白.png'
    with Image.new('RGB', (450, 200), 'white') as image:
        image.save(blank)
        ImageDraw.Draw(image).text((30, 45), 'FORMABOX NOTES', font=ImageFont.load_default(size=41), fill='black')
        image.save(paper)
    previewed = preview(tmp_path, 'pdf.clean_scan', [paper, blank])
    assert [row['blank'] for row in previewed['rows']] == [False, True]
    result, = run(tmp_path, 'pdf.clean_scan', [paper, blank], remove='2', ocr='false')
    assert len(PdfReader(result).pages) == 1


def test_archive_preview_partial_extract_and_links(tmp_path):
    source = tmp_path/'内容'
    source.mkdir()
    (source/'甲.txt').write_text('甲', encoding='utf-8')
    (source/'乙.txt').write_text('乙', encoding='utf-8')
    for operation in ('创建 7z', '创建 TAR', '创建 TAR.GZ'):
        archive, = run(tmp_path, 'file.archive', [source], operation=operation)
        listing = preview(tmp_path, 'file.archive', [archive])
        assert {row['name'] for row in listing['rows']} == {'甲.txt', '乙.txt'}
        unpacked, = run(tmp_path, 'file.archive', [archive], selected='["乙.txt"]')
        assert [f.name for f in unpacked.iterdir()] == ['乙.txt']
        assert (unpacked/'乙.txt').read_text(encoding='utf-8') == '乙'
    gz, = run(tmp_path, 'file.archive', [source/'甲.txt'], operation='创建 GZ')
    unpacked, = run(tmp_path, 'file.archive', [gz])
    assert (unpacked/'甲.txt').read_text(encoding='utf-8') == '甲'
    malformed = tmp_path/'link.tar'
    item = tarfile.TarInfo('shortcut')
    item.type, item.linkname = tarfile.SYMTYPE, 'other'
    with tarfile.open(malformed, 'w') as fixture:
        fixture.addfile(item)
    with pytest.raises(ValueError, match='链接'):
        preview(tmp_path, 'file.archive', [malformed])


@pytest.mark.parametrize('legacy', [False, True])
def test_folder_resume_skips_completed_file(tmp_path, legacy):
    source = tmp_path/'输入'
    source.mkdir()
    (source/'子文件夹').mkdir()
    for path in (source/'a.png', source/'子文件夹'/'b.png'):
        Image.new('RGB', (90, 80), 'teal').save(path)
    previewed = preview(tmp_path, 'folder.batch', [source])
    assert {row['name'] for row in previewed['rows']} == {'a.png', '子文件夹/b.png'}
    cancel = tmp_path/'cancel'
    request = dict(tool='folder.batch', inputs=[str(source)], output=str(tmp_path/'导出'), cancel=str(cancel),
                   params={'session': 'a'*32, 'fingerprint': previewed['fingerprint']})
    def stop(event, current, **fields):
        if current == 1:
            cancel.touch()
    with pytest.raises(Cancelled):
        execute(request, stop)
    batch_directory = tmp_path/'导出'/('Omnora-Batch-' + 'a'*32)
    if legacy:
        previous = batch_directory.with_name('FormaBox-Batch-' + 'a'*32)
        batch_directory.rename(previous)
        batch_directory = previous
    first, = list((tmp_path/'导出').rglob('*.jpg'))
    saved = first.stat().st_mtime_ns
    cancel.unlink()
    results, report = map(Path, execute(request, lambda *a, **k: None)['files'])
    summary = json.loads(report.read_text(encoding='utf-8'))
    assert summary == {'completed': 1, 'resumed': 1, 'failures': []}
    assert first.stat().st_mtime_ns == saved
    assert len(list((results/'子文件夹').rglob('*.jpg'))) == 1
    assert results.parent == batch_directory


def test_folder_checkpoint_pause_preserves_first_file(tmp_path):
    from formabox.core import BatchPaused

    source = tmp_path/'source'
    source.mkdir()
    for name in ('a.png', 'b.png', 'c.png'):
        Image.new('RGB', (80, 80), 'teal').save(source/name)
    plan = preview(tmp_path, 'folder.batch', [source])
    cancel = tmp_path/'cancel'
    pause = tmp_path/'cancel.pause'
    request = dict(tool='folder.batch', inputs=[str(source)], output=str(tmp_path/'output'), cancel=str(cancel),
                   params={'session': 'b'*32, 'fingerprint': plan['fingerprint']})

    def pause_during_first_file(event, current, **fields):
        if current == 0:
            pause.touch()

    with pytest.raises(BatchPaused):
        execute(request, pause_during_first_file)
    first, = list((tmp_path/'output').rglob('*.jpg'))
    original = first.stat().st_mtime_ns, first.read_bytes()
    assert not list((tmp_path/'output').rglob('.staging-*'))
    assert not cancel.exists()
    pause.unlink()
    _, report = map(Path, execute(request, lambda *a, **k: None)['files'])
    assert json.loads(report.read_text(encoding='utf-8')) == {'completed': 2, 'resumed': 1, 'failures': []}
    assert (first.stat().st_mtime_ns, first.read_bytes()) == original


def test_rename_legacy_speech_model_is_reused(tmp_path, monkeypatch):
    model = tmp_path/'FormaBox'/'models'/studio_speech.MODEL
    model.parent.mkdir(parents=True)
    data = b'previously downloaded model'
    model.write_bytes(data)
    monkeypatch.setenv('LOCALAPPDATA' if os.name == 'nt' else 'XDG_CACHE_HOME', str(tmp_path))
    monkeypatch.delenv('FORMABOX_MODEL_DIR', raising=False)
    monkeypatch.setattr(studio_speech, 'MODEL_SHA', sha256(data).hexdigest())
    assert studio_speech.model_path(Context(tmp_path), allow_download=False) == model
    assert not (tmp_path/'Omnora').exists()


@pytest.mark.skipif(not engine_availability()['ffmpeg'], reason='FFmpeg dependency unavailable')
def test_video_target_reencodes_and_silence_edits(tmp_path):
    from subprocess import run as subprocess_run
    from formabox.studio_media import probe
    video = tmp_path/'源片段.mkv'
    subprocess_run([find_executable('ffmpeg'), '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=s=640x360:r=24', '-t', '2', '-c:v', 'libx264', '-crf', '12', str(video)], check=True)
    result, = run(tmp_path, 'video.target_size', [video], target_mib='.12', height='144')
    assert result.stat().st_size <= .12*1024**2
    assert probe(Context(tmp_path), result, 'v')[0] > 1.95
    wave_file = tmp_path/'停顿.wav'
    with wave.open(str(wave_file), 'wb') as audio:
        audio.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\x33\x33'*8000 + b'\0\0'*16000 + b'\x33\x33'*8000)
    spans = preview(tmp_path, 'audio.silence', [wave_file])['rows']
    assert len(spans) == 1 and abs(spans[0]['start']-.5) < .1
    shortened, _ = run(tmp_path, 'audio.silence', [wave_file], mode='缩短选中', selected='[0]', keep='.25')
    with wave.open(str(shortened)) as audio:
        assert 1.18 < audio.getnframes()/audio.getframerate() < 1.35
