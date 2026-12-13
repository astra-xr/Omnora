"""Bounded plain-text concatenation with an anonymous line index."""

import json

from .core import choice, extended_path, param, tool, truth

MAX_BYTES = 16 * 1024**2
ENCODINGS = ('utf-8', 'gb18030', 'utf-16')


@tool('text.join_with_index', '文档', '合并文本与行号索引', [
    param('encoding', '源文件编码（UTF-16 须有 BOM）', 'utf-8', 'choice', list(ENCODINGS)),
    param('blank_line', '在非空文件之间留一空行', 'false', 'bool'),
], minimum=2, maximum=32, description='按输入顺序合并 TXT，输出 UTF-8 及匿名 JSON 行号索引；源文件不变。')
def join_with_index(ctx, inputs, params):
    encoding = choice(params, 'encoding', ENCODINGS)
    separation = truth(params.get('blank_line', 'false'))
    codec = 'utf-8-sig' if encoding == 'utf-8' else encoding
    remaining = MAX_BYTES
    chunks, records = [], []
    lines = 0
    for number, source in enumerate(inputs, 1):
        ctx.tick(number - 1, len(inputs), f'读取第 {number} 份文本')
        if source.suffix.lower() != '.txt':
            raise ValueError(f'第 {number} 个输入须为 TXT 文件')
        path = extended_path(source)
        try:
            if not path.is_file():
                raise OSError()
            with path.open('rb') as stream:
                raw = stream.read(remaining + 1)
        except OSError:
            raise ValueError(f'无法读取第 {number} 个输入') from None
        if len(raw) > remaining:
            raise ValueError('源文本总大小不得超过 16 MiB')
        remaining -= len(raw)
        if raw and encoding == 'utf-16' and not raw.startswith((b'\xff\xfe', b'\xfe\xff')):
            raise ValueError(f'第 {number} 个输入缺少 UTF-16 BOM')
        try:
            text = raw.decode(codec) if raw else ''
        except UnicodeError:
            raise ValueError(f'第 {number} 个输入不是所选编码') from None
        if '\0' in text:
            raise ValueError(f'第 {number} 个输入含 NUL，不是支持的纯文本')
        text = text.replace('\r\n', '\n').replace('\r', '\n')
        if not text:
            records.append(dict(input=number, start_line=None, end_line=None))
            continue
        if lines and separation:
            chunks.append('\n')
            lines += 1
        if not text.endswith('\n'):
            text += '\n'
        start = lines + 1
        lines += text.count('\n')
        records.append(dict(input=number, start_line=start, end_line=lines))
        chunks.append(text)
    ctx.tick(len(inputs), len(inputs), '生成合并文件与行号索引')
    output = ctx.path('merged.txt')
    index = ctx.path('line-index.json')
    with extended_path(output).open('x', encoding='utf-8', newline='\n') as stream:
        for chunk in chunks:
            ctx.check()
            stream.write(chunk)
    with extended_path(index).open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(dict(total_lines=lines, sources=records), stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    return [output, index]
