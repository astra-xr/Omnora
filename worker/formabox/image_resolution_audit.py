"""Header-only batch preflight using physical pixels after EXIF orientation."""
from stat import S_ISREG

from PIL import Image

from .core import choice, extended_path, integer, param, report, tool
from .imageops import open_image

MAX_FILES = 256
MAX_BYTES = 128 * 1024 * 1024
ORIENTATIONS = ('any', 'landscape', 'portrait', 'square')


def _inspect(source, rules):
    try:
        original = source.stat()
        if not S_ISREG(original.st_mode):
            return {'status': 'unreadable', 'issues': ['not_regular_file']}
        if original.st_size > MAX_BYTES:
            return {'status': 'unreadable', 'issues': ['file_too_large']}
        with open_image(source) as image:
            width, height = image.size
            if not 1 <= width * height <= 64_000_000 or max(width, height) > 32_000:
                return {'status': 'unreadable', 'issues': ['image_too_large']}
            if getattr(image, 'is_animated', False) or getattr(image, 'n_frames', 1) != 1:
                return {'status': 'unreadable', 'issues': ['multiple_frames']}
            fmt = image.format
            if image.getexif().get(274) in (5, 6, 7, 8):
                width, height = height, width
        after = source.stat()
        def stamp(s):
            return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
        if stamp(original) != stamp(after):
            return {'status': 'unreadable', 'issues': ['source_changed']}
    except Image.DecompressionBombError:
        return {'status': 'unreadable', 'issues': ['image_too_large']}
    except (OSError, SyntaxError, RuntimeError, ValueError, TypeError, OverflowError):
        return {'status': 'unreadable', 'issues': ['invalid_or_unsupported']}
    issues = []
    facing = 'square' if width == height else ('landscape' if width > height else 'portrait')
    for axis, measured, lo, hi in (
        ('width', width, rules['min_width'], rules['max_width']),
        ('height', height, rules['min_height'], rules['max_height']),
    ):
        if lo and measured < lo:
            issues.append(f'{axis}_too_small')
        if hi and measured > hi:
            issues.append(f'{axis}_too_large')
    if rules['orientation'] not in ('any', facing):
        issues.append('wrong_orientation')
    return dict(status='mismatch' if issues else 'pass', format=fmt, width=width, height=height,
                orientation=facing, issues=issues)


@tool('image.resolution_audit', '图片', '图片分辨率批量验收', [
    param('min_width', '最小宽度（像素，0 不限）', '0', 'number'),
    param('min_height', '最小高度（像素，0 不限）', '0', 'number'),
    param('max_width', '最大宽度（像素，0 不限）', '0', 'number'),
    param('max_height', '最大高度（像素，0 不限）', '0', 'number'),
    param('orientation', '方向要求（any 不限 / landscape 横 / portrait 竖 / square 方）',
          'any', 'choice', list(ORIENTATIONS)),
    param('include_names', '报告包含原文件名（不含路径）', 'false', 'bool'),
], maximum=MAX_FILES, engines=['Pillow'],
    description='按 EXIF 正向检查单帧图像的像素尺寸和方向；生成匿名 JSON，不解码整张图、不校验图像完整性。')
def image_resolution_audit(ctx, inputs, p):
    rules = {key: integer(p, key, 0, 32_000)
             for key in ('min_width', 'min_height', 'max_width', 'max_height')}
    for axis in ('width', 'height'):
        lo, hi = rules['min_' + axis], rules['max_' + axis]
        if hi and lo > hi:
            raise ValueError('最小尺寸不能大于相应的最大尺寸')
    rules['orientation'] = choice(p, 'orientation', ORIENTATIONS)
    names = choice(p, 'include_names', ('true', 'false')) == 'true'
    totals = dict.fromkeys(('pass', 'mismatch', 'unreadable'), 0)
    rows = []
    for pos, source in enumerate(inputs, 1):
        ctx.tick(pos - 1, len(inputs), f'正在检查第 {pos} 张图')
        result = _inspect(extended_path(source), rules)
        if names:
            result['basename'] = source.name
        totals[result['status']] += 1
        rows.append(dict(number=pos, **result))
    ctx.check()
    return report(ctx, 'image-resolution-audit.json',
                  dict(version=1, scope='header_only_exif_upright_pixels', rules=rules,
                       totals=totals, images=rows))
