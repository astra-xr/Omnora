from pathlib import Path
import runpy
import subprocess
import sys
from threading import Barrier
from zipfile import ZipFile

import pytest

from formabox.core import Context, EngineFailed
from formabox.office_sandbox import copy_runtime, python_files
from formabox import tool_preflight as checks


def test_import_archive_is_independent_and_excludes_third_parties(tmp_path):
    recipe = Path(__file__).resolve().parents[1] / 'packaging/windows/stage-runtime.py'
    pack = runpy.run_path(str(recipe))['parser_archive']
    lib = tmp_path / 'Lib'
    third_party = lib / 'site-packages'
    third_party.mkdir(parents=True)
    (lib / 'example.py').write_text('result = 42', encoding='utf-8')
    (third_party / 'private.py').write_text('result = 0', encoding='utf-8')
    output = tmp_path / 'modules.zip'
    pack(lib, output)
    with ZipFile(output) as zip_file:
        assert zip_file.namelist() == ['example.pyc']
        assert str(tmp_path).encode() not in zip_file.read('example.pyc')
    code = 'import sys;sys.path.insert(0,sys.argv[1]);import example;print(example.result)'
    assert subprocess.check_output([sys.executable, '-I', '-B', '-c', code, str(output)]).strip() == b'42'
    with pytest.raises(FileExistsError):
        pack(lib, output)


@pytest.mark.parametrize('mode', ['reader', 'transform', 'missing', 'empty'])
def test_archive_staging_copies_only_requested_packages(tmp_path, mode):
    src, dst = tmp_path / 'python', tmp_path / 'runtime'
    package = src / 'Lib/site-packages/pypdf'
    package.mkdir(parents=True)
    (package / 'file.py').write_bytes(b'not for loose staging')
    (src / 'Lib/source.py').write_bytes(b'not for loose staging')
    (src / 'python313._pth').write_bytes(b'original')
    (src / 'parser-stdlib.zip').write_bytes(b'stdlib')
    if mode != 'missing':
        (src / 'parser-pypdf.zip').write_bytes(b'' if mode == 'empty' else b'parser')
    packages = set() if mode == 'reader' else {'pypdf'}
    def stage():
        copy_runtime(Context(tmp_path), src, dst,
                     lambda p, folder: python_files(p, folder, packages), zip_stdlib=True)
    if mode in ('missing', 'empty'):
        with pytest.raises((FileNotFoundError, EngineFailed)):
            stage()
        return
    stage()
    paths = (dst / 'python313._pth').read_text().splitlines()
    assert (dst / 'stdlib.zip').read_bytes() == b'stdlib'
    assert not (dst / 'stdlib.zip').samefile(src / 'parser-stdlib.zip')
    assert not list(dst.rglob('*.py'))
    assert ('pypdf.zip' in paths) == (mode == 'transform') == (dst / 'pypdf.zip').exists()
    assert (src / 'python313._pth').read_bytes() == b'original'


@pytest.mark.parametrize('fault', [None, 0, 1, 'both'])
def test_merge_checks_are_paired_ordered_and_read_only(tmp_path, monkeypatch, fault):
    paths = [tmp_path / f'{i}.pdf' for i in range(3)]
    for p in paths:
        p.write_bytes(b'fixture')
    calls = []
    barrier = Barrier(2)
    def inspect(tool, path, params):
        assert tool == 'pdf.merge'
        index = paths.index(path)
        calls.append(index)
        if index < 2:
            barrier.wait(timeout=5)
        if fault in ('both', index):
            raise checks.Rejected('inputs', 'invalid', 'retry')
    monkeypatch.setattr(checks, 'parallel_merge_checks', lambda: True)
    monkeypatch.setattr(checks, 'inspect_document', inspect)
    output = tmp_path / 'output'
    result = checks.inspect_request(dict(steps=[dict(tool='pdf.merge')], output=str(output),
                                         inputs=list(map(str, paths))))
    if fault is None:
        assert not result['failedInputs'] and result['deferred'] == 0 and sorted(calls) == [0, 1, 2]
    else:
        assert result['error'].startswith('第 2 项' if fault == 1 else '第 1 项')
        assert sorted(calls) == [0, 1]
    assert not output.exists()


def test_short_memory_budget_does_not_open_two_parsers(monkeypatch):
    from formabox import workflow
    monkeypatch.setattr(workflow, 'branch_capacity', lambda: 1)
    assert not checks.parallel_merge_checks()
