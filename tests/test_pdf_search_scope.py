"""Real PDFium tests for search scope and native word-boundary matching."""

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.pdfreader import MAX_HITS, read_pdf


def search_request(path, page_lines):
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
    }))
    for lines in page_lines:
        page = writer.add_blank_page(500, 450)
        if not lines:
            continue
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/F1'): font}),
        })
        content = DecodedStreamObject()
        rows = [b'BT /F1 11 Tf 30 %d Td (%s) Tj ET' % (420 - 14 * row, line)
                for row, line in enumerate(lines)]
        content.set_data(b'\n'.join(rows))
        page[NameObject('/Contents')] = writer._add_object(content)
    writer.write(path)
    return dict(path=str(path), action='search', signature=read_pdf(dict(path=str(path), action='open'))['signature'])


@pytest.fixture
def request_for_cat(tmp_path):
    return dict(search_request(tmp_path / '多页阅读.pdf', [
        [b'dog Cat catalog'], [], [b'Cat cat CAT category scatter'], [b'tail cat category cat'],
    ]), query=' cat ')


def pages(response, expected_range, limited=False):
    assert (response['start_page'], response['end_page']) == expected_range
    assert response['limited'] is limited
    for hit in response['matches']:
        assert expected_range[0] <= hit['page'] <= expected_range[1]
        assert hit['boxes']
        for x0, y0, x1, y1 in hit['boxes']:
            assert 0 <= x0 < x1 <= 10000 and 0 <= y0 < y1 <= 10000
    return [hit['page'] for hit in response['matches']]


def test_search_default_compatible_inclusive_range_and_no_hits(request_for_cat):
    overall = read_pdf(request_for_cat)
    assert overall['signature'] == request_for_cat['signature']
    assert pages(overall, (0, 3)) == [0, 0, 2, 2, 2, 2, 2, 3, 3, 3]
    assert pages(read_pdf(dict(request_for_cat, start_page=1, end_page=2)), (1, 2)) == [2] * 5
    assert pages(read_pdf(dict(request_for_cat, start_page=0, end_page=0)), (0, 0)) == [0, 0]
    assert pages(read_pdf(dict(request_for_cat, start_page=1, end_page=1)), (1, 1)) == []
    assert pages(read_pdf(dict(request_for_cat, query='not present', start_page=2, end_page=3)), (2, 3)) == []


def test_search_native_whole_word_and_case_flags_combined(request_for_cat):
    assert pages(read_pdf(dict(request_for_cat, whole_word=True)), (0, 3)) == [0, 2, 2, 2, 3, 3]
    scoped = dict(request_for_cat, start_page=2, end_page=2)
    assert pages(read_pdf(dict(scoped, match_case=True)), (2, 2)) == [2, 2, 2]
    assert pages(read_pdf(dict(scoped, match_case=True, whole_word=True)), (2, 2)) == [2]
    assert pages(read_pdf(dict(scoped, match_case=False, whole_word=False)), (2, 2)) == [2] * 5


@pytest.mark.parametrize(('fields', 'error'), [
    (dict(start_page=0), '同时提供'),
    (dict(end_page=3), '同时提供'),
    (dict(start_page=None, end_page=None), '页码超出'),
    (dict(start_page=0, end_page=None), '页码超出'),
    (dict(start_page=-1, end_page=1), '页码超出'),
    (dict(start_page=0, end_page=4), '页码超出'),
    (dict(start_page='0', end_page=1), '页码超出'),
    (dict(start_page=0.0, end_page=1), '页码超出'),
    (dict(start_page=False, end_page=1), '页码超出'),
    (dict(start_page=0, end_page=True), '页码超出'),
    (dict(start_page=3, end_page=1), '起始页不能'),
    (dict(whole_word=None), '布尔值'),
    (dict(whole_word=1), '布尔值'),
])
def test_search_rejects_invalid_range_or_whole_word(request_for_cat, fields, error):
    with pytest.raises(ValueError, match=error):
        read_pdf(dict(request_for_cat, **fields))


def test_search_hit_cap_is_scoped_and_precise(tmp_path):
    assert MAX_HITS == 250
    line = b' '.join([b'hit'] * 25)
    request = dict(search_request(tmp_path / '命中上限.pdf', [
        [b'hit'], [line] * 10, [b'hit'],
    ]), query='hit')
    assert pages(read_pdf(dict(request, start_page=1, end_page=1)), (1, 1)) == [1] * MAX_HITS
    over = read_pdf(dict(request, start_page=1, end_page=2))
    assert pages(over, (1, 2), limited=True) == [1] * MAX_HITS
    assert pages(read_pdf(dict(request, start_page=2, end_page=2)), (2, 2)) == [2]
    assert pages(read_pdf(request), (0, 2), limited=True) == [0, *([1] * (MAX_HITS - 1))]


def test_search_still_rejects_a_stale_document(request_for_cat):
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        read_pdf(dict(request_for_cat, start_page=0, end_page=1, signature='stale'))
