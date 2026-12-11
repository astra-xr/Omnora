from .core import *
from collections import Counter
from datetime import datetime
import zipfile, stat, mimetypes, unicodedata
from PIL import Image

@tool('file.hash','文件','文件哈希校验',[param('algorithm','算法','sha256','choice',['sha256','sha512','sha1','md5']),param('expected','预期值（单文件，可空）','')])
def hashes(ctx,inputs,p):
    algorithm=choice(p,'algorithm',['sha256','sha512','sha1','md5']); fs=list(regular_files(inputs,ctx)); data=[]
    if not fs: raise ValueError('没有普通文件')
    if p['expected'] and len(fs)!=1: raise ValueError('预期哈希只支持单文件')
    for i,f in enumerate(fs):
        ctx.tick(i,len(fs),f.name); h=digest(f,algorithm,ctx); data.append(dict(file=output_path(f),algorithm=algorithm,hash=h,match=h.lower()==str(p['expected']).strip().lower() if p['expected'] else None))
    return report(ctx,'hashes.json',data)

@tool('file.duplicates','文件','重复文件查找（仅报告）')
def duplicates(ctx,inputs,p):
    sizes={}; groups={}
    for f in regular_files(inputs,ctx): sizes.setdefault(f.stat().st_size,[]).append(f)
    for fs in sizes.values():
        if len(fs)>1:
            for f in fs: ctx.check(); groups.setdefault(digest(f,ctx=ctx),[]).append(output_path(f))
    return report(ctx,'duplicates.json',[dict(sha256=h,files=fs) for h,fs in groups.items() if len(fs)>1])

def photo_date(path):
    with Image.open(path) as image:
        exif = image.getexif()
        value = exif.get_ifd(34665).get(36867) or exif.get(36867)
    return datetime.strptime(str(value), '%Y:%m:%d %H:%M:%S').strftime('%Y-%m-%d')


def rename_rows(ctx, inputs, params):
    from .datatools import safe_expression, regex_replace

    mode = choice(params, 'mode', ('number', 'replace', 'regex', 'photo_date'))
    start = integer(params, 'start', 0, 10**9) if mode == 'number' else 0
    digits = integer(params, 'digits', 1, 12) if mode == 'number' else 1
    find = str(params['find'])
    if mode == 'replace' and not find:
        raise ValueError('请输入要替换的文字')
    expression = safe_expression(find) if mode == 'regex' else None
    replacement = str(params['replacement'])
    if expression is not None and len(replacement) > 1024:
        raise ValueError('替换字符串最多 1024 个字符')
    overrides = params['manual_names']
    if overrides == '':
        overrides = {}
    if (not isinstance(overrides, dict) or len(overrides) > 1000
            or any(not isinstance(key, str) or not key or len(key) > 32768
                   or not isinstance(value, str) or not value or len(value) > 255
                   for key, value in overrides.items())):
        raise ValueError('自定义文件名参数无效，最多可修改 1000 项，每项最多 255 字符')
    remaining = set(overrides)
    deadline = time.monotonic() + 3
    rows = []
    for index, path in enumerate(regular_files(inputs, ctx)):
        source = output_path(path)
        name, error = '', ''
        try:
            if source in overrides:
                remaining.discard(source)
                name = overrides[source]
            elif mode == 'number':
                stem = str(params['prefix']) + str(index + start).zfill(digits)
                if truth(params['keep_name']):
                    stem += '-' + path.stem
            elif mode == 'replace':
                stem = path.stem.replace(find, replacement)
            elif mode == 'regex':
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ValueError('批量正则耗时过长，请分批处理')
                stem = regex_replace(expression, replacement, path.stem, min(left, .05))
            else:
                try:
                    stem = photo_date(path) + '-' + path.stem
                except (OSError, ValueError, TypeError, SyntaxError):
                    raise ValueError('没有有效的 EXIF 拍摄日期') from None
            if source not in overrides:
                if not stem.strip():
                    raise ValueError('新文件名不能为空')
                name = stem + path.suffix
            name = safe_name(name)
            if len(name.encode('utf-16-le')) > 510 or (os.name != 'nt' and len(os.fsencode(name)) > 255):
                raise ValueError('新文件名过长')
        except ValueError as exc:
            error = str(exc)
        rows.append(dict(source=source, old=path.name, name=name, error=error, custom=source in overrides))
    if remaining:
        raise ValueError('自定义文件名对应的原文件已不在输入中，请返回后重新预览')
    if not rows:
        raise ValueError('没有可重命名的普通文件')
    def collision_key(name):
        return unicodedata.normalize('NFC', name).casefold()

    used = Counter(collision_key(row['name']) for row in rows if not row['error'])
    for row in rows:
        if not row['error'] and used[collision_key(row['name'])] > 1:
            row['error'] = '新文件名重复（不区分大小写）'
    return rows


def rename_fingerprint(rows):
    pairs = [(row['source'], row['name']) for row in rows]
    return hashlib.sha256(json.dumps(pairs).encode('utf-8')).hexdigest()


def preview_rename(request):
    values = request.get('inputs')
    params = request.get('params', {})
    if not isinstance(values, list) or not values or not isinstance(params, dict):
        raise ValueError('请选择待重命名的文件')
    spec = TOOLS['file.rename'][0]['params']
    options = {param['key']: param['default'] for param in spec}
    if params.keys() - options.keys():
        raise ValueError('未知的重命名参数')
    options.update(params)
    rows = rename_rows(None, [checked_path(value) for value in values], options)
    return dict(rows=rows, plan=rename_fingerprint(rows))


@tool('file.rename', '文件', '批量重命名（复制）', [
    param('mode', '模式', 'number', 'choice', ['number', 'replace', 'photo_date', 'regex']),
    param('prefix', '前缀', 'file-'), param('start', '起始序号', '1', 'number'),
    param('digits', '序号位数', '4', 'number'), param('keep_name', '保留原文件名', 'false', 'bool'),
    param('find', '搜索文字'), param('replacement', '替换为（可空）'),
    param('expected_plan', '预览校验值', '', 'internal'),
    param('manual_names', '逐项自定义文件名', '', 'internal')],
    description='支持编号、文字与正则替换或 EXIF 拍摄日期，输出独立的副本。')
def rename(ctx, inputs, params):
    if params['manual_names'] and not params['expected_plan']:
        raise ValueError('请先预览自定义文件名')
    rows = rename_rows(ctx, inputs, params)
    for row in rows:
        if row['error']:
            raise ValueError(f"{row['old']}：{row['error']}")
    if params['expected_plan'] and params['expected_plan'] != rename_fingerprint(rows):
        raise ValueError('文件或顺序已变化，请重新预览')
    outputs = []
    for index, row in enumerate(rows):
        ctx.tick(index, len(rows), row['old'])
        destination = ctx.path(row['name'])
        copy_file(ctx, extended_path(Path(row['source'])), destination)
        outputs.append(destination)
    return outputs

@tool('file.large','文件','大文件查找',[param('limit_mib','最小 MiB','100','number')])
def large(ctx,inputs,p):
    threshold=number(p,'limit_mib',0,1e9)*1024**2; data=[]
    for f in regular_files(inputs,ctx):
        size=f.stat().st_size
        if size>=threshold: data.append(dict(file=output_path(f),size=size))
    return report(ctx,'large-files.json',sorted(data,key=lambda x:x['size'],reverse=True))

@tool('file.empty_dirs','文件','空目录查找（仅报告）',description='查找完全没有条目的目录。链接或权限错误不会被计为空目录。')
def empty_directories(ctx,inputs,p):
    directories=set()
    for path in inputs:
        if not path.is_dir():
            raise ValueError('请选择文件夹')
        for folder,_,empty in walk_tree(path,ctx):
            if empty:
                directories.add(output_path(folder))
    return report(ctx,'empty-directories.json',sorted(directories))

SIGNATURES = (
    (b'%PDF-', 'PDF', ('.pdf',)),
    (b'\x89PNG\r\n\x1a\n', 'PNG', ('.png',)),
    (b'\xff\xd8\xff', 'JPEG', ('.jpg', '.jpeg')),
    (b'GIF87a', 'GIF', ('.gif',)), (b'GIF89a', 'GIF', ('.gif',)),
    (b'II*\0', 'TIFF', ('.tiff', '.tif')), (b'MM\0*', 'TIFF', ('.tiff', '.tif')),
    (b'8BPS', 'PSD', ('.psd', '.psb')),
    (b'fLaC', 'FLAC', ('.flac',)), (b'OggS', 'Ogg', ('.ogg', '.oga', '.ogv', '.opus')),
    (b'ID3', 'MP3', ('.mp3',)),
    (b'7z\xbc\xaf\x27\x1c', '7z', ('.7z',)),
    (b'Rar!\x1a\x07', 'RAR', ('.rar',)),
    (b'\x1f\x8b\x08', 'GZIP', ('.gz', '.tgz', '.svgz')),
    (b'\xfd7zXZ\0', 'XZ', ('.xz', '.txz')),
    (b'BZh', 'BZIP2', ('.bz2', '.tbz2')),
    (b'\x7fELF', 'ELF', ()),
    (b'MZ', 'Windows PE/EXE candidate', ('.exe', '.dll', '.sys', '.scr', '.ocx')),
    (b'SQLite format 3\0', 'SQLite', ('.db', '.sqlite', '.sqlite3')),
    (b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', 'OLE compound document', ('.doc', '.xls', '.ppt', '.msi', '.msg')),
    (b'\x1a\x45\xdf\xa3', 'EBML', ('.mkv', '.webm', '.mka')),
    (b'\x00asm\x01\0\0\0', 'WebAssembly', ('.wasm',)),
)
ZIP_CONTENTS = (
    ('word/document.xml', 'DOCX', ('.docx', '.docm', '.dotx', '.dotm')),
    ('xl/workbook.xml', 'XLSX', ('.xlsx', '.xlsm', '.xltx', '.xltm')),
    ('ppt/presentation.xml', 'PPTX', ('.pptx', '.pptm', '.ppsx', '.potx')),
    ('META-INF/container.xml', 'EPUB', ('.epub',)),
    ('AndroidManifest.xml', 'APK', ('.apk',)),
    ('META-INF/MANIFEST.MF', 'JAR', ('.jar', '.war', '.ear')),
)


def type_signature(file):
    with file.open('rb') as stream:
        header = stream.read(512)
    if header.startswith((b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')):
        if file.stat().st_size <= 32 * 1024**2:
            try:
                with zipfile.ZipFile(file) as container:
                    names = set(container.namelist())
                for entry, kind, extensions in ZIP_CONTENTS:
                    if entry in names:
                        return kind, extensions
            except zipfile.BadZipFile:
                pass
        return 'ZIP/container', ('.zip', '.docx', '.xlsx', '.pptx', '.epub', '.jar', '.apk',
                                 '.odt', '.ods', '.odp', '.cbz', '.kmz')
    if len(header) >= 16 and header[4:8] == b'ftyp':
        brand = header[8:12]
        if brand in (b'avif', b'avis'):
            return 'AVIF', ('.avif',)
        if brand in (b'heic', b'heix', b'hevc', b'hevx', b'mif1', b'msf1'):
            return 'HEIF', ('.heic', '.heif')
        return 'ISO-BMFF', ('.mp4', '.mov', '.m4a', '.m4v', '.3gp', '.heic', '.heif', '.avif')
    if header.startswith(b'RIFF'):
        return {b'WEBP': ('WebP', ('.webp',)), b'WAVE': ('WAV', ('.wav',)),
                b'AVI ': ('AVI', ('.avi',))}.get(header[8:12], ('RIFF', ()))
    if header[257:262] == b'ustar':
        return 'TAR', ('.tar',)
    return next(((kind, extensions) for magic, kind, extensions in SIGNATURES if header.startswith(magic)),
                ('unknown', ()))


@tool('file.identify', '文件', '文件真实类型识别',
      description='识别常用文档、图片、音视频、归档及程序的文件头，提示扩展名不符。')
def identify(ctx,inputs,p):
    data=[]
    for f in regular_files(inputs,ctx):
        kind, ext = type_signature(f)
        data.append(dict(file=output_path(f),signature=kind,extension_mismatch=bool(ext and f.suffix.lower() not in ext),extension_guess=mimetypes.guess_type(f.name)[0]))
    return report(ctx,'types.json',data)

@tool('file.split','文件','大文件分割',[param('size_mib','每部分 MiB','64','number')],maximum=1)
def split(ctx,inputs,p):
    limit=integer(p,'size_mib',1,4096)*1024**2; f=inputs[0]; parts=[]; meta=[]; whole=hashlib.sha256()
    with f.open('rb') as src:
        i=0
        while True:
            ctx.check(); b=src.read(min(limit,1024**2))
            if not b: break
            i+=1; dest=ctx.path(f'part-{i:06d}.bin'); h=hashlib.sha256(); count=0
            with dest.open('wb') as out:
                while b:
                    ctx.check(); out.write(b); h.update(b); whole.update(b); count+=len(b)
                    if count==limit: break
                    b=src.read(min(limit-count,1024**2))
            parts.append(dest); meta.append(dict(name=dest.name,size=count,sha256=h.hexdigest()))
    manifest=report(ctx,'parts.json',dict(name=f.name,parts=meta,sha256=whole.hexdigest()))[0]
    return [manifest,*parts]

@tool('file.join','文件','合并已分割文件（选择 parts.json）',maximum=1)
def join(ctx,inputs,p):
    manifest=inputs[0]; meta=json.loads(manifest.read_text(encoding='utf-8')); out=ctx.path(meta['name']); whole=hashlib.sha256()
    with out.open('wb') as dest:
        for part in meta['parts']:
            f=manifest.parent/safe_name(part['name']); h=hashlib.sha256(); size=0
            if path_is_link(f) or not f.is_file(): raise ValueError('分片不是普通文件')
            with f.open('rb') as src:
                for b in iter(lambda:src.read(1024**2),b''): ctx.check(); dest.write(b); whole.update(b); h.update(b); size+=len(b)
            if size!=part['size'] or h.hexdigest()!=part['sha256']: raise ValueError('分片校验失败')
    if whole.hexdigest()!=meta['sha256']: raise ValueError('完整文件校验失败')
    return [out]

@tool('file.zip','文件','ZIP 压缩')
def zip_files(ctx,inputs,p):
    out = ctx.path('archive.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        def add_file(file, member):
            ctx.check()
            with file.open('rb') as src, archive.open(member.as_posix(), 'w', force_zip64=True) as dest:
                copy_content(ctx, src, dest)

        for index, source in enumerate(inputs, 1):
            if source.is_symlink():
                raise ValueError('不支持符号链接输入')
            member = Path(f'{index:04d}-{source.name}')
            base = extended_path(source)
            if base.is_file():
                add_file(base, member)
                continue

            for folder, names, empty in walk_tree(base, ctx):
                directory = member / folder.relative_to(base)
                if empty:
                    archive.mkdir(directory.as_posix())
                for name in names:
                    ctx.check()
                    file = folder / name
                    if not path_is_link(file) and file.is_file():
                        add_file(file, directory / name)

    return [out]

@tool('file.unzip','文件','安全解压 ZIP',[param('max_mib','最大解压 MiB','4096','number')])
def unzip(ctx,inputs,p):
    cap=integer(p,'max_mib',1,1048576)*1024**2; total=0; entries=0; results=[]
    for i,f in enumerate(inputs):
        root=ctx.path(f'{i+1:04d}-{f.stem}'); root.mkdir(); used={}; explicit=set()
        with zipfile.ZipFile(f) as z:
            infos=z.infolist()
            entries+=len(infos)
            if entries>100000: raise ValueError('ZIP 条目过多')
            if sum(x.file_size for x in infos)+total>cap: raise ValueError('超出解压大小限制')
            for info in infos:
                ctx.check(); name=info.filename.replace('\\','/'); parts=name.rstrip('/').split('/')
                if not parts: raise ValueError('无效 ZIP 路径')
                mode=info.external_attr>>16
                if info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT or stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR):
                    raise ValueError('ZIP 含特殊文件')
                if stat.S_IFMT(mode) and stat.S_ISDIR(mode) != info.is_dir():
                    raise ValueError('ZIP 条目类型无效')
                for depth, part in enumerate(parts, 1):
                    safe_name(part)
                    original=tuple(parts[:depth]); key=tuple(x.casefold() for x in original)
                    directory=depth<len(parts) or info.is_dir()
                    entry=(original,directory)
                    if used.setdefault(key,entry)!=entry: raise ValueError('ZIP 路径冲突')
                if key in explicit: raise ValueError('ZIP 路径冲突')
                explicit.add(key)
                dest=root.joinpath(*parts)
                if info.is_dir(): dest.mkdir(parents=True,exist_ok=True); continue
                dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,dest.open('xb') as out:
                    for b in iter(lambda:src.read(1024**2),b''):
                        ctx.check(); total+=len(b)
                        if total>cap: raise ValueError('超出解压大小限制')
                        out.write(b)
        results.append(root)
    return results

@tool('file.compare','文件','目录差异比较（两个文件夹）',minimum=2,maximum=2)
def compare(ctx,inputs,p):
    if not all(f.is_dir() for f in inputs): raise ValueError('需要两个文件夹')
    maps=[]
    for root in inputs: maps.append({str(f.relative_to(extended_path(root))):digest(f,ctx=ctx) for f in regular_files([root],ctx)})
    a,b=maps; return report(ctx,'directory-diff.json',dict(only_left=sorted(a.keys()-b.keys()),only_right=sorted(b.keys()-a.keys()),changed=sorted(k for k in a.keys()&b.keys() if a[k]!=b[k])))

@tool('file.classify','文件','按扩展名分类（复制）')
def classify(ctx,inputs,p):
    out=[]; count=0
    for f in regular_files(inputs,ctx):
        ctx.check(); ext=f.suffix.lower().lstrip('.') or 'no-extension'; ext=safe_name(ext); root=ctx.root/ext; root.mkdir(exist_ok=True); count+=1; dest=root/safe_name(f'{count:05d}-{f.name}'); copy_file(ctx,f,dest); out.append(dest)
    return out
