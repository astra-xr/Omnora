"""Offline CycloneDX 1.6 inventory of a clean Windows staging directory."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from email.parser import BytesHeaderParser
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

if __package__:
    from . import runtime_graph
else:
    import runtime_graph


def files(root):
    def visit(folder):
        for path in sorted(folder.iterdir()):
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('不支持链接或重解析点')
            if stat.S_ISDIR(info.st_mode):
                yield from visit(path)
            elif stat.S_ISREG(info.st_mode):
                yield path.relative_to(root).as_posix(), (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            else:
                raise ValueError('安装目录包含非常规文件')
    return dict(visit(root))


def key(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def python_packages(root, names):
    pinned = {}
    for line in (root / 'licenses/runtime-requirements.txt').read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        match = re.fullmatch(r'([\w.-]+)==([^\s=]+)', line)
        if not match or key(match[1]) in pinned:
            raise ValueError('依赖清单包含未固定或重复的版本')
        pinned[key(match[1])] = match[2]
    actual = {}
    dist = {}
    for path in names:
        if not re.fullmatch(r'python/Lib/site-packages/[^/]+\.dist-info/METADATA', path):
            continue
        with (root / path).open('rb') as stream:
            raw = stream.read(1024**2 + 1)
        if len(raw) > 1024**2 and not re.search(rb'\r?\n\r?\n', raw[:1024**2]):
            raise ValueError('Python 包元数据头超过限制')
        headers = BytesHeaderParser().parsebytes(raw)
        if headers.defects or len(headers.get_all('Name', [])) != 1 or len(headers.get_all('Version', [])) != 1:
            raise ValueError('Python 包元数据头无效')
        name = key(headers.get('Name', ''))
        version = headers.get('Version', '')
        if not name or not version or name in actual:
            raise ValueError('Python 包元数据缺失或重复')
        actual[name] = version
        dist[name] = (path, headers)
    if not pinned or pinned != actual:
        raise ValueError('Python 运行包与固定版本清单不一致')
    return runtime_graph.wheels(actual, dist, names, key)


def inventory(root, *, go=None, source_root=None):
    if root.is_symlink() or getattr(root.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError('请选择实际安装目录')
    before = files(root)
    if not {'Omnora.exe', 'omnora-cli.exe', 'OmnoraOcrSandbox.exe', 'python/python.exe',
            'worker/formabox/__init__.py', 'licenses/runtime-requirements.txt'} <= before.keys():
        raise ValueError('缺少万象开发版程序或依赖清单')
    source = (root / 'worker/formabox/__init__.py').read_text(encoding='utf-8')
    version = re.search(r"""(?m)^__version__\s*=\s*['"](\d+\.\d+\.\d+)['"]""", source)
    if not version:
        raise ValueError('无法识别 worker 版本')
    components, edges = python_packages(root, before)
    imports = {}
    if go is not None:
        runtime_graph.add_go(root, before, components, edges, go)
        imports = runtime_graph.linked_files(root, before, edges)
    if source_root is not None:
        if go is None:
            raise ValueError('核对源码需要提供 --go')
        runtime_graph.verify_sources(root, source_root, version[1], components, edges, key)

    def component(path):
        with (root / path).open('rb') as stream:
            info = os.fstat(stream.fileno())
            if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != before[path]:
                raise ValueError('扫描期间文件已变化')
            sha = hashlib.file_digest(stream, 'sha256').hexdigest()
            if runtime_graph.stamp(os.fstat(stream.fileno())) != before[path]:
                raise ValueError('读取文件期间身份或内容发生变化')
        record = dict(type='file', name=path, hashes=[dict(alg='SHA-256', content=sha)])
        if path in imports:
            record['properties'] = imports[path]
        return record
    with ThreadPoolExecutor(max_workers=4) as pool:
        components.extend(pool.map(component, sorted(before)))
    if files(root) != before:
        raise ValueError('扫描期间安装目录已变化，请在静止的暂存目录重试')
    return runtime_graph.document(version[1], components, edges)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--go', type=Path, help='Trusted local Go binary. Include Go build and PE import graphs.')
    parser.add_argument('--source', type=Path, help='Also check this matching Python, Go and embedded JS source tree.')
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.root.resolve()):
        parser.error('清单必须位于待检查目录以外')
    doc = inventory(args.root, go=args.go, source_root=args.source)
    encoded = (json.dumps(doc, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    if args.check:
        if args.output.read_bytes() != encoded:
            parser.error('文件、版本或清单内容发生变化')
    else:
        with tempfile.NamedTemporaryFile(dir=args.output.parent, delete=False) as temp:
            path = Path(temp.name)
            try:
                temp.write(encoded)
                temp.close()
                if os.name == 'nt':
                    # Windows rename refuses an existing destination.
                    path.rename(args.output)
                else:
                    os.link(path, args.output)
            finally:
                temp.close()
                path.unlink(missing_ok=True)
    print(doc['metadata']['component']['version'], len(doc['components']), hashlib.sha256(encoded).hexdigest())


if __name__ == '__main__':
    main()
