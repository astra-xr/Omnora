"""Worker entry-point checks for copying only the reviewed version of a rename batch."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from formabox import rename_files as rename
from formabox.core import Cancelled, execute, register_tools
from formabox.file_snapshot import file_stamp

register_tools()


def job(tmp_path, *paths, params=None):
    return dict(tool='file.rename', inputs=list(map(str, paths)), output=str(tmp_path / 'out'),
                params=dict(params or {}))


def reviewed(spec):
    receipt = rename.preview_rename(spec)
    spec['params']['expected_plan'] = receipt['plan']
    return receipt


def run(spec, progress=None):
    return [Path(p) for p in execute(spec, progress or (lambda *a, **k: None))['files']]


def empty_output(spec):
    output = Path(spec['output'])
    assert not output.exists() or list(output.iterdir()) == []


def test_changed_after_preview_requires_fresh_review_then_copies_exactly(tmp_path):
    source = tmp_path / '原始.txt'
    source.write_bytes(b'first version')
    spec = job(tmp_path, source, params={'prefix': '资料-'})
    first = reviewed(spec)
    assert len(first['plan']) == 64
    assert set(first['rows'][0]) == {'source', 'old', 'name', 'error', 'custom'}
    new = b'updated without reconfirmation'
    source.write_bytes(new)
    with pytest.raises(ValueError, match='原文件.*重新预览'):
        run(spec)
    empty_output(spec)
    fresh = reviewed(spec)
    assert fresh['rows'] == first['rows'] and fresh['plan'] != first['plan']
    result, = run(spec)
    assert result.name == first['rows'][0]['name'] == '资料-0001.txt'
    assert result.read_bytes() == source.read_bytes() == new
    assert result.stat().st_mtime_ns == source.stat().st_mtime_ns


@pytest.mark.parametrize('change', ['in-place', 'replace-preserving-size-and-mtime'])
def test_same_size_changed_file_not_authorized_by_same_names(tmp_path, change):
    source = tmp_path / 'same-name.dat'
    source.write_bytes(b'aaaa')
    old = source.stat()
    spec = job(tmp_path, source)
    reviewed(spec)
    if change == 'in-place':
        source.write_bytes(b'bbbb')
        os.utime(source, ns=(old.st_atime_ns, old.st_mtime_ns + 3_000_000_000))
    else:
        replacement = tmp_path / '保存中的文件'
        replacement.write_bytes(b'bbbb')
        os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
        os.replace(replacement, source)
        if file_stamp(old) == file_stamp(source.stat()):
            pytest.skip('filesystem does not expose differing file identity')
        assert source.stat().st_mtime_ns == old.st_mtime_ns
    with pytest.raises(ValueError, match='重新预览'):
        run(spec)
    empty_output(spec)
    assert source.read_bytes() == b'bbbb'


def test_legacy_receipt_is_identified_and_refused_even_without_changes(tmp_path):
    source = tmp_path / '旧版.txt'
    source.write_bytes(b'old ticket')
    spec = job(tmp_path, source)
    rows = reviewed(spec)['rows']
    legacy = hashlib.sha256(json.dumps([(r['source'], r['name']) for r in rows]).encode()).hexdigest()
    spec['params']['expected_plan'] = legacy
    with pytest.raises(ValueError, match='旧版.*重新预览'):
        run(spec)
    empty_output(spec)


@pytest.mark.parametrize('bad', [False, 0, None, {}, 'wrong'])
def test_bad_receipts_are_not_silently_treated_as_no_preview(tmp_path, bad):
    source = tmp_path / '记录'
    source.write_bytes(b'data')
    spec = job(tmp_path, source, params={'expected_plan': bad})
    with pytest.raises(ValueError, match='重新预览'):
        run(spec)
    empty_output(spec)


@pytest.mark.parametrize('use_preview', [True, False])
def test_mid_copy_edit_between_real_blocks_publishes_nothing(tmp_path, monkeypatch, use_preview):
    first, second = tmp_path / '先.txt', tmp_path / '后.bin'
    first.write_bytes(b'already staged')
    block = 1024**2
    second.write_bytes(b'b' * (block + 47))
    spec = job(tmp_path, first, second)
    if use_preview:
        reviewed(spec)
    transfer = rename.transfer_stable_file
    observed = []

    def interleave(ctx, path, msg, *, expected, sink):
        # The worker uses an extended-length path on Windows.
        if rename.display_path(path) == second:
            original_sink = sink

            class DuringEditing:
                def write(self, data):
                    count = original_sink.write(data)
                    if not observed:
                        assert len(data) == block
                        with second.open('ab') as edit:
                            edit.write(b'new')
                        observed.append(count)
                    return count

            sink = DuringEditing()
        return transfer(ctx, path, msg, expected=expected, sink=sink)

    monkeypatch.setattr(rename, 'transfer_stable_file', interleave)
    with pytest.raises(ValueError, match='重新预览'):
        run(spec)
    assert observed == [block]
    assert first.read_bytes() == b'already staged' and second.stat().st_size == block + 50
    empty_output(spec)


@pytest.mark.parametrize('change', ['edit-previous', 'new-folder-member', 'remove-previous'])
def test_recheck_after_later_copy_detects_whole_batch_drift(tmp_path, change):
    folder = tmp_path / '课程'
    folder.mkdir()
    a, b = folder / 'a.txt', folder / 'b.txt'
    a.write_bytes(b'a'); b.write_bytes(b'b')
    spec = job(tmp_path, folder)
    reviewed(spec)
    seen = []

    def progress(kind, *, current, total, message):
        if current == 1:
            seen.append(message)
            if change == 'edit-previous':
                a.write_bytes(b'edited after first copy')
            elif change == 'new-folder-member':
                (folder / '后来添加.txt').write_bytes(b'added')
            else:
                a.unlink()

    with pytest.raises(ValueError, match='重新预览'):
        run(spec, progress)
    empty_output(spec)
    assert seen == ['b.txt'] and b.read_bytes() == b'b'
    if change == 'edit-previous':
        assert a.read_bytes() == b'edited after first copy'
    elif change == 'new-folder-member':
        assert (folder / '后来添加.txt').read_bytes() == b'added' and a.read_bytes() == b'a'
    else:
        assert not a.exists()


def test_cancellation_drops_stage_and_leaves_prior_job_alone(tmp_path):
    a, b = tmp_path / 'a.txt', tmp_path / 'b.txt'
    a.write_bytes(b'abcd'); b.write_bytes(b'efgh')
    spec = job(tmp_path, a, b)
    reviewed(spec)
    stable_outputs = run(spec)
    stopper = tmp_path / '取消本次'
    spec['cancel'] = str(stopper)

    def stop(kind, *, current, total, message):
        if current == 1:
            stopper.touch()

    with pytest.raises(Cancelled):
        run(spec, stop)
    assert list(Path(spec['output']).iterdir()) == [stable_outputs[0].parent]
    assert [p.read_bytes() for p in [*stable_outputs, a, b]] == [b'abcd', b'efgh'] * 2


def test_sorted_folder_with_duplicate_individual_input_and_no_plan(tmp_path):
    folder = tmp_path / '资料'
    sub = folder / 'sub'
    sub.mkdir(parents=True)
    a, b, c = sub / 'a.md', folder / 'b.txt', folder / 'c.txt'
    for p in (a, b, c):
        p.write_text(p.stem, encoding='utf-8')
    spec = job(tmp_path, c, folder, a)
    assert [r['old'] for r in rename.preview_rename(spec)['rows']] == ['c.txt', 'b.txt', 'a.md']
    results = run(spec)
    assert [p.read_text(encoding='utf-8') for p in results] == ['c', 'b', 'a']
    assert [p.name for p in results] == ['file-0001.txt', 'file-0002.txt', 'file-0003.md']


@pytest.mark.parametrize('budget', ['MAX_FILES', 'MAX_VISITED', 'MAX_DEPTH', 'MAX_ROWS_BYTES'])
def test_budget_refusal_never_publishes_truncated_batch(tmp_path, monkeypatch, budget):
    folder = tmp_path / 'folder'
    (folder / 'deep').mkdir(parents=True)
    (folder / 'deep' / 'a').write_bytes(b'a')
    (folder / 'b').write_bytes(b'b')
    spec = job(tmp_path, folder)
    monkeypatch.setattr(rename, budget, 0 if budget == 'MAX_DEPTH' else 1)
    with pytest.raises(ValueError, match='分批'):
        rename.preview_rename(spec)
    with pytest.raises(ValueError, match='分批'):
        run(spec)
    empty_output(spec)


def test_number_preview_does_not_read_large_file_contents(tmp_path, monkeypatch):
    source = tmp_path / '长录像.mp4'
    with source.open('xb') as stream:
        stream.truncate(2**20 + 9)  # harmless size even on filesystems without sparse files
    for method in ('transfer_stable_file', 'read_stable_file'):
        monkeypatch.setattr(rename, method, lambda *a, **k: pytest.fail('preview read file contents'))
    spec = job(tmp_path, source)
    result = reviewed(spec)
    assert result['rows'][0]['name'] == 'file-0001.mp4'
    assert rename.preview_rename(spec)['plan'] == result['plan']



def test_exact_file_limit_is_not_an_off_by_one(tmp_path, monkeypatch):
    folder = tmp_path / 'two'
    folder.mkdir()
    for name in ('a', 'b'):
        (folder / name).write_text(name, encoding='utf-8')
    monkeypatch.setattr(rename, 'MAX_FILES', 2)
    spec = job(tmp_path, folder)
    assert len(reviewed(spec)['rows']) == len(run(spec)) == 2


@pytest.mark.parametrize('params', [
    {'mode': 'number', 'prefix': 'p' * 8_000},
    {'mode': 'replace', 'find': 'a', 'replacement': 'r' * 8_000},
])
def test_oversized_generated_names_are_short_errors_not_huge_rows(tmp_path, params):
    source = tmp_path / ('a' * 120)
    source.write_bytes(b'raw')
    spec = job(tmp_path, source, params=params)
    row, = reviewed(spec)['rows']
    assert row['error'] == '新文件名过长' and not row['name']
    with pytest.raises(ValueError, match='新文件名过长'):
        run(spec)
    empty_output(spec)
