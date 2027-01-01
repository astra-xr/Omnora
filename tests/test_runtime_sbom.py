from io import BytesIO
import json
import struct
import sys

import pytest

from scripts import runtime_sbom as sbom
from scripts import runtime_graph


def stage(tmp_path):
    root = tmp_path / '万象'
    for path, content in {
        'Omnora.exe': 'gui', 'omnora-cli.exe': 'cli', 'OmnoraOcrSandbox.exe': 'appcontainer',
        'python/python.exe': 'python', 'worker/formabox/__init__.py': "__version__ = '3.1.4'\n",
        'licenses/runtime-requirements.txt': 'Example-Module==1.2\n',
        'python/Lib/site-packages/example_module-1.2.dist-info/METADATA': 'Name: Example_Module\nVersion: 1.2\n',
    }.items():
        item = root / path
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_text(content, encoding='utf-8')
    return root


def test_inventory_check_changes_and_conflict(tmp_path, monkeypatch):
    root = stage(tmp_path)
    output = tmp_path / 'sbom.json'
    args = ['runtime_sbom', str(root), str(output)]
    monkeypatch.setattr(sys, 'argv', args)
    sbom.main()
    original = output.read_bytes()
    doc = json.loads(original)
    assert doc['components'][0]['purl'] == 'pkg:pypi/example-module@1.2'
    assert len(doc['components']) == 8 and str(tmp_path).encode() not in original
    with pytest.raises(FileExistsError):
        sbom.main()
    monkeypatch.setattr(sys, 'argv', args + ['--check'])
    sbom.main()
    (root / 'Omnora.exe').write_bytes(b'GUI')
    with pytest.raises(SystemExit):
        sbom.main()
    assert output.read_bytes() == original


@pytest.mark.parametrize('manifest', ['example_module==2', 'Example-Module>=1', '', 'a==1\na==2'])
def test_version_mismatch_and_duplicate(tmp_path, manifest):
    root = stage(tmp_path)
    (root / 'licenses/runtime-requirements.txt').write_text(manifest, encoding='utf-8')
    with pytest.raises(ValueError):
        sbom.inventory(root)


def test_reject_concurrent_addition(tmp_path, monkeypatch):
    root = stage(tmp_path)
    original = sbom.python_packages
    def replace(folder, files):
        (folder / 'new').write_bytes(b'new')
        return original(folder, files)
    monkeypatch.setattr(sbom, 'python_packages', replace)
    with pytest.raises(ValueError, match='变化'):
        sbom.inventory(root)


def dependency_stage(tmp_path, spec):
    root = stage(tmp_path)
    (root / 'python/python313._pth').touch()
    metadata = next(root.rglob('METADATA'))
    with metadata.open('a', encoding='utf-8') as stream:
        stream.write(f'Requires-Dist: {spec}\n')
    with (root / 'licenses/runtime-requirements.txt').open('a') as stream:
        stream.write('child==2\n')
    child = metadata.parent.with_name('child-2.dist-info')
    child.mkdir()
    (child / 'METADATA').write_text('Name: child\nVersion: 2\n')
    (child / 'LICENSE').touch()
    return root


@pytest.mark.parametrize(('spec', 'linked'), [
    ('child>=2; python_version >= "3.13" and sys_platform == "win32"', True),
    ('missing; extra == "optional"', False),
    ('missing; sys_platform == "linux"', False),
])
def test_runtime_dependency_graph(tmp_path, spec, linked):
    doc = sbom.inventory(dependency_stage(tmp_path, spec))
    graph = {row['ref']: row['dependsOn'] for row in doc['dependencies']}
    assert graph['pkg:pypi/example-module@1.2'] == (['pkg:pypi/child@2'] if linked else [])
    assert len({row['bom-ref'] for row in doc['components']}) == len(doc['components'])
    assert any(p['name'] == 'omnora:wheel:notice' for p in doc['components'][0]['properties'])


@pytest.mark.parametrize('spec', ['child>2', 'missing', 'child @ https://example.invalid/file.whl'])
def test_dependency_drift(tmp_path, spec):
    with pytest.raises(ValueError, match='随包依赖'):
        sbom.inventory(dependency_stage(tmp_path, spec))


def test_duplicate_wheel_metadata(tmp_path):
    root = stage(tmp_path)
    with next(root.rglob('METADATA')).open('a') as stream:
        stream.write('Version: 1.2\n')
    with pytest.raises(ValueError, match='元数据'):
        sbom.inventory(root)


def test_pe_relative_dependency_and_ambiguous_names(tmp_path):
    data = bytearray(1024)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 60, 64)
    struct.pack_into('<4s2xH12xH2x', data, 64, b'PE\0\0', 1, 240)
    struct.pack_into('<H', data, 88, 0x20b)
    struct.pack_into('<II', data, 88 + 120, 4096, 40)
    struct.pack_into('<III', data, 88 + 240 + 12, 4096, 512, 512)
    struct.pack_into('<I', data, 512 + 12, 4196)
    data[612:621] = b'Local.DLL'
    assert runtime_graph.pe_imports(BytesIO(data), len(data)) == {'local.dll'}
    with pytest.raises(ValueError):
        runtime_graph.pe_imports(BytesIO(data), 550)
    (tmp_path / 'A.exe').write_bytes(data)
    for folder in ['a', 'b']:
        (tmp_path / folder).mkdir()
        (tmp_path / folder / 'Local.dll').touch()
    edges = {}
    props = runtime_graph.linked_files(tmp_path, sbom.files(tmp_path), edges)
    assert not edges and props['A.exe'][0]['name'] == 'omnora:pe:ambiguous-import'
    (tmp_path / 'Local.dll').touch()
    runtime_graph.linked_files(tmp_path, sbom.files(tmp_path), edges)
    assert edges == {'file:A.exe': {'file:Local.dll'}}


def test_go_metadata_graph(tmp_path, monkeypatch):
    root = stage(tmp_path)
    go = tmp_path / 'go.exe'
    go.touch()
    (root / 'OmnoraNetworkMedia.exe').touch()
    def local_tool(args, **opts):
        assert args[0] == go and args[1:3] == ['version', '-m']
        assert opts['env']['GOPROXY'] == 'off'
        return runtime_graph.subprocess.CompletedProcess(args, 0, 'app: go1.26.2\n\tdep\texample.org/pkg\tv1.2.3\n')
    monkeypatch.setattr(runtime_graph.subprocess, 'run', local_tool)
    doc = sbom.inventory(root, go=go)
    graph = {row['ref']: row['dependsOn'] for row in doc['dependencies']}
    assert graph['file:OmnoraNetworkMedia.exe'] == ['pkg:golang/example.org/pkg@v1.2.3', 'pkg:golang/stdlib@1.26.2']
