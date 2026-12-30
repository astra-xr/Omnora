import json
import sys

import pytest

from scripts import runtime_sbom as sbom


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
