"""Index the PDF catalog's display labels without inspecting page contents."""

from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject

from .core import extended_path, report, tool
from .pdf_duplex_interleave import MAX_BYTES, MAX_PAGES, file_token

MAX_LENGTH = 256
MAX_START = 1_000_000_000
MAX_DEPTH = 16
ROMAN = ((1000, 'M'), (900, 'CM'), (500, 'D'), (400, 'CD'), (100, 'C'), (90, 'XC'),
         (50, 'L'), (40, 'XL'), (10, 'X'), (9, 'IX'), (5, 'V'), (4, 'IV'), (1, 'I'))
STYLES = {'/D', '/R', '/r', '/A', '/a', None}


def bad_tree():
    return ValueError('PDF 页码标签（PageLabels）结构无效，无法可靠地生成索引')


def resolve(obj):
    return obj.get_object() if hasattr(obj, 'get_object') else obj


def label_ranges(ctx, raw, count):
    ranges, visited = [], set()

    def walk(ref, depth):
        ctx.check()
        node = resolve(ref)
        if (not isinstance(node, DictionaryObject) or id(node) in visited or depth > MAX_DEPTH
                or len(visited) >= 2 * count + MAX_DEPTH):
            raise bad_tree()
        visited.add(id(node))
        if ('/Nums' in node) == ('/Kids' in node):
            raise bad_tree()
        first = len(ranges)
        if '/Nums' in node:
            items = resolve(node.get('/Nums'))
            if (not isinstance(items, ArrayObject) or not items or len(items) % 2
                    or len(items) // 2 + len(ranges) > count):
                raise bad_tree()
            for key, definition in zip(items[::2], items[1::2]):
                ctx.check()
                index, value = resolve(key), resolve(definition)
                if (not isinstance(index, int) or not 0 <= index < count
                        or (ranges and index <= ranges[-1][0]) or not isinstance(value, DictionaryObject)):
                    raise bad_tree()
                style = resolve(value.get('/S'))
                prefix = resolve(value.get('/P', TextStringObject('')))
                start = resolve(value.get('/St', 1))
                if ((style is not None and not isinstance(style, NameObject)) or style not in STYLES
                        or not isinstance(prefix, TextStringObject) or len(prefix) > MAX_LENGTH
                        or not isinstance(start, int) or not 1 <= start <= MAX_START):
                    raise bad_tree()
                try:
                    prefix.encode('utf-8')
                except UnicodeEncodeError:
                    raise bad_tree() from None
                ranges.append((index, style, str(prefix), start))
        else:
            children = resolve(node.get('/Kids'))
            if not isinstance(children, ArrayObject) or not 1 <= len(children) <= count:
                raise bad_tree()
            for child in children:
                walk(child, depth + 1)
        if depth or '/Limits' in node:
            limits = resolve(node.get('/Limits'))
            if (not isinstance(limits, ArrayObject) or len(limits) != 2
                    or not all(isinstance(resolve(k), int) for k in limits)
                    or [resolve(k) for k in limits] != [ranges[first][0], ranges[-1][0]]):
                raise bad_tree()

    walk(raw, 0)
    if not ranges or ranges[0][0] != 0:
        raise bad_tree()
    return ranges


def label_text(style, prefix, number):
    if style == '/D':
        suffix = str(number)
    elif style in ('/A', '/a'):
        repetitions, index = divmod(number - 1, 26)
        if repetitions >= MAX_LENGTH:
            raise ValueError('PDF 页码标签过长，未生成报告')
        suffix = chr(ord('A' if style == '/A' else 'a') + index) * (repetitions + 1)
    elif style in ('/R', '/r'):
        if number >= (MAX_LENGTH + 1) * 1000:
            raise ValueError('PDF 页码标签过长，未生成报告')
        pieces = []
        for value, token in ROMAN:
            repeats, number = divmod(number, value)
            pieces.append(token * repeats)
        suffix = ''.join(pieces)
        if style == '/r':
            suffix = suffix.lower()
    else:
        suffix = ''
    label = prefix + suffix
    if len(label) > MAX_LENGTH:
        raise ValueError('PDF 页码标签过长，未生成报告')
    return label


def build_label_index(ctx, document, count):
    root = document.trailer['/Root']
    explicit = '/PageLabels' in root
    ranges = label_ranges(ctx, root.raw_get('/PageLabels'), count) if explicit else [(0, '/D', '', 1)]
    rows, active = [], 0
    for index in range(count):
        ctx.check()
        if active + 1 < len(ranges) and ranges[active + 1][0] == index:
            active += 1
        first, style, prefix, start = ranges[active]
        rows.append({'physical_page': index + 1, 'page_label': label_text(style, prefix, index - first + start)})
    return {'version': 1, 'page_count': count,
            'label_source': 'pdf_page_labels' if explicit else 'physical_index_fallback', 'pages': rows}


@tool('pdf.page_labels_index', 'PDF', 'PDF 页码标签索引', maximum=1, engines=['pypdf'],
      description='导出实际页序和 PDF 显示标签，例如 i、ii 或 A-1。无标签时用从 1 开始的页序。'
                  '不读取页面正文或页脚，不记录源文件名或路径；显式标签内容可能包含自定义文本。')
def pdf_page_labels(ctx, inputs, _params):
    source = extended_path(inputs[0])
    if source.suffix.lower() != '.pdf' or not source.is_file():
        raise ValueError('请选择一份普通 PDF 文件')
    token = file_token(source)
    if not 0 < token[2] <= MAX_BYTES:
        raise ValueError('请选择不超过 256 MiB 的非空 PDF')
    with source.open('rb') as stream:
        pdf = PdfReader(stream)
        if pdf.is_encrypted:
            raise ValueError('请先解密 PDF 再生成页码标签索引')
        declared = pdf.trailer['/Root']['/Pages'].get('/Count')
        if isinstance(declared, int) and declared > MAX_PAGES:
            raise ValueError('页码标签索引最多支持 1500 页 PDF')
        count = len(pdf.pages)
        if not 1 <= count <= MAX_PAGES:
            raise ValueError('页码标签索引支持 1–1500 页 PDF')
        result = build_label_index(ctx, pdf, count)
    ctx.check()
    if file_token(source) != token:
        raise ValueError('源 PDF 在处理期间发生变化，请重试')
    return report(ctx, 'page-labels.json', result)
