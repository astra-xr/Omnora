"""Actual entry point and rollback tests for bounded CSV/TSV many-to-one joins."""

from codecs import BOM_UTF8
import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import csv_join
from formabox.core import Cancelled, TOOLS, execute, register_tools
from formabox.flow_preview import accepted_formats, output_format
from formabox.protocol import InvalidRequest


def make_sheet(path, rows, *, delimiter=',', encoding='utf-8'):
    with path.open('w', encoding=encoding, newline='') as stream:
        csv.writer(stream, delimiter=delimiter).writerows(rows)
    return path


def read_sheet(path):
    assert path.read_bytes().startswith(BOM_UTF8)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def snapshot(paths):
    return [(path.read_bytes(), path.stat().st_mtime_ns) for path in paths]


def request(tmp, *inputs, **params):
    return dict(tool='data.csv_join', inputs=list(map(str, inputs)), output=str(tmp / 'out'),
                params={'left_keys': '["id"]', **params})


def quiet(*_args, **_kwargs):
    pass


def cli(tmp, paths, *, cancel=None, **params):
    command = [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_join', '-o', str(tmp / 'out')]
    for path in paths:
        command += ['-i', str(path)]
    for key, value in params.items():
        command += ['--param', f'{key}={value}']
    if cancel is not None:
        command += ['--cancel', str(cancel)]
    proc = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=20)
    assert not proc.stderr
    return proc.returncode, json.loads(proc.stdout.splitlines()[-1])


def test_catalog_requires_exactly_two_delimited_files_and_tracks_sidecars():
    register_tools()
    spec = TOOLS['data.csv_join'][0]
    assert (spec['minimum'], spec['maximum'], spec['engines']) == (2, 2, [])
    assert accepted_formats('data.csv_join') == {'csv', 'tsv'}
    assert output_format('data.csv_join', {}) is None
    assert output_format('data.csv_join', {'include_report': 'false'}) == 'csv'
    assert output_format('data.csv_join', {'include_report': False}) == 'csv'


def test_cli_composite_exact_match_with_two_encodings_two_dialects_and_no_fanout(tmp_path):
    left = make_sheet(tmp_path / '私有主表.CSV', [
        ['区', '编号', 'Item', '私有备注'],
        ['甲', '01', 'L1', '带逗号,"引号"\r\n第二行'],
        ['甲', '01', 'L2', '-12'],
        ['甲', '1', 'L3', '不能猜数字'],
        ['甲', '01 ', 'L4', '保留键尾空格'],
        ['甲', ' ', 'L5', '空键'],
        ['甲', 'é', 'L6', '不能按 Unicode 猜'],
        ['甲', 'Ａ', 'L7', '不折叠宽度'],
        ['甲', 'a', 'L8', '不折叠大小写'],
    ], encoding='utf-8-sig')
    right = make_sheet(tmp_path / '私有查找.tsv', [
        ['region', 'id', 'item', 'item_右表', '=备注'],
        ['甲', 'A', 'unusedLatin', '已有名', '无匹配'],
        ['甲', 'e\u0301', 'unusedNFC', '已有名', '原样比较'],
        ['甲', '01', '匹配', '已有名', '＠符号也保护'],
        ['丙', '01', 'unused地区', '已有名', '另一地区'],
    ], encoding='gb18030', delimiter='\t')
    before = snapshot([left, right])
    status, final = cli(tmp_path, [left, right], left_keys='["区","编号"]',
                        right_keys='["region","id"]', right_encoding='GB18030')
    assert status == 0 and final['event'] == 'result' and len(final['files']) == 2
    output, info = map(Path, final['files'])
    assert read_sheet(output) == [
        ['区', '编号', 'Item', '私有备注', 'item_右表_2', 'item_右表', "'=备注"],
        ['甲', '01', 'L1', '带逗号,"引号"\r\n第二行', '匹配', '已有名', "'＠符号也保护"],
        ['甲', '01', 'L2', "'-12", '匹配', '已有名', "'＠符号也保护"],
        ['甲', '1', 'L3', '不能猜数字', '', '', ''],
        ['甲', '01 ', 'L4', '保留键尾空格', '', '', ''],
        ['甲', ' ', 'L5', '空键', '', '', ''],
        ['甲', 'é', 'L6', '不能按 Unicode 猜', '', '', ''],
        ['甲', 'Ａ', 'L7', '不折叠宽度', '', '', ''],
        ['甲', 'a', 'L8', '不折叠大小写', '', '', ''],
    ]
    text = info.read_text(encoding='utf-8')
    counts = json.loads(text)
    assert counts == dict(schema_version=1, mode='left', left_rows=8, right_rows=4,
                          matched_left_rows=2, unmatched_left_rows=6, blank_left_key_rows=1,
                          used_right_rows=1, unused_right_rows=3, appended_right_columns=3,
                          renamed_right_columns=1, output_rows=8, output_columns=7,
                          protected_header_cells=1, protected_data_cells=3, missing_cells_filled=18)
    assert final['details'][0]['csv_join'] == counts
    assert not any(word in text for word in ('私有', '编号', 'unusedLatin', 'unusedNFC', 'region', str(tmp_path)))
    assert snapshot([left, right]) == before


def test_cli_inner_mode_and_explicit_delimiter_override(tmp_path):
    left = make_sheet(tmp_path / '左.csv', [['id', 'name'], ['b', '前'], ['missing', '只左表'],
                                             ['=01', '公式外形是键'], ['b', '重复左键']], delimiter=';')
    right = make_sheet(tmp_path / '右.csv', [['id', 'value'], ['=01', '同原值'], ['b', '带\t分隔符'],
                                              ['extra', '未使用']], delimiter='\t')
    before = snapshot([left, right])
    status, final = cli(tmp_path, [left, right], left_keys='["id"]', mode='inner',
                        left_delimiter='分号', right_delimiter='制表符', include_report='false')
    assert status == 0 and len(final['files']) == 1
    assert read_sheet(Path(final['files'][0])) == [
        ['id', 'name', 'value'], ['b', '前', '带\t分隔符'],
        ["'=01", '公式外形是键', '同原值'], ['b', '重复左键', '带\t分隔符'],
    ]
    counts = final['details'][0]['csv_join']
    assert (counts['matched_left_rows'], counts['unmatched_left_rows'], counts['unused_right_rows']) == (3, 1, 1)
    assert counts['missing_cells_filled'] == 0
    assert snapshot([left, right]) == before


@pytest.mark.parametrize('right_rows,detail', [
    ([['secret-key', 'same'], ['secret-key', 'same']], '键重复'),
    ([['secret-key', 'one'], ['secret-key', 'two']], '键重复'),
    ([[' \t', 'no-key']], '有空键'),
])
def test_cli_rejects_nonunique_lookup_rule_and_never_discloses_keys(tmp_path, right_rows, detail):
    left = make_sheet(tmp_path / '左-私有.csv', [['id'], ['secret-key']])
    right = make_sheet(tmp_path / '右-私有.csv', [['id', 'note'], *right_rows])
    before = snapshot([left, right])
    status, final = cli(tmp_path, [left, right], left_keys='["id"]')
    assert status != 0 and final['event'] == 'error'
    assert detail in final['message'] and '右表' in final['message']
    assert all(secret not in final['message'] for secret in ('secret-key', '私有', str(tmp_path)))
    assert not list((tmp_path / 'out').glob('*'))
    assert snapshot([left, right]) == before


@pytest.mark.parametrize('invalid,detail', [
    (b'id,amount\none,"unfinished', 'CSV 格式'),
    (b'id,amount\none,2,3\n', '列数与表头不符'),
    (b'id,amount\none,\xff\n', '无法按所选编码'),
    (b'id,amount\none,\0\n', '包含空字符'),
    (b'id,id\none,2\n', '重复表头'),
])
def test_cli_invalid_inputs_leave_no_partial_commit(tmp_path, invalid, detail):
    left = make_sheet(tmp_path / '左.csv', [['id'], ['one']])
    right = tmp_path / '右.csv'
    right.write_bytes(invalid)
    before = snapshot([left, right])
    status, final = cli(tmp_path, [left, right], left_keys='["id"]')
    assert status != 0 and detail in final['message']
    assert not list((tmp_path / 'out').glob('*'))
    assert snapshot([left, right]) == before


@pytest.mark.parametrize('params,detail', [
    ({'left_keys': ''}, '左表键需要'),
    ({'left_keys': '["id","id"]'}, '左表键需要'),
    ({'left_keys': '{"id":"id"}'}, 'JSON 字符串数组'),
    ({'left_keys': json.dumps([str(i) for i in range(17)])}, '1–16'),
    ({'left_keys': '["ID"]'}, '左表找不到'),
    ({'right_keys': '["ID"]'}, '右表找不到'),
    ({'right_keys': '["id", "value"]'}, '列数必须相同'),
])
def test_key_settings_are_validated_before_commit(tmp_path, params, detail):
    left = make_sheet(tmp_path / 'left.csv', [['id'], ['one']])
    right = make_sheet(tmp_path / 'right.csv', [['id', 'value'], ['one', 'matched']])
    with pytest.raises(ValueError, match=detail):
        execute(request(tmp_path, left, right, **params), quiet)
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('headers', [['id', 'Name', 'NAME'], ['id', 'é', 'e\u0301'], ['id', '=name', "'=name"]])
def test_left_header_conflicts_after_normalization_or_protection_refuse_to_rename(tmp_path, headers):
    left = make_sheet(tmp_path / '左.csv', [headers, ['one', 'one', 'two']])
    right = make_sheet(tmp_path / '右.csv', [['id', 'value'], ['one', 'matched']])
    with pytest.raises(ValueError, match='左表表头.*冲突'):
        execute(request(tmp_path, left, right), quiet)
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('left_data,right_data,mode,expected', [
    ([], [['one', 'R']], 'left', [['id', 'value']]),
    ([['one']], [], 'left', [['id', 'value'], ['one', '']]),
    ([['one']], [['two', 'R']], 'inner', [['id', 'value']]),
])
def test_header_only_results_are_valid(tmp_path, left_data, right_data, mode, expected):
    left = make_sheet(tmp_path / '左.csv', [['id'], *left_data])
    right = make_sheet(tmp_path / '右.csv', [['id', 'value'], *right_data])
    result = execute(request(tmp_path, left, right, mode=mode), quiet)
    assert read_sheet(Path(result['files'][0])) == expected


def test_real_8_mib_read_budget_is_checked_before_reading(tmp_path):
    left = make_sheet(tmp_path / '左.csv', [['id'], ['one']])
    right = tmp_path / '大右表.csv'
    with right.open('wb') as stream:
        stream.truncate(8 * 1024**2 + 1)
    with pytest.raises(ValueError, match='8 MiB'):
        execute(request(tmp_path, left, right), quiet)
    assert not list((tmp_path / 'out').glob('*'))


def test_real_accumulated_row_limit_and_long_key(tmp_path):
    left = make_sheet(tmp_path / '左.csv', [['id'], *(['a'] for _ in range(100_000))])
    right = make_sheet(tmp_path / '右.csv', [['id'], ['a']])
    with pytest.raises(ValueError, match='100000'):
        execute(request(tmp_path, left, right), quiet)
    left = make_sheet(left, [['id'], ['1' * 513]])
    with pytest.raises(ValueError, match='键字段超过 512'):
        execute(request(tmp_path, left, right), quiet)
    assert not list((tmp_path / 'out').glob('*'))


def test_join_width_and_output_cell_caps_prevent_expansion(tmp_path):
    left = make_sheet(tmp_path / '左.csv', [['id'], *(['a'] for _ in range(2500))])
    right = make_sheet(tmp_path / '右.csv', [['id', *(f'r{i}' for i in range(511))], ['a', *(['z'] * 511)]])
    with pytest.raises(ValueError, match='输出超过 100 万单元格'):
        execute(request(tmp_path, left, right), quiet)
    left = make_sheet(left, [['id', 'local'], ['a', 'x']])
    with pytest.raises(ValueError, match='表头超过 512 列'):
        execute(request(tmp_path, left, right), quiet)
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('fault', ['cancel', 'changed'])
def test_interrupt_or_input_change_during_output_rolls_back(tmp_path, fault):
    left = make_sheet(tmp_path / '左.csv', [['id'], ['one']])
    right = make_sheet(tmp_path / '右.csv', [['id', 'value'], ['one', 'matched']])
    before = snapshot([left, right])
    marker = tmp_path / 'cancel'
    req = request(tmp_path, left, right) | {'cancel': str(marker)}
    reached = []

    def progress(event, **attrs):
        if attrs.get('message') == '写入关联 CSV':
            reached.append(event)
            if fault == 'cancel':
                marker.write_bytes(b'1')
            else:
                right.write_bytes(right.read_bytes() + b'extra,line\n')

    if fault == 'cancel':
        with pytest.raises(Cancelled):
            execute(req, progress)
        assert snapshot([left, right]) == before
    else:
        with pytest.raises(ValueError, match='在关联期间发生变化'):
            execute(req, progress)
        assert snapshot([left, right])[0] == before[0]
    assert reached == ['progress']
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('raw', ['https://example.invalid/report.csv', '//example.invalid/share/右.csv',
                                 r'\\example.invalid\share\右.csv', r'\\?\UNC\example.invalid\share\右.csv'])
def test_url_and_unc_are_rejected_before_any_path_check(monkeypatch, tmp_path, raw):
    def no_stat(*_args, **_kwargs):
        pytest.fail('tried to check a nonlocal path')

    monkeypatch.setattr(csv_join, 'checked_path', no_stat)
    with pytest.raises(InvalidRequest, match='不支持网址或网络共享'):
        execute(request(tmp_path, raw, tmp_path / 'other.csv'), quiet)
    assert not (tmp_path / 'out').exists()


def test_batch_workflow_can_forward_only_csv_with_report_disabled(tmp_path):
    left = make_sheet(tmp_path / 'left.csv', [['id'], ['001']])
    right = make_sheet(tmp_path / 'right.csv', [['id', 'text'], ['001', '命中']])
    work = dict(version=1, nodes=[
        dict(id='join', kind='tool', tool='data.csv_join', mode='batch',
             **{'from': ['input']}, params=dict(left_keys='["id"]', include_report=False)),
        dict(id='tojson', kind='tool', tool='data.csv_json', mode='each', **{'from': ['join']}),
    ])
    result = execute(dict(workflow=work, inputs=[str(left), str(right)], output=str(tmp_path / 'out')), quiet)
    outputs = [Path(name) for name in result['files'] if Path(name).name.endswith('csv-joined.json')]
    assert len(outputs) == 1 and json.loads(outputs[0].read_text(encoding='utf-8')) == [{'id': '001', 'text': '命中'}]
