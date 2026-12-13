"""Join complete PNG tile grids without gaps, scaling, or alpha premultiplication."""
from contextlib import contextmanager
from itertools import accumulate
import os
import re
from stat import S_ISREG

from PIL import Image

from .core import integer, param, tool

MAX_TILES = 128
MAX_AXIS = 16
MAX_PIXELS = 32_000_000
MAX_EDGE = 24_000
MAX_FILE_BYTES = 96 * 1024 * 1024
MAX_BATCH_BYTES = 1024 * 1024 * 1024
SIGNATURE = b'\x89PNG\r\n\x1a\n'
TILE_NAME = re.compile(r'tile-r([0-9]{2})-c([0-9]{2})\.png', re.ASCII | re.IGNORECASE)


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _ordered_grid(inputs, columns):
    if columns:
        if len(inputs) % columns or len(inputs) // columns > MAX_AXIS:
            raise ValueError('切片数量不能组成指定列数的完整网格（最多 16 行）')
        return inputs, len(inputs) // columns, columns
    coordinates = {}
    for path in inputs:
        name = TILE_NAME.fullmatch(path.name)
        if name is None:
            raise ValueError('自动排列只识别 tile-rXX-cXX.png；其他名称请按行选择文件并指定列数')
        row, column = map(int, name.groups())
        if not (1 <= row <= MAX_AXIS and 1 <= column <= MAX_AXIS):
            raise ValueError('切片文件名的行号与列号需为 01–16')
        if (row, column) in coordinates:
            raise ValueError('文件名表示了重复的切片坐标，无法安全自动排列')
        coordinates[row, column] = path
    rows = max(row for row, _ in coordinates)
    columns = max(column for _, column in coordinates)
    if rows * columns != len(coordinates):
        raise ValueError('切片坐标不完整，无法自动拼回网格')
    ordered = [coordinates[row, column] for row in range(1, rows + 1) for column in range(1, columns + 1)]
    return ordered, rows, columns


@contextmanager
def _read_tile(path, number, expected=None):
    try:
        before = path.stat()
        if not S_ISREG(before.st_mode) or before.st_size > MAX_FILE_BYTES:
            raise ValueError(f'第 {number} 块：需要不超过 96 MiB 的普通 PNG 文件')
        if expected is not None and _stamp(before) != expected:
            raise ValueError(f'第 {number} 块：图像在检查后已变化，请重试')
        with path.open('rb') as stream:
            if _stamp(os.fstat(stream.fileno())) != _stamp(before):
                raise ValueError(f'第 {number} 块：文件读取时已变化，请重试')
            header = stream.read(33)
            if (len(header) != 33 or header[:8] != SIGNATURE or header[8:16] != b'\x00\x00\x00\rIHDR'):
                raise ValueError(f'第 {number} 块：需要完整有效的 PNG 图像')
            width = int.from_bytes(header[16:20], 'big')
            height = int.from_bytes(header[20:24], 'big')
            if not 1 <= width * height <= MAX_PIXELS or max(width, height) > MAX_EDGE:
                raise ValueError(f'第 {number} 块：超过 PNG 像素或边长上限')
            if header[24] not in (1, 2, 4, 8):
                raise ValueError(f'第 {number} 块：不支持高位深或异常位深的 PNG，以免损失通道精度')
            stream.seek(0)
            with Image.open(stream, formats=('PNG',)) as tile:
                if tile.size != (width, height) or getattr(tile, 'n_frames', 1) != 1:
                    raise ValueError(f'第 {number} 块：不接受动画或异常尺寸的 PNG')
                if tile.getexif().get(274, 1) != 1:
                    raise ValueError(f'第 {number} 块：PNG 带旋转信息，请先转正再拼接')
                yield tile, before
                if _stamp(os.fstat(stream.fileno())) != _stamp(before):
                    raise ValueError(f'第 {number} 块：图像在处理时已变化，请重试')
    except Image.DecompressionBombError:
        raise ValueError(f'第 {number} 块：超过解码像素上限') from None
    except (OSError, SyntaxError, RuntimeError):
        raise ValueError(f'第 {number} 块：PNG 图像损坏或无法读取') from None


@tool('image.tile_join', '图片', '图片切片拼回', [
    param('columns', '列数（0=按切片文件名自动排列；1–16=按选择顺序）', '0', 'number'),
], minimum=2, maximum=MAX_TILES, engines=['Pillow'],
    description='完整网格的 PNG 切片按行无缝拼回。可自动识别网格切片文件名，或设定列数按选择顺序。列宽与行高允许相差 1 像素，不缩放、不改透明度。')
def image_tile_join(ctx, inputs, p):
    if not 2 <= len(inputs) <= MAX_TILES:
        raise ValueError(f'请选择 2–{MAX_TILES} 张 PNG 切片')
    requested = integer(p, 'columns', 0, MAX_AXIS)
    ordered, rows, columns = _ordered_grid(inputs, requested)
    widths, heights = [0] * columns, [0] * rows
    inspected = []
    total_bytes, total_pixels = 0, 0
    for index, path in enumerate(ordered):
        ctx.check()
        row, column = divmod(index, columns)
        with _read_tile(path, index + 1) as (tile, info):
            width, height = tile.size
            if (widths[column] and widths[column] != width) or (heights[row] and heights[row] != height):
                raise ValueError(f'第 {row + 1} 行第 {column + 1} 列切片与同列宽度或同行高度不一致')
            widths[column], heights[row] = width, height
            total_bytes += info.st_size
            total_pixels += width * height
            if total_bytes > MAX_BATCH_BYTES or total_pixels > MAX_PIXELS:
                raise ValueError('批量 PNG 文件大小或合并后的总像素超过处理上限')
            inspected.append(_stamp(info))
    if max(widths) - min(widths) > 1 or max(heights) - min(heights) > 1:
        raise ValueError('网格各列宽度与各行高度最多相差 1 像素，避免误把无关切片拼在一起')
    size = (sum(widths), sum(heights))
    if max(size) > MAX_EDGE:
        raise ValueError('拼回后的 PNG 边长超过处理上限')
    xs, ys = [0, *accumulate(widths)], [0, *accumulate(heights)]
    with Image.new('RGBA', size, (0, 0, 0, 0)) as canvas:
        for index, (path, stamp) in enumerate(zip(ordered, inspected)):
            ctx.tick(index, len(ordered), f'正在拼回第 {index + 1} 块 PNG')
            row, column = divmod(index, columns)
            with _read_tile(path, index + 1, stamp) as (tile, _):
                if tile.size != (widths[column], heights[row]):
                    raise ValueError(f'第 {index + 1} 块：尺寸与检查时不同，请重试')
                with tile.convert('RGBA') as pixels:
                    canvas.paste(pixels, (xs[column], ys[row]))
        ctx.check()
        output = ctx.path('joined.png')
        canvas.save(output, format='PNG')
    if any(_stamp(path.stat()) != stamp for path, stamp in zip(ordered, inspected)):
        raise ValueError('切片在处理期间已变化，请重试')
    ctx.result_details[output] = dict(image_tile_join=dict(rows=rows, columns=columns, size=list(size),
                                                           column_widths=widths, row_heights=heights,
                                                           order='selection' if requested else 'names'))
    return [output]
