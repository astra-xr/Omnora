"""Additional image tools sharing the main catalogue and output transaction."""
from PIL import Image, ImageChops, ImageFilter, ImageOps

from .core import MissingDependency, choice, integer, param, report, tool
from .imageops import check_image_frame, each, load, open_image, quality


@tool('image.animation', '图片', '动图转换', [
    param('format', '输出格式', 'webp', 'choice', ['webp', 'gif']), quality(),
], maximum=12, engines=['Pillow'], description='转换完整 GIF、动态 WebP 或 APNG，保留播放顺序和各帧时长。GIF 时长以 10 毫秒为单位。')
def convert_animation(ctx, inputs, params):
    target = choice(params, 'format', ('webp', 'gif'))
    level = integer(params, 'quality', 1, 100)

    def convert(file, index):
        with open_image(file) as source:
            start = 1 if source.format == 'PNG' and source.info.get('default_image') else 0
            if source.format not in ('GIF', 'WEBP', 'PNG'):
                raise ValueError('请选择含 2–240 个播放帧的 GIF、动态 WebP 或 APNG')
            pixels = 0
            repeat = source.info.get('loop')
            frames, durations = [], []
            # Avoid scanning an unbounded GIF to compute n_frames.
            for frame in range(start, start + 241):
                ctx.check()
                try:
                    source.seek(frame)
                except EOFError:
                    break
                if len(frames) >= 240:
                    raise ValueError('动图最多 240 个播放帧')
                check_image_frame(source)
                pixels += source.width * source.height
                if pixels > 40_000_000:
                    raise ValueError('动图累计帧像素超过 4000 万')
                # WebP populates its duration when it loads the requested frame.
                rgba = source.convert('RGBA')
                duration = max(1, int(source.info.get('duration', 100)))
                durations.append(min(655_350, max(10, round(duration / 10) * 10)) if target == 'gif' else duration)
                frames.append(rgba)
        if len(frames) < 2:
            raise ValueError('请选择含 2–240 个播放帧的 GIF、动态 WebP 或 APNG')
        options = {'duration': durations}
        if target == 'webp':
            options.update(quality=level, loop=1 if repeat is None else repeat)
        else:
            if repeat is not None:
                options['loop'] = repeat
            options['disposal'] = 2
        output = ctx.path(f'{index + 1:04d}-{file.stem}.{target}')
        frames[0].save(output, save_all=True, append_images=frames[1:], **options)
        with Image.open(output) as check:
            if not getattr(check, 'is_animated', False):
                raise ValueError('编码器合并了所有帧，无法导出为多帧动图')
        return output

    return each(ctx, inputs, convert)


@tool('image.tiff_pages', '图片', '合并为多页 TIFF', minimum=1, maximum=120, engines=['Pillow'],
      description='按输入顺序合并静态图片和多页 TIFF，保留各页尺寸，使用无损压缩。')
def tiff_pages(ctx, inputs, params):
    pages = []
    pixels = 0
    for index, path in enumerate(inputs):
        ctx.tick(index, len(inputs), path.name)
        with open_image(path) as source:
            for frame in range(161 - len(pages)):
                ctx.check()
                try:
                    source.seek(frame)
                except EOFError:
                    break
                if (frame and source.format != 'TIFF') or len(pages) >= 160:
                    raise ValueError('支持静态图片及多页 TIFF，合并结果最多 160 页')
                check_image_frame(source)
                pixels += source.width * source.height
                if pixels > 40_000_000:
                    raise ValueError('TIFF 累计像素超过 4000 万')
                page = ImageOps.exif_transpose(source)
                if page.mode in ('P', 'PA'):
                    page = page.convert('RGBA' if 'transparency' in page.info or page.mode == 'PA' else 'RGB')
                pages.append(page)
    out = ctx.path('多页图像.tiff')
    pages[0].save(out, save_all=True, append_images=pages[1:], compression='tiff_deflate')
    return [out]


@tool('image.heic', '图片', '导出 HEIC', [quality()], maximum=24, engines=['Pillow', 'pillow-heif'],
      description='将静态图片编码为 HEIC，需要本地 HEIC 编码组件。')
def encode_heic(ctx, inputs, params):
    from .optional_engines import heic_encoder
    register_heif_opener = heic_encoder()
    register_heif_opener()
    level = integer(params, 'quality', 1, 100)

    def convert(path, index):
        with load(path) as source:
            mode = 'RGBA' if 'A' in source.getbands() or 'transparency' in source.info else 'RGB'
            out = ctx.path(f'{index + 1:04d}-{path.stem}.heic')
            source.convert(mode).save(out, format='HEIF', quality=level)
            return out

    return each(ctx, inputs, convert)


@tool('image.denoise', '图片', '图片中值降噪', [
    param('strength', '滤波强度', '3', 'choice', ['3', '5']),
], maximum=20, engines=['Pillow'], description='去除孤立亮点和暗点，保留原有透明通道。')
def denoise(ctx, inputs, params):
    kernel = int(choice(params, 'strength', ('3', '5')))

    def convert(path, index):
        with load(path) as source:
            if source.width * source.height > 24_000_000:
                raise ValueError('降噪支持不超过 2400 万像素的图片')
            mode = 'RGBA' if 'A' in source.getbands() or 'transparency' in source.info else 'RGB'
            rgba = source.convert(mode)
            clean = rgba.convert('RGB').filter(ImageFilter.MedianFilter(kernel))
            if mode == 'RGBA':
                clean.putalpha(rgba.getchannel('A'))
            output = ctx.path(f'{index + 1:04d}-{path.stem}-降噪.png')
            clean.save(output)
            return output

    return each(ctx, inputs, convert)


@tool('image.chroma_key', '图片', '纯色背景抠图', [
    param('color', '背景色（如 #FFFFFF，留空取左上角）', ''),
    param('tolerance', '色差容差 0–255', '30', 'number'),
], maximum=24, engines=['Pillow'], description='将与指定颜色接近的像素设为透明，适合白底、绿幕和蓝幕。')
def remove_color(ctx, inputs, params):
    from PIL import ImageColor

    tolerance = integer(params, 'tolerance', 0, 255)
    value = str(params['color']).strip()
    color = ImageColor.getcolor(value, 'RGB') if value else None

    def convert(path, index):
        with load(path) as source:
            rgba = source.convert('RGBA')
            rgb = rgba.convert('RGB')
            reference = color if color is not None else rgb.getpixel((0, 0))
            red, green, blue = ImageChops.difference(rgb, Image.new('RGB', rgb.size, reference)).split()
            difference = ImageChops.lighter(ImageChops.lighter(red, green), blue)
            mask = difference.point([0 if value <= tolerance else 255 for value in range(256)])
            rgba.putalpha(ImageChops.multiply(rgba.getchannel('A'), mask))
            output = ctx.path(f'{index + 1:04d}-{path.stem}-透明.png')
            rgba.save(output)
            return output

    return each(ctx, inputs, convert)


@tool('image.qr_scan', '图片', '图片二维码识别', maximum=32, engines=['OpenCV'],
      description='离线识别单张图片中的二维码，导出文字与像素坐标。')
def scan_qr(ctx, inputs, params):
    try:
        import cv2
        import numpy as np
    except ImportError:
        raise MissingDependency('二维码识别需要 OpenCV 本地组件') from None
    detector = cv2.QRCodeDetector()
    rows = []
    for index, path in enumerate(inputs):
        ctx.tick(index, len(inputs), path.name)
        with load(path) as source:
            if source.width * source.height > 24_000_000:
                raise ValueError('二维码识别支持不超过 2400 万像素的图片')
            gray = np.asarray(source.convert('L'))
            _, decoded, points, _ = detector.detectAndDecodeMulti(gray)
            if not any(decoded):
                text, outline, _ = detector.detectAndDecode(gray)
                decoded, points = ([text], outline) if text else ([], None)
            codes = [] if points is None else [
                {'text': text, 'corners': outline.tolist()}
                for text, outline in zip(decoded, points) if text
            ]
            rows.append({'file': path.name, 'codes': codes})
    return report(ctx, '二维码识别.json', rows)
