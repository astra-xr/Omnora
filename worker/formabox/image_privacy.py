"""Local image privacy inspection, copy generation and independent result verification."""

from collections import Counter
from io import BytesIO
from itertools import chain
from pathlib import Path
import base64
import hashlib
import json
import os
import re
from tempfile import TemporaryDirectory
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from .core import (Cancelled, Context, checked_path, display_path, param, path_is_link, report, safe_name,
                   tool, truth, walk_tree)
from .image_privacy_formats import READERS, WRITERS
from .image_privacy_avif import AvifContainer, UnsupportedAvif
from .image_privacy_metadata import (CHOICES, GROUPS, SENSITIVE, Field, exif_fields, exif_groups,
                                     picked, process_block, xmp_fields)
from .protocol import InvalidRequest, MissingDependency


REPORT = '图片隐私清理报告.omnora-image-privacy.json'
MAX_BYTES = 64 * 1024**2
MAX_REPORT = 1024**2
MAX_FILES = 256
MAX_VISITED = 20000
MAX_FRAMES = 256
MAX_PIXELS = 40_000_000
MAX_FRAME_PIXELS = 120_000_000
FORMATS = {
    '.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP', '.gif': 'GIF',
    '.bmp': 'BMP', '.tif': 'TIFF', '.tiff': 'TIFF', '.avif': 'AVIF', '.heic': 'HEIF', '.heif': 'HEIF',
}
MODES = ('thorough', 'privacy', 'location', 'custom')
SAFE_MESSAGES = {
    'file_limit': '文件为空或超过 64 MiB',
    'unsupported': '图片格式或多图结构暂无可验证的清理方案',
    'tiff_mode': '多页 TIFF 仅支持明确允许无损重写后的彻底清理',
    'quality': '输出的像素、方向、色彩或动画结构与原图不一致，已丢弃候选副本',
    'changed': '原件在读取期间发生变化',
    'collision': '本批存在同名产物',
    'invalid': '文件损坏、格式不匹配或结构无法安全读取',
    'limits': '图片帧数、像素或元数据超过安全上限',
    'space': '无法写入产物，请检查磁盘空间和写入权限',
    'dependency': '缺少适用于此格式的本地解码器',
}


class PrivacyFailure(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(SAFE_MESSAGES[code])


def local_path(value, *, allow_missing=False):
    if os.name == 'nt' and isinstance(value, str) and value.strip():
        import ctypes
        from ctypes import wintypes

        anchor = display_path(Path(value).expanduser()).absolute().anchor
        if anchor.startswith('\\\\'):
            raise InvalidRequest('图片隐私清理只接受本地磁盘路径')
        drive_type = ctypes.WinDLL('kernel32').GetDriveTypeW
        drive_type.argtypes = [wintypes.LPCWSTR]
        drive_type.restype = wintypes.UINT
        if drive_type(anchor) == 4:
            raise InvalidRequest('图片隐私清理只接受本地磁盘路径')
    return checked_path(value, allow_missing=allow_missing)


def photo_bytes(path):
    if not path.is_file() or path_is_link(path):
        raise PrivacyFailure('invalid')
    before = path.stat()
    if not 0 < before.st_size <= MAX_BYTES:
        raise PrivacyFailure('file_limit')
    with path.open('rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
        raise PrivacyFailure('changed')
    if len(data) != before.st_size or len(data) > MAX_BYTES:
        raise PrivacyFailure('changed')
    return data, before


def photo_image(data, suffix):
    if suffix in ('.heic', '.heif'):
        try:
            from pillow_heif import register_heif_opener
        except ImportError as error:
            raise MissingDependency('HEIC/HEIF 需要可用的本地解码器 pillow-heif') from error
        register_heif_opener()
    try:
        image = Image.open(BytesIO(data))
    except UnidentifiedImageError as error:
        if suffix == '.avif' and 'AVIF' not in Image.OPEN:
            raise MissingDependency('AVIF 需要带 AVIF 解码支持的 Pillow') from error
        raise
    if image.format != FORMATS.get(suffix) and not (image.format == 'MPO' and FORMATS.get(suffix) == 'JPEG'):
        image.close()
        raise PrivacyFailure('invalid')
    return image


def sha(data):
    return hashlib.sha256(data).hexdigest()


def display_info(image):
    exif = image.getexif()
    exif_ifd = exif.get_ifd(34665) if 34665 in exif else {}
    return (exif.get(274, 1), exif_ifd.get(40961, exif.get(40961)),
            sha(image.info.get('icc_profile') or b''), image.info.get('loop'),
            image.info.get('default_image', False))


def raster_signature(image, check):
    count = getattr(image, 'n_frames', 1)
    if not 1 <= count <= MAX_FRAMES:
        raise PrivacyFailure('limits')
    total, frames = 0, []
    display = display_info(image)
    for index in range(count):
        check()
        image.seek(index)
        pixels = image.width * image.height
        total += pixels
        if pixels > MAX_PIXELS or total > MAX_FRAME_PIXELS:
            raise PrivacyFailure('limits')
        image.load()
        render = display_info(image)
        frames.append((image.size, image.mode, sha(image.tobytes()), sha(image.getpalette() and bytes(image.getpalette()) or b''),
                       repr(image.info.get('transparency')), image.info.get('duration', 0), render[:3]))
    return display, frames


def fallback_fields(image, check):
    fields = []
    is_tiff = image.format == 'TIFF'
    count = getattr(image, 'n_frames', 1)
    if count > MAX_FRAMES:
        raise PrivacyFailure('limits')
    for index in range(count if is_tiff else 1):
        check()
        image.seek(index)
        try:
            if is_tiff:
                base = dict(image.tag_v2.items())
                exif = image.getexif()
                nested = dict(exif.get_ifd(34665)) if 34665 in exif else {}
                gps = dict(exif.get_ifd(34853)) if 34853 in exif else {}
                items = exif_fields((base, nested, gps, {}, False), tiff=True)
                fields.extend(Field(field.group, f'第 {index + 1} 页 / {field.name}', field.value, field.source)
                              for field in items)
            elif image.info.get('exif'):
                fields.extend(exif_fields(exif_groups(image.info['exif'])))
        except (ValueError, TypeError, IndexError, KeyError, OSError, SyntaxError):
            fields.append(Field('unknown', 'EXIF 或 TIFF 标签无法完整读取', '', 'exif'))
        xmp = image.info.get('xmp')
        if xmp:
            try:
                decoded, _ = xmp_fields(xmp.encode('utf-8') if isinstance(xmp, str) else xmp)
                fields.extend(decoded)
            except (ValueError, SyntaxError):
                fields.append(Field('unknown', 'XMP 无法完整读取', '', 'xmp'))
        if image.info.get('icc_profile') and not is_tiff:
            fields.append(Field('render', 'ICC 色彩配置', '保留以维持颜色', 'icc'))
        if len(fields) > 8000:
            raise PrivacyFailure('limits')
    if not is_tiff:
        fields.append(Field('unknown', '容器中的私有或未知字段无法完整核对', '', 'container'))
    return fields


def inspect_container(data, image, check):
    if image.format == 'AVIF' and getattr(image, 'n_frames', 1) == 1:
        try:
            container = AvifContainer(data)
            return container, container.clean(check)[0]
        except UnsupportedAvif:
            return None, fallback_fields(image, check)
    if image.format not in READERS:
        return None, fallback_fields(image, check)
    blocks = READERS[image.format](data)
    fields = []
    for block in blocks:
        check()
        fields.extend(process_block(block)[1])
        if len(fields) > 8000:
            raise PrivacyFailure('limits')
    return blocks, fields


def metadata_counts(fields):
    return Counter(field.group for field in fields if field.group != 'render')


def selected_groups(params):
    mode = params.get('mode', 'thorough')
    if mode not in MODES:
        raise InvalidRequest('清理模式无效')
    if mode == 'thorough':
        return set(CHOICES)
    if mode == 'privacy':
        return SENSITIVE
    if mode == 'location':
        return {'location'}
    choices = params.get('categories', '')
    if not isinstance(choices, str):
        raise InvalidRequest('自定义类别需要使用逗号分隔')
    selected = {value.strip() for value in choices.split(',') if value.strip()}
    if not selected or not selected.issubset(CHOICES):
        raise InvalidRequest('请选择有效的自定义清理类别')
    return selected


def rewrite_tiff(image, params, check):
    if params.get('mode', 'thorough') != 'thorough' or not truth(params.get('allow_tiff_rewrite')):
        raise PrivacyFailure('tiff_mode')
    count = getattr(image, 'n_frames', 1)
    if not 1 <= count <= 64:
        raise PrivacyFailure('limits')
    profile = image.info.get('icc_profile')
    frames, total = [], 0
    try:
        for index in range(count):
            check()
            image.seek(index)
            if (image.mode not in ('L', 'RGB', 'RGBA', 'CMYK', 'I;16') or image.getexif().get(274, 1) != 1
                    or image.info.get('icc_profile') != profile):
                raise PrivacyFailure('unsupported')
            total += image.width * image.height * (2 if image.mode == 'I;16' else len(image.getbands()))
            if total > MAX_BYTES - 65536:
                raise PrivacyFailure('limits')
            # A fresh image only receives the raster and the explicitly retained profile.
            frames.append(Image.frombytes(image.mode, image.size, image.tobytes()))
        stream = BytesIO()
        settings = {'icc_profile': profile} if profile else {}
        frames[0].save(stream, format='TIFF', save_all=True, append_images=frames[1:], compression='raw', **settings)
        return stream.getvalue()
    finally:
        for frame in frames:
            frame.close()


def reset_times(path):
    fixed = 946684800
    if os.name != 'nt':
        os.utime(path, (fixed, fixed))
        return ['access', 'modified']
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    set_times = kernel.SetFileTime
    set_times.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 3
    set_times.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    date = (11644473600 + fixed) * 10_000_000
    stamp = wintypes.FILETIME(date & 0xffffffff, date >> 32)
    handle = create(str(path), 0x0100, 7, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not set_times(handle, ctypes.byref(stamp), ctypes.byref(stamp), ctypes.byref(stamp)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        close(handle)
    return ['creation', 'access', 'modified']


def clean_copy(ctx, source, destination, params, selected, expected_source=None):
    data, _ = photo_bytes(source)
    if expected_source is not None and sha(data) != expected_source:
        raise PrivacyFailure('changed')
    suffix = source.suffix.lower()
    with photo_image(data, suffix) as image:
        blocks, before = inspect_container(data, image, ctx.check)
        if ((image.format not in WRITERS and image.format != 'TIFF' and not isinstance(blocks, AvifContainer)) or
                (isinstance(blocks, list) and any(block.role == 'multi_image' for block in blocks))):
            raise PrivacyFailure('unsupported')
        signature = raster_signature(image, ctx.check)
        if image.format == 'TIFF':
            encoded = rewrite_tiff(image, params, ctx.check)
            method = 'lossless_rewrite'
        elif isinstance(blocks, AvifContainer):
            _, encoded = blocks.clean(ctx.check, selected, full=params.get('mode', 'thorough') == 'thorough')
            method = 'container'
        else:
            revised = []
            for block in blocks:
                ctx.check()
                new_block, _ = process_block(block, selected, full=params.get('mode', 'thorough') == 'thorough')
                if new_block is not None:
                    revised.append(new_block)
            encoded = WRITERS[image.format](revised)
            method = 'container'
    if len(encoded) > MAX_BYTES:
        raise PrivacyFailure('limits')
    ctx.check()
    with destination.open('xb') as stream:
        stream.write(encoded)
    written, _ = photo_bytes(destination)
    with photo_image(written, suffix) as output:
        _, after = inspect_container(written, output, ctx.check)
        if raster_signature(output, ctx.check) != signature:
            raise PrivacyFailure('quality')
    # Changing a selective mode must not discard unrelated fields.
    if method == 'container' and params.get('mode', 'thorough') != 'thorough':
        kept = Counter(field for field in before if not picked(field, selected))
        if kept - Counter(after):
            raise PrivacyFailure('quality')
    reset = reset_times(destination) if truth(params.get('reset_times')) else []
    before_counts, after_counts = metadata_counts(before), metadata_counts(after)
    unresolved = any(picked(field, selected) or field.group == 'unknown' for field in after)
    return dict(status='partial' if unresolved else 'success', method=method, before_count=sum(before_counts.values()),
                after_count=sum(after_counts.values()), removed=dict(before_counts - after_counts),
                residual=dict(after_counts), sensitive_remaining=any(field.group in SENSITIVE for field in after),
                metadata_uncertain=any(field.group == 'unknown' for field in after),
                before_bytes=len(data), after_bytes=len(written), decoded=True, pixels_match=True,
                frames=len(signature[1]), reset_times=reset)


def discover(inputs, recursive, check=lambda: None):
    paths, seen, visited = [], set(), 0
    for source in inputs:
        check()
        folder_input = source.is_dir()
        if folder_input:
            candidates = (entry for folder, names, _ in walk_tree(source)
                          for entry in chain((folder,), (folder / name for name in names))) if recursive else source.iterdir()
        else:
            candidates = (source,)
        for file in candidates:
            check()
            visited += 1
            if visited > MAX_VISITED:
                raise InvalidRequest('扫描条目超过 20,000，请缩小范围')
            if file.suffix.lower() not in FORMATS and folder_input:
                continue
            if folder_input and (path_is_link(file) or not file.is_file()):
                continue
            if folder_input and (file.name.startswith('.omnora-原件备份-') or any(part.startswith('.omnora-image-')
                                 for part in display_path(file).relative_to(display_path(source)).parts[:-1])):
                continue
            key = os.path.normcase(str(display_path(file)))
            if key in seen:
                continue
            paths.append(file)
            seen.add(key)
            if len(paths) > MAX_FILES:
                raise InvalidRequest('每批最多 256 张图片，请分批导入')
    return paths


def filename_for(source, params, position):
    if truth(params.get('anonymous')):
        stem = f'图片-{uuid.uuid4().hex[:12]}'
    else:
        naming = params.get('naming', '{stem}-已清理')
        if not isinstance(naming, str) or len(naming) > 120 or re.search(r'[{}]', naming.replace('{stem}', '').replace('{n}', '')):
            raise InvalidRequest('文件命名允许普通文字、{stem} 和 {n}')
        stem = re.sub(r'\{(stem|n)\}', lambda result: source.stem[:140] if result[1] == 'stem' else f'{position:04d}', naming)
        if len(stem) > 190:
            raise InvalidRequest('生成的名称过长')
    return safe_name(stem + source.suffix)


def issue(error):
    if isinstance(error, PrivacyFailure):
        return str(error)
    if isinstance(error, MissingDependency):
        return SAFE_MESSAGES['dependency']
    if isinstance(error, Image.DecompressionBombError):
        return SAFE_MESSAGES['limits']
    if isinstance(error, PermissionError) or isinstance(error, OSError) and error.errno in (13, 28, 122):
        return SAFE_MESSAGES['space']
    if isinstance(error, FileExistsError):
        return SAFE_MESSAGES['collision']
    if isinstance(error, InvalidRequest):
        return str(error)
    return SAFE_MESSAGES['invalid']


@tool('image.privacy_clean', '隐私', '图片隐私清理', [
    param('mode', '清理方式', 'thorough', 'choice', list(MODES)),
    param('categories', '自定义类别（逗号分隔）', ''),
    param('recursive', '递归扫描子文件夹', 'true', 'bool'),
    param('naming', '产物名称规则（{stem} 原名，{n} 序号）', '{stem}-已清理'),
    param('conflict', '批内同名处理', 'rename', 'choice', ['rename', 'skip', 'fail']),
    param('anonymous', '使用匿名文件名', 'false', 'bool'),
    param('reset_times', '重置产物文件时间', 'false', 'bool'),
    param('allow_tiff_rewrite', '允许无损重写 TIFF', 'false', 'bool'),
], engines=['Pillow'], description='按格式无损移除图片元数据，并重新读回和验证每张输出。')
def clean_images(ctx, inputs, params):
    local_path(str(ctx.root))
    groups = selected_groups(params)
    conflict = params['conflict']
    if conflict not in ('rename', 'skip', 'fail'):
        raise InvalidRequest('重名策略无效')
    sources = discover([local_path(str(path)) for path in inputs], truth(params['recursive']), ctx.check)
    if not sources:
        raise InvalidRequest('在所选范围内没有图片')
    outputs, rows, names = [], [], {REPORT.casefold(), '.omnora-commit.json'}
    for pos, source in enumerate(sources, 1):
        ctx.tick(pos - 1, len(sources), f'检查第 {pos} / {len(sources)} 张图片')
        row = dict(item=f'图片 {pos:04d}' if truth(params['anonymous']) else source.name, format=source.suffix.lower())
        destination = None
        try:
            name = filename_for(source, params, pos)
            if name.casefold() in names:
                if conflict == 'skip':
                    rows.append(dict(row, status='skipped', reason=SAFE_MESSAGES['collision'], decoded=False))
                    continue
                if conflict == 'fail':
                    raise PrivacyFailure('collision')
                path = Path(name)
                number = 2
                while name.casefold() in names:
                    name = f'{path.stem}-{number}{path.suffix}'
                    number += 1
            destination = ctx.path(name)
            row.update(clean_copy(ctx, source, destination, params, groups), output=name)
            ctx.result_details[destination] = {'image_privacy_status': row['status']}
            outputs.append(destination)
            names.add(name.casefold())
        except (Cancelled, MemoryError):
            raise
        except (OSError, ValueError, TypeError, OverflowError, KeyError, SyntaxError, MissingDependency,
                Image.DecompressionBombError) as error:
            if destination is not None:
                destination.unlink(missing_ok=True)
            row.update(status='failed', reason=issue(error), decoded=False)
        rows.append(row)
    ctx.tick(len(sources), len(sources), '已完成逐张复验')
    counts = Counter(row['status'] for row in rows)
    receipt, = report(ctx, REPORT, dict(format='omnora-image-privacy-1', mode=params['mode'], counts=dict(counts), images=rows))
    ctx.result_details[receipt] = {'image_privacy': dict(counts)}
    # Workflows consume verified image outputs first; the report remains a separate last artifact.
    return [*outputs, receipt]


def atomic_image_replace(source, candidate, backup):
    import ctypes
    from ctypes import wintypes

    replace_file = ctypes.WinDLL('kernel32', use_last_error=True).ReplaceFileW
    replace_file.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                             wintypes.LPVOID, wintypes.LPVOID]
    replace_file.restype = wintypes.BOOL
    if backup.exists():
        raise FileExistsError('原件备份名称冲突')
    if not replace_file(str(source), str(candidate), str(backup), 0, None, None):
        error = ctypes.get_last_error()
        if not source.exists() and backup.exists():
            try:
                backup.rename(source)
            except OSError as recovery:
                raise InvalidRequest(f'替换失败，请保留原件备份 {display_path(backup)}') from recovery
        raise ctypes.WinError(error)


def replace_image(request, *, restore=False):
    if os.name != 'nt' or request.get('confirmed') is not True:
        raise InvalidRequest('覆盖和恢复原件需要明确确认，并使用 Windows 原子替换')
    source = local_path(request.get('path'))
    expected = request.get('snapshot')
    if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
        raise InvalidRequest('原件尚未通过审核')
    if sha(photo_bytes(source)[0]) != expected:
        raise PrivacyFailure('changed')
    options = request.get('params', {})
    if not isinstance(options, dict):
        raise InvalidRequest('替换参数无效')
    if not restore and truth(options.get('anonymous')):
        raise InvalidRequest('匿名文件名仅适用于清理副本')
    identifier = uuid.uuid4().hex
    backup = source.with_name(f'.omnora-原件备份-{identifier}{source.suffix}')
    with TemporaryDirectory(prefix='.omnora-image-', dir=source.parent) as folder:
        candidate = Path(folder) / safe_name(source.name)
        if restore:
            saved = local_path(request.get('backup'))
            if saved.parent != source.parent or not saved.name.startswith('.omnora-原件备份-'):
                raise InvalidRequest('请选择该原件的相邻备份')
            contents, _ = photo_bytes(saved)
            if sha(contents) != request.get('backup_snapshot'):
                raise InvalidRequest('原件备份已变化')
            candidate.write_bytes(contents)
            result = {'status': 'restored'}
        else:
            candidate_options = dict(options, reset_times=False)
            result = clean_copy(Context(Path(folder), progress=lambda *_args, **_kwargs: None), source, candidate,
                                candidate_options, selected_groups(candidate_options), expected_source=expected)
            if result['status'] != 'success':
                raise InvalidRequest('仍有需要核对的元数据，已保留原件。请使用副本模式查看报告。')
        with candidate.open('r+b') as stream:
            os.fsync(stream.fileno())
        replacement = sha(photo_bytes(candidate)[0])
        if sha(photo_bytes(local_path(str(source)))[0]) != expected:
            raise PrivacyFailure('changed')
        atomic_image_replace(source, candidate, backup)
    if truth(options.get('reset_times')) and not restore:
        try:
            result['reset_times'] = reset_times(source)
        except OSError:
            result['time_warning'] = '图片已替换，系统文件时间重置失败。'
    return dict(result, path=str(display_path(source)), snapshot=replacement, backup=str(display_path(backup)),
                backup_snapshot=expected)


def privacy_preview(request):
    action = request.get('action')
    if action in ('replace', 'restore'):
        return replace_image(request, restore=action == 'restore')
    if action == 'report':
        path = local_path(request.get('path'))
        if path.name != REPORT or not path.is_file():
            raise InvalidRequest('请选择万象生成的隐私报告')
        with path.open('rb') as stream:
            data = stream.read(MAX_REPORT + 1)
        if len(data) > MAX_REPORT:
            raise InvalidRequest('隐私报告超过读取上限')
        result = json.loads(data)
        if not isinstance(result, dict) or result.get('format') != 'omnora-image-privacy-1':
            raise InvalidRequest('隐私报告格式无效')
        return result
    if action == 'scan':
        inputs = request.get('inputs')
        if not isinstance(inputs, list) or not 1 <= len(inputs) <= MAX_FILES:
            raise InvalidRequest('请选择要检查的图片或文件夹')
        paths = discover([local_path(path) for path in inputs], truth(request.get('recursive', True)))
        return {'items': [dict(name=path.name, path=str(display_path(path)), suffix=path.suffix.lower()) for path in paths]}
    if action != 'inspect':
        raise InvalidRequest('图片隐私检查操作无效')
    path = local_path(request.get('path'))
    data, stat = photo_bytes(path)
    with photo_image(data, path.suffix.lower()) as image:
        _, fields = inspect_container(data, image, lambda: None)
        image.seek(0)
        frames = getattr(image, 'n_frames', 1)
        dimensions = image.size
        thumbnail = ''
        if image.width * image.height > MAX_PIXELS or frames > MAX_FRAMES:
            raise PrivacyFailure('limits')
        with ImageOps.exif_transpose(image) as upright:
            upright.thumbnail((360, 240))
            with upright.convert('RGBA') as view:
                clean = Image.frombytes(view.mode, view.size, view.tobytes())
                with clean, BytesIO() as buffer:
                    clean.save(buffer, format='PNG')
                    thumbnail = 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
        return dict(format=image.format, frames=frames, width=dimensions[0], height=dimensions[1],
                    bytes=len(data), created_ms=(getattr(stat, 'st_birthtime', stat.st_ctime)
                                                 if os.name == 'nt' else getattr(stat, 'st_birthtime', 0)) * 1000,
                    modified_ms=stat.st_mtime * 1000, count=sum(metadata_counts(fields).values()),
                    sensitive=sorted({field.group for field in fields if field.group in SENSITIVE}),
                    fields=[field.public() for field in fields[:300]], field_count=len(fields),
                    thumbnail=thumbnail, snapshot=sha(data))
