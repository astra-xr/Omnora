from contextlib import closing
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link, Text
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, NameObject,
                            NumberObject, RectangleObject)

from formabox import pdf_split_spread as spread, pdfreader
from formabox.core import Cancelled, execute
from formabox.pdfreader import read_pdf


def make_pdf(path, recipes, *, encrypted=False, layered=False):
    """Each recipe is a displayed shape, rotation and native scale."""
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.7'
    font = writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica')}))
    for index, (shape, rotate, unit) in enumerate(recipes):
        width, height = {'spread': (280, 140), 'portrait': (140, 280), 'square': (180, 180)}[shape]
        if rotate % 180:
            width, height = height, width
        x, y = -12, 20  # visible CropBox origin differs from MediaBox origin
        page = writer.add_blank_page(width + 30, height + 55)
        page.mediabox = RectangleObject((x - 10, y - 30, x + width + 20, y + height + 25))
        page.cropbox = RectangleObject((x, y, x + width, y + height))
        page.rotation = rotate
        if unit != 1:
            page[NameObject('/UserUnit')] = NumberObject(unit)
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
        mid_x, mid_y = width / 2, height / 2
        # A full-media warning color and four differently colored quadrants show exact cut/rotation.
        ops = [f'1 0 1 rg {x - 10} {y - 30} {width + 30} {height + 55} re f']
        for dx, dy, rgb in [(0, 0, '1 .2 .1'), (mid_x, 0, '.1 .4 1'),
                            (0, mid_y, '.1 .7 .3'), (mid_x, mid_y, '1 .8 .1')]:
            ops.append(f'{rgb} rg {x + dx} {y + dy} {mid_x} {mid_y} re f')
        # Non-overlapping test words at separated source positions.
        ops.extend([f'0 0 0 rg BT /F1 8 Tf {x + 10} {y + 30} Td (LEFTMARK{index + 1}) Tj ET',
                    f'0 0 0 rg BT /F1 8 Tf {x + mid_x + 10} {y + mid_y + 15} Td (RIGHTMARK{index + 1}) Tj ET'])
        contents = DecodedStreamObject()
        contents.set_data('\n'.join(ops).encode('ascii'))
        page[NameObject('/Contents')] = writer._add_object(contents.flate_encode())
    if recipes:
        writer.add_metadata({'/Title': 'SOURCE-ONLY-TITLE'})
        writer.add_outline_item(title='SOURCE-ONLY-OUTLINE', page_number=0)
        writer.add_attachment('SOURCE-ONLY.txt', b'SOURCE-ONLY-ATTACHMENT')
        writer.add_annotation(0, Text(rect=(15, 15, 35, 40), text='SOURCE-ONLY-NOTE'))
        writer.add_annotation(0, Link(rect=(15, 15, 45, 65), target_page_index=0))
        writer.root_object[NameObject('/AcroForm')] = DictionaryObject(
            {NameObject('/Fields'): ArrayObject()})
        writer.root_object[NameObject('/OpenAction')] = ArrayObject(
            [writer.pages[0].indirect_reference, NameObject('/Fit')])
    if layered:
        writer.root_object[NameObject('/OCProperties')] = DictionaryObject({
            NameObject('/OCGs'): ArrayObject()})
    if encrypted:
        writer.encrypt('fixture-only')
    writer.write(path)
    return path


def req(source, folder, **params):
    return {'tool': 'pdf.split_spread', 'inputs': [str(source)], 'output': str(folder), 'params': params}


def run(request):
    return execute(request, lambda *args, **kwargs: None)


def rgb_image(page):
    with closing(page.render(scale=2, draw_annots=False)) as bitmap:
        return bitmap.to_pil().convert('RGB')


def pixel(image, x, y):
    return image.getpixel((round((image.width - 1) * x), round((image.height - 1) * y)))


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
@pytest.mark.parametrize('cut,order', [(50, 'left_first'), (37.5, 'right_first'),
                                      (10, 'left_first'), (90, 'right_first')])
def test_visible_geometry_matches_pdfium_original_for_rotations_and_cut(tmp_path, rotation, cut, order):
    source = make_pdf(tmp_path / '双页展开－测试.pdf', [('spread', rotation, 2)])
    source_hash = hashlib.sha256(source.read_bytes()).digest()
    files = run(req(source, tmp_path / '阅读页', cut_percent=cut, order=order, page_map=True))['files']
    target, map_file = map(Path, files)
    assert (target.name, map_file.name) == ('split-spread.pdf', 'split-spread-page-map.json')
    left, right = ('left', 0, cut / 100), ('right', cut / 100, 1 - cut / 100)
    sequence = [left, right] if order == 'left_first' else [right, left]
    plan = json.loads(map_file.read_text(encoding='utf-8'))
    assert plan == {'version': 1, 'source_pages': 1, 'split_source_pages': 1, 'kept_source_pages': 0,
                    'output_pages': 2, 'cut_percent': cut, 'order': order, 'non_landscape': 'reject',
                    'pages': [{'output_page': index + 1, 'source_page': 1, 'part': part}
                              for index, (part, _, _) in enumerate(sequence)]}
    parsed = PdfReader(target)
    assert len(parsed.pages) == 2 and parsed.pdf_header == '%PDF-1.7'
    assert all(page.rotation == 0 and page.user_unit == 2 and '/Annots' not in page for page in parsed.pages)
    refs = [page['/Resources']['/XObject'].raw_get('/Spread') for page in parsed.pages]
    assert refs[0].idnum == refs[1].idnum  # Source vector/image stream is not duplicated.
    assert list(refs[0].get_object()['/BBox']) == list(PdfReader(source).pages[0].cropbox)
    assert not parsed.outline and not parsed.attachments and not parsed.get_fields()
    assert not any(key in parsed.root_object for key in ('/Names', '/AcroForm', '/OpenAction'))
    assert b'SOURCE-ONLY' not in target.read_bytes()
    with (closing(pdfium.PdfDocument(source)) as original,
          closing(pdfium.PdfDocument(target)) as document,
          closing(original[0]) as whole, rgb_image(whole) as combined):
        original_width, original_height = whole.get_size()
        assert original_width > original_height
        for index, (_, start, fraction) in enumerate(sequence):
            with closing(document[index]) as page, rgb_image(page) as actual:
                assert page.get_size() == pytest.approx((original_width * fraction, original_height), abs=.01)
                for x, y in [(0.2, 0.16), (.8, .16), (.2, .8), (.8, .8)]:
                    expected = pixel(combined, start + fraction * x, y)
                    assert expected != (255, 0, 255)
                    assert pixel(actual, x, y) == pytest.approx(expected, abs=3)
    assert hashlib.sha256(source.read_bytes()).digest() == source_hash


def test_mixed_portrait_and_square_are_explicit_choices_instead_of_dropped(tmp_path):
    source = make_pdf(tmp_path / '混合.pdf', [
        ('spread', 90, 1), ('portrait', 90, 1), ('square', 180, 1), ('spread', 270, 1)])
    rejected = tmp_path / 'rejected'
    with pytest.raises(ValueError, match='原第 2 页.*非横向'):
        run(req(source, rejected))
    assert not list(rejected.iterdir())
    output, map_path = run(req(source, tmp_path / 'kept', non_landscape='keep', page_map=True))['files']
    mapping = json.loads(Path(map_path).read_text(encoding='utf-8'))
    assert mapping['kept_source_pages'] == 2
    assert [(row['source_page'], row['part']) for row in mapping['pages']] == [
        (1, 'left'), (1, 'right'), (2, 'whole'), (3, 'whole'), (4, 'left'), (4, 'right')]
    with closing(pdfium.PdfDocument(output)) as document, closing(pdfium.PdfDocument(source)) as original:
        assert len(document) == 6
        for out_index, source_index in [(2, 1), (3, 2)]:
            with (closing(document[out_index]) as page, closing(original[source_index]) as reference,
                  rgb_image(page) as actual, rgb_image(reference) as expected):
                assert page.get_size() == pytest.approx(reference.get_size(), abs=.01)
                for x, y in [(.3, .2), (.72, .3), (.8, .8)]:
                    assert pixel(actual, x, y) == pytest.approx(pixel(expected, x, y), abs=3)


def test_visible_selection_and_omnora_find_keep_the_two_sides_distinct(tmp_path, monkeypatch):
    source = make_pdf(tmp_path / '可搜索.pdf', [('spread', 0, 1)])
    kept = run(req(source, tmp_path / 'preview', cut_percent=42,
                   order='right_first'))['files']
    assert len(kept) == 1
    output = kept[0]
    with closing(pdfium.PdfDocument(output)) as document:
        for i, (visible, clipped) in enumerate([('RIGHTMARK1', 'LEFTMARK1'), ('LEFTMARK1', 'RIGHTMARK1')]):
            with closing(document[i]) as page, closing(page.get_textpage()) as text:
                assert visible in text.get_text_bounded() and clipped not in text.get_text_bounded()
                # Cropping is not removal of hidden content. Even PDFium raw extraction keeps it.
                assert clipped in text.get_text_range()
    # One actual hit and one clipped phantom must not falsely report a reached cap.
    monkeypatch.setattr(pdfreader, 'MAX_HITS', 1)
    info = read_pdf({'path': output, 'action': 'open'})
    query = {'path': output, 'action': 'search', 'signature': info['signature'], 'whole_word': True}
    for needle, index in [('LEFTMARK1', 1), ('RIGHTMARK1', 0)]:
        hits = read_pdf(dict(query, query=needle))
        assert [hit['page'] for hit in hits['matches']] == [index]
        assert hits['matches'][0]['boxes'] and not hits['limited']


def test_real_cli_on_chinese_path_and_retained_source(tmp_path):
    source = make_pdf(tmp_path / '读书 资料.pdf', [('spread', 180, 1), ('portrait', 0, 1)])
    original = source.read_bytes()
    command = [sys.executable, '-m', 'formabox', 'run', '--request', '-']
    request = req(source, tmp_path / '结果', non_landscape='keep', page_map=True)
    finished = subprocess.run(command, input=json.dumps(request, ensure_ascii=False), capture_output=True,
                              encoding='utf-8', timeout=30)
    assert finished.returncode == 0, finished.stdout + finished.stderr
    event = json.loads(finished.stdout.splitlines()[-1])
    assert event['event'] == 'result' and len(event['files']) == 2
    assert event['details'][0]['pdf_split_spread']['output_pages'] == 3
    assert source.read_bytes() == original


@pytest.mark.parametrize('kind,match', [
    ('page0', '页数'), ('empty', '非空 PDF'), ('invalid', '无法读取'), ('locked', '先解密'),
    ('layered', '可选图层'), ('only_portrait', '没有可拆分'), ('cut_bool', '百分比数值'),
    ('cut_low', 'cut_percent'), ('cut_high', 'cut_percent'), ('cut_nan', 'cut_percent'),
    ('wrong_order', 'order'), ('wrong_behavior', 'non_landscape'),
])
def test_rejections_publish_no_results(tmp_path, kind, match):
    source = tmp_path / 'input.pdf'
    output = tmp_path / 'out'
    if kind in ('empty', 'invalid'):
        source.write_bytes(b'' if kind == 'empty' else b'not a PDF')
    else:
        choices = [] if kind == 'page0' else [('portrait' if kind == 'only_portrait' else 'spread', 0, 1)]
        make_pdf(source, choices, encrypted=kind == 'locked', layered=kind == 'layered')
    settings = {'only_portrait': {'non_landscape': 'keep'}, 'cut_bool': {'cut_percent': False},
                'cut_low': {'cut_percent': 9.999}, 'cut_high': {'cut_percent': 90.01},
                'cut_nan': {'cut_percent': 'NaN'}, 'wrong_order': {'order': 'flip'},
                'wrong_behavior': {'non_landscape': 'skip'}}
    original = source.read_bytes()
    with pytest.raises(ValueError, match=match):
        run(req(source, output, page_map=True, **settings.get(kind, {})))
    assert not output.exists() or not list(output.iterdir())
    assert source.read_bytes() == original


def test_cancel_limit_and_source_mutation_do_not_commit(tmp_path, monkeypatch):
    source = make_pdf(tmp_path / 'input.pdf', [('spread', 0, 1), ('spread', 90, 1)])
    original = source.read_bytes()
    output, marker = tmp_path / 'out', tmp_path / 'stop'
    request = req(source, output, page_map=True)
    with monkeypatch.context() as limits:
        limits.setattr(spread, 'MAX_PAGES', 1)
        with pytest.raises(ValueError, match='页数'):
            run(request)
        assert not list(output.iterdir())

    def abort(event, current, total, message):
        if current == 1:
            marker.touch()

    with pytest.raises(Cancelled):
        execute(dict(request, cancel=str(marker)), abort)
    assert source.read_bytes() == original and not list(output.iterdir())

    def modify(event, current, total, message):
        if current == total:
            with source.open('ab') as changed:
                changed.write(b'\n')

    with pytest.raises(ValueError, match='处理期间改动'):
        execute(request, modify)
    assert source.read_bytes() == original + b'\n' and not list(output.iterdir())
