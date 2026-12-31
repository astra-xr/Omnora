import errno
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest
from pypdf import PdfWriter

from formabox import office_sandbox, pdf_raster, pdf_sandbox
from formabox.core import Cancelled, Context, EngineFailed, MissingDependency, execute
from formabox.preflight_media import Rejected, inspect_document


@pytest.fixture
def packaged(tmp_path, monkeypatch):
    source = tmp_path / '用户原件.pdf'
    source.write_bytes(b'private')
    monkeypatch.setattr(pdf_sandbox, 'packaged_broker', lambda: tmp_path / 'broker.exe')
    monkeypatch.setattr(pdf_sandbox, 'copy_runtime', lambda *a, **kw: None)
    return source


def export(source, pages=''):
    request = dict(tool='pdf.render', inputs=[str(source)], params=dict(pages=pages),
                   output=str(source.parent / 'results'))
    return execute(request, lambda *a, **kw: None)


def test_missing_parser_no_local_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(office_sandbox, '__file__', str(tmp_path / 'worker/formabox/office_sandbox.py'))
    (tmp_path / 'omnora-cli.exe').touch()
    source = tmp_path / 'empty.pdf'
    source.touch()
    with pytest.raises(MissingDependency):
        inspect_document('pdf.render', source, {})
    with pytest.raises(MissingDependency):
        export(source)


def test_preflight_uses_only_isolated_count(packaged, monkeypatch):
    def run(ctx, args, cwd, stdout_file, **kw):
        assert args[-2:] == ['raster', '.pdf'] and args[1] == '--parser'
        assert str(packaged) not in str(args)
        assert (cwd / 'document.pdf').read_bytes() == b'private'
        assert json.loads((cwd / 'request.json').read_text()) == [None, '', 0]
        stdout_file.write(b'[2, []]')
        return 'unrelated diagnostics'
    monkeypatch.setattr(Context, 'run', run)
    inspect_document('pdf.render', packaged, dict(pages='2,1'))
    with pytest.raises(Rejected) as exc:
        inspect_document('pdf.render', packaged, dict(pages='3'))
    assert exc.value.code == 'page_out_of_range' and exc.value.field == 'pages'


@pytest.mark.parametrize('reply, pixels', [
    (b'bad', b''), (b' ' * 8193, b''), (b'[true, []]', b''), (b'[1, []]', b''),
    (b'[1, [[1,1,1]]]', b'abc'), (b'[1, [[0,true,1]]]', b'abc'),
    (b'[1, [[0,0,3]]]', b''), (b'[1, [[0,80000001,1]]]', b''),
    (b'[1, [[0,1,1]]]', b'ab'), (b'[1, [[0,1,1]]]', b'abcd'),
    (b'[1, [[0,1,1],[0,1,1]]]', b'abcdef'),
])
def test_rejects_invalid_or_wrong_page_reply(packaged, monkeypatch, reply, pixels):
    roots = []
    def run(ctx, args, cwd, stdout_file, **kw):
        roots.append(cwd)
        (cwd / 'out/pages.rgb').write_bytes(pixels)
        stdout_file.write(reply)
    monkeypatch.setattr(Context, 'run', run)
    with pytest.raises(EngineFailed):
        export(packaged)
    assert roots and not roots[0].exists() and not list(packaged.parent.rglob('*.png'))


@pytest.mark.parametrize('failure', ['changed', 'cancel', 'space', 'crash'])
def test_rollback_after_first_batch(packaged, monkeypatch, failure):
    offsets = []
    def run(ctx, args, cwd, stdout_file, **kw):
        offset = json.loads((cwd / 'request.json').read_text())[-1]
        offsets.append(offset)
        if not offset:
            (cwd / 'out/pages.rgb').write_bytes(b'abc')
            stdout_file.write(b'[2, [[0,1,1]]]')
            return
        assert list(packaged.parent.rglob('*.png'))
        if failure == 'cancel':
            raise Cancelled()
        if failure == 'crash':
            raise EngineFailed('private')
        stdout_file.write(b'"space"' if failure == 'space' else b'[3, [[1,1,1]]]')
    monkeypatch.setattr(Context, 'run', run)
    with pytest.raises({'cancel': Cancelled, 'space': OSError}.get(failure, EngineFailed)) as exc:
        export(packaged)
    if failure == 'space':
        assert exc.value.errno == errno.ENOSPC
    assert 'private' not in str(exc.value)
    assert offsets == [0, 1] and packaged.read_bytes() == b'private'
    assert not list(packaged.parent.rglob('*.png'))


def test_low_temp_space(packaged, monkeypatch):
    monkeypatch.setattr(pdf_sandbox.shutil, 'disk_usage', lambda _: SimpleNamespace(free=1))
    with pytest.raises(OSError) as exc:
        export(packaged)
    assert exc.value.errno == errno.ENOSPC


def test_real_raster_batch_budget(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pdf_raster, 'MAX_BATCH', 3 * 11 * 9)
    source = Path('document.pdf')
    writer = PdfWriter()
    writer.add_blank_page(11, 9)
    writer.add_blank_page(9, 10)
    writer.write(source)
    Path('out').mkdir()
    for offset, expected in enumerate([[1, 9, 10], [0, 11, 9], [1, 9, 10]]):
        Path('request.json').write_text(json.dumps([72, '2,1,2', offset]))
        assert pdf_raster.staged_render(source) == [2, [expected]]
        raw = Path('out/pages.rgb')
        assert raw.read_bytes() == b'\xff' * (expected[1] * expected[2] * 3)
        raw.unlink()


def test_rounded_pixel_limit_and_offset():
    page = SimpleNamespace(get_size=lambda: (8000.001, 9999.1))
    with pytest.raises(pdf_raster.OversizedPage):
        pdf_raster.dimensions(page, 1)
    assert list(pdf_raster.selected_pages('1-99999999,2,4-5', 99999999, 99999998)) == [99999998, 1, 3, 4]


def test_repeat_budget_checked_before_expansion(packaged, monkeypatch):
    assert pdf_raster.export_count('1-5000,1-5000', 5000) == 10000
    with pytest.raises(ValueError, match='10000'):
        pdf_raster.export_count('', 2**31 - 1)
    monkeypatch.setattr(pdf_sandbox, 'isolated_count', lambda *_: 5000)
    with pytest.raises(Rejected, match='10000') as error:
        inspect_document('pdf.render', packaged, dict(pages='1-5000,1-5000,1'))
    assert error.value.field == 'pages'


def test_source_render_names_and_order(tmp_path):
    source = tmp_path / '中文.pdf'
    writer = PdfWriter()
    writer.add_blank_page(27, 18)
    writer.add_blank_page(16, 11)
    writer.write(source)
    result = export(source, '2,1,2')
    for order, (path, size) in enumerate(zip(result['files'], [(32,22), (54,36), (32,22)], strict=True), 1):
        assert Path(path).name == f'0001-中文-{order:04d}.png'
        with Image.open(path) as image:
            assert image.size == size
