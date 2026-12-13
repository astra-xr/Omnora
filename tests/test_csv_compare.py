import csv
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox.core import Cancelled, execute
from formabox.flow_preview import accepted_formats, output_format


def write(path, rows, encoding='utf-8', delimiter=','):
    output = StringIO(newline='')
    csv.writer(output, delimiter=delimiter).writerows(rows)
    path.write_bytes(output.getvalue().encode(encoding))
    return path


def request(tmp, old, new, **params):
    return dict(tool='data.csv_compare', inputs=[str(old), str(new)],
                output=str(tmp / 'exports'), params={'key_column': 'id', **params})


def compare(tmp, old, new, **params):
    [file] = execute(request(tmp, old, new, **params), lambda *args, **kwargs: None)['files']
    return json.loads(Path(file).read_text(encoding='utf-8'))


def assert_no_output(tmp):
    assert not list((tmp / 'exports').glob('*'))


def test_cli_compares_real_mixed_encoding_reordered_inputs(tmp_path):
    old = write(tmp_path / '旧 私有文件.csv',
                [['编号', '数量', '说明'], ['001', '01', '不可泄露旧值\n多行'],
                 ['仅旧', '33', '不可泄露删除值'], ['A', '1', '同一单元格']],
                'utf-8-sig')
    new = write(tmp_path / '新 私有文件.csv',
                [['说明', '编号', '数量'], ['同一单元格', 'A', '1'],
                 ['不可泄露新值\n多行', '001', '1'], ['不可泄露新增值', '仅新', '3']],
                'gb18030')
    originals = [path.read_bytes() for path in [old, new]]
    args = [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_compare',
            '--param', 'key_column=编号', '--param', 'new_encoding=GB18030',
            '--param', 'reverse_order=true', '-i', str(new), '-i', str(old),
            '-o', str(tmp_path / 'exports')]
    completed = subprocess.run(args, check=True, capture_output=True, encoding='utf-8')
    last = json.loads(completed.stdout.splitlines()[-1])
    assert last['event'] == 'result' and len(last['files']) == 1
    raw = Path(last['files'][0]).read_text(encoding='utf-8')
    result = json.loads(raw)
    assert result['summary'] == dict(old_rows=3, new_rows=3, added=1, removed=1, changed=1, unchanged=1)
    assert result['samples'] == dict(added=['仅新'], removed=['仅旧'], changed=[
        dict(key='001', changed_columns=['数量', '说明'], changed_column_count=2)
    ])
    for private in ('不可泄露', '多行', '同一单元格', old.name, new.name, str(tmp_path)):
        assert private not in raw
    assert [path.read_bytes() for path in [old, new]] == originals
    assert accepted_formats('data.csv_compare') == {'csv', 'tsv'}
    assert output_format('data.csv_compare', {}) == 'json'


def test_exact_keys_and_values_including_unicode_and_spaces(tmp_path):
    old = write(tmp_path / 'old.tsv',
                [['id', 'value'], ['a', 'unchanged'], [' a', 'left '], ['A', 'not the same key'],
                 ['001', 'leading zero'], ['e\u0301', 'unicode']], delimiter='\t')
    new = write(tmp_path / 'new.tsv',
                [['id', 'value'], ['a', 'unchanged'], [' a', 'left'], ['1', 'leading zero'], ['é', 'unicode']],
                delimiter='\t')
    result = compare(tmp_path, old, new, delimiter='制表符')
    assert result['summary'] == dict(old_rows=5, new_rows=4, added=2, removed=3, changed=1, unchanged=1)
    assert result['samples']['added'] == ['1', 'é']
    assert result['samples']['removed'] == ['A', '001', 'e\u0301']
    assert result['samples']['changed'][0]['key'] == ' a'


@pytest.mark.parametrize(('rows', 'error'), [
    ([['id', 'value'], ['secret', 'a'], ['secret', 'b']], '键重复'),
    ([['id', 'value'], ['   ', 'secret']], '键为空'),
    ([['not id', 'value'], ['a', 'secret']], '没有指定的键列'),
    ([['id', 'other']], '表头必须完全相同'),
    ([['id', 'id'], ['a', 'secret']], '重复表头'),
    ([['id', ' '], ['a', 'secret']], '空表头'),
    ([['id', 'value'], ['secret']], '列数'),
    ([['id', 'value'], ['x' * 513, 'secret']], '超过 512'),
    ([['id', 'value'], ['x', '\0secret']], '包含空字符'),
    ([], '需有.*表头'),
])
def test_invalid_snapshot_never_publishes_partial_report(tmp_path, rows, error):
    old = write(tmp_path / 'old.csv', [['id', 'value'], ['ok', '7']])
    new = write(tmp_path / 'new.csv', rows)
    with pytest.raises(ValueError, match=error) as exc:
        compare(tmp_path, old, new)
    assert 'secret' not in str(exc.value)
    assert_no_output(tmp_path)


def test_malformed_quoting_and_encoding_do_not_leak_values(tmp_path):
    old = write(tmp_path / 'old.csv', [['id', 'value']])
    new = tmp_path / 'new.csv'
    new.write_bytes(b'id,value\r\n"secret,quote\r\n')
    with pytest.raises(ValueError, match='第 .* 个物理行') as exc:
        compare(tmp_path, old, new)
    assert 'secret' not in str(exc.value)
    assert_no_output(tmp_path)
    write(new, [['id', 'value'], ['1', '中文']], encoding='gb18030')
    with pytest.raises(ValueError, match='不能用所选编码'):
        compare(tmp_path, old, new)
    assert_no_output(tmp_path)


def test_bounded_samples_and_exact_totals(tmp_path):
    headers = ['id'] + [f'column-{i}' for i in range(35)]
    old = write(tmp_path / 'old.csv', [headers] + [
        [str(i), *(['111'] * 35)] for i in range(80)])
    new = write(tmp_path / 'new.csv', [headers] + [
        [str(i), *(['222'] * 35)] for i in range(40, 120)])
    result = compare(tmp_path, old, new)
    assert result['summary'] == dict(old_rows=80, new_rows=80, added=40, removed=40, changed=40, unchanged=0)
    assert all(len(rows) == 30 for rows in result['samples'].values())
    sample = result['samples']['changed'][0]
    assert sample['key'] == '40'
    assert sample['changed_column_count'] == 35
    assert sample['changed_columns'] == headers[1:33]


def test_limits_and_cancellation_leave_no_report(tmp_path, monkeypatch):
    from formabox import csv_compare

    rows = [['id', 'value'], ['1', 'unchanged'], ['2', 'unchanged']]
    old = write(tmp_path / 'old.csv', rows)
    new = write(tmp_path / 'new.csv', rows)
    with monkeypatch.context() as patch:
        patch.setattr(csv_compare, 'MAX_BYTES', 8)
        with pytest.raises(ValueError, match='8 MiB'):
            compare(tmp_path, old, new)
    with monkeypatch.context() as patch:
        patch.setattr(csv_compare, 'MAX_ROWS', 1)
        with pytest.raises(ValueError, match='100000'):
            compare(tmp_path, old, new)
    with monkeypatch.context() as patch:
        patch.setattr(csv_compare, 'MAX_CELLS', 3)
        with pytest.raises(ValueError, match='单元格上限'):
            compare(tmp_path, old, new)

    marker = tmp_path / 'cancel'
    req = request(tmp_path, old, new)
    req['cancel'] = str(marker)

    def cancel_after_read(event, **fields):
        if fields['current'] == 1:
            marker.touch()

    with pytest.raises(Cancelled):
        execute(req, cancel_after_read)
    assert_no_output(tmp_path)


def test_source_replacement_while_reading_is_rejected(tmp_path):
    old = write(tmp_path / 'old.csv', [['id', 'value'], ['1', 'data']])
    new = write(tmp_path / 'new.csv', [['id', 'value'], ['1', 'other']])

    def replace_old_after_read(event, **fields):
        if fields['current'] == 1:
            write(tmp_path / 'replacement.csv', [['id', 'value']]).replace(old)

    with pytest.raises(ValueError, match='旧快照在比较期间发生变化'):
        execute(request(tmp_path, old, new), replace_old_after_read)
    assert_no_output(tmp_path)
