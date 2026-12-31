"""Run with the Windows package's Python and the real AppContainer broker."""
from contextlib import closing
from pathlib import Path
import sys
import tempfile

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
import pypdfium2 as pdfium

from formabox.core import Cancelled, Context, display_path, execute, extended_path
from formabox.pdf_sandbox import packaged_broker
from formabox.preflight_media import Rejected, inspect_document
from formabox.tool_preflight import inspect_request


def fixture(path, encrypted=False, oversized=False):
    writer = PdfWriter()
    page = writer.add_blank_page(20000 if oversized else 39, 20000 if oversized else 52)
    content = DecodedStreamObject()
    content.set_data(b'1 0 0 rg 0 0 22 30 re f')
    page[NameObject('/Contents')] = writer._add_object(content)
    writer.add_blank_page(44, 19).rotate(90)
    if encrypted:
        writer.encrypt('fixture-only')
    writer.write(path)


def check():
    assert packaged_broker() == Path(sys.executable).resolve().parents[1] / 'OmnoraOcrSandbox.exe'
    with tempfile.TemporaryDirectory(prefix='omnora-pdf-qa-') as folder:
        root = Path(folder)
        src = root / '中文 原件.pdf'
        fixture(src)
        original = src.read_bytes()
        def export(path, pages=''):
            return execute(dict(tool='pdf.render', inputs=[str(path)], params=dict(pages=pages, dpi=72),
                                output=str(root / 'results')), lambda *a, **kw: None)
        for case, code in [('damaged', 'invalid_pdf'), ('locked', 'pdf_encrypted'), ('range', 'page_out_of_range')]:
            path = root / (case + '.pdf')
            if case == 'damaged':
                path.write_bytes(b'%PDF-1.7\n%%EOF')
            else:
                fixture(path, encrypted=case == 'locked')
            try:
                inspect_document('pdf.render', path, dict(pages='3'))
            except Rejected as exc:
                assert exc.code == code, (case, exc.code)
            else:
                raise AssertionError(case)
            print('PASS', case, flush=True)
        large = root / 'large.pdf'
        fixture(large, oversized=True)
        try:
            export(large, '2,1')
        except ValueError as exc:
            assert '像素' in str(exc)
        else:
            raise AssertionError('oversized page accepted')
        assert not list(root.rglob('*.png'))
        print('PASS oversized, no partial delivery', flush=True)
        launched = []
        original_run = Context.run
        def cancel_after_launch(ctx, args, **kwargs):
            assert args[1] == '--parser' and args[-2:] == ['raster', '.pdf']
            launched.append(kwargs['cwd'])
            kwargs['poll'] = lambda: setattr(ctx, 'cancel', src)
            return original_run(ctx, args, **kwargs)
        Context.run = cancel_after_launch
        try:
            export(src)
        except Cancelled:
            assert launched and not launched[0].exists() and not list(root.rglob('*.png'))
        else:
            raise AssertionError('cancellation ignored')
        finally:
            Context.run = original_run
        print('PASS cancelled and cleaned', flush=True)
        selection = [1, 0] * 32 + [0]
        result = export(src, ','.join(str(i + 1) for i in selection))
        assert len(result['files']) == len(selection)
        with closing(pdfium.PdfDocument(str(src))) as doc:
            for index, name in zip(selection, result['files']):
                with closing(doc[index]) as page, closing(page.render(scale=1)) as bmp:
                    with bmp.to_pil() as expected, Image.open(name) as actual:
                        assert actual.format == 'PNG' and actual.size == expected.size
                        assert actual.tobytes() == expected.tobytes()
                        if index == 0:
                            assert actual.getpixel((4, 40)) == (255, 0, 0)
        assert src.read_bytes() == original
        print('PASS 65 images across two batches, exact RGB, rotation, order, original unchanged')


def check_long_path():
    assert packaged_broker() == Path(sys.executable).resolve().parents[1] / 'OmnoraOcrSandbox.exe'
    temp = extended_path(Path(tempfile.gettempdir()).resolve())
    with tempfile.TemporaryDirectory(prefix='pdf-long-', dir=temp) as folder:
        root = Path(folder)
        parent = root.joinpath(*(f'中文长目录{i}' + '_x' * 15 for i in range(8)))
        parent.mkdir(parents=True)
        src = parent / '原件一.pdf'
        fixture(src)
        original = src.read_bytes()
        bad = root / '原件二.pdf'
        bad.write_bytes(b'%PDF-1.7\n%%EOF')
        plain = str(display_path(src))
        assert len(plain) > 260
        output = str(display_path(root / 'results'))
        step = dict(tool='pdf.render', params=dict(pages='1', dpi=72))
        info = inspect_request(dict(steps=[step], inputs=[plain], output=output))
        assert 'error' not in info and info['deferred'] == 0
        result = execute(dict(**step, inputs=[str(display_path(bad)), plain], independent_batch=True,
                              output=output), lambda *a, **kw: None)
        batch = result['batch']
        assert batch['failed'] == batch['succeeded'] == 1 and batch['failures'][0]['index'] == 0
        filename, = result['files']
        with Image.open(filename) as image:
            assert image.size == (39, 52) and image.getpixel((4, 40)) == (255, 0, 0)
        assert src.read_bytes() == original and bad.read_bytes() == b'%PDF-1.7\n%%EOF'
    assert not root.exists()
    print('PASS long path, mixed batch, originals unchanged and test directory cleaned', len(plain))


if __name__ == '__main__':
    check()
    check_long_path()
