"""Offline evidence for the runtime CycloneDX inventory. Never load a staged DLL."""
from collections import defaultdict
import hashlib
import mmap
import os
from pathlib import Path
import re
import struct
import subprocess
from urllib.parse import quote


def stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def file_ref(path):
    return 'file:' + quote(path)


def prop(name, value):
    return {'name': 'omnora:' + name, 'value': value}


def wheels(versions, dist, files, key):
    """Resolve Requires-Dist for the *staged* CPython, not the scanner's Python."""
    try:
        from packaging.requirements import Requirement
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement
    paths = [m[1] for name in files if (m := re.fullmatch(r'python/python3(\d+)\._pth', name))]
    environment = dict(platform_python_implementation='CPython', implementation_name='cpython',
                       os_name='nt', sys_platform='win32', platform_system='Windows', platform_machine='AMD64',
                       extra='')
    if len(paths) == 1:
        environment.update(python_version='3.' + paths[0], python_full_version='3.' + paths[0] + '.0')
    refs = {name: f'pkg:pypi/{name}@{quote(version, safe="")}' for name, version in versions.items()}
    edges = {}
    components = []
    for name, version in sorted(versions.items()):
        path, headers = dist[name]
        props = [prop('wheel:metadata', path)]
        notice_dir = path.rpartition('/')[0] + '/'
        for notice in sorted(n for n in files if n.startswith(notice_dir)
                             and re.search(r'/(?:licen[cs]e|copying|notice)', n, re.I)):
            props.append(prop('wheel:notice', notice))
        ref = refs[name]
        edges[ref] = set()
        for entry in headers.get_all('Requires-Dist', []):
            dep = Requirement(entry)
            if dep.marker:
                if 'python_version' not in environment:
                    raise ValueError('无法从随包 Python 路径识别目标版本')
                marker = str(dep.marker)
                if (re.search(r'\b(?:implementation_version|platform_release|platform_version)\b', marker) or
                        ('python_full_version' in marker and re.search(r'\d+\.\d+\.\d+', marker))):
                    raise ValueError('无法离线确定依赖的目标平台标记')
                if not dep.marker.evaluate(environment):
                    continue
            target = key(dep.name)
            if dep.url or target not in refs or not dep.specifier.contains(versions[target], prereleases=True):
                raise ValueError(f'随包依赖缺失、来源未固定或版本不兼容: {name} -> {target}')
            edges[ref].add(refs[target])
        components.append({'type': 'library', 'name': name, 'version': version, 'purl': ref,
                           'bom-ref': ref, 'properties': props})
    return components, edges


def add_go(root, names, components, edges, go):
    go = go.resolve(strict=True)
    if not go.is_file() or go.is_relative_to(root.resolve()):
        raise ValueError('请指定安装目录外的可信 Go 工具')
    seen = set()
    env = dict(os.environ, GOENV='off', GOFLAGS='', GOTOOLCHAIN='local', GOPROXY='off', GOSUMDB='off',
               GOWORK='off', GOTELEMETRY='off')
    for path in ('OmnoraNetworkMedia.exe', 'modules/Feidu.exe', 'modules/Lueying.exe', 'modules/Zhaixing.exe'):
        if path not in names:
            continue
        result = subprocess.run([go, 'version', '-m', (root / path).resolve()], env=env, check=True,
                                stdout=subprocess.PIPE, encoding='utf-8', timeout=30)
        lines = result.stdout.splitlines()
        if not lines or not re.search(r': go\d+\.\d+(?:\.\d+)?$', lines[0]):
            raise ValueError(f'无法核对 Go 编译器版本: {path}')
        modules = [('stdlib', lines[0].rsplit('go', 1)[1])]
        for line in lines[1:]:
            parts = line.strip().split('\t')
            if parts[0] == '=>':
                raise ValueError('Go 依赖替换需单独确认实际版本')
            if parts[0] == 'dep':
                if len(parts) < 3 or not parts[2].startswith('v'):
                    raise ValueError(f'无法确定 Go 模块版本: {path}')
                modules.append((parts[1], parts[2]))
        for name, version in modules:
            ref = 'pkg:golang/' + quote(name) + '@' + quote(version, safe='')
            if ref not in seen:
                components.append({'type': 'library', 'name': name, 'version': version,
                                   'bom-ref': ref, 'purl': ref})
                seen.add(ref)
            edges.setdefault(file_ref(path), set()).add(ref)


def pe_imports(stream, size):
    """Read conventional PE imports only, with bounded sections, names and descriptors."""
    def read(offset, length):
        if offset < 0 or offset + length > size:
            raise ValueError('PE 文件读取越界')
        stream.seek(offset)
        data = stream.read(length)
        if len(data) != length:
            raise ValueError('PE 文件在读取期间被截断')
        return data

    if size < 2 or read(0, 2) != b'MZ':
        return None
    offset, = struct.unpack('<I', read(60, 4))
    sig, count, opt = struct.unpack('<4s2xH12xH2x', read(offset, 24))
    if sig != b'PE\x00\x00' or count > 96:
        raise ValueError('无法识别 PE 文件头或节数量')
    header = offset + 24
    magic, = struct.unpack('<H', read(header, 2))
    start = {0x10b: 96, 0x20b: 112}.get(magic)
    if not start or opt < start + 16:
        raise ValueError('PE 可选头无效')
    rva, table_size = struct.unpack('<II', read(header + start + 8, 8))
    if not rva:
        return set()
    sections = [struct.unpack('<III', read(header + opt + i * 40 + 12, 12)) for i in range(count)]

    def section(address):
        for base, length, pos in sections:
            if base <= address < base + length:
                return pos + address - base, base + length - address
        raise ValueError('PE 导入表地址无效')

    pos, space = section(rva)
    result = set()
    for index in range(min(space // 20, table_size // 20, 4096)):
        row = read(pos + index * 20, 20)
        if row == bytes(20):
            return result
        address, = struct.unpack_from('<I', row, 12)
        name_pos, available = section(address)
        raw, end, _ = read(name_pos, min(available, 260)).partition(b'\0')
        if not raw or not end or not re.fullmatch(rb'[ A-Za-z0-9_+.\-]+', raw):
            raise ValueError('PE 导入名称无效')
        result.add(raw.decode('ascii').lower())
    raise ValueError('PE 导入表缺少结束项或超出上限')


def linked_files(root, names, edges):
    grouped = defaultdict(list)
    for name in names:
        grouped[name.rsplit('/', 1)[-1].lower()].append(name)
    imports = {}
    for path in sorted(names):
        if not path.lower().endswith(('.exe', '.dll', '.pyd', '.com')):
            continue
        with (root / path).open('rb') as stream:
            info = os.fstat(stream.fileno())
            if stamp(info) != names[path]:
                raise ValueError('读取 PE 前安装文件已变化')
            try:
                libraries = pe_imports(stream, info.st_size)
            except ValueError as exc:
                raise ValueError(f'{path}: {exc}') from exc
        if libraries is None:
            continue
        props = []
        for lib in sorted(libraries):
            candidates = grouped.get(lib, [])
            same = [n for n in candidates if n.rpartition('/')[0] == path.rpartition('/')[0]]
            matches = same or candidates
            if len(matches) == 1:
                edges.setdefault(file_ref(path), set()).add(file_ref(matches[0]))
            else:
                props.append(prop('pe:ambiguous-import' if matches else 'pe:external-import', lib))
        if props:
            imports[path] = props
    return imports


def verify_sources(root, source, version, components, edges, key):
    """Match the current release tree to installed Python, linked Go and embedded JS."""
    import tomllib
    try:
        from packaging.requirements import Requirement
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement
    project = tomllib.loads((source / 'worker/pyproject.toml').read_text(encoding='utf-8'))['project']
    if project['version'] != version:
        raise ValueError('源码与暂存目录版本不一致')
    lock = 'runtime-requirements.txt'
    if ((root / 'licenses' / lock).read_text(encoding='utf-8-sig').splitlines() !=
            (source / 'packaging/windows' / lock).read_text(encoding='utf-8-sig').splitlines()):
        raise ValueError('随包 Python 锁与源码不一致')
    wheels = {item['name']: item for item in components if item.get('purl', '').startswith('pkg:pypi/')}
    for entry in project['dependencies'] + project['optional-dependencies']['faces']:
        req = Requirement(entry)
        target = wheels.get(key(req.name))
        if req.url or req.marker or not target or target['version'] not in req.specifier:
            raise ValueError(f'Python 直接依赖与源码不符: {req.name}')
        edges.setdefault(file_ref('worker/formabox/__init__.py'), set()).add(target['bom-ref'])

    for group, apps in [('shiguang', ('OmnoraNetworkMedia.exe',)),
                        ('workspaces', ('modules/Feidu.exe', 'modules/Lueying.exe', 'modules/Zhaixing.exe'))]:
        declared = set()
        for line in (source / 'engines' / group / 'go.mod').read_text(encoding='utf-8').splitlines():
            line = line.split('//', 1)[0].strip()
            if not line or line == ')' or line == 'require (' or line.startswith(('module ', 'go ')):
                continue
            parts = line.removeprefix('require ').split()
            if len(parts) != 2 or not parts[1].startswith('v'):
                raise ValueError(f'需复核 go.mod 声明: {group}')
            declared.add('pkg:golang/' + quote(parts[0]) + '@' + quote(parts[1], safe=''))
        linked = set()
        for app in apps:
            modules = edges.get(file_ref(app), set())
            if not any(ref.startswith('pkg:golang/stdlib@') for ref in modules):
                raise ValueError(f'缺少 Go 构建信息: {app}')
            linked.update(ref for ref in modules if ref.startswith('pkg:golang/')
                          and not ref.startswith('pkg:golang/stdlib@'))
        if linked != declared:
            raise ValueError(f'Go 链接模块与源码声明不一致: {group}')

    for app, assets in [('Feidu', ['sha256.min.js', 'js-sha256-license.txt']),
                        ('Lueying', ['fflate.js', 'fflate-license.txt'])]:
        name = f'modules/{app}.exe'
        with (root / name).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as binary:
            for asset in assets:
                path = f'engines/workspaces/{app}/ui/lib/{asset}'
                data = (source / path).read_bytes()
                if not data or binary.find(data) == -1:
                    raise ValueError(f'无法确认嵌入的脚本或许可: {asset}')
                ref = 'embedded:' + quote(path)
                components.append({'type': 'file', 'name': path, 'bom-ref': ref,
                                   'hashes': [{'alg': 'SHA-256', 'content': hashlib.sha256(data).hexdigest()}],
                                   'properties': [prop('embedded-in', name)]})
                edges[file_ref(name)].add(ref)


def document(version, components, edges):
    refs = set()
    for item in components:
        if item['type'] == 'file' and 'bom-ref' not in item:
            item['bom-ref'] = file_ref(item['name'])
        ref = item['bom-ref']
        if ref in refs:
            raise ValueError('清单组件标识重复')
        refs.add(ref)
    if not edges.keys() <= refs or any(not deps <= refs for deps in edges.values()):
        raise ValueError('清单依赖引用缺少目标')
    root = dict(type='application', name='Omnora', version=version)
    return dict(bomFormat='CycloneDX', specVersion='1.6', version=1, metadata=dict(component=root),
                components=components, dependencies=[dict(ref=ref, dependsOn=sorted(targets))
                                                      for ref, targets in sorted(edges.items())])
