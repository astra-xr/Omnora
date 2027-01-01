"""PDF reader search-result subset, PDFium/pypdf tradeoffs and safe publication."""
from contextlib import closing
import pytest
import pypdfium2
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.pdfreader import read_pdf


@pytest.fixture
def match_pages(tmp_path):
    path = tmp_path / '课本.pdf'
    out = tmp_path / 'out'
    out.mkdir()
    w = PdfWriter()
    w.pdf_header = "%PDF-1.7"
    font = w._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
    }))
    for width, height, name in ((300, 400, b'HIT_FIRST'), (112, 234, b'SKIP_THIS_PAGE'),
                                (500, 200, b'HIT_THIRD')):
        page = w.add_blank_page(width, height)
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/Annots'): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b'BT /Annots 12 Tf 10 80 Td (' + name + b') Tj ET')
        page[NameObject('/Contents')] = w._add_object(stream)
    w.pages[2].rotate(90)
    w.pages[2].cropbox.lower_left = (2, 3)
    w.pages[2].cropbox.upper_right = (490, 190)
    w.add_annotation(0, Link(rect=(10, 10, 20, 20), target_page_index=1))
    w.pages[2][NameObject('/UnrelatedPage')] = w.pages[1].indirect_reference
    w.add_outline_item(title='SOURCE_ONLY_OUTLINE', page_number=1)
    w.add_metadata({'/Title': 'SOURCE_ONLY_TITLE'})
    w.add_attachment('source-only.txt', b'SOURCE_ONLY_ATTACHMENT')
    w.write(path)
    return path, out, dict(path=str(path), output=str(out), action='export-match-pages',
                           signature=read_pdf({'path': str(path), 'action': 'open'})['signature'],
                           pages=[0, 2])


def test_subset_rectangles_order_text_and_optional_interaction_removed(match_pages):
    path, out, request = match_pages
    original = path.read_bytes()
    result = read_pdf(request)
    target = out / 'matched-pages.pdf'
    assert result == dict(export=target.name, size=target.stat().st_size, pages=[0, 2],
                          page_count=2, signature=request['signature'])
    assert path.read_bytes() == original and list(out.iterdir()) == [target]
    with target.open('rb') as f:
        exported = PdfReader(f)
        assert len(exported.pages) == 2 and not exported.outline and not exported.attachments
        first, last = exported.pages
        assert (int(first.mediabox.width), int(first.mediabox.height)) == (300, 400)
        assert (int(last.mediabox.width), int(last.mediabox.height), last.rotation) == (500, 200, 90)
        assert tuple(last.cropbox) == (2, 3, 490, 190)
        assert '/Annots' not in first and '/UnrelatedPage' not in last
        assert first.extract_text().strip() == 'HIT_FIRST' and last.extract_text().strip() == 'HIT_THIRD'
        assert exported.metadata.title is None and exported.pdf_header == "%PDF-1.7"
    with pypdfium2.PdfDocument(str(target)) as r:
        with closing(r[0]) as page, closing(page.get_textpage()) as first:
            assert 'HIT_FIRST' in first.get_text_bounded()
    data = target.read_bytes()
    assert b'SKIP_THIS_PAGE' not in data and b'SOURCE_ONLY' not in data


@pytest.mark.parametrize('pages', [None, [], [0, 0], [2, 0], [True], [0.0], ['0'], [-1], [3], list(range(251))])
def test_bad_pages_never_create_output(pages, match_pages):
    path, out, request = match_pages
    content = path.read_bytes()
    with pytest.raises(ValueError):
        read_pdf(dict(request, pages=pages))
    assert list(out.iterdir()) == [] and path.read_bytes() == content


def test_stale_input_and_source_overwrite_rejected(match_pages):
    path, out, request = match_pages
    data = path.read_bytes()
    stale = dict(request, signature='stale version')
    with pytest.raises(ValueError, match='已变化'):
        read_pdf(stale)
    existing = out / 'matched-pages.pdf'
    # Source can actually have the output filename; never replace it.
    existing.write_bytes(data)
    overlap = dict(request, path=str(existing),
                   signature=read_pdf(dict(path=str(existing), action='open'))['signature'])
    with pytest.raises(ValueError, match='不能覆盖'):
        read_pdf(overlap)
    assert list(out.iterdir()) == [existing] and existing.read_bytes() == data and path.read_bytes() == data


def test_revision_change_during_export_cleans_temporary_output(match_pages, monkeypatch):
    from formabox import pdfreader
    path, out, request = match_pages
    target = out / 'matched-pages.pdf'
    target.write_bytes(b'previous copy')
    signature = pdfreader.revision
    checks = []

    def shifted_revision(source):
        checks.append(source)
        if len(checks) == 2:
            path.write_bytes(path.read_bytes() + b'\n% changed in test\n')
        return signature(source)

    monkeypatch.setattr(pdfreader, 'revision', shifted_revision)
    with pytest.raises(ValueError, match='已变化'):
        read_pdf(request)
    assert len(checks) == 2 and list(out.iterdir()) == [target]
    assert target.read_bytes() == b'previous copy'
