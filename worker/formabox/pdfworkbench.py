import io
import json
import os
from contextlib import closing, ExitStack

from PIL import Image
from pypdf import PdfWriter

from .core import Context, checked_path, extended_path, integer, invoke
from .imageops import load
from .image_thumbnail import white_background
from .pdfops import reader, save


MAX_PAGES = 300
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff', '.avif', '.ico'}


def source_type(path):
    if path.is_file():
        if path.suffix.lower() == '.pdf':
            return 'pdf'
        if path.suffix.lower() in IMAGE_EXTENSIONS:
            return 'image'
    raise ValueError(f'{path.name}: 工作台支持 PDF 和单帧图片')


def rgb_image(path, thumbnail_size=None):
    with load(path) as image:
        if thumbnail_size:
            image.thumbnail(thumbnail_size, Image.Resampling.LANCZOS)
        return white_background(image)


def _thumbnails(ctx, path, remaining):
    from .pdf_sandbox import isolated_pages, packaged_broker
    from .pdf_raster import thumbnail_scale

    kind = source_type(path)
    if broker := packaged_broker():
        mode = 'image' if kind == 'image' else {'thumbnails': remaining}
        with closing(isolated_pages(ctx, broker, path, mode)) as pages:
            for index, image, _, _ in pages:
                yield index, image
        return
    if kind == 'image':
        with rgb_image(path, (160, 210)) as image:
            yield 0, image
        return

    import pypdfium2 as pdfium
    with closing(pdfium.PdfDocument(str(path))) as doc:
        if not len(doc):
            raise ValueError(f'{path.name}: PDF 没有页面')
        if len(doc) > remaining:
            raise ValueError('工作台最多容纳 300 页')
        for number in range(len(doc)):
            with closing(doc[number]) as page:
                with closing(page.render(scale=thumbnail_scale(page))) as bitmap, bitmap.to_pil() as image:
                    yield number, image


def _discard_thumbnail(path, created):
    try:
        if os.path.samestat(created, path.lstat()):
            path.unlink()
    except FileNotFoundError:
        pass


def preview_pages(request):
    inputs, limit = request.get('inputs'), request.get('limit')
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 32:
        raise ValueError('每次请选择 1–32 个文件')
    if type(limit) is not int or not 1 <= limit <= MAX_PAGES:
        raise ValueError('工作台最多容纳 300 页')
    output = extended_path(checked_path(request.get('output')))
    rows = []

    ctx = Context(output)
    with ExitStack() as rollback:
        def record(index, page, thumbnail):
            path = output / f'{len(rows):04d}.png'
            with path.open('xb') as stream:
                rollback.callback(_discard_thumbnail, path, os.fstat(stream.fileno()))
                thumbnail.save(stream, format='PNG')
            rows.append(dict(source=index, page=page, thumbnail=path.name))

        for index, value in enumerate(inputs):
            if len(rows) == limit:
                raise ValueError('工作台最多容纳 300 页')
            path = extended_path(checked_path(value))
            with closing(_thumbnails(ctx, path, limit - len(rows))) as pages:
                for number, thumbnail in pages:
                    record(index, number, thumbnail)
        rollback.pop_all()
    return rows


def write_pages(ctx, inputs, plan):
    if not isinstance(plan, str) or len(plan) > 65536:
        raise ValueError('页面顺序必须是 JSON 文本')
    rows = json.loads(plan)
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PAGES:
        raise ValueError('请选择 1–300 页')

    writer = PdfWriter()
    sources = {}
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {'source', 'page', 'rotation'}:
            raise ValueError('页面记录无效')
        index, number, rotation = row['source'], row['page'], row['rotation']
        if (any(type(value) is not int for value in (index, number, rotation)) or
                not 0 <= index < len(inputs) or number < 0 or rotation not in (0, 90, 180, 270)):
            raise ValueError('页面、来源或旋转角度无效')
        path = extended_path(inputs[index])
        ctx.tick(i, len(rows), f'{path.name} · {number + 1}')
        if index not in sources:
            if source_type(path) == 'pdf':
                sources[index] = reader(path)
            else:
                stream = io.BytesIO()
                with rgb_image(path) as image:
                    image.save(stream, 'PDF')
                sources[index] = reader(stream)
        source = sources[index]
        if number >= len(source.pages):
            raise ValueError(f'{path.name}: 页码超出范围')
        page = writer.add_page(source.pages[number])
        if rotation:
            page.rotate(rotation)
    return save(writer, ctx, 'workbench.pdf')


def preview_compression(request):
    import pypdfium2 as pdfium
    from .pdfprocessing import best_pdf, render_page

    values = request.get('inputs')
    if not isinstance(values, list) or not 1 <= len(values) <= 32:
        raise ValueError('请选择 1–32 个文件')
    inputs = [checked_path(value) for value in values]
    ctx = Context(extended_path(checked_path(request.get('output'))), progress=lambda *args, **fields: None)
    limit = integer(request, 'target_kib', 1, 262144) * 1024
    original, = invoke('pdf.compose', inputs, {'pages': request.get('pages')}, ctx)
    destination = ctx.path('compressed.pdf')
    size = best_pdf(ctx, original, destination, limit)
    for path, name in ((original, 'before.png'), (destination, 'after.png')):
        with closing(pdfium.PdfDocument(str(path))) as document:
            index = integer(request, 'page', 0, len(document) - 1)
            with closing(document[index]) as page, closing(render_page(page, 560)) as bitmap, bitmap.to_pil() as image:
                image.save(ctx.path(name))
    return dict(original=original.stat().st_size, size=size, target=limit, met=size <= limit)
