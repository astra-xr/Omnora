"""Compare two JSON documents without copying their values into the report."""

from decimal import Decimal, InvalidOperation
import json
import os
import re

from .core import extended_path, param, report, tool
from .json_extract_pointer import LIMIT, MAX_DEPTH, invalid_number, object_unique
from .text_extract_lines import file_stamp

MAX_NODES = 100_000
SAMPLE_LIMIT = 100
POINTER_LIMIT = 512
TOKEN = re.compile(r'"|[\[\]{}]|[^\s,:\[\]{}"]+')
KEY_END = re.compile(r'\s*:')
TYPES = {dict: 'object', list: 'array', Decimal: 'number', str: 'string', bool: 'boolean', type(None): 'null'}


def check_budget(ctx, text):
    """Bound the graph before allocating it. json.loads still validates the grammar."""
    pos = depth = nodes = 0
    while match := TOKEN.search(text, pos):
        pos = match.end()
        token = text[match.start()]
        if token in ']}':
            depth -= 1
            continue
        if token == '"':
            value, pos = json.decoder.scanstring(text, pos)
            value.encode('utf-8')  # Reject unpaired surrogate escapes, even in an unreported key.
            if KEY_END.match(text, pos):
                continue
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise ValueError('单份 JSON 最多 100000 个值（含容器），嵌套路径最多 64 段')
        if token in '[{':
            depth += 1
        if nodes % 512 == 0:
            ctx.check()


def number(token):
    if len(token) > 4096:
        raise ValueError('JSON 单个数字不能超过 4096 个字符')
    try:
        value = Decimal(token)
    except InvalidOperation:
        raise ValueError('JSON 数字超出可比较范围') from None
    if not value.is_finite():
        raise ValueError('JSON 数字超出可比较范围')
    return value


def read_snapshot(ctx, source, side):
    if not source.is_file() or source.suffix.lower() != '.json':
        raise ValueError(f'{side}必须为 JSON 文件')
    with source.open('rb') as stream:
        stamp = file_stamp(os.fstat(stream.fileno()))
        raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError(f'{side}超过 8 MiB')
        if file_stamp(os.fstat(stream.fileno())) != stamp:
            raise ValueError(f'{side}在读取期间发生变化')
    ctx.check()
    try:
        text = raw.decode('utf-8-sig')
        check_budget(ctx, text)
        return json.loads(text, parse_int=number, parse_float=number, parse_constant=invalid_number,
                          object_pairs_hook=object_unique), stamp
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError(f'{side}不是有效的 UTF-8 JSON 文件') from None


def pointer(parts):
    if sum(len(part) + 1 for part in parts) > POINTER_LIMIT:
        return None
    encoded = ''.join('/' + part.replace('~', '~0').replace('/', '~1') for part in parts)
    return encoded if len(encoded) <= POINTER_LIMIT else None


def compare(ctx, old, new, summary_only):
    counts = dict(added=0, removed=0, changed=0, type_changed=0)
    samples = []
    missing = object()
    visited = 0

    def visit(before, after, path):
        nonlocal visited
        visited += 1
        if visited % 512 == 0:
            ctx.check()
        if before is missing:
            kind = 'added'
        elif after is missing:
            kind = 'removed'
        elif type(before) is not type(after):
            kind = 'type_changed'
        elif isinstance(before, dict):
            for key, value in before.items():
                visit(value, after.get(key, missing), path + (key,))
            for key in after:
                if key not in before:
                    visit(missing, after[key], path + (key,))
            return
        elif isinstance(before, list):
            for i in range(max(len(before), len(after))):
                visit(before[i] if i < len(before) else missing,
                      after[i] if i < len(after) else missing, path + (str(i),))
            return
        elif before != after:
            kind = 'changed'
        else:
            return
        counts[kind] += 1
        if not summary_only and len(samples) < SAMPLE_LIMIT:
            location = pointer(path)
            if location is not None:
                sample = dict(kind=kind, pointer=location)
                if kind == 'type_changed':
                    sample.update(old_type=TYPES[type(before)], new_type=TYPES[type(after)])
                samples.append(sample)

    visit(old, new, ())
    data = dict(schema_version=1, summary_only=summary_only, summary=counts,
                comparison='对象忽略键序，数组按下标，数字按精确十进制数值比较。增删子树或类型变化各计一处，不展开子项。')
    if not summary_only:
        data.update(samples=samples, omitted=sum(counts.values()) - len(samples),
                    notice='JSON Pointer 中的键名可能含隐私。空串表示根，数组从 0 开始；最多展示 100 处，跳过超过 512 字符的路径。')
    return data


@tool('data.json_compare', '文档', 'JSON 快照对比', [
    param('swap_inputs', '交换新旧快照', 'false', 'bool'),
    param('summary_only', '仅统计（关闭后路径中的键名可能含隐私）', 'true', 'bool'),
], minimum=2, maximum=2,
      description='按旧、新顺序选择两份 UTF-8 JSON（各 ≤8 MiB）。忽略对象键序，数组按位置比较。'
                  '统计增删、值和类型变化，不输出原值；可选最多 100 条 JSON Pointer 路径。')
def json_compare(ctx, inputs, params):
    flags = {key: str(params[key]).lower() for key in ('swap_inputs', 'summary_only')}
    if not set(flags.values()) <= {'true', 'false'}:
        raise ValueError('仅统计与交换新旧快照必须为 true 或 false')
    sources = [extended_path(p) for p in inputs]
    if flags['swap_inputs'] == 'true':
        sources.reverse()
    ctx.tick(0, 3, '读取旧快照')
    old, first = read_snapshot(ctx, sources[0], '旧快照')
    ctx.tick(1, 3, '读取新快照')
    new, second = read_snapshot(ctx, sources[1], '新快照')
    ctx.tick(2, 3, '比较 JSON 结构和数值')
    result = compare(ctx, old, new, flags['summary_only'] == 'true')
    ctx.check()
    outputs = report(ctx, 'json-compare.json', result)
    ctx.tick(3, 3, '已生成 JSON 对比报告')
    if any(file_stamp(source.stat()) != stamp for source, stamp in zip(sources, (first, second))):
        raise ValueError('JSON 快照在处理期间发生变化，请重新比较')
    return outputs
