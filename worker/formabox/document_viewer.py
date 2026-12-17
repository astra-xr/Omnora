"""Dispatch bounded, local, read-only document views without enqueuing a task."""

import json
import os
import re
from pathlib import Path
import stat

from .core import checked_path, display_path
from .file_snapshot import file_stamp, read_stable_file


_FORMATS_PATH = Path(__file__).with_name('viewer_formats.json')
_FORMATS = json.loads(_FORMATS_PATH.read_text(encoding='utf-8'))
_GROUPS = tuple(_FORMATS.values())
_SUFFIXES = {suffix: group['kind'] for group in _GROUPS for suffix in group['extensions']}
_FILENAMES = {name.casefold(): group['kind'] for group in _GROUPS for name in group.get('filenames', [])}
EXTENSIONS = tuple(_SUFFIXES)
_OLD = {
    '.doc': 'DOCX', '.xls': 'XLSX', '.ppt': 'PPTX', '.xlsb': 'XLSX',
    '.docm': 'DOCX', '.xlsm': 'XLSX', '.pptm': 'PPTX',
    '.wps': 'DOCX', '.et': 'XLSX', '.dps': 'PPTX',
}
_OPTIONS = frozenset({'encoding', 'mode', 'offset', 'revision', 'query', 'direction'})
_MAX_QML_INTEGER = (1 << 53) - 1


def _local_file(value):
    if (not isinstance(value, str) or not value.strip() or
            any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in value) or
            value.replace('\\', '/').startswith('//') or not Path(value).is_absolute()):
        raise ValueError('请打开本机文件，不支持网址、设备或网络共享路径。')
    if os.name == 'nt':
        # Reject a mapped remote drive before accessing the path.
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(Path(value).anchor) == 4:
            raise ValueError('请先将网络文件另存到本机。')
    try:
        path = checked_path(value)
    except ValueError as exc:
        raise ValueError('请直接选择本机文件，不支持链接、重解析点或设备路径。') from exc
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('请选择单个普通文档，不支持目录或特殊文件。')
    return path, info


def _options(request):
    if set(request) - _OPTIONS - {'path', 'protocol_version', 'match_token'}:
        raise ValueError('预览请求含不支持的字段。')
    opts = dict(mode='auto', offset=0, encoding='auto', revision='', query='', direction=1)
    opts.update((key, request[key]) for key in _OPTIONS if key in request)
    mode, offset, encoding, revision, query, direction = (opts[key] for key in
        ('mode', 'offset', 'encoding', 'revision', 'query', 'direction'))
    if mode not in ('auto', 'text', 'hex'):
        raise ValueError('不支持所选查看方式。')
    if type(offset) is not int or not 0 <= offset <= _MAX_QML_INTEGER:
        raise ValueError('预览位置无效。')
    if not isinstance(encoding, str) or not encoding or len(encoding) > 24:
        raise ValueError('编码设置无效。')
    if not isinstance(revision, str) or len(revision) > 512 or (offset and not revision):
        raise ValueError('文件快照无效，请重新打开。')
    if (not isinstance(query, str) or len(query) > 256 or
            any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in query) or
            type(direction) is not int or direction not in (-1, 1)):
        raise ValueError('全文查找参数无效。')
    return opts


def _pdf_route(path):
    # Real parsing, page count and rendering stay in the PDFium reader.
    with read_stable_file(path, 'PDF 在读取中发生了变化，请重新打开。') as (stream, _):
        if b'%PDF-' not in stream.read(1024):
            raise ValueError('文件缺少 PDF 标识，请检查文件是否完整。')
    return dict(kind='pdf', sections=[], notice='', layout='pdf-page')


def _html_display(result):
    """Add a passive reading view to decoded HTML, retaining the original source."""
    if result.get('sourceLimited', result.get('limited')) or len(result['sections']) != 1:
        return result
    from .viewer_markup import parse_markup
    try:
        _, layout = parse_markup(result['sections'][0]['text'])
    except ValueError:
        result['notice'] += ' · 结构预览不可用，仍可查看原文。'
        return result
    fields = layout.fields()
    if fields['text'].strip():
        result['sections'].insert(0, dict(fields, title='网页简化阅读'))
        if layout.limited:
            result['limited'] = True
            result['notice'] += ' · 阅读视图已达上限。'
        result['layout'] = 'reflow'
        result['notice'] += ' · 不加载图片、样式、脚本或链接。'
    return result


def _preview(path, size, opts):
    suffix = path.suffix.lower()
    route = _SUFFIXES.get(suffix) or _FILENAMES.get(path.name.casefold(), '')
    if suffix in _OLD:
        raise ValueError(f'暂不支持这种格式，请用原应用另存为 {_OLD[suffix]} 或 PDF 后再打开。')

    if route in ('office', 'ebook', 'pdf'):
        if (opts['mode'] != 'auto' or opts['encoding'] != 'auto' or opts['offset'] or
                opts['revision'] or opts['query'] or opts['direction'] != 1):
            raise ValueError('此文档不支持原始文本/十六进制分段或编码切换。')
        if route == 'pdf':
            return _pdf_route(path)
        if route == 'office':
            from .viewer_office import read_office
            doc = read_office(path)
            return dict(doc, layout='table' if doc['kind'] == 'table' else 'office-content')
        from .viewer_ebook import read_ebook
        return dict(read_ebook(path), layout='reflow')

    from .viewer_text import MAX_BYTES, read_text
    if (not route or size > MAX_BYTES or opts['mode'] != 'auto' or opts['revision'] or opts['query']):
        from .viewer_stream import read_stream
        result = read_stream(path, **opts)
        return dict(result, layout='hex' if result['stream']['mode'] == 'hex' else 'stream-text', canStream=True)

    from .viewer_encoding import TextEncodingError
    try:
        result = read_text(path, encoding=opts['encoding'])
    except TextEncodingError:
        if opts['encoding'] != 'auto':
            raise
        # A recognised suffix does not prove a decodable text body. Keep access
        # to encoding overrides without showing misdecoded bytes as text.
        from .viewer_stream import read_stream
        fallback = read_stream(path, mode='hex')
        fallback['notice'] += ' · 无法可靠解码，已显示十六进制；可改选编码。'
        return dict(fallback, layout='hex', canStream=True)
    result['layout'] = 'table' if result['kind'] == 'table' else ('reflow' if
        suffix in _FORMATS['markdown']['extensions'] else 'source')
    result['canStream'] = True
    if suffix in ('.html', '.htm'):
        return _html_display(result)
    return result


def read_document(request):
    if not isinstance(request, dict):
        raise ValueError('需要一个文档路径。')
    try:
        opts = _options(request)
        token = request.get('match_token')
        if 'match_token' in request and (not isinstance(token, str) or not re.fullmatch('[0-9a-f]{64}', token)):
            raise ValueError('查找定位凭据无效，请重新查找。')
        path, info = _local_file(request.get('path'))
        if token:
            from .viewer_collection_search import MAX_FILE_BYTES, preview_token
            if info.st_size > MAX_FILE_BYTES:
                raise ValueError('文档已超过本次查找上限，请在单文件中查看。')
        result = _preview(path, info.st_size, opts)
        if token:
            actual, after = _local_file(request.get('path'))
            if (str(actual) != str(path) or file_stamp(info) != file_stamp(after) or
                    token != preview_token(result, info)):
                raise ValueError('文档已变化，或当前预览与查找时不同。请重新查找。')
        return dict(result, path=str(display_path(path)), name=path.name)
    except FileNotFoundError as exc:
        raise ValueError('文件不存在或已移动，请重新选择。') from exc
    except PermissionError as exc:
        raise ValueError('文件无权访问或正被占用，请检查权限后重试。') from exc
    except (OSError, RuntimeError, UnicodeError) as exc:
        raise ValueError('读取文档失败，请检查文件是否完整或另存为支持的格式。') from exc
