from contextlib import closing
import hashlib
import json
import os
import re
import subprocess
import sys

import pypdfium2 as pdfium
import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Text
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, NameObject,
                            NumberObject, RectangleObject, TextStringObject)

from formabox import file_snapshot
from formabox import pdf_spread_preview as preview
from formabox.core import execute


def example(path, pages, *, encrypted=False, layered=False, external_on=None):
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.7'
    writer.add_metadata({'/Title': 'TESTsourceNameOnly'})
    for index, (view_w, view_h, rotate) in enumerate(pages):
        width, height = (view_h, view_w) if rotate % 180 else (view_w, view_h)
        x, y = -12, 20
        page = writer.add_blank_page(width + 20, height + 50)
        page.mediabox = RectangleObject((x, y - 25, x + width + 20, y + height + 25))
        # Left CropBox edge extends beyond the media edge. Its intersection
        # with MediaBox is the -12 origin used to paint the four quadrants.
        page.cropbox = RectangleObject((x - 14, y, x + width, y + height))
        page.rotation = rotate
        page[NameObject('/UserUnit')] = NumberObject(2)
        ops = [f'1 0 1 rg {x} {y - 25} {width + 20} {height + 50} re f']
        for dx, dy, rgb in [(0, 0, '.9 .2 .1'), (width / 2, 0, '.1 .3 1'),
                            (0, height / 2, '.1 .7 .3'), (width / 2, height / 2, '.9 .8 .1')]:
            ops.append(f'{rgb} rg {x + dx} {y + dy} {width / 2} {height / 2} re f')
        stream = DecodedStreamObject()
        stream.set_data('\n'.join(ops).encode('ascii'))
        if index == external_on:
            stream[NameObject('/F')] = TextStringObject('unused-test-reference.dat')
        page[NameObject('/Contents')] = writer._add_object(stream)
    if pages:
        writer.add_annotation(0, Text(rect=(10, 30, 46, 64), text='TEST_SOURCE_NOTE_ONLY'))
        writer.root_object[NameObject('/AcroForm')] = DictionaryObject({
            NameObject('/Fields'): ArrayObject()})
        writer.root_object[NameObject('/OpenAction')] = ArrayObject(
            [writer.pages[0].indirect_reference, NameObject('/Fit')])
    if layered:
        writer.root_object[NameObject('/OCProperties')] = DictionaryObject({
            NameObject('/OCGs'): ArrayObject()})
    if encrypted:
        writer.encrypt('fixture-only')
    writer.write(path)
    return path


def request(source, output, page=0, **fields):
    output.mkdir()
    return dict(path=str(source), output=str(output), page=page, **fields)


def rgb(page):
    with closing(page.render(scale=2, draw_annots=False, may_draw_forms=False)) as bitmap:
        return bitmap.to_pil().convert('RGB')


def pixel(image, x, y):
    return image.getpixel((round((image.width - 1) * x), round((image.height - 1) * y)))


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_preview_matches_visible_rotated_geometry_and_split_cut(tmp_path, rotation):
    source = example(tmp_path / '有裁切框图书.pdf', [(280, 140, rotation)])
    original = hashlib.sha256(source.read_bytes()).digest()
    output = tmp_path / '切线'
    result = preview.preview_spread(request(source, output))
    assert set(result) == {'page', 'total', 'width', 'height', 'orientation', 'image', 'revision'}
    assert (result['page'], result['total'], result['width'], result['height'],
            result['orientation'], result['image']) == (0, 1, 280, 140, 'landscape', 'spread.png')
    assert re.fullmatch('[0-9a-f]{64}', result['revision'])
    assert [p.name for p in output.iterdir()] == ['spread.png']
    args = dict(tool='pdf.split_spread', inputs=[str(source)], output=str(tmp_path / '阅读页'),
                params={'cut_percent': 38.5, 'order': 'right_first'})
    split, = execute(args, lambda *_a, **_k: None)['files']
    with (Image.open(output / result['image']) as image, closing(pdfium.PdfDocument(split)) as document,
          closing(pdfium.PdfDocument(source)) as raw, closing(raw[0]) as before, rgb(before) as reference):
        assert image.format == 'PNG' and image.mode == 'RGB'
        assert max(image.size) <= preview.MAX_EDGE and image.width * image.height <= preview.MAX_PIXELS
        assert image.width / image.height == pytest.approx(280 / 140, rel=.005)
        for x, y in [(.18, .2), (.78, .2), (.24, .8), (.81, .75)]:
            assert pixel(image, x, y) == pytest.approx(pixel(reference, x, y), abs=3)
        for index, start, portion in [(0, .385, .615), (1, 0, .385)]:
            with closing(document[index]) as page, rgb(page) as side:
                assert page.get_size() == pytest.approx((280 * portion, 140), abs=.01)
                for x, y in [(0.2, .24), (.78, .24), (.2, .72), (.75, .73)]:
                    assert pixel(side, x, y) == pytest.approx(pixel(image, start + portion * x, y), abs=3)
    assert hashlib.sha256(source.read_bytes()).digest() == original


def test_renderer_sees_only_selected_static_surface_and_keeps_other_orientation(tmp_path, monkeypatch):
    source = example(tmp_path / '目录 混排.pdf', [(300, 140, 0), (140, 300, 90), (180, 180, 270)])
    actual = pdfium.PdfDocument
    sizes = []

    def inspect_stream(buffer):
        reader = PdfReader(buffer, strict=True)
        assert len(reader.pages) == 1
        assert '/Annots' not in reader.pages[0] and reader.pages[0].rotation == 0
        assert not any(key in reader.root_object for key in ('/AcroForm', '/OpenAction', '/OCProperties'))
        assert 'TESTsourceNameOnly' not in str(reader.metadata)
        sizes.append((float(reader.pages[0].mediabox.width), float(reader.pages[0].mediabox.height)))
        buffer.seek(0)
        return actual(buffer)

    monkeypatch.setattr(pdfium, 'PdfDocument', inspect_stream)
    first = preview.preview_spread(request(source, tmp_path / 'p0'))
    for i, dims in [(1, (140, 300)), (2, (180, 180))]:
        result = preview.preview_spread(request(source, tmp_path / f'p{i}', i,
                                               expectedRevision=first['revision']))
        assert result['orientation'] == 'other' and result['page'] == i and result['total'] == 3
        assert (result['width'], result['height']) == dims
        assert result['revision'] == first['revision']
    assert sizes == [(300, 140), (140, 300), (180, 180)]


def test_only_selected_page_drawing_is_parsed(tmp_path):
    source = example(tmp_path / 'sample.pdf', [(280, 140, 0), (280, 140, 180)], external_on=1)
    first = preview.preview_spread(request(source, tmp_path / 'visible'))
    assert first['total'] == 2
    target = tmp_path / 'rejected'
    with pytest.raises(ValueError, match='外部文件'):
        preview.preview_spread(request(source, target, 1, expectedRevision=first['revision']))
    assert not list(target.iterdir())


def test_revision_mismatch_never_loads_or_publishes_a_second_page(tmp_path, monkeypatch):
    source = example(tmp_path / 'file.pdf', [(280, 140, 0), (280, 140, 90)])
    first = preview.preview_spread(request(source, tmp_path / 'initial'))
    source.write_bytes(source.read_bytes().replace(b'TESTsourceNameOnly', b'NEXTsourceNameOnly'))
    out = tmp_path / 'changed'

    def touched(*_a):
        pytest.fail('mismatched revision should stop before pypdf parsing')

    monkeypatch.setattr(preview, 'parse_print_pdf', touched)
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        preview.preview_spread(request(source, out, 1, expectedRevision=first['revision']))
    assert not list(out.iterdir())


def test_mid_render_same_size_rewrite_with_preserved_mtime_is_rejected(tmp_path, monkeypatch):
    source = example(tmp_path / 'file.pdf', [(280, 140, 180)])
    old = source.read_bytes()
    new = old.replace(b'TESTsourceNameOnly', b'NEXTsourceNameOnly')
    assert new != old and len(new) == len(old)
    out = tmp_path / 'working'
    stamp = source.stat()
    render = preview._raster
    # Exercise the byte proof even on a filesystem where creation time/mtime
    # and the file size do not disclose a same-size, in-place edit.
    def stable_fields(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, 0

    def edit(*args):
        raster = render(*args)
        source.write_bytes(new)
        os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        assert stable_fields(source.stat()) == stable_fields(stamp)
        return raster

    monkeypatch.setattr(preview, 'file_stamp', stable_fields)
    monkeypatch.setattr(file_snapshot, 'file_stamp', stable_fields)
    monkeypatch.setattr(preview, '_raster', edit)
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        preview.preview_spread(request(source, out))
    assert source.read_bytes() == new and not list(out.iterdir())


@pytest.mark.parametrize('kind,message', [
    ('damaged', '无法读取'), ('encrypted', '先解密'), ('layered', '可选图层'),
    ('empty', '非空'), ('no_pages', '页数'), ('range', '页码超出'), ('negative', '页码超出'),
    ('bool', '页码超出'), ('float', '页码超出'), ('bad_revision', '版本'),
    ('bad_field', '字段'), ('too_large', '256 MiB'), ('memory_cap', '64 MiB'),
])
def test_invalid_inputs_and_budget_failures_leave_temp_empty(tmp_path, monkeypatch, kind, message):
    source, target = tmp_path / 'source.pdf', tmp_path / 'out'
    if kind in ('damaged', 'empty'):
        source.write_bytes(b'invalid' if kind == 'damaged' else b'')
    else:
        example(source, [] if kind == 'no_pages' else [(280, 140, 0)],
                encrypted=kind == 'encrypted', layered=kind == 'layered')
    index = {'range': 1, 'negative': -1, 'float': 0.0, 'bool': False}.get(kind, 0)
    extra = {'bad_revision': {'expectedRevision': 'A' * 64}, 'bad_field': {'extra': 'not supported'}}
    if kind == 'too_large':
        monkeypatch.setattr(preview, 'MAX_BYTES', 32)
    if kind == 'memory_cap':
        monkeypatch.setattr(preview, 'MAX_SURFACE_BYTES', 24)
    before = source.read_bytes()
    with pytest.raises(ValueError, match=message):
        preview.preview_spread(request(source, target, index, **extra.get(kind, {})))
    assert source.read_bytes() == before and not list(target.iterdir())


def test_png_not_written_to_nonempty_directory_or_url_path(tmp_path):
    source = example(tmp_path / 'source.pdf', [(280, 140, 0)])
    target = tmp_path / 'out'
    args = request(source, target)
    existing = target / 'spread.png'
    existing.write_bytes(b'older preview')
    with pytest.raises(ValueError, match='空临时目录'):
        preview.preview_spread(args)
    assert existing.read_bytes() == b'older preview' and len(list(target.iterdir())) == 1
    where = tmp_path / 'empty'
    where.mkdir()
    for unsupported in ('https://example.invalid/a.pdf', '//not-local/share/file.pdf', 'relative.pdf'):
        with pytest.raises(ValueError, match='本机'):
            preview.preview_spread({'path': unsupported, 'output': str(where), 'page': 0})
    assert not list(where.iterdir())


@pytest.mark.skipif(os.name == 'nt', reason='local symlink creation may require Windows developer mode')
def test_no_symlink_source_or_output_is_accepted(tmp_path):
    source = example(tmp_path / 'source.pdf', [(280, 140, 0)])
    asset = tmp_path / 'real'
    asset.mkdir()
    alias, folder_link = tmp_path / 'alias.pdf', tmp_path / 'output-link'
    alias.symlink_to(source)
    folder_link.symlink_to(asset, target_is_directory=True)
    for path, target in [(alias, asset), (source, folder_link)]:
        with pytest.raises(ValueError, match='重解析点'):
            preview.preview_spread({'path': str(path), 'output': str(target), 'page': 0})
    assert not list(asset.iterdir())


def test_high_resolution_square_is_raster_bounded(tmp_path):
    source = example(tmp_path / 'large square.pdf', [(1600, 1600, 270)])
    output = tmp_path / 'preview'
    result = preview.preview_spread(request(source, output))
    assert result['orientation'] == 'other'
    assert (result['width'], result['height']) == (1600, 1600)
    with Image.open(output / 'spread.png') as image:
        assert 1300 < image.width == image.height <= preview.MAX_EDGE
        assert image.width * image.height <= preview.MAX_PIXELS


def test_replaced_temp_directory_is_not_a_publication_target(tmp_path, monkeypatch):
    source = example(tmp_path / 'source.pdf', [(280, 140, 0)])
    output, moved = tmp_path / 'preview', tmp_path / 'moved'
    accept = request(source, output)
    render = preview._raster

    def replace_empty_directory(*args):
        result = render(*args)
        output.rename(moved)
        output.mkdir()
        return result

    monkeypatch.setattr(preview, '_raster', replace_empty_directory)
    with pytest.raises(ValueError, match='空临时目录'):
        preview.preview_spread(accept)
    assert not list(output.iterdir()) and not list(moved.iterdir())


def test_real_cli_returns_only_constant_png_asset_on_chinese_path(tmp_path):
    source = example(tmp_path / '第 1 页 示范.pdf', [(280, 140, 90)])
    target = tmp_path / '本机 临时'
    finished = subprocess.run([sys.executable, '-m', 'formabox', 'preview-pdf-spread'],
                              input=json.dumps(request(source, target), ensure_ascii=False),
                              capture_output=True, encoding='utf-8', timeout=30)
    assert finished.returncode == 0, finished.stdout + finished.stderr
    payload = json.loads(finished.stdout)
    assert payload['protocol_version'] == 1 and payload['result']['image'] == 'spread.png'
    assert str(source) not in finished.stdout and str(target) not in finished.stdout
    with Image.open(target / 'spread.png') as result:
        result.load()
        assert result.width > result.height
