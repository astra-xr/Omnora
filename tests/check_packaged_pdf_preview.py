"""Run with the development package's Python on Windows, using generated fixtures."""
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, FloatObject, NameObject, RectangleObject
import pypdfium2 as pdfium

from formabox.core import Cancelled, Context, execute
from formabox.pdf_print_checks import render_samples
from formabox.pdf_sandbox import packaged_broker
from formabox.pdfworkbench import preview_pages


def make_fixture(path):
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.6'
    for i in range(65):
        width, height = [(600, 800), (595, 842), (792, 612), (80, 120)][min(3, i)]
        page = writer.add_blank_page(width, height)
        stream = DecodedStreamObject()
        stream.set_data(b'1 0 0 rg 0 0 70 100 re f' if i != 1 else b'0 0 0 rg 580 200 14 450 re f')
        page[NameObject('/Contents')] = writer._add_object(stream)
        if i == 0:
            page.cropbox = RectangleObject((20, 30, 496, 703.6))
            page[NameObject('/UserUnit')] = writer._add_object(FloatObject(1.25))
            page.rotate(90)
    writer.write(path)


def check():
    assert packaged_broker() == Path(sys.executable).resolve().parents[1] / 'OmnoraOcrSandbox.exe'
    with tempfile.TemporaryDirectory(prefix='pdf-workbench-') as folder:
        root = Path(folder)
        path = root / '混排与装订.pdf'
        make_fixture(path)
        before = path.read_bytes()
        png = root / '插页.png'
        with Image.new('RGBA', (32, 23), (0, 0, 0, 0)) as insert:
            insert.putpixel((0, 0), (255, 0, 0, 255))
            orientation = Image.Exif()
            orientation[274] = 6
            insert.save(png, exif=orientation)
        thumbs = root / 'thumbs'
        thumbs.mkdir()
        request = dict(inputs=[str(png), str(path)], limit=66, output=str(thumbs))
        rows = preview_pages(request)
        assert len(rows) == 66 and rows[0]['source'] == 0
        with Image.open(thumbs / rows[0]['thumbnail']) as actual:
            assert actual.size == (23, 32) and actual.getpixel((22, 0)) == (255, 0, 0)
            assert actual.getpixel((0, 0)) == (255, 255, 255)
        with closing(pdfium.PdfDocument(str(path))) as doc:
            for i, row in enumerate(rows[1:]):
                assert row['source'] == 1 and row['page'] == i
                with closing(doc[i]) as page:
                    scale = min(160 / page.get_width(), 210 / page.get_height())
                    with closing(page.render(scale=scale)) as bmp, bmp.to_pil() as ref:
                        with Image.open(thumbs / row['thumbnail']) as actual:
                            assert actual.size == ref.size and actual.tobytes() == ref.tobytes()
        print('PASS mixed sources, 65 thumbnails across batches, exact RGB', flush=True)

        failed = root / 'failed'
        failed.mkdir()
        try:
            preview_pages(dict(request, limit=65, output=str(failed)))
        except ValueError as exc:
            assert '300' in str(exc) and not list(failed.iterdir())
        else:
            raise AssertionError('ignored remaining capacity')
        print('PASS over capacity rolls back earlier thumbnail', flush=True)

        conflict = root / 'conflict'
        conflict.mkdir()
        existing = conflict / '0064.png'
        existing.write_bytes(png.read_bytes())
        try:
            preview_pages(dict(inputs=[str(path)], limit=65, output=str(conflict)))
        except FileExistsError as exc:
            assert Path(exc.filename).name == existing.name
            assert list(conflict.iterdir()) == [existing] and existing.read_bytes() == png.read_bytes()
        else:
            raise AssertionError('replaced an existing thumbnail in the second batch')
        print('PASS collision on page 65 preserves existing file and rolls back pages 1-64', flush=True)

        corrupt = root / '损坏的插页.png'
        truncated = png.read_bytes()[:16]
        corrupt.write_bytes(truncated)
        try:
            preview_pages(dict(inputs=[str(path), str(corrupt)], limit=66, output=str(failed)))
        except ValueError as exc:
            assert '无法读取图片' in str(exc) and not list(failed.iterdir())
            assert corrupt.read_bytes() == truncated and path.read_bytes() == before
        else:
            raise AssertionError('accepted a truncated image')
        print('PASS truncated image after 65 pages rolls back both batches and preserves inputs', flush=True)

        tiff = root / '多帧.tif'
        with Image.new('RGB', (50, 40)) as first, Image.new('RGB', (30, 20)) as second:
            first.save(tiff, save_all=True, append_images=[second])
        try:
            preview_pages(dict(inputs=[str(tiff)], limit=1, output=str(failed)))
        except ValueError as exc:
            assert '多帧' in str(exc) and not list(failed.iterdir())
        else:
            raise AssertionError('silently discarded TIFF frames')
        print('PASS multi-frame image rejected without output', flush=True)

        def report(tool, pages):
            result = execute(dict(tool=tool, params=dict(pages=pages), inputs=[str(path)],
                                  output=str(root / 'reports')), lambda *a, **kw: None)
            filename, = result['files']
            return json.loads(Path(filename).read_bytes())['pages']
        binding = report('pdf.binding_check', '2,1,3')
        assert [r['paper'] for r in binding] == ['A4', 'A4', 'Letter']
        assert binding[0]['edge'] == 'right' and binding[0]['suspected_binding_conflict']
        assert binding[1]['size_pt'] == [842, 595] and binding[1]['rotation'] == 90
        print('PASS source order, mirrored binding, UserUnit, crop and rotation', flush=True)
        quality = report('pdf.scan_quality', '1-65')
        assert len(quality) == 65 and quality[0]['width_pt'] == 842 and quality[0]['height_pt'] == 595
        assert quality[-1]['page'] == 65 and quality[-1]['dark_fraction'] > 0
        print('PASS 65-page quality report and physical size', flush=True)
        duplicate, = execute(dict(tool='pdf.duplicate_page_report', inputs=[str(path)], params={},
                                  output=str(root / 'reports')), lambda *a, **kw: None)['files']
        data = json.loads(Path(duplicate).read_bytes())
        assert data['mode'] == 'report_only' and data['pages_checked'] == 65
        assert data['groups'] == [{'pages': list(range(4, 66)), 'white_thumbnail': False}]
        assert not list((root / 'reports').rglob('*.png'))
        print('PASS duplicate group across batches, report only', flush=True)
        ctx = Context(root)
        with closing(render_samples(ctx, path, '4-24', True)) as samples:
            sizes = [(n, gray.size, preview) for n, _, _, _, preview, gray in samples]
        assert len(sizes) == 21 and sizes[19] == (23, (192, 288), (96, 144))
        assert sizes[20] == (24, (96, 144), (96, 144))
        print('PASS orientation raster budget at positions 20 and 21', flush=True)

        launched = []
        run = Context.run
        def cancel_after_start(ctx, args, **kwargs):
            launched.append(kwargs['cwd'])
            kwargs['poll'] = lambda: setattr(ctx, 'cancel', path)
            return run(ctx, args, **kwargs)
        Context.run = cancel_after_start
        try:
            preview_pages(dict(request, output=str(failed)))
        except Cancelled:
            assert launched and not launched[0].exists() and not list(failed.iterdir())
        else:
            raise AssertionError('ignored cancellation')
        finally:
            Context.run = run
        assert path.read_bytes() == before
        print('PASS cancelled, workspace removed, originals intact', flush=True)


def check_image_formats():
    from formabox.pdfworkbench import rgb_image

    assert packaged_broker() == Path(sys.executable).resolve().parents[1] / 'OmnoraOcrSandbox.exe'
    with tempfile.TemporaryDirectory(prefix='workbench-images-') as folder:
        root = Path(folder)
        inputs = []
        for suffix in ('jpg', 'png', 'webp', 'bmp', 'tiff', 'avif', 'ico'):
            path = root / ('插页.' + suffix)
            with Image.new('RGB', (320, 240) if suffix != 'ico' else (32, 32), (26, 50, 155)) as image:
                image.save(path)
            inputs.append(path)
        rows = preview_pages(dict(inputs=list(map(str, inputs)), output=str(root), limit=len(inputs)))
        for path, row in zip(inputs, rows, strict=True):
            with rgb_image(path, (160, 210)) as expected, Image.open(root / row['thumbnail']) as actual:
                assert expected.size == actual.size and expected.tobytes() == actual.tobytes(), path.suffix
        print('PASS JPEG, PNG, WebP, BMP, TIFF, AVIF and ICO pixel comparison', flush=True)


if __name__ == '__main__':
    check()
    check_image_formats()
