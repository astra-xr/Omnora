"""Private Windows runtime copies for the packaged Office processing path."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import errno
import json
import shutil
import stat
import tempfile

from .core import EngineFailed, MissingDependency, bundled_engine, checked_path, stat_is_link
from .file_snapshot import transfer_stable_file


def broker_for(engine):
    bundled = bundled_engine('soffice')
    if not bundled or Path(engine) != Path(bundled):
        return None
    return required_broker()


def required_broker():
    broker = Path(__file__).resolve().parents[2] / 'OmnoraOcrSandbox.exe'
    if not broker.is_file():
        raise MissingDependency('缺少随包文档隔离组件，请修复万象安装')
    return checked_path(str(broker))


def copy_runtime(ctx, source, destination, include, *, zip_stdlib=False):
    """Never give the isolated token access to the installed runtime itself."""
    source = checked_path(str(source))
    # Only packaged Python code is shared at build time. Each AppContainer still
    # receives independent copies with its own read-only ACL. Older development
    # layouts use the original per-request archive builder.
    archives = {}
    if zip_stdlib and (source / 'parser-stdlib.zip').exists():
        archives['stdlib.zip'] = source / 'parser-stdlib.zip'
        if include(Path('Lib/site-packages/pypdf'), True):
            archives['pypdf.zip'] = source / 'parser-pypdf.zip'
    files = []
    def collect(folder, target):
        target.mkdir()
        for item in folder.iterdir():
            ctx.check()
            rel = item.relative_to(source)
            if archives and len(rel.parts) > 1 and rel.parts[0] == 'Lib':
                if rel.parts[1] != 'site-packages':
                    continue
                if len(rel.parts) > 2 and rel.parts[2] == 'pypdf':
                    continue
            info = item.lstat()
            directory = stat.S_ISDIR(info.st_mode)
            if not include(rel, directory):
                continue
            if stat_is_link(info):
                raise EngineFailed('隔离运行文件不能是链接或重解析点')
            if directory:
                collect(item, target / item.name)
            elif stat.S_ISREG(info.st_mode):
                files.append((item, target / item.name, info.st_size))
            else:
                raise EngineFailed('隔离运行文件类型无效')
    collect(source, destination)
    stamps = {name: path.lstat() for name, path in archives.items()}
    if any(not stat.S_ISREG(s.st_mode) or stat_is_link(s) or s.st_nlink != 1 or s.st_size == 0
           for s in stamps.values()):
        raise EngineFailed('隔离运行库不是独立的普通文件')
    if shutil.disk_usage(destination).free < sum(size for _, _, size in files) + sum(s.st_size for s in stamps.values()):
        raise OSError(errno.ENOSPC, '隔离运行副本需要更多临时空间')
    if archives:
        for name, path in archives.items():
            with (destination / name).open('xb') as sink:
                transfer_stable_file(ctx, path, '隔离运行库已变化', expected=stamps[name], sink=sink)
        for _, dst, _ in files:
            if dst.suffix == '._pth':
                paths = ['.', *archives, 'DLLs', 'Lib/site-packages', '../worker']
                with dst.open('x', encoding='ascii') as f:
                    f.write('\n'.join(paths) + '\n')
        files = [entry for entry in files if entry[1].suffix != '._pth']
    elif zip_stdlib:
        # A single uncompressed archive avoids hundreds of tiny file copies and
        # inherited ACL changes. Keep native libraries and PDFium on disk.
        from zipfile import ZipFile
        loose = []
        with ZipFile(destination / 'stdlib.zip', 'x') as archive:
            for src, dst, size in files:
                ctx.check()
                rel = src.relative_to(source)
                if rel.parts[0] == 'Lib' and rel.parts[1] != 'site-packages' and src.suffix == '.py':
                    name = rel.relative_to('Lib').as_posix()
                    archive.write(src, name)
                    if archive.getinfo(name).file_size != size:
                        raise EngineFailed('隔离标准库复制不完整')
                elif rel.suffix == '._pth':
                    dst.write_text('.\nstdlib.zip\nLib\nDLLs\nLib/site-packages\n../worker\n', encoding='ascii')
                else:
                    loose.append((src, dst, size))
        files = loose
    def copy(entry):
        ctx.check()
        src, dst, size = entry
        shutil.copyfile(src, dst)
        if dst.stat().st_size != size:
            raise EngineFailed('隔离运行文件复制不完整')
    with ThreadPoolExecutor(max_workers=4) as pool:
        for _ in pool.map(copy, files):
            ctx.check()


def python_files(rel, directory, packages=('pypdf',)):
    if '__pycache__' in rel.parts:
        return False
    if len(rel.parts) == 1:
        return rel.name in ('Lib', 'DLLs', 'python.exe') or rel.suffix in ('.dll', '._pth')
    if rel.parts[:2] == ('Lib', 'site-packages') and len(rel.parts) > 2:
        if rel.parts[2] not in packages:
            return False
        if rel.name == 'version.json' and rel.parts[2] in ('pypdfium2', 'pypdfium2_raw'):
            return True
    return directory or rel.suffix in ('.py', '.pyd', '.dll')


def office_files(rel, directory):
    parts = rel.parts
    if '__pycache__' in parts:
        return False
    if parts[0] == 'program':
        if len(parts) == 1:
            return directory
        if len(parts) == 2 and not directory:
            if parts[1] in ('uno.py', 'unohelper.py', 'pyuno.pyd'):
                return True
            return rel.suffix.lower() in ('.dll', '.ini', '.rdb', '.dat', '.bin', '.res', '.xml')
        if parts[1] == 'resource':
            return len(parts) == 2 or parts[2].startswith(('en', 'zh'))
        return parts[1] in ('intl', 'services', 'types')
    if parts[0] == 'presets':
        return True
    if parts[0] != 'share':
        return False
    if len(parts) == 1:
        return True
    if parts[1] == 'config':
        return rel.suffix != '.zip' or rel.name == 'images_colibre.zip'
    if parts[1:3] == ('registry', 'res') and len(parts) > 3:
        return parts[3].startswith(('registry_en', 'registry_zh', 'fcfg_langpack_en', 'fcfg_langpack_zh'))
    return parts[1] in ('registry', 'filter', 'liblangtag', 'calc', 'numbertext', 'palette', 'dtd')


def stage_office(ctx, root, package):
    copy_runtime(ctx, package / 'python', root / 'runtime',
                 lambda rel, directory: 'site-packages' not in rel.parts and python_files(rel, directory))
    copy_runtime(ctx, package / 'engines/libreoffice', root / 'office', office_files)
    (root / 'worker').mkdir()
    copy_runtime(ctx, package / 'worker/formabox', root / 'worker/formabox',
                 lambda rel, directory: rel.name in ('__init__.py', 'office_kit.py'))
    for path in ('runtime/python.exe', 'office/program/mergedlo.dll', 'office/program/uno.py',
                 'office/program/pyuno.pyd', 'worker/formabox/office_kit.py'):
        if not (root / path).is_file():
            raise EngineFailed('缺少文档隔离运行文件，请修复万象安装')


def packaged_broker():
    package = Path(__file__).resolve().parents[2]
    if any((package / path).is_file() for path in ('python/python.exe', 'omnora-cli.exe', 'OmnoraOcrSandbox.exe')):
        return required_broker()
    return None


def extract_body(ctx, source, *, include_layout=False):
    from .office_extract import extract, MAX_FILE
    expected = source.lstat()
    if expected.st_size > MAX_FILE:
        raise ValueError('请选择不超过 32 MiB 的文档')
    if broker := packaged_broker():
        return run_parser(ctx, broker, source, 'extract', expected=expected, include_layout=include_layout)
    return extract(ctx, source, include_layout=include_layout)


def _body_reply(stream, *, include_layout=False):
    from .office_extract import COUNTERS, REJECT, valid_layout
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError
        return result
    stream.seek(0)
    data = stream.read(8 * 1024**2 + 1)
    try:
        if len(data) <= 8 * 1024**2:
            stats, blocks, layout = json.loads(data.decode('utf-8'), object_pairs_hook=unique)
            if (type(stats) is dict and set(stats) == set(COUNTERS)
                    and all(type(n) is int and 0 <= n <= 400000 for n in stats.values())
                    and type(blocks) is list and len(blocks) <= 100000
                    and all(type(x) is str and x and x.isprintable() for x in blocks)
                    and sum(map(len, blocks)) <= 1000000
                    and (layout is None or valid_layout(layout, len(blocks)))):
                if include_layout:
                    return stats, blocks, layout
                return stats, blocks
    except (ValueError, TypeError, RecursionError):
        pass
    raise EngineFailed(REJECT)


def run_parser(ctx, broker, source, operation, *, expected=None, include_layout=False):
    suffix = source.suffix.lower()
    if operation not in ('inspect', 'verify', 'extract') or suffix not in (
            '.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.pdf'):
        raise EngineFailed('不支持此隔离检查')
    package = broker.parent
    with tempfile.TemporaryDirectory(prefix='omnora-parser-') as temp:
        root = checked_path(temp)
        (root / 'out').mkdir()
        copy_runtime(ctx, package / 'python', root / 'runtime', python_files)
        (root / 'worker').mkdir()
        modules = {'__init__', 'office_guard', 'office_extract', 'officefiles', 'office_batch', 'core', 'protocol',
                   'file_snapshot', 'delivery_verify', 'delivery_supplement', 'batch_handoff',
                   'folder_hash_manifest', 'tree_inventory'}
        copy_runtime(ctx, package / 'worker/formabox', root / 'worker/formabox',
                     lambda rel, directory: not directory and rel.suffix == '.py' and rel.stem in modules)
        with (root / ('document' + suffix)).open('xb') as stream:
            transfer_stable_file(ctx, source, 'Office 暂存文件已变化', expected=expected, sink=stream)
        try:
            args = [broker, '--parser', '-I', '-B', '-X', 'utf8', '-m',
                    'formabox.office_guard', operation, suffix]
            # CPython can emit its Windows path resolution warning on stderr
            # inside an AppContainer. The reply lives on stdout only.
            with tempfile.TemporaryFile() as stream:
                ctx.run(args, cwd=root, timeout=90, stdout_file=stream)
                if operation == 'extract':
                    return _body_reply(stream, include_layout=include_layout)
                stream.seek(0)
                reply = stream.read(256)
        except EngineFailed:
            if operation == 'extract':
                from .office_extract import REJECT
                raise EngineFailed(REJECT) from None
            raise EngineFailed('隔离文档检查未能运行，请检查安装及临时目录') from None
        if reply.strip() != b'OMNORA_OFFICE_OK':
            raise EngineFailed('文档结构、外部引用或活动内容未通过隔离检查，请先另存安全副本')
