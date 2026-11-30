import json
import os
from pathlib import Path
from shutil import which

from PIL import Image, ImageDraw
from openpyxl import Workbook
from pypdf import PdfReader, PdfWriter
import pytest

from formabox.core import execute
from formabox.image_models import FSRCNN_NAME
from formabox.studio_preview import preview_tool
from formabox.studio_speech import model_directory
from smoke_tools import text_pdf


def run(root, tool, paths, **params):
    result = execute({'tool': tool, 'inputs': [str(path) for path in paths], 'params': params,
                      'output': str(root / 'out')}, lambda *args, **kwargs: None)
    return [Path(path) for path in result['files']]


def preview(root, tool, paths, **options):
    target = root / 'preview'
    target.mkdir(exist_ok=True)
    return preview_tool(dict(options, tool=tool, inputs=[str(path) for path in paths], output=str(target)))


def test_fulltext_reopens_original_page_and_marks_changed_input(tmp_path):
    pdf = tmp_path / 'article.pdf'
    plain = tmp_path / 'notes.txt'
    plain.write_text('流水线转发，数据冒险', encoding='utf-8')
    text_pdf(pdf, 'Pipeline hazards happen')
    index, _ = run(tmp_path, 'file.index', [pdf, plain])
    data = preview(tmp_path, 'file.index_search', [index], params={'scope': 'content', 'query': 'pipeline'})
    row, = data['rows']
    assert row['page'] == 1 and 'Pipeline' in row['excerpt']
    assert Path(row['openPath']) == pdf
    plain.write_text('changed size', encoding='utf-8')
    data = preview(tmp_path, 'file.index_search', [index], params={'scope': 'content', 'query': '流水线'})
    assert data['rows'][0]['openPath'] == ''


def test_organization_plan_and_reversible_copy(tmp_path):
    source = tmp_path / '原件.txt'
    source.write_bytes(b'original')
    plan = preview(tmp_path, 'file.organize', [source])
    assert plan['rows'][0]['target'] == 'txt/原件.txt'
    result, log = run(tmp_path, 'file.organize', [source], plan=plan['fingerprint'])
    run(tmp_path, 'file.organize_undo', [log], confirm=True)
    assert source.read_bytes() == b'original' and not result.exists()
    run(tmp_path, 'file.organize_undo', [log], confirm=True, action='restore')
    assert (result / 'txt' / source.name).read_bytes() == b'original'
    (result / 'txt' / source.name).write_bytes(b'changed')
    with pytest.raises(ValueError, match='已修改'):
        run(tmp_path, 'file.organize_undo', [log], confirm=True)


def test_workbook_comparison_uses_key_instead_of_row_order(tmp_path):
    sources = []
    for name, rows in [('before', [(1, 'As before'), (2, 'Old'), (3, 'Removed')]),
                       ('after', [(2, 'New'), (1, 'As before'), (4, 'Added')])]:
        workbook = Workbook()
        workbook.active.append(['ID', 'Description'])
        for row in rows:
            workbook.active.append(row)
        source = tmp_path / f'{name}.xlsx'
        workbook.save(source)
        sources.append(source)
    report, = run(tmp_path, 'file.compare_versions', sources, key='ID')
    rows = json.loads(report.read_text(encoding='utf-8'))['rows']
    assert [row['status'] for row in rows] == ['修改', '删除', '新增']
    assert rows[0]['name'] == '2 · Description' and rows[0]['after'] == 'New'


def test_scan_rotation_preview_and_export(tmp_path):
    source = tmp_path / 'scan.png'
    Image.new('RGB', (120, 240), 'white').save(source)
    params = {'rotations': '{"1":90}', 'ocr': False}
    data = preview(tmp_path, 'pdf.clean_scan', [source], purpose='scan_page', page=1, params=params)
    assert data['replacePage'] == 1
    row, = data['rows']
    with Image.open(tmp_path / 'preview' / row['thumbnail']) as result:
        assert result.size == (240, 120)
    output, = run(tmp_path, 'pdf.clean_scan', [source], **params)
    page, = PdfReader(output).pages
    assert page.mediabox.width > page.mediabox.height


def test_visual_word_reopens_in_libreoffice(tmp_path):
    if not (os.environ.get('FORMABOX_SOFFICE') or which('soffice')):
        pytest.skip('requires LibreOffice')
    source = tmp_path / '混合页面.pdf'
    sizes = [(144, 216), (288, 144), (144, 216)]
    writer = PdfWriter()
    for width, height in sizes:
        writer.add_blank_page(width, height)
    writer.write(source)
    document, = run(tmp_path, 'pdf.visual_docx', [source])
    reopened, = run(tmp_path, 'doc.pdf', [document])
    pages = PdfReader(reopened).pages
    assert [(float(page.mediabox.width), float(page.mediabox.height)) for page in pages] == sizes
    assert all(page.images for page in pages)


def test_fsrcnn_loads_pinned_protobuf_and_upscales(tmp_path):
    if not (model_directory() / FSRCNN_NAME).is_file():
        pytest.skip('requires the pinned FSRCNN model')
    source = tmp_path / '超分样本.png'
    image = Image.new('RGB', (64, 48), 'white')
    ImageDraw.Draw(image).ellipse((8, 4, 44, 40), fill='teal')
    image.save(source)
    output, = run(tmp_path, 'image.super_resolution', [source])
    with Image.open(output) as result:
        assert result.size == (128, 96)
        low, high = result.getextrema()[0]
        assert low < 25 and high > 230
