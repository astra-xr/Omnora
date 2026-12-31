"""Exercise the PDF preview protocol with real PDFium and controlled broker replies."""
import json
from pathlib import Path

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, FloatObject, NameObject, RectangleObject
import pytest

from formabox import pdf_print_checks, pdf_raster, pdf_sandbox
from formabox.core import Cancelled, Context, EngineFailed, execute
from formabox.pdfworkbench import preview_pages


@pytest.fixture
def source(tmp_path):
    path = tmp_path / '裁边与装订.pdf'
    writer = PdfWriter()
    writer.pdf_header = '%PDF-1.6'
    for width, height in ((40, 70), (600, 800), (100, 99)):
        page = writer.add_blank_page(width, height)
        stream = DecodedStreamObject()
        stream.set_data(b'0.3 0 0 rg 0 0 23 47 re f')
        page[NameObject('/Contents')] = writer._add_object(stream)
    rotated = writer.pages[1]
    rotated.cropbox = RectangleObject((20, 30, 496, 703.6))
    rotated[NameObject('/UserUnit')] = writer._add_object(FloatObject(1.25))
    rotated.rotate(90)
    writer.write(path)
    return path


@pytest.fixture
def broker(tmp_path, monkeypatch):
    requests = []
    monkeypatch.setattr(pdf_sandbox, 'packaged_broker', lambda: tmp_path / 'broker.exe')
    monkeypatch.setattr(pdf_sandbox, 'copy_runtime', lambda *a, **kw: None)
    def run(ctx, args, cwd, stdout_file, **kwargs):
        assert args[1] == '--parser' and args[-2:] in (['raster', '.pdf'], ['thumbnail', '.image'])
        assert '裁边' not in str(args)
        requests.append((cwd, json.loads((cwd / 'request.json').read_text())))
        with monkeypatch.context() as patch:
            patch.chdir(cwd)
            if args[-1] == '.image':
                from formabox.image_thumbnail import staged_thumbnail
                result = staged_thumbnail()
            else:
                result = pdf_raster.staged_render(Path('document.pdf'))
        stdout_file.write(json.dumps(result).encode('ascii'))
    monkeypatch.setattr(Context, 'run', run)
    return requests


def preview(root, paths, limit=300):
    root.mkdir(exist_ok=True)
    return preview_pages(dict(inputs=list(map(str, paths)), output=str(root), limit=limit))


def report(root, src, tool, pages=''):
    result = execute(dict(tool=tool, inputs=[str(src)], output=str(root), params=dict(pages=pages)),
                     lambda *a, **kw: None)
    return json.loads(Path(result['files'][0]).read_bytes())['pages']


def test_thumbnail_order_and_remainder(tmp_path, source, broker, monkeypatch):
    monkeypatch.setattr(pdf_raster, 'MAX_PAGES', 2)
    image = tmp_path / '首页.png'
    Image.new('RGB', (40, 20), 'red').save(image)
    rows = preview(tmp_path / 'view', [image, source], limit=4)
    assert [(r['source'], r['page']) for r in rows] == [(0,0), (1,0), (1,1), (1,2)]
    assert [request for _, request in broker] == [['image', '', 0], [{'thumbnails': 3}, '', 0], [{'thumbnails': 3}, '', 2]]
    assert not broker[0][0].exists()
    with Image.open(tmp_path / 'view/0002.png') as thumbnail:
        assert 159 <= thumbnail.width <= 161 and thumbnail.height == 114


def test_preview_does_not_overwrite_existing_file(tmp_path, source, broker):
    view = tmp_path / 'view'
    view.mkdir()
    original = view / '0001.png'
    original.write_bytes(b'keep')
    with pytest.raises(FileExistsError):
        preview(view, [source])
    assert original.read_bytes() == b'keep' and list(view.iterdir()) == [original]
    assert not broker[0][0].exists()


def test_second_input_over_limit_rolls_back(tmp_path, source, broker):
    view = tmp_path / 'view'
    with pytest.raises(ValueError, match='300'):
        preview(view, [source, source], limit=5)
    assert not list(view.iterdir())
    assert len(broker) == 2 and all(not folder.exists() for folder, _ in broker)


@pytest.mark.parametrize('tool', ['pdf.binding_check', 'pdf.scan_quality'])
def test_print_checks_use_only_broker(tmp_path, source, tool, broker, monkeypatch):
    monkeypatch.setattr(pdf_print_checks, 'reader', lambda *_: pytest.fail('parent opened PDF'))
    monkeypatch.setattr(pdf_raster, 'MAX_PAGES', 2)
    original = source.read_bytes()
    rows = report(tmp_path / 'reports', source, tool, '2,1,3')
    assert [r['page'] for r in rows] == [2, 1, 3]
    assert rows[0]['rotation'] == 90
    if tool == 'pdf.binding_check':
        assert rows[0]['size_pt'] == [842, 595] and rows[0]['edge'] == 'right'
    else:
        assert [rows[0]['width_pt'], rows[0]['height_pt']] == [842, 595]
    assert [request for _, request in broker] == [['print', '2,1,3', 0], ['print', '2,1,3', 2]]
    assert source.read_bytes() == original and not broker[0][0].exists()


@pytest.mark.parametrize('selection', ['1,1', '1-150,1', '1-999999999'])
def test_print_budget_precedes_expansion(selection):
    with pytest.raises(ValueError, match='150'):
        pdf_raster.selection_count('print', selection, 999999999)


@pytest.mark.parametrize('row', [
    [0, 12, 12, 10, 10, 1, 45], [0, 12, 12, 10, 10, -1, 0],
    [0, 12, 12, 10, 10, float('inf'), 0], [0, 12, 12, 10, 10, True, 0],
    [0, 12, 12, 10, 10, 1, False], [0, 13, 12, 10, 10, 1, 0],
    [0, 12, 12, 10, 10, 1, 0, 'file'], [0, 12, 12],
])
def test_untrusted_paper_geometry(row):
    with pytest.raises(EngineFailed):
        pdf_sandbox._validate_rows([row], [0], 'print', 0)


def test_osd_high_resolution_only_for_first_twenty_positions():
    first = [19, 24, 24, 10, 10, 2, 90]
    second = [20, 12, 12, 10, 10, 1, 0]
    _, info = pdf_sandbox._validate_rows([first, second], [19, 20], 'osd', 19)
    assert info == [(90, 20, 20, (12,12)), (0, 10, 10, (12,12))]
    with pytest.raises(EngineFailed):
        pdf_sandbox._validate_rows([first], [19], 'osd', 20)


def test_thumbnail_size_is_bounded():
    with pytest.raises(EngineFailed):
        pdf_sandbox._validate_rows([[0, 162, 80]], [0], {'thumbnails': 1}, 0)
    with pytest.raises(EngineFailed):
        pdf_sandbox._validate_rows([[0, 161, 80]], [0], 'image', 0)


def test_transparent_insert_and_exif(tmp_path, broker):
    path = tmp_path / '透明.png'
    exif = Image.Exif()
    exif[274] = 6
    with Image.new('RGBA', (120, 80), (0, 0, 0, 0)) as image:
        image.putpixel((0, 0), (255, 0, 0, 255))
        image.save(path, exif=exif)
    preview(tmp_path / 'thumbs', [path])
    with Image.open(tmp_path / 'thumbs/0000.png') as image:
        assert image.size == (80, 120) and image.getpixel((79, 0)) == (255, 0, 0)
        assert image.getpixel((0, 0)) == (255, 255, 255)


@pytest.mark.parametrize('multi', [True, False])
def test_bad_image_insert_rolls_back(tmp_path, broker, multi):
    path = tmp_path / '多页.tif'
    if multi:
        with Image.new('RGB', (20, 10)) as first, Image.new('RGB', (10, 20)) as last:
            first.save(path, save_all=True, append_images=[last])
    else:
        path.write_bytes(b'invalid')
    with pytest.raises(ValueError, match='多帧' if multi else '读取图片'):
        preview(tmp_path / 'thumbs', [path])
    assert not list((tmp_path / 'thumbs').iterdir()) and not broker[0][0].exists()


def test_duplicate_report_never_opens_pdf_in_parent(tmp_path, broker, monkeypatch):
    from formabox import pdf_duplicate_page_report as duplicates
    monkeypatch.setattr(duplicates, 'PdfReader', lambda *_: pytest.fail('parent opened PDF'))
    monkeypatch.setattr(pdf_raster, 'MAX_PAGES', 2)
    path = tmp_path / '空白.pdf'
    writer = PdfWriter()
    for angle in (0, 180, 0):
        writer.add_blank_page(70, 100).rotate(angle)
    writer.write(path)
    out = tmp_path / 'out'
    result = execute(dict(tool='pdf.duplicate_page_report', inputs=[str(path)], output=str(out)),
                     lambda *a, **kw: None)
    raw = Path(result['files'][0]).read_bytes()
    assert json.loads(raw)['groups'] == [{'pages': [1, 3], 'white_thumbnail': True}]
    assert not list(out.rglob('*.png')) and b'digest' not in raw
    assert [request for _, request in broker] == [['duplicate', '', 0], ['duplicate', '', 2]]
    assert not broker[0][0].exists()


def test_duplicate_budget_and_unit():
    assert pdf_raster.selection_count('duplicate', '', 500) == 500
    with pytest.raises(ValueError, match='500'):
        pdf_raster.selection_count('duplicate', '', 501)
    with pytest.raises(EngineFailed):
        pdf_sandbox._validate_rows([[0, 256, 256, 1, 1, 75001, 0]], [0], 'duplicate', 0)


def test_cancel_after_partial_preview(tmp_path, source, broker, monkeypatch):
    monkeypatch.setattr(pdf_raster, 'MAX_PAGES', 1)
    run = Context.run
    def cancel(ctx, *args, **kwargs):
        if broker:
            raise Cancelled()
        return run(ctx, *args, **kwargs)
    monkeypatch.setattr(Context, 'run', cancel)
    view = tmp_path / 'view'
    with pytest.raises(Cancelled):
        preview(view, [source])
    assert not list(view.iterdir()) and not broker[0][0].exists()


@pytest.mark.parametrize('replace', [False, True])
def test_rollback_respects_moved_and_replaced_thumbnail(tmp_path, source, broker, monkeypatch, replace):
    monkeypatch.setattr(pdf_raster, 'MAX_PAGES', 2)
    view = tmp_path / 'view'
    first = view / '0000.png'
    moved = tmp_path / '移出的预览.png'
    run = Context.run

    def cancel(ctx, *args, **kwargs):
        if not broker:
            return run(ctx, *args, **kwargs)
        assert (view / '0001.png').is_file()
        first.rename(moved)
        if replace:
            first.write_bytes(b'new file')
        raise Cancelled()

    monkeypatch.setattr(Context, 'run', cancel)
    with pytest.raises(Cancelled):
        preview(view, [source])
    assert moved.is_file() and not broker[0][0].exists()
    assert list(view.iterdir()) == ([first] if replace else [])
    if replace:
        assert first.read_bytes() == b'new file'
