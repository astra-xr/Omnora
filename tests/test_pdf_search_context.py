"""PDFium search context is a bounded convenience; it cannot discard hits."""
import pytest
import pypdfium2
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.pdfreader import read_pdf, search_snippet


@pytest.fixture
def context_request(tmp_path):
    path = tmp_path / 'search-context.pdf'
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
    }))
    for lines in (['left context   NEEDLE   right context'],
                  ['outside ' + 'a' * 200 + ' before', 'NEEDLE after ' + 'b' * 200 + ' outside']):
        page = writer.add_blank_page(3600, 400)
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/F1'): font}),
        })
        contents = DecodedStreamObject()
        contents.set_data('\n'.join('BT /F1 10 Tf 30 %d Td (%s) Tj ET' % (350 - 30*i, line)
                                    for i, line in enumerate(lines)).encode())
        page[NameObject('/Contents')] = writer._add_object(contents)
    writer.write(path)
    signature = read_pdf(dict(action='open', path=str(path)))['signature']
    return dict(action='search', path=str(path), signature=signature, whole_word=True, query='NEEDLE')


def test_actual_context_bounds_wrapping_and_scope(context_request):
    result = read_pdf(context_request)
    first, second = result['matches']
    assert first['page'] == 0 and first['boxes']
    assert first['snippet'] == 'left context NEEDLE right context'
    assert second['page'] == 1 and second['boxes']
    assert 'before NEEDLE after' in second['snippet']
    assert len(second['snippet']) <= 120 and second['snippet'][0] == second['snippet'][-1] == '…'
    assert '\n' not in second['snippet'] and 'outside' not in second['snippet']
    assert read_pdf(dict(context_request, start_page=1, end_page=1))['matches'] == [second]


def test_real_hit_geometry_survives_context_reader_failure(context_request, monkeypatch):
    expected = read_pdf(context_request)

    def fail(*_args, **_kwargs):
        raise pypdfium2.PdfiumError('test extraction failure')

    monkeypatch.setattr(pypdfium2.PdfTextPage, 'get_text_range', fail)
    result = read_pdf(context_request)
    assert result == dict(expected, matches=[dict(match, snippet='') for match in expected['matches']])


def test_controls_and_invalid_engine_offsets_are_safe():
    class Range:
        def get_text_range(self, *_args, **_kwargs):
            return '  a\x00\r\n 中\u202e😀 \ud800tail '

    assert search_snippet(Range(), 10, 2, 3) == 'a 中😀 �tail'
    for start, count in [(-1, 1), (9, 2), (True, 1), (0, 0)]:
        assert search_snippet(None, 10, start, count) == ''
