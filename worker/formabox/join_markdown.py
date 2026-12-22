"""Join independent local notes, or reassemble the selected numbered sections verbatim."""

from codecs import BOM_UTF8
from io import BytesIO
import re
import stat

from .core import choice, extended_path, param, tool
from .file_snapshot import file_stamp, transfer_stable_file
from .protocol import InvalidRequest
from .split_markdown import (BLOCK, CHANGED, EXTENSIONS, MAX_BYTES, MAX_PARTS,
                             check_markdown, check_section_boundaries)
from .text_source import local_text_path


LOCAL_ONLY = 'Markdown 合并只接受本机文件及输出目录，不支持网址、设备或网络共享'
SEQUENCE = '原样拼回需要同一目录中从 section-001.md 起连续编号的文件，请按编号升序选择，不含 JSON 索引'


def local_path(value, *, allow_missing=False):
    try:
        path = local_text_path(value, allow_missing=allow_missing, message=LOCAL_ONLY)
        if not allow_missing:
            mode = path.stat().st_mode
            if not stat.S_ISREG(mode) and not stat.S_ISDIR(mode):
                raise InvalidRequest('请选择普通文件')
        return path
    except InvalidRequest:
        raise
    except FileNotFoundError:
        raise FileNotFoundError('所需文件或目录不存在，可能已被移动或删除') from None
    except PermissionError as exc:
        if getattr(exc, 'winerror', None) in (32, 33):
            import errno
            raise OSError(errno.EBUSY, '文件正被其他程序占用') from None
        raise PermissionError('没有权限读取所选文件或目录') from None
    except OSError as exc:
        raise OSError(exc.errno, '无法访问所选本机路径') from None
    except (ValueError, RuntimeError):
        raise InvalidRequest('请检查本机路径是否可访问，不支持链接或重解析点') from None


def _sources(ctx, inputs, reassemble):
    sources, identities = [], set()
    total = 0
    for number, item in enumerate(inputs, 1):
        ctx.check()
        path = local_path(str(item))
        if reassemble and (path.parent != inputs[0].parent or path.name != f'section-{number:03d}.md'):
            raise ValueError(SEQUENCE)
        if path.suffix.lower() not in EXTENSIONS:
            raise ValueError(f'第 {number} 份请选 Markdown 文件（MD、MARKDOWN、MDOWN、MKD）')
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f'第 {number} 份不是普通文件')
        identity = (info.st_dev, info.st_ino) if info.st_ino else path
        if identity in identities:
            raise ValueError(f'第 {number} 份与前面重复，请核对输入')
        identities.add(identity)
        total += info.st_size
        if total > MAX_BYTES:
            raise ValueError('Markdown 源文件合计不得超过 16 MiB')
        sources.append((path, info))
    return sources


def _separator(left, right):
    # Two physical breaks, counting existing breaks on *both* sides. In
    # particular, a lone CR followed by LF would form just one CRLF.
    tail = re.search(rb'[\r\n]*\Z', left[-4:])[0]
    head = re.match(rb'[\r\n]*', right[:4])[0]
    breaks = len((tail + head).replace(b'\r\n', b'\n'))
    ending = b'\r\n' if tail.endswith(b'\r\n') else b'\r' if tail.endswith(b'\r') else b'\n'
    return ending * max(0, 2 - breaks)


def _merge(ctx, sources, reassemble, total):
    merged, offsets, hashes = bytearray(), [], []
    for index, (path, info) in enumerate(sources):
        ctx.tick(index, total, f'正在读取第 {index + 1}/{len(sources)} 份 Markdown')
        with BytesIO() as buffer:
            _, digest = transfer_stable_file(ctx, path, CHANGED, expected=info, validate=local_path,
                                             sink=buffer, hash_bytes=True)
            raw = buffer.getvalue()
        hashes.append(digest)
        if not raw or raw == BOM_UTF8:
            raise ValueError(f'第 {index + 1} 份没有正文')
        if reassemble:
            offsets.append(len(merged))
        else:
            try:
                start = check_markdown(raw)
            except ValueError as error:
                raise ValueError(f'第 {index + 1} 份：{error}') from None
            if index:
                raw = raw[start:]
                merged.extend(_separator(merged, raw))
        merged.extend(raw)
    if reassemble:
        check_section_boundaries(ctx, merged, offsets)
    return merged, hashes


@tool('doc.join_markdown', '文档', 'Markdown 合并', [
    param('reassemble', '按拆分编号原样拼回（不补空行）', 'false', 'bool'),
], minimum=2, maximum=MAX_PARTS, description='按输入顺序合并 UTF-8 Markdown 笔记，篇间补足空行。'
                                            '也可核对连续编号和标题边界，原样拼接所选章节。')
def join_markdown(ctx, inputs, params):
    reassemble = choice(params, 'reassemble', ('true', 'false')) == 'true'
    local_path(str(ctx.root))
    total = len(inputs) * 2 + 1
    try:
        sources = _sources(ctx, inputs, reassemble)
        merged, hashes = _merge(ctx, sources, reassemble, total)
    except OSError:
        raise ValueError(CHANGED) from None

    ctx.tick(len(inputs), total, '正在另存合并副本')
    output = ctx.path('joined.md')
    view = memoryview(merged)
    with extended_path(output).open('xb') as dest:
        for offset in range(0, len(view), BLOCK):
            ctx.check()
            chunk = view[offset:offset + BLOCK]
            if dest.write(chunk) != len(chunk):
                raise OSError('Markdown 合并结果未写入完整')

    # Reopen and hash every source, including its original BOM. A size and
    # timestamp check alone would miss edits on some filesystems.
    try:
        for index, (path, info) in enumerate(sources):
            ctx.tick(len(inputs) + 1 + index, total, f'正在复核第 {index + 1}/{len(inputs)} 份原件')
            _, digest = transfer_stable_file(ctx, path, CHANGED, expected=info,
                                             validate=local_path, hash_bytes=True)
            if digest != hashes[index]:
                raise ValueError(CHANGED)
        if any(file_stamp(path.stat()) != file_stamp(info) for path, info in sources):
            raise ValueError(CHANGED)
    except OSError:
        raise ValueError(CHANGED) from None
    ctx.tick(total, total, f'已合并所选的 {len(inputs)} 份 Markdown')
    return [output]
