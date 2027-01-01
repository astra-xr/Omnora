"""Validate raw pixels from isolated PDF renderers and workbench image decoders."""
from contextlib import closing, contextmanager
import errno
from itertools import islice
import json
from math import ceil
import shutil
import tempfile
import time
import os
from pathlib import Path

from .core import EngineFailed, checked_path
from .file_snapshot import read_stable_file, transfer_stable_file
from .office_sandbox import copy_runtime, packaged_broker, python_files
from .pdf_raster import (MAX_BATCH, MAX_PAGES, MAX_PIXELS, METADATA_MODES, dimensions,
                         sample_geometry, selection_count, selected_pages)

REJECT = '隔离渲染结果不完整或格式无效，未交付图片'


class EncryptedPDF(ValueError):
    pass


class InvalidPDF(ValueError):
    pass


@contextmanager
def _parser_directory():
    # Closing a broker job can race Windows releasing a mapped DLL. Do not
    # let a transient sharing violation mask the timeout or cancellation.
    path = Path(tempfile.mkdtemp(prefix='omnora-parser-'))
    identity = path.lstat()
    try:
        yield path
    finally:
        for delay in (0, .05, .1, .2, .4, .8, 1.6):
            if delay:
                time.sleep(delay)
            try:
                if not os.path.samestat(identity, path.lstat()):
                    raise EngineFailed('隔离临时目录已被替换，已停止清理')
                shutil.rmtree(path)
                break
            except FileNotFoundError:
                if not path.exists():
                    break
                raise
            except PermissionError:
                if delay == 1.6:
                    raise


@contextmanager
def _workspace(ctx, broker, source, mode=None, *, reader_action=None, expected=None):
    ctx.check()
    if expected is None:
        expected = source.lstat()
    with _parser_directory() as temp:
        root = checked_path(str(temp))
        (root / 'out').mkdir()
        package = broker.parent
        image = mode == 'image'
        transform = reader_action in ('transform', 'check-transform')
        packages = {'PIL'} if image else {'pypdfium2', 'pypdfium2_raw', 'pypdfium2_cfg'}
        if transform:
            packages.clear()
        if mode in METADATA_MODES or reader_action in ('page-labels', 'preflight', 'export', 'extract-pages', 'verify-copy', 'transform', 'check-transform'):
            packages.add('pypdf')
        copy_runtime(ctx, package / 'python', root / 'runtime',
                     lambda rel, folder: python_files(rel, folder, packages),
                     zip_stdlib=True)
        (root / 'worker').mkdir()
        modules = {'__init__.py', 'office_guard.py'}
        if reader_action:
            modules.update(('core.py', 'protocol.py'))
            if transform:
                modules.update(('pdfops.py', 'pdf_raster.py', 'pdf_transform.py'))
            else:
                modules.add('pdfreader.py')
            if reader_action == 'page-labels':
                modules.update(('pdf_page_labels_index.py', 'pdf_duplex_interleave.py'))
        else:
            modules.add('image_thumbnail.py' if image else 'pdf_raster.py')
        copy_runtime(ctx, package / 'worker/formabox', root / 'worker/formabox',
                     lambda rel, folder: not folder and rel.name in modules)
        if shutil.disk_usage(root).free < expected.st_size:
            raise OSError(errno.ENOSPC, '隔离副本需要更多临时空间')
        with (root / ('document.image' if image else 'document.pdf')).open('xb') as stream:
            transfer_stable_file(ctx, source, '输入在复制期间已变化', expected=expected, sink=stream)
        yield root


def _request(ctx, broker, root, mode=None, selection='', offset=0):
    operation = ('thumbnail', '.image') if mode == 'image' else ('raster', '.pdf')
    args = [broker, '--parser', '-I', '-B', '-X', 'utf8', '-m', 'formabox.office_guard', *operation]
    (root / 'request.json').write_text(json.dumps([mode, str(selection), offset]), encoding='ascii')
    with tempfile.TemporaryFile() as stream:
        try:
            ctx.run(args, cwd=root, timeout=20 if mode is None else 180, stdout_file=stream)
        except EngineFailed:
            raise EngineFailed('无法启动或完成隔离渲染，请检查安装和临时目录') from None
        ctx.check()
        stream.seek(0)
        data = stream.read(8193)
    if len(data) > 8192:
        raise EngineFailed(REJECT)
    try:
        result = json.loads(data.decode('ascii'))
    except (ValueError, RecursionError):
        raise EngineFailed(REJECT) from None
    if result == 'encrypted':
        raise EncryptedPDF('PDF 已加密，请先提供未加密副本')
    if result == 'invalid':
        raise InvalidPDF('无法读取 PDF，请检查文档是否完整')
    if result == 'oversized':
        raise ValueError('页面渲染像素过大，请降低 DPI')
    if result == 'space':
        raise OSError(errno.ENOSPC, '渲染临时空间不足')
    if mode == 'image':
        if result == 'too_large':
            raise ValueError('图片像素数过大，请选择不超过 8000 万像素的图片')
        if result == 'multiple':
            raise ValueError('此图片含多帧，请先拆分；不静默丢弃帧')
        if result == 'bad_image':
            raise ValueError('无法读取图片，请检查文件是否完整或转成 PNG、JPEG 后重试')
    if not (type(result) is list and len(result) == 2 and type(result[0]) is int
            and 0 < result[0] <= 2**31 - 1 and type(result[1]) is list and len(result[1]) <= MAX_PAGES):
        raise EngineFailed(REJECT)
    return result


def isolated_count(ctx, path):
    broker = packaged_broker()
    if broker is None:
        return None
    with _workspace(ctx, broker, path) as root:
        count, rows = _request(ctx, broker, root)
        if rows:
            raise EngineFailed(REJECT)
        return count


def _validate_rows(rows, expected, mode, offset):
    if not rows or len(rows) > len(expected):
        raise EngineFailed(REJECT)
    size = 0
    details = []
    fields = 7 if mode in METADATA_MODES else 3
    for index, row in zip(expected, rows):
        if not (type(row) is list and len(row) == fields and all(type(n) is int for n in row[:3])):
            raise EngineFailed(REJECT)
        number, width, height = row[:3]
        if number != index or min(width, height) < 1 or width * height > MAX_PIXELS:
            raise EngineFailed(REJECT)
        info = None
        if mode in METADATA_MODES:
            try:
                scale, info = sample_geometry(mode, row[3:], offset + len(details))
            except (ValueError, OverflowError):
                raise EngineFailed(REJECT) from None
            if (width, height) != (ceil(row[3] * scale), ceil(row[4] * scale)):
                raise EngineFailed(REJECT)
        elif isinstance(mode, dict) and (width > 161 or height > 211):
            raise EngineFailed(REJECT)
        elif mode == 'image' and (width > 160 or height > 210):
            raise EngineFailed(REJECT)
        details.append(info)
        size += width * height * 3
        if size > MAX_BATCH:
            raise EngineFailed(REJECT)
    return size, details


def isolated_pages(ctx, broker, source, mode, selection=''):
    """Yield one verified image at a time. Callers close the iterator on early exit."""
    from PIL import Image
    with _workspace(ctx, broker, source, mode) as root:
        offset = 0
        total = count = None
        while total is None or offset < total:
            actual, rows = _request(ctx, broker, root, mode, selection, offset)
            if count is None:
                count = actual
                total = selection_count(mode, selection, count)
            elif count != actual:
                raise EngineFailed(REJECT)
            expected = list(islice(selected_pages(selection, count, offset), MAX_PAGES))
            size, details = _validate_rows(rows, expected, mode, offset)
            raw = root / 'out/pages.rgb'
            with read_stable_file(raw, REJECT) as (stream, length):
                if length != size:
                    raise EngineFailed(REJECT)
                for row, info in zip(rows, details):
                    index, width, height = row[:3]
                    ctx.check()
                    data = stream.read(width * height * 3)
                    if len(data) != width * height * 3:
                        raise EngineFailed(REJECT)
                    with Image.frombytes('RGB', (width, height), data) as image:
                        del data
                        yield index, image, info, total
                    offset += 1
            raw.unlink()


def _local(ctx, source, dpi, selection, save):
    import pypdfium2 as pdfium
    scale = dpi / 72
    with closing(pdfium.PdfDocument(str(source))) as doc:
        total = selection_count(dpi, selection, len(doc))
        for offset, index in enumerate(selected_pages(selection, len(doc))):
            ctx.check()
            with closing(doc[index]) as page:
                dimensions(page, scale)
                with closing(page.render(scale=scale)) as bitmap, bitmap.to_pil() as image:
                    save(image, offset, total, index)


def render_documents(ctx, inputs, dpi, selection):
    broker = packaged_broker()
    outputs = []
    for number, source in enumerate(inputs, 1):
        def save(image, offset, total, index):
            ctx.check()
            path = ctx.path(f'{number:04d}-{source.stem}-{offset + 1:04d}.png')
            with path.open('xb') as stream:
                image.save(stream, format='PNG')
            outputs.append(path)
            ctx.tick(number - 1 + (offset + 1) / total, len(inputs),
                     f'第 {number} 份 PDF，已导出 {offset + 1}/{total} 张（原第 {index + 1} 页）')
        if broker is None:
            _local(ctx, source, dpi, selection, save)
        else:
            with closing(isolated_pages(ctx, broker, source, dpi, selection)) as pages:
                for offset, (index, image, _, total) in enumerate(pages):
                    save(image, offset, total, index)
    return outputs
