from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link, Text
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, NameObject,
                            NumberObject, RectangleObject, TextStringObject)

from formabox import pdf_booklet as booklet, pdf_print_forms as forms
from formabox.core import Cancelled, execute


COLORS = ('1 0 0', '0 .7 0', '0 .3 1', '1 .6 0', '.6 .1 .7', '0 .7 .8', '.6 .3 .1', '0 .3 .3')


def write_source(path, n=4, *, geometry=False, password=None, layers=False, external=False, drawing_filter=None):
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.7'
    font = writer._add_object(DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')}))
    for index in range(n):
        page = writer.add_blank_page(220, 330)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
            DictionaryObject({NameObject('/Annots'): font})})  # Legitimate drawing alias.
        if geometry:
            page.mediabox = RectangleObject((-20, -10, 220, 330))
            page.cropbox = RectangleObject((-5, 20, 175, 245))
            page.rotation = 90 * index
            page[NameObject('/UserUnit')] = NumberObject(2)
            page[NameObject('/Group')] = DictionaryObject({NameObject('/Type'): NameObject('/Group'),
                NameObject('/S'): NameObject('/Transparency'), NameObject('/CS'): NameObject('/DeviceRGB')})
            marks = ('1 0 1 rg -20 -10 240 340 re f 1 1 1 rg -5 20 180 225 re f\n'
                     '1 0 0 rg -5 20 90 112.5 re f 0 1 0 rg 85 20 90 112.5 re f\n'
                     '0 0 1 rg -5 132.5 90 112.5 re f 1 1 0 rg 85 132.5 90 112.5 re f\n')
        else:
            marks = f'{COLORS[index % len(COLORS)]} rg 0 0 220 330 re f\n'
        drawing = DecodedStreamObject()
        drawing.set_data(marks.encode('ascii'))
        if external and not index:
            drawing[NameObject('/F')] = TextStringObject('test-reference-not-fetched.dat')
        if drawing_filter and not index:
            drawing[NameObject('/Filter')] = NameObject(drawing_filter)
        wording = DecodedStreamObject()
        wording.set_data(f'0 0 0 rg BT /Annots 12 Tf 40 95 Td (SAMPLE{index + 1}) Tj ET'.encode('ascii'))
        page[NameObject('/Contents')] = ArrayObject([writer._add_object(drawing),
                                                     writer._add_object(wording.flate_encode())])
    if n:
        writer.add_metadata({'/Title': 'SOURCE-ONLY-TITLE'})
        writer.add_attachment('SOURCE-ONLY.txt', b'SOURCE-ONLY-ATTACHMENT')
        writer.add_outline_item(title='SOURCE-ONLY-OUTLINE', page_number=0)
        writer.add_annotation(0, Text(rect=(8, 9, 40, 32), text='SOURCE-ONLY-ANNOTATION'))
        writer.add_annotation(0, Link(rect=(8, 9, 40, 32), target_page_index=0))
        writer.root_object[NameObject('/OpenAction')] = ArrayObject(
            [writer.pages[0].indirect_reference, NameObject('/Fit')])
        writer.root_object[NameObject('/AcroForm')] = DictionaryObject(
            {NameObject('/Fields'): ArrayObject()})
    if layers:
        writer.root_object[NameObject('/OCProperties')] = DictionaryObject(
            {NameObject('/OCGs'): ArrayObject()})
    if password:
        writer.encrypt(password)
    writer.write(path)
    return path


def _request(source, target, **params):
    return dict(tool='pdf.booklet', inputs=[str(source)], output=str(target), params=params)


def _execute(source, target, **params):
    return execute(_request(source, target, **params), lambda *a, **kw: None)


def _render(page):
    with closing(page.render(scale=1.5)) as bitmap:
        return bitmap.to_pil().convert('RGB')


def _text(page):
    with closing(page.get_textpage()) as textpage:
        return textpage.get_text_range().split()


@pytest.mark.parametrize('count,expected', [
    (1, [(None, 1), (None, None)]),
    (4, [(4, 1), (2, 3)]),
    (5, [(None, 1), (2, None), (None, 3), (4, 5)]),
    (8, [(8, 1), (2, 7), (6, 3), (4, 5)]),
])
@pytest.mark.parametrize('binding', ('left', 'right'))
def test_one_fold_and_stacked_sheet_page_order(tmp_path, count, expected, binding):
    if binding == 'right':
        expected = [pair[::-1] for pair in expected]
    source = write_source(tmp_path / '原讲义.pdf', count)
    original = source.read_bytes()
    result = _execute(source, tmp_path / '拼版成品', binding=binding, page_map=True)
    output, report = map(Path, result['files'])
    assert output.name == 'booklet.pdf' and report.name == 'booklet-page-map.json'
    printed = json.loads(report.read_text(encoding='utf-8'))
    assert [(row['left'], row['right']) for row in printed['sides']] == expected
    assert [row['output_page'] for row in printed['sides']] == list(range(1, len(expected) + 1))
    assert [row['sheet'] for row in printed['sides']] == [i // 2 + 1 for i in range(len(expected))]
    assert [row['side'] for row in printed['sides']] == ['front', 'back'] * (len(expected) // 2)
    assert printed['source_pages'] == count and printed['blank_pages'] == (-count) % 4
    assert printed['sheet_count'] == len(expected) // 2 and printed['output_sides'] == len(expected)
    assert 'SAMPLE' not in str(printed) and str(source) not in str(printed) and '原讲义' not in str(printed)
    assert result['details'][0]['pdf_booklet']['binding'] == binding
    parsed = PdfReader(output)
    assert all(page.rotation == 0 and '/Annots' not in page and '/AA' not in page for page in parsed.pages)
    assert not parsed.outline and not parsed.attachments and not parsed.get_fields()
    assert not any(key in parsed.root_object for key in ('/OpenAction', '/AcroForm', '/Names'))
    assert b'SOURCE-ONLY' not in output.read_bytes()
    with closing(pdfium.PdfDocument(output)) as pdf:
        assert len(pdf) == len(expected)
        for index, pair in enumerate(expected):
            with closing(pdf[index]) as page, _render(page) as rgb:
                assert page.get_size() == pytest.approx((841.8898, 595.2756), abs=.01)
                assert sorted(_text(page)) == sorted(f'SAMPLE{n}' for n in pair if n is not None)
                for cx, number in zip((.25, .75), pair):
                    color = (255, 255, 255) if number is None else tuple(
                        round(float(value) * 255) for value in COLORS[number - 1].split())
                    observed = rgb.getpixel((round(rgb.width * cx), rgb.height // 2))
                    assert observed == pytest.approx(color, abs=3)
    assert source.read_bytes() == original


@pytest.mark.parametrize('paper,mm', [('a4', (297, 210)), ('letter', (279.4, 215.9)), ('a3', (420, 297))])
def test_pdfium_preserves_rotated_nonzero_crop_across_paper_sizes(tmp_path, paper, mm):
    source = write_source(tmp_path / '非零坐标.pdf', geometry=True)
    original = source.read_bytes()
    margin, gap = 12.5, 16.75
    result = _execute(source, tmp_path / 'out', paper=paper, margin_mm=margin, gutter_mm=gap)
    assert len(result['files']) == 1  # JSON is explicit opt-in.
    output = Path(result['files'][0])
    assert result['details'][0]['pdf_booklet']['margin_mm'] == margin
    parsed = PdfReader(output)
    assert len(parsed.pages) == 2
    for side in parsed.pages:
        for form in side['/Resources']['/XObject'].values():
            obj = form.get_object()
            assert list(obj['/BBox']) == [-5, 20, 175, 245]
            assert obj['/Group']['/S'] == '/Transparency'
            assert obj['/Subtype'] == '/Form' and b' Tj ET' in obj.get_data()
    ratio = 72 / 25.4
    width, height = (value * ratio for value in mm)
    with closing(pdfium.PdfDocument(source)) as src, closing(pdfium.PdfDocument(output)) as out:
        for index, pair in enumerate(((4, 1), (2, 3))):
            with closing(out[index]) as page, _render(page) as rgb:
                assert page.get_size() == pytest.approx((width, height), abs=.01)
                # Outer margin and the gap are empty even though the source carries full-page bleed.
                for x, y in [(1, height / 2), (width - 1, height / 2), (width / 2, height / 2),
                             (width / 4, 1), (width / 4, height - 1)]:
                    assert rgb.getpixel((round(x * 1.5), round(y * 1.5))) == (255, 255, 255)
                for index_in_side, number in enumerate(pair):
                    with closing(src[number - 1]) as source_page, _render(source_page) as sample:
                        available_width = ((mm[0] - 2 * margin - gap) / 2) * ratio
                        available_height = (mm[1] - 2 * margin) * ratio
                        pw, ph = (225, 180) if (number - 1) % 2 else (180, 225)
                        scale = min(available_width / pw, available_height / ph)
                        x0 = (margin * ratio + index_in_side * (available_width + gap * ratio)
                              + (available_width - pw * scale) / 2)
                        y0 = (height - ph * scale) / 2
                        for fx, fy in [(0.2, 0.2), (0.8, 0.2), (0.2, 0.8), (0.8, 0.8)]:
                            color = sample.getpixel((round(sample.width * fx), round(sample.height * fy)))
                            pixel = rgb.getpixel((round((x0 + fx * pw * scale) * 1.5),
                                                  round((y0 + fy * ph * scale) * 1.5)))
                            assert color not in ((255, 0, 255), (255, 255, 255))
                            assert pixel == pytest.approx(color, abs=3)
                        # Outside the effective crop, no magenta bleed paints onto the sheet.
                        assert rgb.getpixel((round((x0 + .2 * pw * scale) * 1.5),
                                             round((y0 - 2) * 1.5))) == (255, 255, 255)
    assert source.read_bytes() == original


def test_scan_image_stream_retained_without_reencoding(tmp_path):
    source = tmp_path / '图像扫描.pdf'
    with Image.new('RGB', (96, 144), (220, 20, 30)) as image:
        ImageDraw.Draw(image).rectangle((48, 0, 95, 143), fill=(5, 30, 230))
        image.save(source, 'PDF')
    original = source.read_bytes()
    output = _execute(source, tmp_path / 'scan-out')['files'][0]
    src_image = next(iter(PdfReader(source).pages[0]['/Resources']['/XObject'].values())).get_object()
    form = PdfReader(output).pages[0]['/Resources']['/XObject']['/Right']
    result_image = next(iter(form['/Resources']['/XObject'].values())).get_object()
    assert src_image['/Filter'] == result_image['/Filter'] == '/DCTDecode'
    assert src_image.get_data() == result_image.get_data()
    with closing(pdfium.PdfDocument(output)) as pdf, closing(pdf[0]) as page, _render(page) as rgb:
        first = rgb.getpixel((round(rgb.width * .65), rgb.height // 2))
        second = rgb.getpixel((round(rgb.width * .85), rgb.height // 2))
        assert first[0] > 185 and first[2] < 70 and second[2] > 185 and second[0] < 70
        assert not _text(page)
    assert source.read_bytes() == original


def test_real_worker_cli_handles_chinese_paths_and_keeps_input(tmp_path):
    source = write_source(tmp_path / 'booklet.pdf', 5)
    data = source.read_bytes()
    folder = tmp_path / '中文 输出'
    folder.mkdir()
    request = _request(source, folder, page_map=True)
    command = [sys.executable, '-m', 'formabox', 'run', '--request', '-']
    event_runs = []
    for _ in range(2):
        process = subprocess.run(command, input=json.dumps(request, ensure_ascii=False),
                                 capture_output=True, encoding='utf-8', timeout=30)
        assert process.returncode == 0, process.stdout + process.stderr
        event_runs.append(json.loads(process.stdout.splitlines()[-1]))
    assert all(event['event'] == 'result' and len(event['files']) == 2 for event in event_runs)
    assert event_runs[0]['directory'] != event_runs[1]['directory']
    assert source.read_bytes() == data
    assert all(Path(event['files'][0]).is_file() for event in event_runs)


def test_degenerate_crop_is_rejected_but_partially_overlapping_crop_intersects_media(tmp_path):
    source = write_source(tmp_path / 'source.pdf', 1)
    for limits, effective in [((-500, 20, 200, 500), (0, 20, 200, 330)),
                              ((-300, 20, -200, 200), None)]:
        writer = PdfWriter(clone_from=source)
        writer.pages[0].cropbox = RectangleObject(limits)
        recropped = tmp_path / f'{limits[0]}.pdf'
        writer.write(recropped)
        out = tmp_path / str(limits[0])
        if effective is None:
            with pytest.raises(ValueError, match='页面尺寸'):
                _execute(recropped, out)
            assert not list(out.iterdir())
        else:
            report = _execute(recropped, out)
            form = PdfReader(report['files'][0]).pages[0]['/Resources']['/XObject']['/Right']
            assert tuple(form['/BBox']) == effective


@pytest.mark.parametrize('kind,match', [
    ('empty', '非空 PDF'), ('bad', '无法读取'), ('locked', '先解密'), ('page0', '页数'),
    ('layers', '可选图层'), ('external', '外部文件'), ('image_filter', '不支持的压缩方式'),
    ('paper', 'paper'), ('binding', 'binding'), ('nan', 'margin_mm'),
    ('gutter', 'gutter_mm'), ('boolean', '填写毫米数值'), ('other', '普通 PDF 文件'),
])
def test_rejects_invalid_or_unsupported_sources_and_settings_without_results(tmp_path, kind, match):
    source = tmp_path / ('note.txt' if kind == 'other' else 'source.pdf')
    out = tmp_path / 'out'
    if kind in ('empty', 'bad', 'other'):
        source.write_bytes(b'' if kind == 'empty' else b'This is not a PDF.')
    else:
        write_source(source, 0 if kind == 'page0' else 4, password='sample' if kind == 'locked' else None,
                     layers=kind == 'layers', external=kind == 'external',
                     drawing_filter='/DCTDecode' if kind == 'image_filter' else None)
    settings = {'paper': {'paper': 'legal'}, 'binding': {'binding': 'top'},
                'nan': {'margin_mm': 'NaN'}, 'gutter': {'gutter_mm': 31},
                'boolean': {'margin_mm': True}}
    original = source.read_bytes()
    with pytest.raises(ValueError, match=match):
        _execute(source, out, page_map=True, **settings.get(kind, {}))
    assert not out.exists() or not list(out.iterdir())
    assert source.read_bytes() == original


@pytest.mark.parametrize('cap,value,error', [
    ('MAX_BYTES', 128, '256 MiB'), ('MAX_PAGES', 3, '支持 1–3 页'),
    ('MAX_PAGE_CONTENT_BYTES', 30, '绘图流过大'), ('MAX_CONTENT_BYTES', 90, '绘图流过大'),
    ('MAX_CONTENT_STREAMS', 1, '绘图流数量'), ('MAX_RESOURCE_CONTAINERS', 1, '绘图资源'),
])
def test_resource_limits_leave_no_committed_files(tmp_path, monkeypatch, cap, value, error):
    source = write_source(tmp_path / 'source.pdf')
    out = tmp_path / 'out'
    monkeypatch.setattr(booklet if cap in ('MAX_BYTES', 'MAX_PAGES') else forms, cap, value)
    with pytest.raises(ValueError, match=error):
        _execute(source, out, page_map=True)
    assert not list(out.iterdir())


def test_bounds_written_bytes_if_serialized_output_exceeds_input_cap(tmp_path, monkeypatch):
    writer = PdfWriter()
    writer.add_blank_page(150, 260)
    source = tmp_path / 'one-blank.pdf'
    writer.write(source)
    result = _execute(source, tmp_path / 'large-output')
    source_bytes, output_bytes = source.stat().st_size, Path(result['files'][0]).stat().st_size
    assert output_bytes > source_bytes
    monkeypatch.setattr(booklet, 'MAX_BYTES', source_bytes)
    out = tmp_path / 'bounded'
    with pytest.raises(ValueError, match='拼版后的 PDF 超过'):
        _execute(source, out, page_map=True)
    assert not list(out.iterdir())


def test_cancel_or_mutation_during_processing_publish_no_result(tmp_path):
    source = write_source(tmp_path / 'source.pdf', 8)
    original = source.read_bytes()
    marker = tmp_path / 'cancelled'
    out = tmp_path / 'out'
    request = _request(source, out, page_map=True)

    def cancel_on_middle(event, current, total, message):
        if current == 1:
            marker.touch()

    with pytest.raises(Cancelled):
        execute(dict(request, cancel=str(marker)), cancel_on_middle)
    assert not list(out.iterdir())
    assert source.read_bytes() == original

    def edit_when_writing(event, current, total, message):
        if current == total:
            # Metadata and descriptor identity are held until writing finishes.
            with source.open('ab') as stream:
                stream.write(b'\n')

    with pytest.raises(ValueError, match='处理期间改动'):
        execute(request, edit_when_writing)
    assert not list(out.iterdir())
    assert source.read_bytes() == original + b'\n'


def test_every_supported_count_has_exactly_one_of_each_source_page_and_expected_blanks():
    for count in range(1, booklet.MAX_PAGES + 1):
        left, right = (tuple(booklet._pairs(count, bind)) for bind in ('left', 'right'))
        numbers = [n for pair in left for n in pair]
        assert len(left) % 2 == 0 and len(numbers) % 4 == 0
        assert numbers.count(None) == (-count) % 4
        assert sorted(n for n in numbers if n is not None) == list(range(1, count + 1))
        assert right == tuple(pair[::-1] for pair in left)
