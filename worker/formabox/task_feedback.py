"""Bounded task diagnostics. Never send engine stderr/tracebacks, request data or credentials to the UI."""
import errno
import json
import re
import zipfile
from .protocol import EngineFailed, InvalidRequest, diagnostic_type, error_code

_SECRET_KEYS = {'password', 'passphrase', 'token', 'secret', 'authorization', 'api_key', 'apikey',
                'draft', 'cues', 'replacement', 'pattern', 'find', 'replace', 'watermark'}
_KEY_VALUES = re.compile(r'(?i)\b(password|passphrase|api[_-]?key|token|secret|authorization)\s*[:=]\s*(?:"[^"]*"|\'[^\']*\'|[^\s,;]+)')
_LOCATION = re.compile(r'''(?:https?|file)://[^\s，；）"'<>]+|(?<!\w)(?:[A-Za-z]:[\\/]|\\\\|/)[^\s，；）"'<>]*''', re.I)
_CN = re.compile(r'[\u3400-\u9fff]')
_DEFAULT = {'invalid_argument': '文件内容或工具参数无效', 'invalid_request': '输入或参数不符合工具要求',
            'task_failed': '处理引擎未完成任务，且未返回可展示的原因',
            'file_conflict': '输出位置已有同名文件或目录，未覆盖',
            'file_not_found': '找不到所需的文件或目录，可能已被移动或删除',
            'permission_denied': '没有读写权限，或文件正被其他程序占用',
            'insufficient_space': '磁盘空间不足或已达到配额，释放空间后可重试',
            'missing_dependency': '所需的处理引擎或依赖尚不可用', 'timeout': '等待处理引擎超时',
            'io_error': '读取或写入文件时遇到错误', 'engine_failed': '外部处理引擎未能完成操作'}

def _redactions(value):
    if isinstance(value, dict):
        for key, item in value.items():
            key = str(key).casefold()
            if key == 'terms' and isinstance(item, str):
                yield from (term.strip() for term in item.split('|') if term.strip())
            elif key in _SECRET_KEYS and isinstance(item, (str, int, float)) and str(item):
                yield str(item)
            elif key in ('inputs', 'files', 'paths') and isinstance(item, list):
                yield from (p for p in item if isinstance(p, str) and p)
            elif key in ('output', 'cancel', 'path', 'source', 'directory') and isinstance(item, str) and item:
                yield item
            elif isinstance(item, (list, dict)):
                yield from _redactions(item)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (list, dict)):
                yield from _redactions(item)


def safe_text(text, request=None):
    text = str(text or '')[:12000]
    # Check secrets and supplied paths first because file names may contain whitespace.
    if request:
        for value in sorted(set(_redactions(request)), key=len, reverse=True):
            text = text.replace(value, '[已隐藏]')
    text = _KEY_VALUES.sub(lambda m: m.group(1) + '=[已隐藏]', text)
    text = re.sub(r'(?i)\bBearer\s+[A-Za-z0-9_./+=:-]+', 'Bearer [已隐藏]', text)
    text = _LOCATION.sub('[路径已隐藏]', text)
    # Prevent terminal controls, bidi overrides, and markup interpreting error contents.
    text = re.sub(r'[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]', ' ', text)
    return text.strip()[:1000]


def safe_failure(error, request=None):
    code, kind = error_code(error), diagnostic_type(error)
    raw = str(error)
    if isinstance(error, json.JSONDecodeError):
        code, message = 'invalid_argument', f'JSON 语法错误：第 {error.lineno} 行，第 {error.colno} 列'
    elif isinstance(error, UnicodeDecodeError):
        code, message = 'invalid_encoding', f'无法用 {error.encoding} 解码输入，在第 {error.start + 1} 个字节遇到无效内容'
    elif isinstance(error, UnicodeEncodeError):
        code, message = 'invalid_encoding', f'所选编码 {error.encoding} 无法表示第 {error.start + 1} 个字符'
    elif kind == 'UnidentifiedImageError':
        code, message = 'invalid_image', '无法识别这张图片：文件可能损坏，或实际格式不受支持'
    elif kind in ('FileNotDecryptedError', 'WrongPasswordError'):
        code, message = 'pdf_encrypted', 'PDF 已加密或密码不正确，无法读取'
    elif kind in ('PdfReadError', 'PdfStreamError', 'EmptyFileError'):
        code, message = 'invalid_pdf', 'PDF 内容不完整或无法解析，请确认它能在阅读器中正常打开'
    elif isinstance(error, zipfile.BadZipFile):
        code, message = 'invalid_container', '文件不是有效的压缩文档，或文件结构已经损坏'
    elif getattr(error, 'winerror', None) in (32, 33) or getattr(error, 'errno', None) in (errno.EBUSY, getattr(errno, 'ETXTBSY', -1000)):
        code, message = 'file_busy', '文件正被其他程序占用，无法读取或写入'
    elif isinstance(error, FileNotFoundError) and getattr(error, 'filename', None):
        message = _DEFAULT['file_not_found']
    elif isinstance(error, (IsADirectoryError, NotADirectoryError)):
        code, message = 'invalid_path', '文件与目录类型不符，请核对输入文件和输出目录'
    elif code == 'insufficient_space':
        message = _DEFAULT[code]
    elif isinstance(error, OSError) and getattr(error, 'errno', None) is not None:
        message = _DEFAULT.get(code, '文件系统无法完成此次读写')
    elif isinstance(error, EngineFailed) and raw.startswith('外部工具失败'):
        # A diagnostic tail from FFmpeg/LibreOffice can contain full paths, metadata and actual source text.
        causes = (('unknown encoder', '所选编码器不可用'), ('encoder not found', '找不到所选编码器'),
                  ('unknown decoder', '输入格式缺少解码器'), ('invalid data found', '引擎无法识别输入媒体数据'),
                  ('permission denied', '引擎无权读写文件'), ('no space left', '引擎输出时磁盘空间不足'),
                  ('moov atom not found', '视频文件缺少索引，可能未完整保存'),
                  ('invalid argument', '引擎拒绝了当前参数或输出格式组合'))
        message = next((s for token, s in causes if token in raw.lower()), '外部处理引擎未能完成操作')
        rc = re.match(r'外部工具失败 \((-?\d{1,9})\)', raw)
        if rc:
            message += f'（退出码 {rc[1]}）'
    elif re.search(r'\b(?:temporary (?:error|failure)|resource temporarily unavailable|try again later)\b', raw, re.I):
        # Keep the recognized diagnostic category, not the opaque engine payload.
        message = '遇到临时错误（temporary error），资源暂时不可用，请稍后重试'
    elif isinstance(error, (ValueError, RuntimeError)) and 'unexpected end of' in raw.lower():
        message = '输入内容提前结束，文件可能未完整保存'
    elif isinstance(error, ImportError):
        message = _DEFAULT['missing_dependency']
    elif _CN.search(raw):
        # Preserve the business rule (including its bounds) rather than replacing it
        # with only the exception class. Validation messages are displayed as plain text.
        message = raw
    elif isinstance(error, ValueError) and raw.startswith('invalid literal for int'):
        message = '参数必须为整数，请检查输入的数值'
    elif raw.lower().find('password') >= 0 and 'pdf' in kind.lower():
        code, message = 'pdf_encrypted', 'PDF 已加密，当前密码无法打开文件'
    else:
        message = _DEFAULT.get(code, '没有可安全展示的详细原因，请查看错误代码并核对输入')
    return dict(code=code, reason=safe_text(message, request), type=kind)
