"""Wire format shared by the worker CLI and its request handlers."""

import errno
import json


PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 16 * 1024 * 1024


class InvalidRequest(ValueError):
    pass


class UnsupportedProtocol(ValueError):
    pass


class MissingDependency(RuntimeError):
    pass


class EngineFailed(RuntimeError):
    pass


def decode_request(source):
    try:
        return json.loads(source)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise InvalidRequest(str(error)) from error


def read_request(stream):
    source = stream.read(MAX_REQUEST_BYTES + 1)
    if len(source) > MAX_REQUEST_BYTES:
        raise InvalidRequest('工作请求超过 16 MiB')
    return decode_request(source)


def validate_request(request):
    if not isinstance(request, dict):
        raise InvalidRequest('工作请求必须为 JSON 对象')
    version = request.get('protocol_version', PROTOCOL_VERSION)
    if type(version) is not int or version != PROTOCOL_VERSION:
        raise UnsupportedProtocol(f'不支持的工作进程协议版本（当前支持 {PROTOCOL_VERSION}）')


def emit(event, **fields):
    print(json.dumps(dict(event=event, protocol_version=PROTOCOL_VERSION, **fields), ensure_ascii=False), flush=True)


def error_code(error):
    if isinstance(error, OSError) and (
        error.errno in {errno.ENOSPC, getattr(errno, 'EDQUOT', -1)} or
        getattr(error, 'winerror', None) in {39, 112}
    ):
        return 'insufficient_space'
    codes = (
        (UnsupportedProtocol, 'unsupported_protocol'),
        (InvalidRequest, 'invalid_request'),
        ((MissingDependency, ImportError), 'missing_dependency'),
        (EngineFailed, 'engine_failed'),
        (TimeoutError, 'timeout'),
        (FileNotFoundError, 'file_not_found'),
        (PermissionError, 'permission_denied'),
        (FileExistsError, 'file_conflict'),
        (OSError, 'io_error'),
        (ValueError, 'invalid_argument'),
    )
    return next((code for category, code in codes if isinstance(error, category)), 'task_failed')


def diagnostic_type(error):
    if isinstance(error, InvalidRequest) and error.__cause__ is not None:
        return type(error.__cause__).__name__
    if isinstance(error, (InvalidRequest, UnsupportedProtocol)):
        return 'ValueError'
    if isinstance(error, (MissingDependency, EngineFailed)):
        return 'RuntimeError'
    return type(error).__name__
