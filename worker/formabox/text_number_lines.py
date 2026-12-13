"""Number physical text lines without changing their content or line endings."""

import codecs
import os
import re
from stat import S_ISREG

from .core import choice, extended_path, integer, param, tool
from .text_extract_lines import ENCODINGS, MAX_BYTES, MAX_LINES, MAX_OUTPUT, file_stamp

LINE = re.compile(r'[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+\Z')


@tool('text.number_lines', '文档', '文本添加行号', [
    param('start', '起始编号', '1', 'number'),
    param('pad', '编号最小位数（左侧补零）', '1', 'number'),
    param('separator', '编号后的分隔符', 'tab', 'choice', ['tab', '空格', '冒号']),
    param('blank', '空白行也添加编号', 'true', 'bool'),
    param('encoding', '源文件编码（UTF-16 须有 BOM）', 'utf-8', 'choice', list(ENCODINGS)),
], maximum=1, description='给 TXT 添加物理行号，可选起始编号与分隔符。保留原换行、空白和文本内容，输出新 UTF-8 BOM 文件。')
def number_lines(ctx, inputs, p):
    source = extended_path(inputs[0])
    if source.suffix.lower() != '.txt':
        raise ValueError('请选择 TXT 文件')
    start = integer(p, 'start', 1, MAX_LINES)
    pad = integer(p, 'pad', 1, 8)
    sep = {'tab': '\t', '空格': ' ', '冒号': ': '}[choice(p, 'separator', ('tab', '空格', '冒号'))]
    include_blank = choice(p, 'blank', ('true', 'false')) == 'true'
    encoding = ENCODINGS[choice(p, 'encoding', tuple(ENCODINGS))]
    if not source.is_file():
        raise ValueError('请选择普通 TXT 文件')
    ctx.check()
    with source.open('rb') as f:
        initial = os.fstat(f.fileno())
        if not S_ISREG(initial.st_mode) or initial.st_size > MAX_BYTES:
            raise ValueError('请输入不超过 16 MiB 的普通 TXT 文件')
        raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('源文件超过 16 MiB 上限')
        if file_stamp(os.fstat(f.fileno())) != file_stamp(initial):
            raise ValueError('源文件在读取期间变化，请重试')
    if encoding == 'gb18030' and raw.startswith(codecs.BOM_UTF8):
        raise ValueError('文件含 UTF-8 BOM，请选择 utf-8')
    if encoding == 'utf-16' and not raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        raise ValueError('UTF-16 文件必须包含 BOM')
    try:
        text = raw.decode(encoding)
    except UnicodeError:
        raise ValueError('源文本不符合所选编码') from None
    if '\0' in text:
        raise ValueError('源文本含 NUL 空字符')
    if not text:
        raise ValueError('TXT 没有可编号的内容')
    ctx.tick(0, 1, '正在添加文本行号')
    output = ctx.path('numbered-lines.txt')
    written = len(codecs.BOM_UTF8)
    with extended_path(output).open('xb') as f:
        f.write(codecs.BOM_UTF8)
        for pos, match in enumerate(LINE.finditer(text)):
            if pos % 256 == 0:
                ctx.check()
            if pos >= MAX_LINES:
                raise ValueError('TXT 最多支持 100 万行')
            line = match[0]
            # Blank lines still consume their physical line numbers so this
            # copy can be used with the extract-lines tool and original file.
            prefix = str(start + pos).zfill(pad) + sep if include_blank or line.strip() else ''
            encoded = (prefix + line).encode('utf-8')
            written += len(encoded)
            if written > MAX_OUTPUT:
                raise ValueError('加入编号后的文件超过 32 MiB 上限')
            f.write(encoded)
    if file_stamp(source.stat()) != file_stamp(initial):
        raise ValueError('源文件在编号期间变化，请重试')
    return [output]
