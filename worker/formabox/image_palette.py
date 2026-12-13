"""Offline source color samples, deterministic palette clustering and PNG cards."""
from collections import Counter
from stat import S_ISREG

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .core import choice, extended_path, integer, param, report, tool
from .imageops import open_image

MAX_FILES = 64
MAX_FILE_BYTES = 96 * 1024 * 1024
MAX_BATCH_BYTES = 1024 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_BATCH_PIXELS = 512_000_000
MAX_EDGE = 24_000
SAMPLE_EDGE = 256
REPORT_NAME = 'image-palettes.json'


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _sample_size(width, height):
    edge = max(width, height)
    if edge <= SAMPLE_EDGE:
        return width, height
    return max(1, (width * SAMPLE_EDGE + edge // 2) // edge), max(1, (height * SAMPLE_EDGE + edge // 2) // edge)


def _read_sample(path, number, remaining_bytes, remaining_pixels):
    try:
        info = path.stat()
        if not S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            raise ValueError(f'第 {number} 张：需要不超过 96 MiB 的普通图像文件')
        if info.st_size > remaining_bytes:
            raise ValueError('图像总文件大小超过 1 GiB，请分批处理')
        with open_image(path) as source:
            pixels = source.width * source.height
            if not 1 <= pixels <= MAX_PIXELS or max(source.size) > MAX_EDGE:
                raise ValueError(f'第 {number} 张：超过单张像素或边长上限')
            if pixels > remaining_pixels:
                raise ValueError('图像总像素超过 5.12 亿，请分批处理')
            if getattr(source, 'n_frames', 1) != 1:
                raise ValueError(f'第 {number} 张：不接受动画或多帧图像，请先拆分')
            ImageOps.exif_transpose(source, in_place=True)
            with source.convert('RGBA') as image:
                source_size = list(image.size)
                box = image.getbbox(alpha_only=True)
                if box is None:
                    raise ValueError(f'第 {number} 张：完全透明，没有颜色可提取')
                size = _sample_size(box[2] - box[0], box[3] - box[1])
                # Nearest-neighbor chooses a real source color; resizing with
                # interpolation would invent RGB blends and alpha weights.
                with image.resize(size, Image.Resampling.NEAREST, box=box) as sample:
                    data = sample.tobytes()
        if _stamp(path.stat()) != _stamp(info):
            raise ValueError(f'第 {number} 张：原图处理期间已变化，请重新添加')
    except Image.DecompressionBombError:
        raise ValueError(f'第 {number} 张：超过解码像素上限') from None
    except (OSError, SyntaxError, RuntimeError):
        raise ValueError(f'第 {number} 张：图像损坏、无法读取或缺少对应解码器') from None
    return data, source_size, size, box, pixels, info.st_size


def _bucket(points):
    spreads = [max(rgb[channel] for rgb, _, _ in points) - min(rgb[channel] for rgb, _, _ in points)
               for channel in range(3)]
    axis = max(range(3), key=spreads.__getitem__)
    weight = sum(alpha for _, _, alpha in points)
    return points, weight, axis, spreads[axis]


def _group_colors(counts, weights, maximum, check):
    points = [(rgb, count, weights[rgb]) for rgb, count in sorted(counts.items())]
    if len(points) <= maximum:
        return points
    buckets = [_bucket(points)]
    while len(buckets) < maximum:
        check()
        choices = [idx for idx, (colors, _, _, _) in enumerate(buckets) if len(colors) > 1]
        if not choices:
            break
        index = max(choices, key=lambda idx: (buckets[idx][1] * buckets[idx][3], buckets[idx][1], len(buckets[idx][0])))
        colors, weight, axis, _ = buckets.pop(index)
        ordered = sorted(colors, key=lambda entry: (entry[0][axis], entry[0]))
        accumulated = 0
        cut = 1
        for i, (_, _, alpha) in enumerate(ordered[:-1], 1):
            accumulated += alpha
            cut = i
            if 2 * accumulated >= weight:
                break
        buckets.extend((_bucket(ordered[:cut]), _bucket(ordered[cut:])))

    grouped = []
    for colors, weight, _, _ in buckets:
        sums = [sum(rgb[channel] * alpha for rgb, _, alpha in colors) for channel in range(3)]
        # Report an observed RGB color closest to the weighted centroid, not
        # an invented average unavailable in the input screenshot.
        rgb = min((entry[0] for entry in colors),
                  key=lambda c: (sum((c[i] * weight - sums[i]) ** 2 for i in range(3)), c))
        grouped.append((rgb, sum(count for _, count, _ in colors), weight))
    return grouped


def _palette(data, maximum, check):
    counts, weights = Counter(), Counter()
    for r, g, b, a in zip(data[0::4], data[1::4], data[2::4], data[3::4]):
        if a:
            rgb = (r, g, b)
            counts[rgb] += 1
            weights[rgb] += a
    if not counts:
        return None
    total = sum(weights.values())
    grouped = sorted(_group_colors(counts, weights, maximum, check), key=lambda entry: (-entry[2], entry[0]))
    parts = [divmod(weight * 10_000, total) for _, _, weight in grouped]
    basis_points = [part[0] for part in parts]
    remainder = 10_000 - sum(basis_points)
    for index in sorted(range(len(parts)), key=lambda i: (-parts[i][1], i))[:remainder]:
        basis_points[index] += 1
    colors = [dict(hex='#%02X%02X%02X' % rgb, rgb=list(rgb), sample_count=count,
                   opacity_weight=weight, percent=points / 100)
              for (rgb, count, weight), points in zip(grouped, basis_points)]
    return colors, sum(counts.values()), total, len(counts)


def _label_ink(rgb):
    def linear(value):
        channel = value / 255
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
    luminance = sum(factor * linear(value) for factor, value in zip((0.2126, 0.7152, 0.0722), rgb))
    return '#000000' if (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) else '#FFFFFF'


def _draw_swatch(path, number, colors, sampled_visible):
    header_font, label_font, small_font = (ImageFont.load_default(size=size) for size in (28, 22, 15))
    with Image.new('RGB', (620, 104 + 60 * len(colors)), '#F6F8FC') as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, image.width, 87), fill='#17243C')
        draw.text((24, 15), f'PALETTE {number:03d}', font=header_font, fill='#FFFFFF')
        draw.text((26, 53), f'{len(colors)} colors  /  {sampled_visible:,} visible samples  /  opacity-weighted',
                  font=small_font, fill='#D5E2F9')
        for rank, color in enumerate(colors):
            y = 98 + rank * 60
            draw.rounded_rectangle((24, y, 393, y + 49), radius=10,
                                   fill=color['hex'], outline='#C3CDE0', width=1)
            draw.text((42, y + 25), color['hex'], font=label_font, fill=_label_ink(color['rgb']), anchor='lm')
            draw.text((592, y + 24), f'{color["percent"]:.2f}%', font=label_font, fill='#182845', anchor='rm')
        image.save(path, format='PNG')


@tool('image.palette', '图片', '图片主色提取与色卡', [
    param('colors', '最多提取颜色（2–16）', '6', 'number'),
    param('swatch', '同时输出带色值和百分比的 PNG 色卡', 'true', 'bool'),
], maximum=MAX_FILES, engines=['Pillow'],
    description='按可见像素提取主色与 HTML 色值。忽略全透明像素，半透明按不透明度加权；输出 JSON 和可选色卡，不记录来源文件名或路径。')
def image_palette(ctx, inputs, p):
    if not 1 <= len(inputs) <= MAX_FILES:
        raise ValueError(f'请选择 1–{MAX_FILES} 张图像')
    maximum = integer(p, 'colors', 2, 16)
    draw_card = choice(p, 'swatch', ('true', 'false')) == 'true'
    remaining_pixels, remaining_bytes = MAX_BATCH_PIXELS, MAX_BATCH_BYTES
    outputs, images = [], []
    for number, source in enumerate(inputs, 1):
        ctx.tick(number - 1, len(inputs), f'正在从第 {number} 张图片提取颜色')
        data, size, sample_size, sample_box, pixels, file_bytes = _read_sample(
            extended_path(source), number, remaining_bytes, remaining_pixels)
        remaining_pixels -= pixels
        remaining_bytes -= file_bytes
        palette = _palette(data, maximum, ctx.check)
        if palette is None:
            raise ValueError(f'第 {number} 张：有限采样未覆盖可见像素，请裁去多余透明区域后重试')
        colors, visible, weight, distinct = palette
        sampled = sample_size[0] * sample_size[1]
        row = dict(number=number, image_size=size, sample_size=list(sample_size), sample_box=list(sample_box),
                   sampled_pixels=sampled, visible_sampled_pixels=visible, transparent_sampled_pixels=sampled-visible,
                   opacity_weight_total=weight, clustered=distinct > maximum, colors=colors)
        if draw_card:
            ctx.check()
            output = ctx.path(f'palette-{number:03d}.png')
            _draw_swatch(extended_path(output), number, colors, visible)
            outputs.append(output)
            row['swatch'] = output.name
        images.append(row)
    ctx.check()
    outputs.extend(report(ctx, REPORT_NAME, dict(version=1, method='deterministic_nearest_visible_bounds',
                                                 alpha='ignore_zero_weight_by_opacity', percent_basis='opacity_weight',
                                                 color_space='decoded_rgb_no_icc_transform', images=images)))
    return outputs
