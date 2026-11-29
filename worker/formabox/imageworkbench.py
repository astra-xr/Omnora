"""Render and encode a nondestructive image edit in the same preview request."""

import os
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageCms, ImageDraw, ImageEnhance, ImageFont, ImageOps

from .core import Context, checked_path, choice, extended_path, integer
from .imageops import FORMATS, compressed_image, load, open_image

PREVIEW_EDGE = 2200
MAX_PIXELS = 50_000_000


def for_display(image, profile):
    alpha = image.convert('RGBA').getchannel('A') if (
        'A' in image.getbands() or 'transparency' in image.info
    ) else None
    if image.info.get('icc_profile'):
        embedded = ImageCms.ImageCmsProfile(BytesIO(image.info['icc_profile']))
        mode = {'RGB': 'RGB', 'CMYK': 'CMYK', 'GRAY': 'L', 'LAB': 'LAB'}.get(
            embedded.profile.xcolor_space.strip()
        )
        if mode is None:
            raise ValueError('图片使用了工作台无法转换的 ICC 色彩空间')
        base = image if image.mode == mode else image.convert(mode)
        rgb = ImageCms.profileToProfile(base, embedded, profile, outputMode='RGB')
    else:
        rgb = image.convert('RGB')
    rgb.info.clear()
    if alpha is not None:
        rgb.putalpha(alpha)
    return rgb


def preview_png(image, path, icc):
    thumbnail = image.copy()
    thumbnail.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
    thumbnail.save(path, icc_profile=icc)


def adjustments(image, request):
    crop = request.get('crop')
    if crop is not None:
        if not isinstance(crop, dict):
            raise ValueError('裁剪区域无效')
        left = integer(crop, 'x', 0, 9999)
        top = integer(crop, 'y', 0, 9999)
        right = integer(crop, 'right', left + 1, 10000)
        bottom = integer(crop, 'bottom', top + 1, 10000)
        x, y = image.width * left // 10000, image.height * top // 10000
        image = image.crop((x, y, max(x + 1, (image.width * right + 9999) // 10000),
                            max(y + 1, (image.height * bottom + 9999) // 10000)))
    rotation = integer(request, 'rotation', 0, 270)
    if rotation not in (0, 90, 180, 270):
        raise ValueError('旋转角度应为 90 度的整数倍')
    if rotation:
        image = image.rotate(-rotation, expand=True)
    if request.get('flip_horizontal') is True:
        image = ImageOps.mirror(image)
    if request.get('flip_vertical') is True:
        image = ImageOps.flip(image)
    alpha = image.getchannel('A') if 'A' in image.getbands() else None
    for key, adjust in (('brightness', ImageEnhance.Brightness), ('contrast', ImageEnhance.Contrast),
                        ('saturation', ImageEnhance.Color)):
        factor = integer(request, key, 0, 200)
        if factor != 100:
            image = adjust(image).enhance(factor / 100)
    if alpha is not None:
        image.putalpha(alpha)
    return image


def add_watermark(image, request, profile):
    text = request.get('text', '')
    if not isinstance(text, str) or len(text) > 160 or any(ord(char) < 32 for char in text):
        raise ValueError('文字水印最多 160 个字符，使用单行文本')
    path = request.get('watermark')
    if not text.strip() and not path:
        return image
    opacity = integer(request, 'opacity', 5, 100)
    base = image.convert('RGBA')
    margin = max(0, min(base.size) // 35)
    if path:
        with load(extended_path(checked_path(path))) as logo:
            mark = for_display(logo, profile).convert('RGBA')
            mark.thumbnail((max(1, base.width // 4), max(1, base.height // 4)), Image.Resampling.LANCZOS)
            mark.putalpha(mark.getchannel('A').point(lambda alpha: alpha * opacity // 100))
            base.alpha_composite(mark, (margin, margin))
    if text.strip():
        size = max(8, min(280, min(base.size) // 16))
        font_path = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'Fonts' / 'msyh.ttc'
        font = ImageFont.truetype(font_path, size) if os.name == 'nt' and font_path.is_file() else ImageFont.load_default(size)
        layer = Image.new('RGBA', base.size)
        draw = ImageDraw.Draw(layer)
        draw.text((base.width - margin, base.height - margin), text.strip(), anchor='rb',
                  font=font, fill=(255, 255, 255, int(255 * opacity / 100)),
                  stroke_width=max(1, size // 13), stroke_fill=(0, 0, 0, int(205 * opacity / 100)))
        base.alpha_composite(layer)
    return base


def preview_image_workbench(request):
    path = extended_path(checked_path(request.get('path')))
    output = extended_path(checked_path(request.get('output')))
    controls = request.get('edits')
    if not isinstance(controls, dict):
        raise ValueError('图片处理参数无效')
    ext = choice(controls, 'format', ('jpg', 'png', 'webp', 'avif'))
    quality = integer(controls, 'quality', 1, 100)
    target = integer(controls, 'target_kib', 0, 1048576) * 1024
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
    icc = profile.tobytes()
    source_size = path.stat().st_size
    with open_image(path) as source:
        count = getattr(source, 'n_frames', 1)
        source.seek(integer(controls, 'frame', 0, count - 1))
        if source.width * source.height > MAX_PIXELS:
            raise ValueError('图片工作台单帧上限为 5000 万像素')
        original = for_display(ImageOps.exif_transpose(source), profile)
    original_size = original.size
    preview_png(original, output / 'original.png', icc)
    edited = adjustments(original, controls)
    edited = add_watermark(edited, controls, profile)
    encoded = compressed_image(Context(output), edited, FORMATS[ext], quality, target, icc_profile=icc)
    export = output / f'edited.{ext}'
    export.write_bytes(encoded)
    with Image.open(BytesIO(encoded)) as decoded:
        preview_png(decoded, output / 'result.png', icc)
        width, height = decoded.size
    return dict(before='original.png', after='result.png', export=export.name, size=len(encoded),
                original=source_size, target=target, frames=count, original_width=original_size[0],
                original_height=original_size[1], width=width, height=height)
