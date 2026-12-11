from pathlib import Path
import json

import pytest

from formabox.core import execute
from formabox import sync_copy


def fixture(tmp):
    src, dst = tmp/'source', tmp/'target'
    src.mkdir(); dst.mkdir()
    (src/'new.txt').write_bytes(b'new')
    (src/'change.txt').write_bytes(b'new version')
    (dst/'change.txt').write_bytes(b'target original')
    (dst/'only.txt').write_bytes(b'target only')
    (src/'blocked').mkdir()
    (src/'blocked'/'child.txt').write_bytes(b'blocked')
    (dst/'blocked').write_bytes(b'file not directory')
    run = lambda tool, inputs, output, params={}: execute(
        {'tool': tool, 'inputs': list(map(str, inputs)), 'output': str(output), 'params': params}, lambda *a, **k: None)
    plan, = run('folder.sync_plan', [src, dst], tmp/'plans')['files']
    return run, Path(plan), src, dst


def test_sync_copy_only_and_opt_in_updates(tmp_path):
    run, plan, _, dst = fixture(tmp_path)
    data = json.loads(plan.read_text())
    assert data['copy'] == ['new.txt'] and data['updates'] == ['change.txt']
    assert data['conflicts'] == ['blocked/child.txt']
    for updates in (False, True):
        files, summary = run('folder.sync_apply', [plan], tmp_path/f'out-{updates}', {'include_updates': updates})['files']
        assert (Path(files)/'new.txt').read_bytes() == b'new'
        candidate = Path(files)/'change.txt'
        assert candidate.exists() == updates
        if updates:
            assert candidate.read_bytes() == b'new version'
        assert not (Path(files)/'blocked').exists()
        assert not json.loads(Path(summary).read_text())['original_target_modified']
        assert (dst/'change.txt').read_bytes() == b'target original'
        assert (dst/'only.txt').exists() and not (dst/'new.txt').exists()


def test_sync_rejects_stale_plan_and_race(tmp_path, monkeypatch):
    run, plan, _, dst = fixture(tmp_path)
    new_target = dst/'new.txt'
    new_target.write_bytes(b'raced')
    with pytest.raises(ValueError, match='计划'):
        run('folder.sync_apply', [plan], tmp_path/'before')
    new_target.unlink()
    real_read = sync_copy._read
    def race(ctx, path, output=None):
        result = real_read(ctx, path, output)
        if output is not None:
            new_target.write_bytes(b'late target')
        return result
    monkeypatch.setattr(sync_copy, '_read', race)
    output = tmp_path/'after'
    with pytest.raises(ValueError, match='计划'):
        run('folder.sync_apply', [plan], output)
    assert not list(output.iterdir())
    assert new_target.read_bytes() == b'late target'


def test_sync_rejects_output_inside_target_before_creating_it(tmp_path):
    run, plan, _, dst = fixture(tmp_path)
    unsafe = dst/'not-created'
    with pytest.raises(ValueError, match='输出目录'):
        run('folder.sync_apply', [plan], unsafe)
    assert not unsafe.exists()
