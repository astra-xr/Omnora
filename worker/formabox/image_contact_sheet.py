"""Build numbered contact sheets without copying source metadata into the PNGs."""
import json
from pathlib import Path
from stat import S_ISREG

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .core import choice, integer, param, tool
from .imageops import open_image

MAX_FILES = 256
MAX_PAGES = 64
MAX_SOURCE_BYTES = 96 * 1024 * 1024
MAX_BATCH_BYTES = 1024 * 1024 * 1024
MAX_SOURCE_PIXELS = 32_000_000
MAX_BATCH_PIXELS = 512_000_000
MAX_PAGE_PIXELS = 16_000_000
MAX_OUTPUT_PIXELS = 128_000_000
MARGIN = 14
GAP = 10
LABEL_HEIGHT = 26
INDEX_NAME = 'contact-sheet-index.json'


def _geometry(columns, rows, thumb_width, thumb_height):
    width = 2 * MARGIN + columns * thumb_width + (columns - 1) * GAP
    height = 2 * MARGIN + rows * (thumb_height + LABEL_HEIGHT) + (rows - 1) * GAP
    return width, height


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _thumbnail(path: Path, number, width, height, remaining_bytes, remaining_pixels):
    try:
        before = path.stat()
        if not S_ISREG(before.st_mode) or before.st_size > MAX_SOURCE_BYTES:
            raise ValueError(f'第 {number} 张：需要普通图片文件，且不得超过 96 MiB')
        if before.st_size > remaining_bytes:
            raise ValueError('图片总文件大小超过 1 GiB')
        with open_image(path) as image:
            pixels = image.width * image.height
            if not (1 <= pixels <= MAX_SOURCE_PIXELS) or max(image.size) > 24_000:
                raise ValueError(f'第 {number} 张：图片超过单张像素或边长上限')
            if pixels > remaining_pixels:
                raise ValueError('图片总像素超过 5.12 亿，请分批处理')
            if getattr(image, 'n_frames', 1) != 1:
                raise ValueError(f'第 {number} 张：不接受动画或多帧图片，请先拆分')
            ImageOps.exif_transpose(image, in_place=True)
            rgba = image.convert('RGBA')
        try:
            if _stamp(path.stat()) != _stamp(before):
                raise ValueError(f'第 {number} 张：图片处理期间已变化，请重试')
            rgba.thumbnail((width, height), Image.Resampling.LANCZOS)
        except BaseException:
            rgba.close()
            raise
        return rgba, pixels, before.st_size
    except Image.DecompressionBombError:
        raise ValueError(f'第 {number} 张：图片超过解码像素上限') from None
    except (OSError, RuntimeError, SyntaxError):
        raise ValueError(f'第 {number} 张：图片损坏、无法读取或缺少对应解码器') from None


@tool('image.contact_sheet', '图片', '批量图片联系表', [
    param('columns', '每页列数（1–8）', '4', 'number'),
    param('rows', '每页行数（1–12）', '5', 'number'),
    param('thumb_width', '缩略图宽度（像素）', '224', 'number'),
    param('thumb_height', '缩略图高度（像素）', '164', 'number'),
    param('include_names', '索引附原文件名（不含路径）', 'false', 'bool'),
], maximum=MAX_FILES, engines=['Pillow'],
    description='按输入顺序生成分页编号 PNG 联系表与 JSON 索引；默认不记录原文件名和路径，拒绝多帧或损坏图片。')
def image_contact_sheet(ctx, inputs, p):
    if not 1 <= len(inputs) <= MAX_FILES:
        raise ValueError(f'请选择 1–{MAX_FILES} 张图片')
    columns = integer(p, 'columns', 1, 8)
    rows = integer(p, 'rows', 1, 12)
    thumb_width = integer(p, 'thumb_width', 96, 512)
    thumb_height = integer(p, 'thumb_height', 72, 512)
    include_names = choice(p, 'include_names', ('true', 'false')) == 'true'
    per_page = columns * rows
    page_count = (len(inputs) + per_page - 1) // per_page
    page_size = _geometry(columns, rows, thumb_width, thumb_height)
    page_pixels = page_size[0] * page_size[1]
    if page_count > MAX_PAGES:
        raise ValueError(f'最多生成 {MAX_PAGES} 页，请增加每页的格数或分批处理')
    if page_pixels > MAX_PAGE_PIXELS or page_pixels * page_count > MAX_OUTPUT_PIXELS:
        raise ValueError('联系表尺寸或输出总像素过大，请减小缩略图、减少格数或分批处理')

    font = ImageFont.load_default(size=19)
    remaining_pixels = MAX_BATCH_PIXELS
    remaining_bytes = MAX_BATCH_BYTES
    outputs = []
    index_pages = []
    for start in range(0, len(inputs), per_page):
        ctx.check()
        page = start // per_page + 1
        filename = f'contact-sheet-{page:03d}.png'
        items = []
        with Image.new('RGB', page_size, '#ffffff') as sheet:
            draw = ImageDraw.Draw(sheet)
            for offset, source in enumerate(inputs[start:start + per_page]):
                number = start + offset + 1
                ctx.tick(number - 1, len(inputs), f'正在生成联系表：第 {page}/{page_count} 页')
                thumb, pixels, input_bytes = _thumbnail(source, number, thumb_width, thumb_height,
                                                        remaining_bytes, remaining_pixels)
                remaining_pixels -= pixels
                remaining_bytes -= input_bytes
                row, column = divmod(offset, columns)
                x = MARGIN + column * (thumb_width + GAP)
                y = MARGIN + row * (thumb_height + LABEL_HEIGHT + GAP)
                draw.rectangle((x, y, x + thumb_width - 1, y + thumb_height - 1), fill='#f2f4f8')
                with thumb:
                    with thumb.getchannel('A') as alpha:
                        sheet.paste(thumb, (x + (thumb_width - thumb.width) // 2,
                                            y + (thumb_height - thumb.height) // 2), alpha)
                draw.text((x + thumb_width // 2, y + thumb_height + LABEL_HEIGHT // 2), str(number),
                          font=font, fill='#25334a', anchor='mm')
                item = dict(number=number, row=row + 1, column=column + 1)
                if include_names:
                    item['name'] = source.name
                items.append(item)
            ctx.check()
            output = ctx.path(filename)
            sheet.save(output, format='PNG')
            outputs.append(output)
        index_pages.append(dict(page=page, sheet=filename, items=items))
    ctx.check()
    index = ctx.path(INDEX_NAME)
    index.write_text(json.dumps(dict(version=1, pages=index_pages), ensure_ascii=False, indent=2) + '\n',
                     encoding='utf-8')
    return [*outputs, index]
