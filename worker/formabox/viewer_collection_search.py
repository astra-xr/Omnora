"""Search the bounded previews of explicitly named open viewer tabs.

No file discovery, task submission, disk writes, OCR or renderer. Search
locates the first literal match in the default preview of each tab, or uses
the existing stream reader’s first-match scan for admitted plain-text streams.
"""

import hashlib
import json
import re
import time

from .document_viewer import _OLD, _local_file, _options, _preview
from .file_snapshot import file_stamp
from .viewer_encoding import TextEncodingError

MAX_FILES = 32
MAX_FILE_BYTES = 8 * 1024**2
MAX_TOTAL_BYTES = 32 * 1024**2
MAX_SECONDS = 12
MAX_QUERY = 256
_PATH_LENGTH = 32_767
_SAFE_LABEL = re.compile(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]')
_MESSAGES = {
    'duplicate': '重复标签页未再次检索。',
    'pdf': '本处不读取 PDF，请在 PDF 阅读器查找。',
    'legacy': '旧版 Office、二进制表格或带宏格式不在本次范围。',
    'hex': '十六进制或无法自动解码的内容未检索，请在单文件中查看。',
    'encrypted': '加密或受保护的内容未检索。',
    'unreadable': '文件不存在、不是可读本机文件、已加密或格式不受支持。',
    'single_limit': '超过单文件 8 MiB 上限，请在单文件中查看。',
    'total_limit': '本次原文件额度不足（共 32 MiB），此文件未检索。',
    'time_limit': '本次查找达到时间上限，此文件未检索完。',
    'changed': '查找期间文件发生变化，未返回位置。请重新查找。',
    'not_scanned_after_change': '前一个文件在查找时变化，此文件尚未检索。',
}


def preview_token(document, info):
    """Identify a bounded projection and source stamp, not whole-file integrity."""
    # Avoid including initiating/canonical paths or basename. In particular,
    # do not echo a marker from the untrusted document as its own token.
    keys = ('kind', 'layout', 'encoding', 'limited', 'sourceLimited', 'sections', 'stream')
    projection = {key: document[key] for key in keys if key in document}
    payload = json.dumps([1, file_stamp(info), projection], sort_keys=True,
                         ensure_ascii=True, separators=(',', ':')).encode('ascii')
    return hashlib.sha256(payload).hexdigest()


def _normalized(value):
    return value.replace('\r\n', '\n').replace('\r', '\n')


def _u16(value):
    return len(value) if value.isascii() else len(value.encode('utf-16-le')) // 2


def _safe_label(value, limit):
    return _SAFE_LABEL.sub(' ', value[:limit]).strip()


def _basename(path):
    return _safe_label(path.rstrip('/\\').replace('\\', '/').rsplit('/', 1)[-1], 200) or '未命名文档'


def _snippet(text, index, length):
    left = max(0, index - 36)
    right = min(len(text), index + length + 36)
    return ('…' if left else '') + _safe_label(text[left:right], MAX_QUERY + 72) + (
        '…' if right < len(text) else '')


def _text_hit(section, query, part):
    source = _normalized(section['text'])
    index = source.find(query)
    if index < 0:
        return None
    return dict(part=part, start=_u16(source[:index]), title=_safe_label(section['title'], 160),
                snippet=_snippet(source, index, len(query)))


def _seek(document, query):
    if stream := document.get('stream'):
        if stream.get('search') != 'hit':
            return None
        hit = _text_hit(document['sections'][0], query, 0)
        if hit is None or hit['start'] != stream['hit']:
            raise ValueError('流式查找位置无效')
        return dict(hit, kind='stream', streamRevision=stream['revision'], byteOffset=stream['hitOffset'])
    if document['kind'] == 'table':
        for part, section in enumerate(document['sections']):
            for row, cells in enumerate(section['rows']):
                for column, cell in enumerate(cells):
                    if query not in cell:
                        continue
                    # Match UI offsets, which count CRLF as one character.
                    # The query has no line breaks, so the precheck is exact.
                    text = _normalized(cell)
                    start = text.index(query)
                    return dict(kind='table', part=part, row=row, column=column, start=_u16(text[:start]),
                                title=_safe_label(section['title'], 160),
                                snippet=_snippet(text, start, len(query)))
        return None
    for part, section in enumerate(document['sections']):
        if hit := _text_hit(section, query, part):
            return dict(hit, kind='text')
    return None


def _args(request):
    if not isinstance(request, dict) or set(request) - {'paths', 'query', 'protocol_version'}:
        raise ValueError('多文件查找参数无效。')
    paths = request.get('paths')
    if (not isinstance(paths, list) or not 1 <= len(paths) <= MAX_FILES or
            any(not isinstance(path, str) or len(path) > _PATH_LENGTH for path in paths)):
        raise ValueError('请明确指定 1–32 个已打开的本机文件。')
    query = request.get('query')
    if (not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY or
            _SAFE_LABEL.search(query)):
        raise ValueError('查找词应是 1–256 个字符的普通单行文本。')
    return paths, query


def _skip(entry, reason):
    return dict(entry, status='skipped', scope='none', limited=True, reason=reason, message=_MESSAGES[reason])


def _same_file(value, path, info):
    try:
        actual, current = _local_file(value)
    except (ValueError, OSError, RuntimeError):
        return False
    return str(actual) == str(path) and file_stamp(current) == file_stamp(info)


def search_collection(request):
    paths, query = _args(request)
    deadline = time.monotonic() + MAX_SECONDS
    options = _options({})
    left = MAX_TOTAL_BYTES
    results, seen = [], set()
    for index, value in enumerate(paths):
        entry = dict(index=index, name=_basename(value))
        if time.monotonic() >= deadline:
            results.append(_skip(entry, 'time_limit'))
            continue
        if value in seen:
            results.append(_skip(entry, 'duplicate'))
            continue
        seen.add(value)
        try:
            path, info = _local_file(value)
        except (ValueError, OSError, RuntimeError):
            results.append(_skip(entry, 'unreadable'))
            continue
        suffix = path.suffix.lower()
        if suffix == '.pdf' or suffix in _OLD:
            results.append(_skip(entry, 'pdf' if suffix == '.pdf' else 'legacy'))
            continue
        size = info.st_size
        if size > MAX_FILE_BYTES or size > left:
            results.append(_skip(entry, 'single_limit' if size > MAX_FILE_BYTES else 'total_limit'))
            continue
        # This is the budget of source sizes admitted, not an exact read-byte
        # count. Existing reader limits also bound decompression and parsing.
        left -= size
        try:
            document = _preview(path, size, options)
            scope = 'preview'
            if stream := document.get('stream'):
                if stream['total'] != size or not _same_file(value, path, info):
                    results.append(_skip(entry, 'changed'))
                    break
                if stream['mode'] == 'hex':
                    results.append(_skip(entry, 'hex'))
                    continue
                if time.monotonic() >= deadline:
                    results.append(_skip(entry, 'time_limit'))
                    continue
                # Same options are used when the user reopens this match.
                # Requiring the initial stream revision stops a changed or
                # grown source before the existing reader's whole scan.
                source_options = dict(options, mode='text', revision=stream['revision'], query=query)
                document = _preview(path, size, source_options)
                scope = 'stream'
            hit = _seek(document, query)
            if not _same_file(value, path, info):
                results.append(_skip(entry, 'changed'))
                break
            if time.monotonic() >= deadline:
                results.append(_skip(entry, 'time_limit'))
                continue
            result = dict(entry, status='match' if hit else 'miss', scope=scope,
                          limited=bool(document.get('limited') or document.get('sourceLimited')))
            if hit:
                result['hit'] = dict(hit, matchToken=preview_token(document, info))
            results.append(result)
        except (ValueError, OSError, RuntimeError, LookupError) as error:
            if not _same_file(value, path, info):
                results.append(_skip(entry, 'changed'))
                break
            # Only explicitly recognised evidence gets the encryption label;
            # format errors can also mean a file was damaged or renamed.
            if time.monotonic() >= deadline:
                reason = 'time_limit'
            elif isinstance(error, TextEncodingError):
                reason = 'hex'
            elif str(error) == '暂不支持受 DRM 保护或带加密资源的 EPUB':
                reason = 'encrypted'
            else:
                reason = 'unreadable'
            results.append(_skip(entry, reason))
    # Once observed, stop on a changing source. Do not let repeated file
    # races use a different larger input than was charged to the batch.
    for index in range(len(results), len(paths)):
        results.append(_skip(dict(index=index, name=_basename(paths[index])), 'not_scanned_after_change'))
    count = sum(row['status'] == 'match' for row in results)
    skipped = sum(row['status'] == 'skipped' for row in results)
    return dict(query=query, files=results, matchCount=count, skipCount=skipped,
                limited=any(row['limited'] for row in results))
