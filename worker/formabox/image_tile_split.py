"""Split one EXIF-upright image into a complete row-major grid of PNG crops."""
from stat import S_ISREG

from PIL import Image, ImageOps

from .core import choice, integer, param, report, tool
from .imageops import open_image

MAX_TILES = 128
MAX_BYTES = 96 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_EDGE = 24_000
INDEX_NAME = 'tile-index.json'
COORDINATES = 'exif_upright_xyxy_half_open'


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _ends(length, parts):
    # A shared partition boundary belongs to both adjacent boxes without
    # being copied twice: Pillow crop boxes include left/top, exclude right/bottom.
    return [index * length // parts for index in range(parts + 1)]


def _open_upright(path, rows, columns):
    try:
        before = path.stat()
        if not S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
            raise ValueError('需要不超过 96 MiB 的普通图像文件')
        with open_image(path) as source:
            if not 1 <= source.width * source.height <= MAX_PIXELS or max(source.size) > MAX_EDGE:
                raise ValueError('图像超过单张像素或边长上限')
            if getattr(source, 'n_frames', 1) != 1:
                raise ValueError('不接受动画或多帧图像，请先拆帧')
            if source.mode in {'I', 'F'} or source.mode.startswith('I;16'):
                raise ValueError('不静默降低高位深图像精度；请先另存为普通 RGB 或 RGBA')
            rotation = source.getexif().get(274, 1)
            width, height = source.size[::-1] if rotation in (5, 6, 7, 8) else source.size
            if columns > width or rows > height:
                raise ValueError('转正后的行列数不能超过图片像素尺寸，否则会产生空切片')
            ImageOps.exif_transpose(source, in_place=True)
            if columns > source.width or rows > source.height:
                raise ValueError('转正后的行列数不能超过图片像素尺寸，否则会产生空切片')
            image = source.convert('RGBA')
    except Image.DecompressionBombError:
        raise ValueError('超过解码像素上限') from None
    except (OSError, SyntaxError, RuntimeError):
        raise ValueError('图像损坏、无法读取或缺少对应解码器') from None
    return image, before


@tool('image.tile_split', '图片', '图片网格切片', [
    param('rows', '切成几行（1–16）', '3', 'number'),
    param('columns', '切成几列（1–16）', '3', 'number'),
    param('include_index', '同时导出切片坐标 JSON（无原图名称）', 'true', 'bool'),
], minimum=1, maximum=1, engines=['Pillow'],
    description='将一张转正后的图片按网格切成 2–128 张 PNG，不缩放；奇数像素均分、各格边长最多相差 1 像素，不遗漏或重叠。')
def image_tile_split(ctx, inputs, p):
    if len(inputs) != 1:
        raise ValueError('请选择恰好一张待切片的图像')
    rows = integer(p, 'rows', 1, 16)
    columns = integer(p, 'columns', 1, 16)
    count = rows * columns
    if not 2 <= count <= MAX_TILES:
        raise ValueError(f'网格总块数需为 2–{MAX_TILES}')
    include_index = choice(p, 'include_index', ('true', 'false')) == 'true'
    source = inputs[0]
    ctx.tick(0, count, '正在读取待切片的图像')
    image, before = _open_upright(source, rows, columns)
    outputs, entries = [], []
    with image:
        if _stamp(source.stat()) != _stamp(before):
            raise ValueError('原图在读取时已变化，请重新添加')
        upright_size = list(image.size)
        x_edges = _ends(image.width, columns)
        y_edges = _ends(image.height, rows)
        for row in range(rows):
            for column in range(columns):
                ctx.check()
                box = (x_edges[column], y_edges[row], x_edges[column + 1], y_edges[row + 1])
                output = ctx.path(f'tile-r{row + 1:02d}-c{column + 1:02d}.png')
                with image.crop(box) as tile:
                    tile.info.clear()
                    tile.save(output, format='PNG')
                entry = dict(row=row + 1, column=column + 1, box=list(box),
                             size=[box[2] - box[0], box[3] - box[1]], file=output.name)
                ctx.result_details[output] = dict(image_tile_split=entry)
                outputs.append(output)
                entries.append(entry)
                ctx.tick(len(outputs), count, f'已切出第 {row + 1} 行第 {column + 1} 列')
    ctx.check()
    if _stamp(source.stat()) != _stamp(before):
        raise ValueError('切图时原图已变化，请重新添加')
    if include_index:
        outputs.extend(report(ctx, INDEX_NAME, dict(version=1, rows=rows, columns=columns,
                                                   image_size=upright_size, coordinates=COORDINATES,
                                                   tiles=entries)))
    return outputs
