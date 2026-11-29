"""Duplicate review, local image similarity and safe asset previews."""

from collections import defaultdict
from contextlib import closing
import hashlib
from itertools import islice
import json
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from .core import checked_path, copy_file, digest, extended_path, integer, output_path, param, regular_files, report, safe_name, tool
from .imageops import load
from .pdfprocessing import render_page

IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.avif', '.tif', '.tiff', '.ico'}
TEXT_SUFFIXES = {'.txt', '.md', '.json', '.yaml', '.yml', '.csv', '.xml', '.srt', '.vtt', '.log', '.ini', '.html', '.py', '.js'}


def duplicate_plan(ctx, inputs):
    files = sorted(islice(regular_files(inputs, ctx), 4001), key=lambda path: (str(path).casefold(), str(path)))
    if not 1 <= len(files) <= 4000:
        raise ValueError('去重整理支持 1–4000 个文件')
    sizes = defaultdict(list)
    records = {}
    for file in files:
        info = file.stat()
        sizes[info.st_size].append(file)
        records[output_path(file)] = (info.st_size, info.st_mtime_ns)
    groups = []
    for values in sizes.values():
        if len(values) < 2:
            continue
        hashes = defaultdict(list)
        for file in values:
            hashes[digest(file, ctx=ctx)].append(output_path(file))
        groups.extend(dict(key=code, paths=items) for code, items in sorted(hashes.items()) if len(items)>1)
    stamp = hashlib.sha256(json.dumps([records, groups], ensure_ascii=False).encode('utf-8')).hexdigest()
    return records, groups, stamp


@tool('file.dedupe_collection', '文件', '分组去重与保留副本',
      [param('selection', '保留记录', '{}', 'internal'), param('fingerprint', '分组校验值', '', 'internal')],
      description='按字节内容分组，可改选和撤销选择。导出仅含保留项的目录副本。')
def dedupe_collection(ctx, inputs, params):
    records, groups, stamp = duplicate_plan(ctx, inputs)
    if params['fingerprint'] and params['fingerprint'] != stamp:
        raise ValueError('源文件已变化，请重新分组')
    raw = str(params['selection'])
    if len(raw) > 2 * 1024**2:
        raise ValueError('保留清单过长')
    selected = json.loads(raw)
    groups_by_key = {group['key']: group['paths'] for group in groups}
    if not isinstance(selected, dict) or any(key not in groups_by_key or value not in groups_by_key[key]
                                            for key, value in selected.items()):
        raise ValueError('保留项与当前分组不符')
    skip = set()
    manifest = []
    for key, files in groups_by_key.items():
        keep = selected.get(key, files[0])
        skip.update(value for value in files if value != keep)
        manifest.append(dict(sha256=key, kept=keep, copies=files))
    output = ctx.path('去重副本')
    output.mkdir()
    result = []
    for index, name in enumerate((name for name in records if name not in skip), 1):
        file = extended_path(checked_path(name))
        root = next((extended_path(item) for item in inputs
                     if item.is_dir() and file.is_relative_to(extended_path(item))), None)
        if root is not None:
            root_index = next(i for i, path in enumerate(inputs, 1) if extended_path(path) == root)
            components = [f'{root_index:03d}-{safe_name(root.name)}', *file.relative_to(root).parts]
        else:
            components = [f'{index:04d}-{file.name}']
        target = output.joinpath(*(safe_name(component) for component in components))
        target.parent.mkdir(parents=True, exist_ok=True)
        info = file.stat()
        if (info.st_size, info.st_mtime_ns) != records[name]:
            raise ValueError('源文件在整理时发生变化')
        ctx.tick(index, len(records)-len(skip), file.name)
        copy_file(ctx, file, target)
        if target.stat().st_size != info.st_size:
            raise ValueError('整理期间文件大小已变化')
        result.append(dict(source=name, output=target.relative_to(output).as_posix()))
    return [output, *report(ctx, '去重清单.json', dict(duplicates=manifest, outputs=result))]


def image_hash(path):
    with load(path) as image, image.convert('L').resize((9, 8), Image.Resampling.LANCZOS) as small:
        samples = list(small.getdata())
    return sum(1 << (y * 8 + x) for y in range(8) for x in range(8)
               if samples[y * 9 + x] > samples[y * 9 + x + 1])


@tool('file.similar_images', '文件', '相似图片查找',
      [param('distance', '最大感知距离', '6', 'number')], engines=['Pillow'],
      description='使用 64 位感知特征列出可能相似的图片对，便于人工核对。')
def similar_images(ctx, inputs, params):
    distance = integer(params, 'distance', 0, 24)
    images = list(islice((p for p in regular_files(inputs, ctx) if p.suffix.lower() in IMAGE_SUFFIXES), 501))
    if not 2 <= len(images) <= 500:
        raise ValueError('请选择 2–500 张图片')
    entries = []
    for index, path in enumerate(images):
        ctx.tick(index, len(images), path.name)
        entries.append((path, image_hash(path)))
    pairs = []
    for index, (left, key) in enumerate(entries):
        ctx.check()
        for right, other in entries[index+1:]:
            bits = (key ^ other).bit_count()
            if bits <= distance:
                pairs.append(dict(left=output_path(left), right=output_path(right), distance=bits))
                if len(pairs) > 20000:
                    raise ValueError('相似结果过多，请降低阈值或缩小范围')
    pairs.sort(key=lambda item: item['distance'])
    return report(ctx, '相似图片.json', pairs)


def asset_summary(path):
    return dict(name=path.name, kind='folder' if path.is_dir() else (path.suffix.lstrip('.').lower() or 'file'),
                bytes=0 if path.is_dir() else path.stat().st_size)


@tool('file.inspect_asset', '文件', '通用文件预览与摘要', maximum=1,
      description='打开本机图片、PDF、文本或文档的预览，亦可导出文件类型和体积。')
def inspect_asset(ctx, inputs, params):
    return report(ctx, '文件摘要.json', asset_summary(inputs[0]))


def preview_asset(ctx, raw):
    path = extended_path(raw)
    result = dict(asset=asset_summary(path))
    suffix = path.suffix.lower()
    if path.is_dir():
        result['text'] = '\n'.join(item.name for item in islice(path.iterdir(), 200))
    elif suffix in IMAGE_SUFFIXES:
        with load(path) as image:
            image.thumbnail((1100, 900))
            image.convert('RGBA').save(ctx.path('asset.png'))
        result['image'] = 'asset.png'
    elif suffix == '.pdf':
        import pypdfium2 as pdfium
        if path.stat().st_size > 256 * 1024**2:
            raise ValueError('PDF 超过 256 MiB')
        with closing(pdfium.PdfDocument(str(path))) as pdf:
            if not len(pdf):
                raise ValueError('PDF 没有可预览页面')
            with closing(pdf[0]) as page, closing(render_page(page, 1100)) as bitmap, bitmap.to_pil() as image:
                image.save(ctx.path('asset.png'))
            result.update(image='asset.png', text=f'第 1 页 / 共 {len(pdf)} 页')
    elif suffix in TEXT_SUFFIXES:
        with path.open('rb') as stream:
            data = stream.read(65536)
        encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
        result['text'] = data.decode(encoding, errors='replace')
    elif suffix in ('.docx', '.xlsx', '.pptx'):
        from xml.etree import ElementTree as XML
        member = {'.docx': 'word/document.xml', '.xlsx': 'xl/sharedStrings.xml',
                  '.pptx': 'ppt/slides/slide1.xml'}[suffix]
        with ZipFile(path) as archived:
            if member in archived.NameToInfo and archived.getinfo(member).file_size <= 1024**2:
                data = archived.read(member)
                if b'<!doctype' not in data.lower() and b'<!entity' not in data.lower() and b'\0' not in data:
                    result['text'] = '\n'.join(part.strip() for part in XML.fromstring(data).itertext() if part.strip())[:65536]
    return result
