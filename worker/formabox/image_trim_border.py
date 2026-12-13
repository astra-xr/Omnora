"""Conservative batch border detection; all crop coordinates are EXIF-upright."""
from contextlib import ExitStack
from stat import S_ISREG

from PIL import Image, ImageChops, ImageOps

from .core import choice, integer, param, report, tool
from .imageops import open_image

MAX_FILES = 256
MAX_FILE_BYTES = 96 * 1024 * 1024
MAX_BATCH_BYTES = 1024 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000
MAX_BATCH_PIXELS = 512_000_000
MAX_EDGE = 24_000
REPORT_NAME = 'trim-border-report.json'


def _stamp(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _solid_content_box(image, tolerance, check):
    """Only trust an opaque, consistent perimeter; never fill or erase interior pixels."""
    pixels = image.load()
    width, height = image.size
    reference = pixels[0, 0][:3]

    def boundary_pixel_matches(pixel):
        return pixel[3] == 255 and all(abs(pixel[index] - channel) <= tolerance
                                      for index, channel in enumerate(reference))

    if (any(not boundary_pixel_matches(pixels[x, 0]) or not boundary_pixel_matches(pixels[x, height - 1])
            for x in range(width)) or
            any(not boundary_pixel_matches(pixels[0, y]) or not boundary_pixel_matches(pixels[width - 1, y])
                for y in range(1, height - 1))):
        return None, 'mixed_perimeter'

    # Pillow applies these LUTs in C. Preserve even a partially transparent pixel
    # as foreground in solid mode, and work in strips to bound scratch memory.
    tables = [255 if abs(value - channel) > tolerance else 0
              for channel in reference for value in range(256)] + [255] * 255 + [0]
    strip_height = max(1, 1_000_000 // width)
    bounds = None
    for top in range(0, height, strip_height):
        check()
        with ExitStack() as stack:
            strip = stack.enter_context(image.crop((0, top, width, min(height, top + strip_height))))
            compare = stack.enter_context(strip.point(tables))
            bands = [stack.enter_context(band) for band in compare.split()]
            mask = bands[0]
            for band in bands[1:]:
                mask = stack.enter_context(ImageChops.lighter(mask, band))
            box = mask.getbbox()
        if box:
            left, ymin, right, ymax = box
            ymin += top
            ymax += top
            if bounds is None:
                bounds = (left, ymin, right, ymax)
            else:
                bounds = (min(bounds[0], left), min(bounds[1], ymin),
                          max(bounds[2], right), max(bounds[3], ymax))
    return bounds, 'trimmed' if bounds else 'uniform_image'


def _crop_box(image, mode, tolerance, margin, check):
    full = (0, 0, *image.size)
    alpha_bounds = image.getbbox(alpha_only=True)
    if alpha_bounds is None:
        raise ValueError('图像完全透明，没有可保留的内容')
    if mode == 'transparent':
        content = alpha_bounds
    else:
        content, reason = _solid_content_box(image, tolerance, check)
        if content is None:
            return full, 0, reason
    left, top, right, bottom = content
    kept = min(margin, left, top, full[2] - right, full[3] - bottom)
    box = (left - kept, top - kept, right + kept, bottom + kept)
    if box == full:
        return full, kept, 'no_removable_border'
    if mode == 'solid':
        with image.crop(box) as crop:
            # An opaque plain frame around a transparent window is not an
            # invitation to publish an entirely transparent output.
            if crop.getbbox(alpha_only=True) is None:
                return full, 0, 'empty_crop_prevented'
    return box, kept, 'trimmed'


def _oriented_image(path, number, remaining_bytes, remaining_pixels):
    try:
        before = path.stat()
        if not S_ISREG(before.st_mode) or before.st_size > MAX_FILE_BYTES:
            raise ValueError(f'第 {number} 张：需要不超过 96 MiB 的普通图像文件')
        if before.st_size > remaining_bytes:
            raise ValueError('图像总文件大小超过 1 GiB，请分批处理')
        with open_image(path) as original:
            pixels = original.width * original.height
            if not 1 <= pixels <= MAX_IMAGE_PIXELS or max(original.size) > MAX_EDGE:
                raise ValueError(f'第 {number} 张：超过单张像素或边长上限')
            if pixels > remaining_pixels:
                raise ValueError('图像总像素超过 5.12 亿，请分批处理')
            if getattr(original, 'n_frames', 1) != 1:
                raise ValueError(f'第 {number} 张：不接受动画或多帧图像，请先拆分')
            ImageOps.exif_transpose(original, in_place=True)
            image = original.convert('RGBA')
    except Image.DecompressionBombError:
        raise ValueError(f'第 {number} 张：超过解码像素上限') from None
    except (OSError, SyntaxError, RuntimeError):
        raise ValueError(f'第 {number} 张：图像损坏、无法读取或缺少对应解码器') from None
    return image, before, pixels


@tool('image.trim_border', '图片', '图片自动裁边', [
    param('mode', '边缘类型（transparent=透明，solid=同色）', 'transparent', 'choice', ['transparent', 'solid']),
    param('tolerance', '同色边 RGB 容差（0–24）', '0', 'number'),
    param('margin', '四边等量保留边距（像素）', '0', 'number'),
    param('include_report', '同时导出裁切框与尺寸 JSON 清单', 'true', 'bool'),
], maximum=MAX_FILES, engines=['Pillow'],
    description='只裁外缘，保留内侧像素及透明通道；同色模式须四角与外框一致，不处理动画、不修改原图。')
def image_trim_border(ctx, inputs, p):
    if not 1 <= len(inputs) <= MAX_FILES:
        raise ValueError(f'请选择 1–{MAX_FILES} 张图像')
    mode = choice(p, 'mode', ('transparent', 'solid'))
    tolerance = integer(p, 'tolerance', 0, 24)
    margin = integer(p, 'margin', 0, 256)
    include_report = choice(p, 'include_report', ('true', 'false')) == 'true'
    remaining_bytes, remaining_pixels = MAX_BATCH_BYTES, MAX_BATCH_PIXELS
    outputs, entries = [], []
    for ordinal, source in enumerate(inputs, 1):
        ctx.tick(ordinal - 1, len(inputs), f'正在检查第 {ordinal} 张图的边缘')
        image, before, pixel_count = _oriented_image(source, ordinal, remaining_bytes, remaining_pixels)
        remaining_bytes -= before.st_size
        remaining_pixels -= pixel_count
        with image:
            try:
                box, kept, status = _crop_box(image, mode, tolerance, margin, ctx.check)
            except ValueError as error:
                raise ValueError(f'第 {ordinal} 张：{error}') from None
            if _stamp(source.stat()) != _stamp(before):
                raise ValueError(f'第 {ordinal} 张：处理时原图已变化，请重新添加')
            ctx.check()
            output = ctx.path(f'trimmed-{ordinal:03d}.png')
            with image.crop(box) as cropped:
                # The orientation is already applied to pixels; never copy
                # original metadata (or its old orientation flag) to the PNG.
                cropped.info.clear()
                cropped.save(output, format='PNG')
                entry = dict(number=ordinal, file=output.name, box=list(box), input_size=list(image.size),
                             output_size=list(cropped.size), status=status, kept_margin=kept)
        outputs.append(output)
        entries.append(entry)
        ctx.result_details[output] = dict(image_trim_border=entry)
    if include_report:
        ctx.check()
        outputs.extend(report(ctx, REPORT_NAME, dict(version=1, mode=mode, tolerance=tolerance,
                                                     requested_margin=margin, coordinates='exif_upright_xyxy',
                                                     images=entries)))
    return outputs
