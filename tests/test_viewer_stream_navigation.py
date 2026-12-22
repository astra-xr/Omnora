"""Directional raw-view search, checked against full decoded text and physical bytes."""
from bisect import bisect_right
import codecs
from io import BytesIO
from itertools import accumulate

import pytest

from formabox import viewer_stream as reader
from formabox.viewer_encoding import TextEncoding, TextEncodingError


@pytest.mark.parametrize('codec,bom,accent', [
    ('utf-8', b'', '🎁'), ('utf-8', codecs.BOM_UTF8, '🎁'),
    ('utf-16-le', codecs.BOM_UTF16_LE, '🎁'), ('utf-16-be', codecs.BOM_UTF16_BE, '🎁'),
    ('windows-1252', b'', 'é'), ('gb18030', b'', '🎁'), ('big5', b'', '書'),
])
def test_directional_search_against_full_text_for_every_byte(monkeypatch, codec, bom, accent):
    # Small grids put the query, multi-byte text, CRLF, and a CR immediately
    # followed by an incomplete multibyte character on many actual page edges.
    step = 32
    monkeypatch.setattr(reader, 'TEXT_PAGE', step)
    width = len('x'.encode(codec))
    pad = (step - len(bom) - 4) // width
    body = ('x' * pad + '\r' + accent + 'ABABA\r\n' + accent + 'ABAxx') * 2 + 'ABABA'
    raw = bom + body.encode(codec)
    enc = TextEncoding(codec, codec, len(bom))
    coordinates = list(accumulate((len(c.encode(codec)) for c in body), initial=len(bom)))
    # Page ownership oracle: fit whole characters to each nominal byte edge,
    # then defer an otherwise-final CR just as the public page contract specifies.
    pages = []
    first = 0
    for grid in range(0, len(raw), step):
        stop = min(len(raw), grid + step)
        end = bisect_right(coordinates, stop) - 1
        if stop < len(raw) and end > first and body[end - 1] == '\r':
            end -= 1
        pages.append((grid, first, end))
        first = end
    assert first == len(body)
    for query in ('ABA', accent, accent + 'ABA', 'xxABABA', 'x' * pad, 'missing'):
        hits = [i for i in range(len(body)) if body.startswith(query, i)]
        for cursor in range(len(raw) + 1):
            for direction in (1, -1):
                page = reader._search(BytesIO(raw), len(raw), enc, query, cursor, direction)
                if not hits:
                    assert page is None
                    continue
                if direction > 0:
                    i = next((i for i in hits if coordinates[i] >= cursor), hits[0])
                else:
                    i = next((i for i in reversed(hits) if coordinates[i] < cursor), hits[-1])
                grid, first, end = next(item for item in pages if item[1] <= i < item[2])
                visible_end = max(end, i + len(query))
                assert (page.grid, page.start, page.end) == (grid, coordinates[first], coordinates[visible_end])
                assert page.text == raw[page.start:page.end].decode(codec) == body[first:visible_end]
                expected_qt = len(body[first:i].replace('\r\n', '\n').encode('utf-16-le')) // 2
                assert (page.hit_offset, page.hit) == (coordinates[i], expected_qt)


@pytest.mark.parametrize('codec,bom', [
    ('utf-8', b''), ('utf-16-le', codecs.BOM_UTF16_LE), ('utf-16-be', codecs.BOM_UTF16_BE),
    ('windows-1252', b''),
])
def test_near_tail_navigation_reads_header_and_nearby_pages_only(tmp_path, monkeypatch, codec, bom):
    page = reader.TEXT_PAGE
    width = len('x'.encode(codec))
    end = 64 * page
    body = 'x' * ((end - len(bom)) // width) + 'ABABA'
    path = tmp_path / 'large.log'
    path.write_bytes(bom + body.encode(codec))
    rev = reader.read_stream(path, encoding=codec)['stream']['revision']
    original = reader._read
    requests = []

    def measured(source, start, stop):
        requests.append((start, stop))
        return original(source, start, stop)

    monkeypatch.setattr(reader, '_read', measured)
    for offset, direction, expected in ((end + 1, 1, end + 2 * width),
                                        (end + 2 * width, -1, end)):
        requests.clear()
        result = reader.read_stream(path, encoding=codec, query='ABA', revision=rev,
                                    offset=offset, direction=direction)['stream']
        assert result['hitOffset'] == expected
        assert all(start == 0 or start >= end - 8 for start, _ in requests)
        assert sum(stop - start for start, stop in requests) < 2 * page


@pytest.mark.parametrize('codec,bom,corruption', [
    ('utf-8', b'', b'\xff'), ('utf-16-le', codecs.BOM_UTF16_LE, b'\x00\xdc'),
    ('utf-16-be', codecs.BOM_UTF16_BE, b'\xdc\x00'), ('windows-1252', b'', b'\x00')
])
def test_hit_is_local_but_a_miss_must_validate_every_page(tmp_path, codec, bom, corruption):
    step = reader.TEXT_PAGE
    width = len('x'.encode(codec))
    data = bytearray(bom + ('x' * (5 * step // width) + 'MATCH').encode(codec))
    data[step + 64:step + 64 + len(corruption)] = corruption
    path = tmp_path / 'report.log'
    path.write_bytes(data)
    rev = reader.read_stream(path, encoding=codec)['stream']['revision']
    for direction in (1, -1):
        at = len(data) - (5 * width if direction > 0 else 0)
        opts = dict(encoding=codec, revision=rev, offset=at, direction=direction)
        assert reader.read_stream(path, query='MATCH', **opts)['stream']['hitOffset'] == len(data) - 5 * width
        with pytest.raises(TextEncodingError):
            reader.read_stream(path, query='absent', **opts)


@pytest.mark.parametrize('codec,char', [('big5', '書'), ('gb18030', '🎁')])
def test_ambiguous_legacy_text_can_be_searched_without_random_resynchronization(tmp_path, monkeypatch, codec, char):
    step = reader.TEXT_PAGE
    # A random jump would give up on this separator-free, ambiguous region.
    monkeypatch.setattr(reader, '_LEGACY_LOOKBACK', step)
    lead = char * (3 * step // len(char.encode(codec)))
    data = (lead + 'ABABA').encode(codec)
    path = tmp_path / 'legacy.log'
    path.write_bytes(data)
    rev = reader.read_stream(path, encoding=codec)['stream']['revision']
    for cursor, direction, expected in ((len(data) - 4, 1, len(data) - 3),
                                        (len(data) - 3, -1, len(data) - 5)):
        result = reader.read_stream(path, revision=rev, encoding=codec, query='ABA',
                                    offset=cursor, direction=direction)
        assert result['stream']['hitOffset'] == expected


def test_dense_legacy_matches_only_materialize_one_result(tmp_path, monkeypatch):
    path = tmp_path / 'dense.log'
    path.write_bytes(('書ABABA\n' * reader.TEXT_PAGE).encode('big5'))
    size = path.stat().st_size
    rev = reader.read_stream(path, encoding='big5')['stream']['revision']
    hits = []
    original = reader._match

    def counted(*args):
        hits.append(None)
        return original(*args)

    monkeypatch.setattr(reader, '_match', counted)
    found = reader.read_stream(path, encoding='big5', revision=rev, query='ABA', direction=-1, offset=size)
    assert found['stream']['hitOffset'] == size - 4 and len(hits) == 1
