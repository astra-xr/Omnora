"""Keep install metadata, the Python package and the worker CLI on one release."""
from pathlib import Path
import re
import subprocess
import sys
import tomllib

import formabox


ROOT = Path(__file__).resolve().parents[1]


def test_product_version_matches_package_and_cli():
    # Match the exact project declaration consumed by package-windows.ps1.
    cmake = (ROOT / 'CMakeLists.txt').read_text(encoding='utf-8')
    versions = re.findall(r'^project\(Omnora VERSION (\d+\.\d+\.\d+) ', cmake, re.MULTILINE)
    assert len(versions) == 1, 'Expected a single installer-readable Omnora version'
    worker = ROOT / 'worker'
    with (worker / 'pyproject.toml').open('rb') as stream:
        assert tomllib.load(stream)['project']['version'] == versions[0]
    assert formabox.__version__ == versions[0]
    result = subprocess.run([sys.executable, '-B', '-m', 'formabox', '--version'],
                            cwd=worker, capture_output=True, check=True, timeout=30)
    assert result.stdout.decode('utf-8').strip() == versions[0]
