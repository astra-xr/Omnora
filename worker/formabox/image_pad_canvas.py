"""Place images on exact, transparent PNG canvases without cropping or enlargement."""
from stat import S_ISREG

from PIL import Image, ImageOps

from .core import choice, integer, param, tool
from .imageops import open_image

MAX_FILES = 128
MAX_SOURCE_BYTES = 96 * 1024 * 1024
MAX_BATCH_BYTES = 1024 * 1024 * 1024
MAX_SOURCE_PIXELS = 32_000_000
MAX_BATCH_PIXELS = 512_000_000
MAX_CANVAS_PIXELS = 32_000_000
MAX_OUTPUT_PIXELS = 256_000_000
MAX_SOURCE_EDGE = 24_000
ANCHORS = {
    'top_left': (0, 0), 'top': (1, 0), 'top_right': (2, 0),
    'left': (0, 1), 'center': (1, 1), 'right': (2, 1),
    'bottom_left': (0, 2), 'bottom': (1, 2), 'bottom_right': (2, 2),
}


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _fits(size, canvas_size):
    return size[0] <= canvas_size[0] and size[1] <= canvas_size[1]


def _too_large(number):
    return ValueError(f'第 {number} 张图转正后放不进目标画布。请增大画布，或明确选择等比缩小。')


def _decode(path, number, canvas_size, fit, remaining_bytes, remaining_pixels):
    try:
        before = path.stat()
        if not S_ISREG(before.st_mode) or before.st_size > MAX_SOURCE_BYTES:
            raise ValueError(f'第 {number} 张：需要不超过 96 MiB 的普通图像文件')
        if before.st_size > remaining_bytes:
            raise ValueError('图像总文件大小超过 1 GiB，请分批处理')
        with open_image(path) as original:
            pixels = original.width * original.height
            if not 1 <= pixels <= MAX_SOURCE_PIXELS or max(original.size) > MAX_SOURCE_EDGE:
                raise ValueError(f'第 {number} 张：图像超过单张像素或边长上限')
            if pixels > remaining_pixels:
                raise ValueError('图像总像素超过 5.12 亿，请分批处理')
            if getattr(original, 'n_frames', 1) != 1:
                raise ValueError(f'第 {number} 张：不接受动画或多帧图像，请先拆分')
            if original.mode in {'I', 'F'} or original.mode.startswith('I;16'):
                raise ValueError(f'第 {number} 张：不静默降低高位深图像精度；请先另存为普通 RGB 或 RGBA')
            if fit == 'original':
                orientation = original.getexif().get(274, 1)
                upright_size = original.size[::-1] if orientation in (5, 6, 7, 8) else original.size
                if not _fits(upright_size, canvas_size):
                    raise _too_large(number)
            ImageOps.exif_transpose(original, in_place=True)
            if fit == 'original' and not _fits(original.size, canvas_size):
                raise _too_large(number)
            image = original.convert('RGBA')
    except Image.DecompressionBombError:
        raise ValueError(f'第 {number} 张：超过解码像素上限') from None
    except (OSError, SyntaxError, RuntimeError):
        raise ValueError(f'第 {number} 张：图像损坏、无法读取或缺少对应解码器') from None
    return image, before, pixels


@tool('image.pad_canvas', '图片', '图片透明补边', [
    param('width', '画布宽度（像素）', '1080', 'number'),
    param('height', '画布高度（像素）', '1080', 'number'),
    param('anchor', '对齐位置（center=居中，top/bottom/left/right=贴边）', 'center', 'choice', list(ANCHORS)),
    param('fit', '缩放方式（original=保留原大小，shrink=必要时等比缩小）', 'original', 'choice', ['original', 'shrink']),
], maximum=MAX_FILES, engines=['Pillow'],
    description='将图片放进精确尺寸的透明 PNG 画布。默认保持转正后的像素尺寸，放不下会报错；可明确选择等比缩小，不放大、不裁切。')
def image_pad_canvas(ctx, inputs, p):
    if not 1 <= len(inputs) <= MAX_FILES:
        raise ValueError(f'请选择 1–{MAX_FILES} 张图像')
    canvas_size = (integer(p, 'width', 1, 12_000), integer(p, 'height', 1, 12_000))
    canvas_pixels = canvas_size[0] * canvas_size[1]
    if canvas_pixels > MAX_CANVAS_PIXELS or canvas_pixels * len(inputs) > MAX_OUTPUT_PIXELS:
        raise ValueError('单张画布或批量输出总像素过大，请缩小画布或分批处理')
    alignment = ANCHORS[choice(p, 'anchor', ANCHORS)]
    fit = choice(p, 'fit', ('original', 'shrink'))
    remaining_bytes, remaining_pixels = MAX_BATCH_BYTES, MAX_BATCH_PIXELS
    outputs = []
    for number, source in enumerate(inputs, 1):
        ctx.tick(number - 1, len(inputs), f'正在为第 {number} 张图补透明边')
        image, before, pixels = _decode(source, number, canvas_size, fit, remaining_bytes, remaining_pixels)
        remaining_bytes -= before.st_size
        remaining_pixels -= pixels
        with image:
            upright_size = image.size
            if fit == 'shrink' and not _fits(image.size, canvas_size):
                image.thumbnail(canvas_size, Image.Resampling.LANCZOS)
            if _stamp(source.stat()) != _stamp(before):
                raise ValueError(f'第 {number} 张：处理时原图已变化，请重新添加')
            ctx.check()
            left = (canvas_size[0] - image.width) * alignment[0] // 2
            top = (canvas_size[1] - image.height) * alignment[1] // 2
            output = ctx.path(f'padded-{number:03d}.png')
            with Image.new('RGBA', canvas_size, (0, 0, 0, 0)) as canvas:
                # No paste mask: multiplying by alpha would diminish the
                # source's partially transparent pixels on this blank canvas.
                canvas.paste(image, (left, top))
                canvas.save(output, format='PNG')
            ctx.result_details[output] = dict(image_pad_canvas=dict(
                input_size=list(upright_size), output_size=list(canvas_size), placed_size=list(image.size),
                box=[left, top, left + image.width, top + image.height], scaled=image.size != upright_size,
            ))
        outputs.append(output)
    return outputs
