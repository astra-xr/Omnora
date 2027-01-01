import json
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, RectangleObject

from formabox import pdf_study_editions  # noqa: F401; independent of tool registry loading
from formabox.core import execute


def fixture(path, outline=None):
    pdf = PdfWriter()
    sizes = [(595, 842), (595, 842), (842, 595), (612, 792), (612, 792)]
    for i, (w, h) in enumerate(sizes):
        page = pdf.add_blank_page(w, h)
        if i != 1:
            stream = DecodedStreamObject()
            stream.set_data(b'0 0 10 10 re f')  # visible painted square, no text
            page[NameObject('/Contents')] = pdf._add_object(stream)
        if i == 2:
            page.cropbox = RectangleObject((2, 3, 800, 580))
            page.rotate(90)
    if outline == 'unordered':
        pdf.add_outline_item(title='Later', page_number=3)
        pdf.add_outline_item(title='Earlier', page_number=1)
    elif outline:
        first = pdf.add_outline_item(title='First', page_number=1)
        pdf.add_outline_item(title='Sub A', page_number=1, parent=first)
        pdf.add_outline_item(title='Sub B', page_number=2, parent=first)
        second = pdf.add_outline_item(title='Second', page_number=3)
        pdf.add_outline_item(title='Same destination', page_number=3)
        pdf.add_outline_item(title='Sub C', page_number=4, parent=second)
    pdf.write(path)
    return path


def invoke(tool, source, output, **params):
    return [Path(file) for file in execute({'tool': tool, 'inputs': [str(source)],
            'output': str(output), 'params': params}, lambda *_a, **_kw: None)['files']]


def test_explicit_editions_keep_original_media_crop_and_rotation(tmp_path):
    source = fixture(tmp_path / 'review.pdf')
    before = source.read_bytes()
    practice, answers = invoke('pdf.study_editions', source, tmp_path / 'out', answer_pages='5,3')
    assert len(PdfReader(practice).pages) == 3
    a, b = PdfReader(answers).pages
    assert (a.mediabox.width, a.mediabox.height, a.rotation) == (842, 595, 90)
    assert tuple(a.cropbox) == (2, 3, 800, 580)
    assert (b.mediabox.width, b.mediabox.height) == (612, 792)
    assert source.read_bytes() == before


@pytest.mark.parametrize('invalid', ['', '2,2', '1-5', '6'])
def test_invalid_answer_mapping_has_no_pdf_outputs(tmp_path, invalid):
    source = fixture(tmp_path / 'review.pdf')
    before = source.read_bytes()
    with pytest.raises(ValueError):
        invoke('pdf.study_editions', source, tmp_path / 'out', answer_pages=invalid)
    assert not list((tmp_path / 'out').rglob('*.pdf'))
    assert source.read_bytes() == before


def test_structural_suggestions_preview_then_explicit_groups(tmp_path):
    source = fixture(tmp_path / 'review.pdf')
    before = source.read_bytes()
    artifact, = invoke('pdf.study_split_suggest', source, tmp_path / 'out')
    data = json.loads(artifact.read_bytes())
    assert data['mode'] == 'preview_only'
    assert data['boundaries'] == [
        {'start_page': 3, 'reasons': ['after_structurally_blank_page'], 'paper_pt': [595.0, 842.0]},
        {'start_page': 4, 'reasons': ['paper_size_change'], 'paper_pt': [612.0, 792.0]},
    ]
    assert data['confirmed_groups'] == '1-2|3|4-5'
    assert not list((tmp_path / 'out').rglob('*.pdf'))
    copies = invoke('pdf.split_groups', source, tmp_path / 'confirmed', groups=data['confirmed_groups'])
    assert [len(PdfReader(file).pages) for file in copies] == [2, 1, 2]
    assert source.read_bytes() == before


@pytest.mark.parametrize('depth,expected,title_lists', [
    (1, '1|2-3|4-5', [['First'], ['Second', 'Same destination']]),
    (2, '1|2|3-4|5', [['Sub A'], ['Sub B'], ['Sub C']]),
])
def test_outline_depth_unique_ordered_ranges_preview_only(tmp_path, depth, expected, title_lists):
    source = fixture(tmp_path / 'book.pdf', outline='normal')
    artifact, = invoke('pdf.study_outline_suggest', source, tmp_path / 'out', depth=depth)
    data = json.loads(artifact.read_bytes())
    assert data['confirmed_groups'] == expected
    assert [b['titles'] for b in data['boundaries']] == title_lists
    assert not list((tmp_path / 'out').rglob('*.pdf'))


def test_unordered_or_missing_outline_fails_without_outputs(tmp_path):
    source = fixture(tmp_path / 'book.pdf', outline='unordered')
    for depth in (1, 2):
        with pytest.raises(ValueError):
            invoke('pdf.study_outline_suggest', source, tmp_path / 'out', depth=depth)
    assert not list((tmp_path / 'out').rglob('*.json'))
