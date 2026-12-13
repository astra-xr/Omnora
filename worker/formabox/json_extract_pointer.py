"""Read a local JSON value by a JSON Pointer without rounding number tokens."""

import json
import os
import re

from .core import extended_path, param, tool
from .text_extract_lines import file_stamp

LIMIT = 8 * 1024**2
OUTPUT_LIMIT = 16 * 1024**2
MAX_DEPTH = 64
ESCAPE = re.compile(r'~[01]')
INDEX = re.compile(r'0|[1-9][0-9]{0,8}')


class NumberToken(str):
    """A number already validated by the JSON decoder, not a normal string."""


def object_unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('JSON 包含重复对象键，无法可靠定位')
        result[key] = value
    return result


def invalid_number(_):
    raise ValueError('JSON 不接受 NaN 或 Infinity')


def pointer_parts(path):
    if not isinstance(path, str) or len(path) > 4096:
        raise ValueError('JSON Pointer 最长 4096 个字符')
    if path == '':
        return []
    if not path.startswith('/') or re.search(r'~(?![01])', path):
        raise ValueError('JSON Pointer 必须以 / 开始；键内的 / 和 ~ 分别写作 ~1 和 ~0')
    parts = path[1:].split('/')
    if len(parts) > MAX_DEPTH:
        raise ValueError('JSON Pointer 最多 64 段')
    return [ESCAPE.sub(lambda match: '/' if match[0] == '~1' else '~', item) for item in parts]


def follow(value, path):
    for step, key in enumerate(path, 1):
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and INDEX.fullmatch(key) and int(key) < len(value):
            value = value[int(key)]
        else:
            raise ValueError(f'JSON Pointer 第 {step} 段无法定位（数组下标从 0 开始）')
    return value


def dump_items(value, level=0):
    if level > MAX_DEPTH:
        raise ValueError('待导出的 JSON 值嵌套超过 64 层')
    if isinstance(value, NumberToken):
        yield str(value)
    elif isinstance(value, dict):
        yield '{'
        for i, (key, child) in enumerate(value.items()):
            if i:
                yield ','
            yield json.dumps(key, ensure_ascii=False) + ': '
            yield from dump_items(child, level + 1)
        yield '}'
    elif isinstance(value, list):
        yield '['
        for i, child in enumerate(value):
            if i:
                yield ', '
            yield from dump_items(child, level + 1)
        yield ']'
    else:
        yield json.dumps(value, ensure_ascii=False)


@tool('data.json_extract_pointer', '文档', '按路径提取 JSON 值', [
    param('pointer', 'JSON Pointer（如 /items/0/name，空=整个文件）'),
], maximum=1, description='将指定的对象、数组或单个值另存为 JSON。数组下标从 0 开始；不执行表达式或更改源文件。')
def extract_json_pointer(ctx, inputs, params):
    path = pointer_parts(params.get('pointer', ''))
    source = extended_path(inputs[0])
    if source.suffix.lower() != '.json' or not source.is_file():
        raise ValueError('请选择 JSON 文件')
    ctx.check()
    with source.open('rb') as stream:
        initial = file_stamp(os.fstat(stream.fileno()))
        raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError('JSON 文件不能超过 8 MiB')
        if file_stamp(os.fstat(stream.fileno())) != initial:
            raise ValueError('源文件读取期间发生变化')
    try:
        value = json.loads(raw.decode('utf-8-sig'), parse_int=NumberToken, parse_float=NumberToken,
                           parse_constant=invalid_number, object_pairs_hook=object_unique)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise ValueError('无效、过深或不是 UTF-8 的 JSON 文件') from None
    value = follow(value, path)
    ctx.check()
    target = ctx.path('extracted-value.json')
    size = 0
    try:
        with extended_path(target).open('xb') as stream:
            for i, item in enumerate(dump_items(value)):
                if i % 128 == 0:
                    ctx.check()
                encoded = item.encode('utf-8')
                size += len(encoded)
                if size >= OUTPUT_LIMIT:
                    raise ValueError('结果超过 16 MiB')
                stream.write(encoded)
            stream.write(b'\n')
    except UnicodeEncodeError:
        raise ValueError('提取内容含无效 Unicode 字符') from None
    if file_stamp(source.stat()) != initial:
        raise ValueError('源文件处理期间发生变化')
    return [target]
