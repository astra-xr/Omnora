from pathlib import Path
import json
from types import SimpleNamespace

import pytest

from formabox.core import Context, execute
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
    data = json.loads(plan.read_text(encoding='utf-8'))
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
        assert not json.loads(Path(summary).read_text(encoding='utf-8'))['original_target_modified']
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


def test_sync_uses_consistent_handle_metadata(tmp_path, monkeypatch):
    source = tmp_path / 'source.txt'
    source.write_bytes(b'stable')
    original_fstat = sync_copy.os.fstat
    identity = source.stat()

    def different_handle_clock(fd):
        info = original_fstat(fd)
        if not sync_copy.os.path.samestat(identity, info):
            return info
        return SimpleNamespace(st_mode=info.st_mode, st_dev=info.st_dev, st_ino=info.st_ino,
                               st_size=info.st_size, st_mtime_ns=info.st_mtime_ns,
                               st_ctime_ns=info.st_ctime_ns + 100)

    monkeypatch.setattr(sync_copy.os, 'fstat', different_handle_clock)
    assert sync_copy._read(Context(tmp_path), source)['size'] == 6


def test_sync_rejects_another_file_at_the_same_path(tmp_path, monkeypatch):
    source = tmp_path / 'source.txt'
    source.write_bytes(b'old')
    replacement = tmp_path / 'replacement.txt'
    replacement.write_bytes(b'new')
    real_check_path = sync_copy.checked_path
    checks = 0

    def replace_after_read(path):
        nonlocal checks
        checks += 1
        if checks == 2:
            replacement.replace(source)
        return real_check_path(path)

    if sync_copy.os.name == 'nt':
        # The Windows CRT handle denies delete sharing. Exercise a real swap
        # between the named snapshot and open, while replacement is possible.
        from formabox import file_snapshot
        snapshot = file_snapshot._regular_snapshot

        def replace_before_open(path, message):
            info = snapshot(path, message)
            if path == source and replacement.exists():
                replacement.replace(source)
            return info

        monkeypatch.setattr(file_snapshot, '_regular_snapshot', replace_before_open)
    else:
        monkeypatch.setattr(sync_copy, 'checked_path', replace_after_read)
    with pytest.raises(ValueError, match='文件变化'):
        sync_copy._read(Context(tmp_path), source)
    assert source.read_bytes() == b'new'


def test_sync_detects_early_source_edit_during_target_scan(tmp_path, monkeypatch):
    run, _, src, dst = fixture(tmp_path)
    real_read = sync_copy._read
    changed = False

    def edit_source(ctx, path, output=None):
        nonlocal changed
        result = real_read(ctx, path, output)
        if path.parent == dst and not changed:
            changed = True
            (src / 'new.txt').write_bytes(b'edited')
        return result

    monkeypatch.setattr(sync_copy, '_read', edit_source)
    out = tmp_path / 'unstable'
    with pytest.raises(ValueError, match='文件变化'):
        run('folder.sync_plan', [src, dst], out)
    assert changed and not list(out.iterdir())


def test_sync_flags_case_and_normalized_unicode_collisions(tmp_path):
    run, _, src, dst = fixture(tmp_path)
    (src / 'Ascii.txt').write_text('original')
    (dst / 'ASCII.txt').write_text('different')
    (src / 'Café.txt').write_text('original')
    (dst / 'Cafe\u0301.txt').write_text('different')
    package, = run('folder.sync_plan', [src, dst], tmp_path / 'portable')['files']
    data = json.loads(Path(package).read_text(encoding='utf-8'))
    assert 'Ascii.txt' in data['conflicts'] and 'Café.txt' in data['conflicts']
    assert not {'Ascii.txt', 'Café.txt'}.intersection(data['copy'])


def test_sync_does_not_export_internal_task_receipts(tmp_path):
    run, _, src, dst = fixture(tmp_path)
    (src / '.omnora-commit.json').write_text('private receipt')
    plan, = run('folder.sync_plan', [src, dst], tmp_path / 'receipt-plan')['files']
    package, _ = run('folder.sync_apply', [Path(plan)], tmp_path / 'receipt-package')['files']
    assert '.omnora-commit.json' not in Path(plan).read_text(encoding='utf-8')
    assert not (Path(package) / '.omnora-commit.json').exists()


def test_sync_depth_bound_fails_without_output(tmp_path, monkeypatch):
    run, _, src, dst = fixture(tmp_path)
    (src / 'deep' / 'nested').mkdir(parents=True)
    monkeypatch.setattr(sync_copy, 'MAX_DEPTH', 1)
    out = tmp_path / 'too-deep'
    with pytest.raises(ValueError, match='层级'):
        run('folder.sync_plan', [src, dst], out)
    assert not list(out.iterdir())
