"""Read-only raw views. Page cursors are byte-grid tokens, not character indices."""

import codecs
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import time

from .core import extended_path
from .file_snapshot import file_stamp, read_stable_file
from .viewer_encoding import (VALID_ENCODINGS, TextEncodingError, detect_text_encoding,
                              validate_text)

TEXT_PAGE = 64 * 1024
HEX_PAGE = 2 * 1024
MAX_BYTES = 2 * 1024 ** 3
MAX_SEARCH = 128 * 1024 ** 2
SEARCH_SECONDS = 12
_LEGACY_LOOKBACK = 8 * 1024 ** 2
_CHANGED = '文件已发生变化，请关闭预览并重新打开。'
_DECODE = '此段无法按所选编码完整读取，请切换编码或查看十六进制。'


def _read(source, start, end):
    source.seek(start)
    block = source.read(end - start)
    if len(block) != end - start:
        raise ValueError(_CHANGED)
    return block


def _prefix(data, codec, *, final):
    """Return complete characters and their byte length; defer split CRLF as a unit."""
    decoder = codecs.getincrementaldecoder(codec)()
    text = decoder.decode(data, final=final)
    used = len(data) - len(decoder.getstate()[0])
    if not final and text.endswith('\r'):
        text = text[:-1]
        used -= len('\r'.encode(codec))
    return text, used


def _boundary(source, grid, enc):
    if not grid:
        return enc.bom_length
    # Decode just enough before the nominal boundary to reproduce sequential
    # decoding. UTF-8 continuation bytes and UTF-16 low surrogates self-identify.
    codec = enc.codec
    at = grid - 8
    if codec in ('gb18030', 'big5'):
        # Neither is self-synchronizing. Space/newline bytes cannot be trail
        # bytes or GB18030 digits. Never guess alignment on an ambiguous run.
        end = at
        while end > 0:
            begin = max(0, end - TEXT_PAGE)
            data = _read(source, begin, end)
            sep = max(data.rfind(b'\n'), data.rfind(b' '), data.rfind(b'\t'))
            if sep >= 0 or not begin:
                at = begin + sep + 1
                break
            if grid - begin >= _LEGACY_LOOKBACK:
                raise ValueError('旧编码连续无分隔内容过长，无法安全定位，请转存 UTF-8 或查看十六进制。')
            end = begin
    probe = _read(source, at, grid)
    if codec == 'utf-8':
        while probe and 0x80 <= probe[0] < 0xc0:
            at += 1
            probe = probe[1:]
    elif codec in ('utf-16-le', 'utf-16-be'):
        high = probe[1 if codec == 'utf-16-le' else 0]
        if 0xdc <= high <= 0xdf:
            at += 2
            probe = probe[2:]
    return at + _prefix(probe, codec, final=False)[1]


@dataclass(frozen=True)
class _Page:
    grid: int
    start: int
    end: int
    text: str
    hit: int = -1
    hit_offset: int = -1


def _page(source, size, enc, grid, start):
    stop = min(size, grid + TEXT_PAGE)
    text, used = _prefix(_read(source, start, stop), enc.codec, final=stop == size)
    validate_text(text)
    return _Page(grid, start, start + used, text)


def _hex(source, size, grid):
    data = _read(source, grid, min(size, grid + HEX_PAGE))
    lines = []
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        chars = ''.join(chr(b) if 32 <= b < 127 else '.' for b in row)
        lines.append(f'{grid + i:08X}  {row.hex(" ").upper():47}  |{chars}|')
    return _Page(grid, grid, grid + len(data), '\n'.join(lines))


def _cut(source, page, codec, offset):
    """First character whose starting byte is >= offset (including multibyte input)."""
    if offset <= page.start:
        return 0
    if offset >= page.end:
        return len(page.text)
    # A complete one-byte page (or all-BMP UTF-16 page) needs no second read.
    width = page.end - page.start
    if width == len(page.text):
        return offset - page.start
    if codec in ('utf-16-le', 'utf-16-be') and width == 2 * len(page.text):
        return (offset - page.start + 1) // 2
    decoder = codecs.getincrementaldecoder(codec)()
    text = decoder.decode(_read(source, page.start, offset), final=False)
    return len(text) + int(bool(decoder.getstate()[0]))


def _match(page, combined, start, length, codec):
    prefix = combined[:start]
    # QML TextArea indices refer to normalized UTF-16, not Python code points.
    index = len(prefix.replace('\r\n', '\n').encode('utf-16-le')) // 2
    extra = combined[len(page.text):start + length]
    visible = page.text + extra if extra else page.text
    return _Page(page.grid, page.start, page.end + len(extra.encode(codec)), visible,
                 index, page.start + len(prefix.encode(codec)))


def _search_pages(source, size, enc, query, grids, deadline):
    next_grid, next_start = 0, enc.bom_length
    for grid in grids:
        if time.monotonic() > deadline:
            raise ValueError('全文查找超时，尚未查完，请改在当前分段中查找。')
        start = next_start if grid == next_grid else _boundary(source, grid, enc)
        page = _page(source, size, enc, grid, start)
        next_grid, next_start = grid + TEXT_PAGE, page.end
        text = page.text
        if (len(query) > 1 and page.end < size and
                text.find(query[0], max(0, len(text) - len(query) + 1)) >= 0):
            # Only a possible query prefix at the edge needs lookahead.
            # Complete matches that *start* on this page, up to four bytes per
            # additional code point. Never search the next page's own starts.
            end = min(size, page.end + 4 * (len(query) - 1))
            tail = _prefix(_read(source, page.end, end), enc.codec, final=end == size)[0]
            tail = tail[:len(query) - 1]
            validate_text(tail)
            text += tail
        yield page, text


def _locate(text, query, lo, hi, direction):
    """Search exclusive start bounds [lo, hi); the match may extend beyond hi."""
    if lo >= hi:
        return -1
    method = text.find if direction > 0 else text.rfind
    return method(query, lo, hi + len(query) - 1)


def _sequential_search(source, size, enc, query, offset, direction, deadline):
    """Big5 and GB18030 aren't self-synchronizing: decode once, from the BOM."""
    best = wrapped = None
    for page, text in _search_pages(source, size, enc, query, range(0, size, TEXT_PAGE), deadline):
        count = len(page.text)
        cut = _cut(source, page, enc.codec, offset)
        if direction > 0:
            hit = _locate(text, query, cut, count, direction)
            if hit >= 0:
                return page, text, hit
            if wrapped is None:
                hit = _locate(text, query, 0, cut, direction)
                if hit >= 0:
                    wrapped = page, text, hit
        else:
            hit = _locate(text, query, 0, cut, direction)
            if hit >= 0:
                best = page, text, hit
            if best is not None and offset <= page.end:
                return best
            hit = _locate(text, query, cut, count, direction)
            if hit >= 0:
                wrapped = page, text, hit
    return best or wrapped


def _circular_search(source, size, enc, query, offset, direction, deadline):
    pages = (size + TEXT_PAGE - 1) // TEXT_PAGE
    pivot = min(offset, size - 1) // TEXT_PAGE
    edge = (pivot + 1) * TEXT_PAGE
    # A page may defer a CR and an incomplete UTF character. Up to four
    # bytes just before the byte grid can therefore belong to its next page.
    if edge < size and edge - offset <= 4 and offset >= _boundary(source, edge, enc):
        pivot += 1
    grids = (((pivot + direction * i) % pages) * TEXT_PAGE for i in range(pages))
    wrapped = None
    for i, (page, text) in enumerate(_search_pages(source, size, enc, query, grids, deadline)):
        count = len(page.text)
        lo, hi = 0, count
        if i == 0:
            cut = _cut(source, page, enc.codec, offset)
            lo, hi = (cut, count) if direction > 0 else (0, cut)
        hit = _locate(text, query, lo, hi, direction)
        if hit >= 0:
            return page, text, hit
        if i == 0:
            # Reuse the other half of the pivot only after a full wrap.
            lo, hi = (0, lo) if direction > 0 else (hi, count)
            hit = _locate(text, query, lo, hi, direction)
            if hit >= 0:
                wrapped = page, text, hit
    return wrapped


def _search(source, size, enc, query, offset, direction):
    """A hit validates visited text, not the entire file. A miss requires
    visiting and validating every page under the same deadline.
    """
    if size > MAX_SEARCH:
        raise ValueError('超过 128 MiB，仅支持在当前分段查找。')
    if not size:
        return None
    # At either endpoint navigation wraps before inspecting a candidate.
    if direction > 0 and offset == size:
        offset = enc.bom_length
    elif direction < 0 and offset <= enc.bom_length:
        offset = size
    seekable = enc.codec in ('utf-8', 'utf-16-le', 'utf-16-be', 'windows-1252')
    search = _circular_search if seekable else _sequential_search
    result = search(source, size, enc, query, offset, direction, time.monotonic() + SEARCH_SECONDS)
    if result is not None:
        page, text, hit = result
        return _match(page, text, hit, len(query), enc.codec)
    return None


def _result(page, size, revision, enc, *, searched=False):
    is_text = enc is not None
    step = TEXT_PAGE if is_text else HEX_PAGE
    mode = 'text' if is_text else 'hex'
    meta = enc.metadata() if enc else dict(encoding='auto', encodingLabel='',
                                          encodingOptions=list(VALID_ENCODINGS))
    can_search = is_text and size <= MAX_SEARCH
    stream = {
        'mode': mode, 'revision': revision, 'encoding': meta['encoding'],
        'offset': page.grid, 'start': page.start, 'end': page.end, 'total': size,
        'previous': page.grid - step if page.grid else -1,
        'next': page.grid + step if page.grid + step < size else -1,
        'hit': page.hit, 'hitOffset': page.hit_offset,
        'search': 'hit' if page.hit >= 0 else ('miss' if searched else ''),
        'canSearch': can_search, 'searchLimit': MAX_SEARCH,
    }
    title = '分段原文' if is_text else '十六进制'
    notes = [enc.label + ' · 分段原文' if enc else '十六进制 · 左侧为字节偏移']
    if not size:
        notes.append('文件为空')
    elif not can_search:
        notes.append('仅在当前分段查找' if not is_text else '超过 128 MiB，仅在当前分段查找')
    elif searched and page.hit < 0:
        notes.append('全文未找到匹配项')
    return dict(kind='text', sections=[dict(title=title, text=page.text)],
                notice=' · '.join(notes), stream=stream, **meta)


def read_stream(path: Path, *, mode='auto', offset=0, encoding='auto', revision='',
                query='', direction=1):
    """Page unregistered files or explicitly requested raw content, never execute it."""
    if (mode not in ('auto', 'text', 'hex') or encoding not in VALID_ENCODINGS or
            not isinstance(revision, str) or len(revision) > 512 or
            type(offset) is not int or offset < 0 or (offset and not revision) or
            type(direction) is not int or direction not in (-1, 1) or
            not isinstance(query, str) or len(query) > 256 or
            any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in query)):
        raise ValueError('分段查看参数无效。')
    with read_stable_file(extended_path(path), _CHANGED) as (source, size):
        if size > MAX_BYTES:
            raise ValueError('分段查看支持最大 2 GiB 的文件。')
        sample = _read(source, 0, min(size, TEXT_PAGE))
        # Fast identity guard, not a hash of the whole source. The context also
        # rechecks the descriptor, path, timestamps and size before returning.
        stamp = file_stamp(os.fstat(source.fileno()))
        digest = hashlib.sha256(os.fsencode(path) + repr(stamp).encode() + sample).hexdigest()
        if revision and revision != digest:
            raise ValueError(_CHANGED)
        if offset > size:
            raise ValueError('分段位置超出文件范围。')
        point = min(offset, max(size - 1, 0))
        enc = None
        if mode != 'hex':
            try:
                enc = detect_text_encoding(sample, encoding, truncated=size > len(sample))
                preview, _ = _prefix(sample[enc.bom_length:], enc.codec, final=size == len(sample))
                validate_text(preview)
            except TextEncodingError:
                if mode == 'text' or encoding != 'auto':
                    raise
                enc = None
        if enc is None:
            if query:
                raise ValueError('十六进制视图仅支持在当前分段查找。')
            return _result(_hex(source, size, point // HEX_PAGE * HEX_PAGE), size, digest, None)
        grid = point // TEXT_PAGE * TEXT_PAGE
        try:
            page = _search(source, size, enc, query, offset, direction) if query else None
            if page is None:
                page = _page(source, size, enc, grid, _boundary(source, grid, enc))
            return _result(page, size, digest, enc, searched=bool(query))
        except UnicodeError:
            raise TextEncodingError(_DECODE) from None
