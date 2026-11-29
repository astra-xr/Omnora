"""Bounded local structured data conversion and developer utilities."""

import codecs
import csv
from io import StringIO
import json
import math
from xml.etree import ElementTree as XML

from .core import choice, extended_path, param, report, tool

DATA_EXTENSIONS = {'json': 'json', 'csv': 'csv', 'xml': 'xml', 'yaml': 'yaml', 'yml': 'yaml'}
LIMIT = 8 * 1024**2


def read_bytes(path, limit=LIMIT):
    if not path.is_file():
        raise ValueError('请选择文件')
    with extended_path(path).open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'{path.name}: 文件超出 {limit / 1024**2:g} MiB 上限')
    return data


def read_utf8(path, limit=LIMIT):
    data = read_bytes(path, limit)
    try:
        text = data.decode('utf-16' if data.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)) else 'utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError(f'{path.name}: 请先转为 UTF-8 或带 BOM 的 UTF-16') from None
    if '\0' in text:
        raise ValueError('文本包含空字符')
    return text


def checked_data(value):
    pending = [(value, 0)]
    total = 0
    while pending:
        item, depth = pending.pop()
        total += 1
        if depth > 40 or total + len(pending) > 100000:
            raise ValueError('数据过深或超出十万个节点')
        if isinstance(item, dict):
            if not all(isinstance(key, str) for key in item):
                raise ValueError('对象字段必须是文本')
            pending.extend((child, depth+1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth+1) for child in item)
        elif not (item is None or type(item) in (str, bool, int) or type(item) is float and math.isfinite(item)):
            raise ValueError('数据含不支持的类型或非有限数字')
    return value


def unique_dict(pairs):
    result = {}
    for key, item in pairs:
        if not isinstance(key, str):
            raise ValueError('对象字段必须是文本')
        if key in result:
            raise ValueError(f'字段重复：{key[:80]}')
        result[key] = item
    return result


def load_yaml(text):
    import yaml
    from yaml.events import AliasEvent, CollectionStartEvent, CollectionEndEvent

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            return unique_dict(self.construct_pairs(node, deep=deep))

    depth = 0
    for count, token in enumerate(yaml.parse(text, Loader=UniqueLoader), 1):
        if isinstance(token, AliasEvent) or getattr(token, 'anchor', None):
            raise ValueError('YAML 不支持锚点和别名')
        if isinstance(token, CollectionStartEvent):
            depth += 1
        elif isinstance(token, CollectionEndEvent):
            depth -= 1
        if depth > 40 or count > 200000:
            raise ValueError('YAML 结构超过限制')
    return yaml.load(text, Loader=UniqueLoader)


def xml_mapping(text):
    if '<!doctype' in text.lower() or '<!entity' in text.lower():
        raise ValueError('XML 不支持 DTD 或实体声明')
    root = XML.fromstring(text)

    def element(node, depth):
        if depth > 35:
            raise ValueError('XML 元素嵌套过深')
        row = {'tag': node.tag}
        if node.attrib:
            row['attributes'] = node.attrib
        if node.text is not None:
            row['text'] = node.text
        if len(node):
            row['children'] = [element(child, depth + 1) for child in node]
        if node.tail is not None:
            row['tail'] = node.tail
        return row

    return element(root, 0)


def csv_rows(text):
    rows = csv.DictReader(StringIO(text), strict=True)
    fields = rows.fieldnames
    if not fields or not all(str(value).strip() for value in fields) or len(fields) != len(set(fields)):
        raise ValueError('CSV 表头必须非空且唯一')
    result = []
    for row in rows:
        if None in row or None in row.values():
            raise ValueError('CSV 存在长度与表头不符的行')
        result.append(row)
        if len(result) * len(fields) > 100000:
            raise ValueError('CSV 超过十万个单元格')
    return result


def load_data(path):
    kind = DATA_EXTENSIONS.get(path.suffix.lower().lstrip('.'))
    if not kind:
        raise ValueError('请选择 JSON、CSV、XML 或 YAML')
    text = read_utf8(path)
    if kind == 'json':
        result = json.loads(text, object_pairs_hook=unique_dict)
    elif kind == 'csv':
        result = csv_rows(text)
    elif kind == 'xml':
        result = xml_mapping(text)
    else:
        result = load_yaml(text)
    return checked_data(result)


def csv_field(value):
    if value is None:
        return ''
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    if isinstance(value, str) and (text.startswith(('\t', '\r', '\n')) or
            text.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠'))):
        return "'" + text
    return text


def object_rows(value):
    if not isinstance(value, list) or not value or not all(isinstance(row, dict) for row in value):
        raise ValueError('表格需要非空的对象数组或有效 CSV')
    return value


def xml_document(data):
    def from_structure(value):
        if set(value) - {'tag', 'attributes', 'text', 'children', 'tail'} or not isinstance(value.get('tag'), str):
            raise ValueError('XML 结构字段无效')
        attrs = value.get('attributes', {})
        if not isinstance(attrs, dict) or not all(isinstance(text, str) for text in attrs.values()):
            raise ValueError('XML 属性必须是文本')
        made = XML.Element(value['tag'], attrs)
        for key in ('text', 'tail'):
            child = value.get(key)
            if child is not None and not isinstance(child, str):
                raise ValueError('XML 文本必须是字符串')
            setattr(made, key, child)
        for child in value.get('children', []):
            if not isinstance(child, dict):
                raise ValueError('XML 子元素无效')
            made.append(from_structure(child))
        return made

    def from_value(parent, value):
        if isinstance(value, dict):
            for key, child in value.items():
                from_value(XML.SubElement(parent, 'entry', {'name': key}), child)
        elif isinstance(value, list):
            for child in value:
                from_value(XML.SubElement(parent, 'item'), child)
        else:
            parent.text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    if isinstance(data, dict) and isinstance(data.get('tag'), str) and not (set(data) - {'tag', 'attributes', 'text', 'children', 'tail'}):
        root = from_structure(data)
    else:
        root = XML.Element('data')
        from_value(root, data)
    raw = XML.tostring(root, encoding='utf-8', xml_declaration=True)
    XML.fromstring(raw)
    return raw


def write_data(path, data, kind, headers=None):
    if kind == 'csv':
        rows = object_rows(data) if headers is None else data
        if headers is None:
            headers = list(dict.fromkeys(key for row in rows for key in row))
        if not headers or any(not key.strip() for key in headers):
            raise ValueError('没有可导出的列')
        with path.open('x', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(map(csv_field, headers))
            writer.writerows([csv_field(row.get(name)) for name in headers] for row in rows)
    elif kind == 'json':
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    elif kind == 'xml':
        path.write_bytes(xml_document(data))
    else:
        import yaml
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')
    return path


@tool('data.convert', '文档', 'JSON / CSV / XML / YAML 转换',
      [param('format', '输出格式', 'json', 'choice', ['json', 'csv', 'xml', 'yaml'])],
      maximum=16, engines=['PyYAML'], description='结构化格式互转。CSV 使用对象数组，XML 保留元素结构。')
def convert_data(ctx, inputs, params):
    target = choice(params, 'format', ('json', 'csv', 'xml', 'yaml'))
    outputs = []
    for index, path in enumerate(inputs, 1):
        ctx.tick(index - 1, len(inputs), path.name)
        outputs.append(write_data(ctx.path(f'{index:03d}-{path.stem}.{target}'), load_data(path), target))
    return outputs


@tool('data.table', '文档', '表格筛选与字段映射',
      [param('column', '筛选字段（可空）', ''), param('comparison', '比较', '包含', 'choice', ['包含', '等于', '不等于']),
       param('query', '匹配值', ''), param('mapping', '字段映射 JSON（可空）', ''),
       param('format', '输出格式', 'csv', 'choice', ['csv', 'json', 'yaml'])],
      maximum=1, engines=['PyYAML'], description='筛选行，并按字段映射选择、排序、重命名输出列。')
def filter_table(ctx, inputs, params):
    rows = object_rows(load_data(inputs[0]))
    fields = list(dict.fromkeys(key for row in rows for key in row))
    column = str(params['column']).strip()
    condition = choice(params, 'comparison', ('包含', '等于', '不等于'))
    needle = str(params['query']).casefold()
    raw = str(params['mapping']).strip()
    mapping = json.loads(raw, object_pairs_hook=unique_dict) if raw else {name: name for name in fields}
    if (not isinstance(mapping, dict) or not mapping or any(key not in fields for key in mapping)
            or not all(isinstance(name, str) and name.strip() for name in mapping.values())
            or len(set(mapping.values())) != len(mapping)):
        raise ValueError('字段映射需要有效的旧字段和唯一的新字段')
    if column and column not in fields:
        raise ValueError(f'找不到筛选字段：{column}')
    output = []
    for row in rows:
        ctx.check()
        item = str(row.get(column, '')).casefold()
        matches = needle in item if condition == '包含' else item == needle if condition == '等于' else item != needle
        if not column or matches:
            output.append({target: row.get(key) for key, target in mapping.items()})
    ext = choice(params, 'format', ('csv', 'json', 'yaml'))
    return [write_data(ctx.path(f'已筛选.{ext}'), output, ext, list(mapping.values()))]


def safe_expression(value):
    import regex

    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise ValueError('正则表达式长为 1–512 字符')
    try:
        return regex.compile(value)
    except regex.error as error:
        raise ValueError(f'正则表达式无效：{str(error)[:240]}') from None


def regex_replace(pattern, replacement, text, limit=.25):
    import regex

    try:
        return pattern.sub(replacement, text, timeout=limit)
    except TimeoutError:
        raise ValueError('正则执行超时，请缩小范围或简化表达式') from None
    except (regex.error, IndexError) as error:
        raise ValueError(f'正则替换无效：{str(error)[:240]}') from None


@tool('text.regex', '文档', '正则批量替换',
      [param('pattern', '正则表达式', ''), param('replacement', '替换为', '')],
      maximum=16, engines=['regex'], description='对 UTF-8 或带 BOM 的 UTF-16 文本做受时限的正则替换，输出副本。')
def replace_regex(ctx, inputs, params):
    pattern = safe_expression(params['pattern'])
    replacement = str(params['replacement'])
    if len(replacement) > 1024:
        raise ValueError('替换字符串最多 1024 个字符')
    outputs = []
    for index, path in enumerate(inputs, 1):
        ctx.tick(index - 1, len(inputs), path.name)
        source = read_utf8(path, 512 * 1024).replace('\r\n', '\n').replace('\r', '\n')
        text = regex_replace(pattern, replacement, source)
        if len(text) > 8 * 1024**2:
            raise ValueError('正则替换结果过长')
        target = ctx.path(f'{index:03d}-{path.stem}.txt')
        target.write_text(text, encoding='utf-8', newline='\n')
        outputs.append(target)
    return outputs


@tool('text.detect_encoding', '文档', '文本编码与 BOM 检测', maximum=32, engines=['charset-normalizer'],
      description='核对 BOM 和 UTF-8，再给出样本推测、相容性及置信提示。')
def detect_encoding(ctx, inputs, params):
    from charset_normalizer import from_bytes

    candidates = ((codecs.BOM_UTF8, 'utf-8-sig'), (codecs.BOM_UTF32_LE, 'utf-32-le'),
                  (codecs.BOM_UTF32_BE, 'utf-32-be'), (codecs.BOM_UTF16_LE, 'utf-16-le'),
                  (codecs.BOM_UTF16_BE, 'utf-16-be'))
    rows = []
    for path in inputs:
        ctx.check()
        if not path.is_file():
            raise ValueError('请选择待检测的文本文件')
        with extended_path(path).open('rb') as stream:
            sample = stream.read(262144)
        fixed = next((name for marker, name in candidates if sample.startswith(marker)), None)
        if fixed:
            rows.append(dict(name=path.name, encoding=fixed, evidence='bom'))
            continue
        try:
            codecs.getincrementaldecoder('utf-8')().decode(sample, final=len(sample)<262144)
            if b'\0' not in sample:
                rows.append(dict(name=path.name, encoding='utf-8', evidence='ascii' if sample.isascii() else 'utf8'))
                continue
        except UnicodeDecodeError:
            pass
        matches = from_bytes(sample, cp_isolation=('gb18030', 'big5', 'shift_jis', 'cp1252', 'utf_16_le', 'utf_16_be'))
        best = matches.best()
        rows.append(dict(name=path.name, encoding=best.encoding if best else None,
                         coherence=round(best.coherence, 3) if best else None,
                         evidence='heuristic' if best else 'unknown'))
    return report(ctx, '编码检测.json', rows)
