"""End-to-end CLI acceptance for the opt-in CSV report modes."""

import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest


def snapshot(path, rows):
    with path.open('w', encoding='utf-8', newline='') as stream:
        csv.writer(stream).writerows(rows)
    return path


def cli(tmp, old, new, *params, output='report'):
    completed = subprocess.run(
        [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_compare', '-i', str(old), '-i', str(new),
         '-o', str(tmp / output), '--param', 'key_column=编号',
         *(arg for param in params for arg in ('--param', param))],
        check=False, capture_output=True, encoding='utf-8', timeout=15,
    )
    final = json.loads(completed.stdout.splitlines()[-1])
    if completed.returncode:
        assert final['event'] == 'error'
        assert not list((tmp / output).glob('*'))
        return None, final['message']
    assert final['event'] == 'result' and len(final['files']) == 1
    text = Path(final['files'][0]).read_text(encoding='utf-8')
    return json.loads(text), text


def test_schema_changes_only_compare_shared_fields_and_keep_strict_default(tmp_path):
    old = snapshot(tmp_path / 'old.csv',
                   [['退役', '编号', '共用A', '共用B'], ['old', 'unchanged', 'x', 'y'],
                    ['old', 'changed', 'x', 'y'], ['old', 'removed', 'x', 'z']])
    new = snapshot(tmp_path / 'new.csv',
                   [['共用B', '编号', '新增', '共用A'], ['y', 'unchanged', 'different', 'x'],
                    ['new-y', 'changed', 'different', 'x'], ['w', 'added', 'different', 'z']])
    before = [old.read_bytes(), new.read_bytes()]
    failed, error = cli(tmp_path, old, new)
    assert failed is None and '表头必须完全相同' in error
    result, text = cli(tmp_path, old, new, 'allow_schema_changes=true')
    assert result['summary'] == dict(old_rows=3, new_rows=3, added=1, removed=1, changed=1, unchanged=1)
    assert result['samples'] == dict(added=['added'], removed=['removed'], changed=[
        dict(key='changed', changed_columns=['共用B'], changed_column_count=1)])
    assert result['schema_changes'] == dict(added_columns=['新增'], removed_columns=['退役'], compared_column_count=2)
    assert 'new-y' not in text and 'different' not in text
    assert [old.read_bytes(), new.read_bytes()] == before


def test_summary_only_counts_are_exact_without_any_key_samples(tmp_path):
    old = snapshot(tmp_path / 'old.csv',
                   [['编号', '资料'], ['PRIVATE_CHANGE_711', 'old-value'],
                    ['PRIVATE_REMOVE_712', 'old-value'], ['PRIVATE_KEEP_713', 'same-value']])
    new = snapshot(tmp_path / 'new.csv',
                   [['编号', '资料'], ['PRIVATE_CHANGE_711', 'new-value'],
                    ['PRIVATE_ADD_714', 'new-value'], ['PRIVATE_KEEP_713', 'same-value']])
    full, _ = cli(tmp_path, old, new, output='full')
    summary, text = cli(tmp_path, old, new, 'summary_only=true')
    assert summary['summary'] == full['summary']
    assert summary['samples'] == dict(added=[], removed=[], changed=[])
    assert summary['summary_only'] is True and summary['key_column'] == '编号'
    assert 'summary_only' not in full and 'schema_changes' not in full
    assert 'PRIVATE_' not in text and 'old-value' not in text and 'new-value' not in text


def test_combined_modes_with_only_key_in_common(tmp_path):
    old = snapshot(tmp_path / 'old.csv', [['旧列', '编号'], ['old', 'PRIVATE_same'], ['old', 'PRIVATE_del']])
    new = snapshot(tmp_path / 'new.csv', [['编号', '新列'], ['PRIVATE_same', 'new'], ['PRIVATE_add', 'new']])
    result, text = cli(tmp_path, old, new, 'allow_schema_changes=true', 'summary_only=true', 'reverse_order=true')
    assert result['summary'] == dict(old_rows=2, new_rows=2, added=1, removed=1, changed=0, unchanged=1)
    assert result['schema_changes'] == dict(added_columns=['旧列'], removed_columns=['新列'], compared_column_count=0)
    assert result['samples'] == dict(added=[], removed=[], changed=[])
    assert 'PRIVATE_' not in text


@pytest.mark.parametrize(('invalid', 'message'), [
    ([['编号2', '新增列'], ['PRIVATE_1', 'value']], '没有指定的键列'),
    ([['编号', '新增列', '新增列'], ['PRIVATE_1', 'value', 'value']], '重复表头'),
    ([['编号', '新增列'], ['PRIVATE_1', 'value'], ['PRIVATE_1', 'value']], '键重复'),
])
def test_schema_option_never_weakens_key_or_header_validation(tmp_path, invalid, message):
    old = snapshot(tmp_path / 'old.csv', [['编号', '旧列'], ['PRIVATE_1', 'value']])
    new = snapshot(tmp_path / 'new.csv', invalid)
    result, error = cli(tmp_path, old, new, 'allow_schema_changes=true', 'summary_only=true')
    assert result is None and message in error
    assert 'PRIVATE_' not in error
