"""Read just the first logical record of a selected local delimited file."""

import codecs
import csv
from hashlib import sha256
from hmac import compare_digest
import json
import os
from pathlib import Path
import re

from .core import display_path, extended_path
from .csv_append_rows import DELIMITERS, ENCODINGS, FILE_BYTES, MAX_COLUMNS, MAX_HEADER_CHARS
from .csv_join import BY_SUFFIX, DELIMITER_CHOICES, local_path as csv_local_path
from .file_snapshot import file_stamp, read_stable_file
from .protocol import InvalidRequest, validate_request


MAX_HEADER_BYTES = 256 * 1024
_LOCAL_ONLY = '请选择本机 CSV/TSV 普通文件；不支持网址、设备、链接或网络共享'
_STALE = '表头或文件已变化，请重新读取表头'
_READ_ERROR = '所选文件无法读取或已移动，请重新选择'
_LIMIT = '首条逻辑记录超过表头预览的 256 KiB 上限'
_LINE_END = re.compile(br'\r\n?|\n')
_REVISION = re.compile(r'[0-9a-f]{64}')
_OPTIONS = {'path', 'encoding', 'delimiter', 'expectedRevision', 'protocol_version'}


def _local_file(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 32768
            or any(ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
            or not Path(value).is_absolute()):
        raise InvalidRequest(_LOCAL_ONLY)
    try:
        return csv_local_path(value, message=_LOCAL_ONLY)
    except InvalidRequest:
        raise
    except (ValueError, RuntimeError):
        # checked_path diagnostics can include an actual path component.
        raise InvalidRequest(_LOCAL_ONLY) from None


def _first_header(prefix, codec, delimiter, *, complete):
    """Feed only physical lines needed for a strict CSV reader's first record."""
    if codec == 'gb18030' and prefix.startswith(codecs.BOM_UTF8):
        raise ValueError('文件带 UTF-8 BOM，请将输入编码改为 UTF-8')
    decoder = codecs.getincrementaldecoder(codec)()
    used = 0

    def lines():
        nonlocal used
        # Delimited record terminators are single ASCII bytes in the two
        # supported encodings. Preserve CR/LF inside quoted fields exactly.
        for end in _LINE_END.finditer(prefix):
            start, used = used, end.end()
            yield decoder.decode(prefix[start:used], final=False)
        if not complete:
            # Never return a truncated unterminated header as an entire row.
            raise ValueError(_LIMIT)
        if used < len(prefix):
            start, used = used, len(prefix)
            yield decoder.decode(prefix[start:used], final=True)

    try:
        headers = next(csv.reader(lines(), delimiter=delimiter, strict=True), [])
    except UnicodeError:
        raise ValueError('无法按所选编码读取表头') from None
    except csv.Error:
        raise ValueError('无法解析首条逻辑记录，请核对分隔符、引号和表头长度') from None

    if not 1 <= len(headers) <= MAX_COLUMNS:
        raise ValueError('首条逻辑记录须有 1–512 列表头')
    if any('\0' in name or not name.strip() or len(name) > MAX_HEADER_CHARS for name in headers):
        raise ValueError('表头含空字符、空名称或超过 256 字符的列名')
    if len(set(headers)) != len(headers):
        raise ValueError('首条逻辑记录有重复表头，请先区分列名')
    return headers, used


def _revision(path, stamp, codec, delimiter, headers):
    digest = sha256(b'omnora:csv-header:1\0')
    digest.update(os.fsencode(display_path(path)))
    digest.update(b'\0')
    digest.update(json.dumps([stamp, codec, delimiter], separators=(',', ':')).encode('ascii'))
    digest.update(b'\0')
    digest.update(headers)
    return digest.hexdigest()


def preview_header(request):
    """Return exact raw headers and a bounded freshness token, not document content."""
    validate_request(request)
    if set(request) - _OPTIONS:
        raise InvalidRequest('表头预览含不支持的请求字段')
    enc = request.get('encoding', 'UTF-8')
    delim = request.get('delimiter', BY_SUFFIX)
    expected = request.get('expectedRevision', '')
    if not isinstance(enc, str) or enc.lower() not in ENCODINGS:
        raise InvalidRequest('表头预览支持 UTF-8 或 GB18030 编码')
    if not isinstance(delim, str) or delim not in DELIMITER_CHOICES:
        raise InvalidRequest('请选择支持的 CSV/TSV 分隔符')
    if not isinstance(expected, str) or (expected and not _REVISION.fullmatch(expected)):
        raise InvalidRequest('表头校验标记无效，请重新读取表头')

    try:
        path = extended_path(_local_file(request.get('path')))
        suffix = path.suffix.lower()
        if suffix not in ('.csv', '.tsv'):
            raise ValueError('请选择 CSV 或 TSV 文件预览表头')
        if delim == BY_SUFFIX:
            delim = '制表符' if suffix == '.tsv' else '逗号'
        codec = ENCODINGS[enc.lower()]
        separator = DELIMITERS[delim]
        with read_stable_file(path, _STALE, validate=_local_file) as (stream, size):
            if size > FILE_BYTES:
                raise ValueError('CSV/TSV 文件超过 8 MiB 上限')
            stamp = file_stamp(os.fstat(stream.fileno()))
            read_size = min(size, MAX_HEADER_BYTES)
            prefix = stream.read(read_size)
            if len(prefix) != read_size:
                raise ValueError(_STALE)
            headers, used = _first_header(prefix, codec, separator, complete=(read_size == size))
        revision = _revision(path, stamp, codec, separator, prefix[:used])
    except OSError:
        raise ValueError(_READ_ERROR) from None
    if expected and not compare_digest(expected, revision):
        raise ValueError(_STALE)
    return {'headers': headers, 'revision': revision, 'encoding': enc.upper(), 'delimiter': delim}
