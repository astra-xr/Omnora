"""Bounded raw text/hex views: real files, byte continuity and snapshot fences."""
import codecs
import os

import pytest

from formabox import viewer_stream as reader
from formabox.viewer_encoding import TextEncodingError


def _data(tmp_path, raw):
    path = tmp_path / '未知.形式'
    path.write_bytes(raw)
    return path


def _text(result):
    return result['sections'][0]['text']


@pytest.mark.parametrize('codec,bom,character', [
    ('utf-8', b'', '🎁'), ('utf-8', codecs.BOM_UTF8, '汉'),
    ('utf-16-le', codecs.BOM_UTF16_LE, '🎁'), ('utf-16-be', codecs.BOM_UTF16_BE, '🎁'),
    ('gb18030', b'', '🎁'), ('big5', b'', '書'), ('windows-1252', b'', 'é'),
])
def test_seek_roundtrips_with_multibyte_and_split_crlf(tmp_path, codec, bom, character):
    width = len('x'.encode(codec))
    pad = (reader.TEXT_PAGE - len(bom)) // width - 1
    body = ('x' * pad + character + '\r\n') * 3 + 'tail'
    path = _data(tmp_path, bom + body.encode(codec))
    result = reader.read_stream(path, mode='text', encoding=codec)
    rev = result['stream']['revision']
    parts = []
    end = len(bom)
    while True:
        stream = result['stream']
        assert stream['mode'] == 'text' and stream['start'] == end
        assert result['encoding'] == codec and stream['revision'] == rev
        end = stream['end']
        parts.append(_text(result))
        if stream['next'] < 0:
            break
        result = reader.read_stream(path, offset=stream['next'], revision=rev, encoding=codec)
    assert end == stream['total'] == path.stat().st_size
    assert ''.join(parts) == body
    for prior in reversed(parts[:-1]):
        result = reader.read_stream(path, offset=result['stream']['previous'], revision=rev, encoding=codec)
        assert _text(result) == prior
    assert result['stream']['previous'] == -1


@pytest.mark.parametrize('size', [0, 1, reader.TEXT_PAGE, reader.TEXT_PAGE * 2])
def test_empty_and_exact_page_multiple(tmp_path, size):
    path = _data(tmp_path, b'y' * size)
    first = reader.read_stream(path)
    final = reader.read_stream(path, offset=size, revision=first['stream']['revision'])
    assert final['stream']['next'] == -1
    assert final['stream']['end'] == size
    assert len(_text(final)) == min(size, reader.TEXT_PAGE)


def test_auto_text_and_explicit_hex_are_literal(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(socket, 'socket', lambda *args: pytest.fail('offline view'))
    raw = b'<script>x</script>\r\n'
    path = _data(tmp_path, raw)
    assert _text(reader.read_stream(path)) == raw.decode()
    assert _text(reader.read_stream(path, mode='hex')).startswith('00000000  3C 73')
    assert path.read_bytes() == raw and list(tmp_path.iterdir()) == [path]


def test_hex_dump_has_exact_offsets_ascii_and_no_implicit_text(tmp_path):
    path = _data(tmp_path, bytes(range(256)) * 8 + b'X\0\x7f\xff')
    view = reader.read_stream(path)
    stream = view['stream']
    assert stream['mode'] == 'hex' and not stream['canSearch']
    assert stream['next'] == reader.HEX_PAGE and stream['previous'] == -1
    assert _text(view).startswith('00000000  00 01 02 03')
    tail = reader.read_stream(path, revision=stream['revision'], offset=stream['next'])
    assert _text(tail).startswith('00000800  58 00 7F FF') and _text(tail).endswith('|X...|')
    assert tail['stream']['previous'] == 0 and tail['stream']['next'] == -1
    with pytest.raises(TextEncodingError):
        reader.read_stream(path, mode='text')
    with pytest.raises(TextEncodingError):
        reader.read_stream(path, encoding='windows-1252')
    with pytest.raises(ValueError, match='当前分段'):
        reader.read_stream(path, mode='hex', query='X')


@pytest.mark.parametrize('codec,bom', [
    ('utf-8', b''), ('utf-16-le', codecs.BOM_UTF16_LE),
    ('utf-16-be', codecs.BOM_UTF16_BE), ('gb18030', b''),
])
def test_cross_page_hit_normalized_utf16_offset_and_wrap(tmp_path, codec, bom):
    prefix = '🎁\r\n一\r\n'
    needle = '万象🏵'
    width = len('x'.encode(codec))
    pad = (reader.TEXT_PAGE - len(bom) - len(prefix.encode(codec))) // width - 3
    lead = prefix + 'x' * pad
    body = lead + needle + 'end' + needle
    path = _data(tmp_path, bom + body.encode(codec))
    a = reader.read_stream(path, encoding=codec, query=needle)
    m = a['stream']
    assert m['canSearch'] and m['search'] == 'hit'
    assert m['hit'] == len(lead.replace('\r\n', '\n').encode('utf-16-le')) // 2
    assert m['hitOffset'] == len(bom) + len(lead.encode(codec))
    assert _text(a).endswith(needle)
    assert m['end'] == len(bom) + len(_text(a).encode(codec))
    rev = m['revision']

    def find(cursor, direction):
        return reader.read_stream(path, encoding=codec, revision=rev, query=needle,
                                  offset=cursor, direction=direction)['stream']['hitOffset']

    first = m['hitOffset']
    last = len(bom) + len((lead + needle + 'end').encode(codec))
    assert find(first + 1, 1) == last and find(last + 1, 1) == first
    assert find(first, -1) == last and find(last, -1) == first
    assert find(m['total'], -1) == last
    missing = reader.read_stream(path, encoding=codec, query='MISSING')['stream']
    assert missing['hit'] == missing['hitOffset'] == -1 and missing['search'] == 'miss'


def test_no_split_crlf_at_exact_boundary_and_overlapping_query(tmp_path):
    path = _data(tmp_path, b'a' * (reader.TEXT_PAGE - 1) + b'\r\naaa')
    first = reader.read_stream(path)
    assert not _text(first).endswith('\r')
    rev = first['stream']['revision']
    tail = reader.read_stream(path, offset=reader.TEXT_PAGE, revision=rev)
    assert _text(tail) == '\r\naaa'
    last = reader.read_stream(path, query='aa', direction=-1)
    assert last['stream']['hitOffset'] == path.stat().st_size - 2


def test_late_decode_error_not_reported_as_miss(tmp_path):
    path = _data(tmp_path, codecs.BOM_UTF16_BE + b'\x00x' * reader.TEXT_PAGE + b'\xd8\x00')
    first = reader.read_stream(path)
    assert first['encoding'] == 'utf-16-be'
    with pytest.raises(TextEncodingError, match='十六进制'):
        reader.read_stream(path, query='missing')
    with pytest.raises(TextEncodingError):
        reader.read_stream(path, offset=reader.TEXT_PAGE * 2, revision=first['stream']['revision'])


def test_explicit_recovery_after_ambiguous_ascii_prefix(tmp_path):
    path = _data(tmp_path, b'x' * reader.TEXT_PAGE + '汉'.encode('gb18030'))
    first = reader.read_stream(path)
    opts = dict(offset=reader.TEXT_PAGE, revision=first['stream']['revision'])
    with pytest.raises(TextEncodingError):
        reader.read_stream(path, **opts)
    assert _text(reader.read_stream(path, encoding='gb18030', **opts)) == '汉'


def test_file_replaced_and_during_read_mutation(tmp_path, monkeypatch):
    path = _data(tmp_path, b'first')
    rev = reader.read_stream(path)['stream']['revision']
    before = path.stat()
    path.write_bytes(b'other')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(ValueError, match='变化'):
        reader.read_stream(path, revision=rev)
    original = reader._read

    def mutate(source, start, end):
        value = original(source, start, end)
        if not start and end:
            path.write_bytes(b'another length')
        return value

    monkeypatch.setattr(reader, '_read', mutate)
    with pytest.raises((ValueError, PermissionError)):
        reader.read_stream(path, mode='hex')


def test_limit_seek_and_search_use_bounded_io(tmp_path, monkeypatch):
    path = _data(tmp_path, b'x' * (4 * 1024**2) + b'end')
    rev = reader.read_stream(path)['stream']['revision']
    original = reader._read
    requests = []

    def guarded(source, start, end):
        requests.append(end - start)
        assert 0 <= end - start <= reader.TEXT_PAGE + 8
        return original(source, start, end)

    monkeypatch.setattr(reader, '_read', guarded)
    assert _text(reader.read_stream(path, offset=path.stat().st_size, revision=rev)) == 'end'
    assert sum(requests) < 2 * reader.TEXT_PAGE
    requests.clear()
    assert reader.read_stream(path, query='end')['stream']['hitOffset'] == 4 * 1024**2
    assert sum(requests) < path.stat().st_size + 2 * reader.TEXT_PAGE
    monkeypatch.setattr(reader, 'MAX_SEARCH', 4 * 1024**2)
    assert not reader.read_stream(path)['stream']['canSearch']
    with pytest.raises(ValueError, match='当前分段'):
        reader.read_stream(path, query='end')
    monkeypatch.setattr(reader, 'MAX_BYTES', 4 * 1024**2)
    with pytest.raises(ValueError, match='2 GiB'):
        reader.read_stream(path)


def test_deadline_not_reported_as_miss(tmp_path, monkeypatch):
    path = _data(tmp_path, b'x' * (reader.TEXT_PAGE + 1))
    ticks = iter((0, 1, reader.SEARCH_SECONDS + 1))
    monkeypatch.setattr(reader.time, 'monotonic', lambda: next(ticks))
    with pytest.raises(ValueError, match='超时'):
        reader.read_stream(path, query='z')


@pytest.mark.parametrize('options', [
    {'direction': 0}, {'direction': True}, {'offset': -1}, {'offset': True}, {'offset': 1},
    {'query': 'a' * 257}, {'query': '\n'}, {'mode': 'html'}, {'encoding': 'utf-7'},
])
def test_bad_request_rejected_before_open(tmp_path, options):
    with pytest.raises(ValueError, match='参数'):
        reader.read_stream(tmp_path / 'missing', **options)
