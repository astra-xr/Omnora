"""Normalize physical line endings without recoding or modifying the source."""

import codecs

from .core import choice, extended_path, param, tool
from .file_snapshot import read_stable_file
from .text_source import BINARY_CONTROLS, NON_TEXT_SIGNATURES, local_text_path


EXTENSIONS = frozenset({'.txt', '.text', '.log', '.md', '.markdown', '.mdown', '.mkd'})
MAX_BYTES = 16 * 1024**2
# Doubling LF/CR to CRLF plus at most one new separator at the very end.
MAX_OUTPUT = 2 * MAX_BYTES + 4
BLOCK_SIZE = 256 * 1024
ENCODINGS = ('自动', 'UTF-8', 'UTF-16 BOM', 'GB18030')
ENDINGS = ('LF', 'CRLF')
FINAL_POLICIES = ('保留', '缺少时补齐', '去掉最后一个')
LOCAL_ONLY = '统一文本换行只接受本机文件及输出目录，不支持网址、设备或网络共享'
CHANGED = '文本在读取期间发生变化或不是普通文件，请重新选择'
_BOMS = ((codecs.BOM_UTF8, 'utf-8', 'utf-8'), (codecs.BOM_UTF16_LE, 'utf-16-le', 'utf-16 bom'),
         (codecs.BOM_UTF16_BE, 'utf-16-be', 'utf-16 bom'))


def local_path(value, *, allow_missing=False):
    return local_text_path(value, allow_missing=allow_missing, message=LOCAL_ONLY)


def _encoding(prefix, selected):
    if prefix.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        raise ValueError('统一换行不支持 UTF-32，请先另存为 UTF-8')
    for marker, codec, selection in _BOMS:
        if prefix.startswith(marker):
            if selected not in ('自动', selection):
                raise ValueError('所选编码与文件的 BOM 不匹配，请选自动或匹配的编码')
            return codec, marker
    if selected == 'utf-16 bom':
        raise ValueError('UTF-16 文本需要字节序标记（BOM）')
    return ('gb18030' if selected == 'gb18030' else 'utf-8'), b''


def _rewrite(ctx, source, target, remaining, codec, marker, ending, policy):
    preserve_bytes = codec in ('utf-8', 'gb18030')
    # CR and LF bytes cannot occur inside valid UTF-8 or GB18030 multibyte
    # characters. Preserve all other original bytes (even a noncanonical
    # representation). UTF-16 must be matched on decoded code boundaries.
    cr, lf = (b'\r', b'\n') if preserve_bytes else ('\r', '\n')
    pair = cr + lf
    desired = lf if ending == 'LF' else pair
    pending = cr[:0]
    decoder = codecs.getincrementaldecoder(codec)(errors='strict')
    before = dict(crlf=0, lf=0, cr=0)
    separator_count = written = 0
    final_change = 'unchanged'

    def write(data):
        nonlocal written
        size = len(data)
        if written + size > MAX_OUTPUT:
            raise ValueError('统一换行后超出输出大小上限')
        if size and target.write(data) != size:
            raise OSError('文本结果未写入完整')
        written += size

    write(marker)
    while remaining:
        ctx.check()
        count = min(BLOCK_SIZE, remaining)
        raw = source.read(count)
        if len(raw) != count:
            raise ValueError(CHANGED)
        remaining -= count
        try:
            decoded = decoder.decode(raw, final=not remaining)
        except UnicodeError:
            raise ValueError('文本内容与所选编码不符；若为 GB18030，请明确选择该编码') from None
        if BINARY_CONTROLS.search(decoded):
            raise ValueError('文件包含二进制内容或不支持的控制字符')
        chunk, pending = pending + (raw if preserve_bytes else decoded), cr[:0]
        if remaining and chunk.endswith(cr):
            # The next block can start with LF; count it together with CR.
            chunk, pending = chunk[:-1], cr
        crlf = chunk.count(pair)
        line_feeds = chunk.count(lf)
        returns = chunk.count(cr)
        before['crlf'] += crlf
        before['lf'] += line_feeds - crlf
        before['cr'] += returns - crlf
        separator_count += line_feeds + returns - crlf
        if ending == 'LF':
            converted = chunk.replace(pair, lf).replace(cr, lf)
        else:
            converted = chunk.replace(pair, lf).replace(cr, lf).replace(lf, pair)
        if not remaining:
            last_separator = converted.endswith(desired)
            if policy == '去掉最后一个' and last_separator:
                converted = converted[:-len(desired)]
                separator_count -= 1
                final_change = 'removed'
            elif policy == '缺少时补齐' and not last_separator:
                # This loop only runs for a nonempty body. Empty/BOM-only
                # input remains empty rather than creating a blank line.
                converted += desired
                separator_count += 1
                final_change = 'added'
        write(converted if preserve_bytes else converted.encode(codec))
    return dict(encoding=codec, bom=bool(marker), before=before,
                after=dict(ending=ending, count=separator_count), final_change=final_change)


@tool('text.normalize_newlines', '文档', '统一文本换行', [
    param('encoding', '源编码（不会转码）', ENCODINGS[0], 'choice', list(ENCODINGS)),
    param('ending', '统一换行符', ENDINGS[0], 'choice', list(ENDINGS)),
    param('final_break', '文末换行', FINAL_POLICIES[0], 'choice', list(FINAL_POLICIES)),
], maximum=1, description='将 TXT、日志或 Markdown 内的 CRLF、LF、CR 统一为 LF 或 CRLF，'
                          '按需要调整最后一个换行，保留源编码及后缀，另存副本。')
def normalize_newlines(ctx, inputs, params):
    selected = choice(params, 'encoding', tuple(value.lower() for value in ENCODINGS))
    ending = choice(params, 'ending', tuple(value.lower() for value in ENDINGS)).upper()
    policy = choice(params, 'final_break', FINAL_POLICIES)
    source = local_path(str(inputs[0]))
    if source.suffix.lower() not in EXTENSIONS:
        raise ValueError('请选择 TXT、TEXT、LOG 或 Markdown 文件（MD、MARKDOWN、MDOWN、MKD）')
    local_path(str(ctx.root))
    ctx.tick(0, 2, '检查本机文本及编码')
    with read_stable_file(source, CHANGED, validate=local_path) as (stream, size):
        if size > MAX_BYTES:
            raise ValueError('单份源文本不得超过 16 MiB')
        probe = min(16, size)
        prefix = stream.read(probe)
        if len(prefix) != probe:
            raise ValueError(CHANGED)
        if prefix.startswith(NON_TEXT_SIGNATURES):
            raise ValueError('文件内容不是可处理的纯文本')
        codec, marker = _encoding(prefix, selected)
        stream.seek(len(marker))
        ctx.tick(1, 2, '正在统一物理换行')
        output = ctx.path('normalized-newlines' + source.suffix)
        with extended_path(output).open('xb') as dest:
            metadata = _rewrite(ctx, stream, dest, size - len(marker), codec, marker, ending, policy)
        ctx.check()
    ctx.result_details[output] = dict(newline_normalization=metadata)
    ctx.tick(2, 2, '已统一换行并核对源文件')
    return [output]
