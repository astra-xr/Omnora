"""CSV exact key/count/sum fixtures through the real worker and local CLI."""

from codecs import BOM_UTF8
import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import csv_group, csv_join
from formabox.core import Cancelled, TOOLS, execute
from formabox.csv_append_rows import GeneratedDecimal
from formabox.flow_preview import accepted_formats, output_format
from formabox.protocol import InvalidRequest


def sheet(path, rows, *, encoding='utf-8', delimiter=','):
    with path.open('w', encoding=encoding, newline='') as stream:
        csv.writer(stream, delimiter=delimiter).writerows(rows)
    return path


def output_rows(path):
    assert path.read_bytes().startswith(BOM_UTF8)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def snapshot(path):
    return path.read_bytes(), path.stat().st_mtime_ns


def req(root, source, **params):
    return dict(tool='data.csv_group', inputs=[str(source)], output=str(root / 'out'),
                params={'key_columns': '["id"]', **params})


def quiet(*_args, **_kwargs):
    pass


def cli(tmp, source, **params):
    args = [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_group', '-i', str(source),
            '-o', str(tmp / 'out')]
    for key, value in params.items():
        args += ['--param', f'{key}={value}']
    child = subprocess.run(args, capture_output=True, encoding='utf-8', timeout=20)
    assert not child.stderr
    return child.returncode, json.loads(child.stdout.splitlines()[-1])


def stats(result):
    return result['details'][0]['csv_group']


def test_catalog_and_workflow_treat_the_tool_as_one_csv_artifact():
    spec = TOOLS['data.csv_group'][0]
    assert (spec['minimum'], spec['maximum'], spec['engines']) == (1, 1, [])
    assert {p['key'] for p in spec['params']} == {'key_columns', 'sum_column', 'encoding', 'delimiter'}
    assert accepted_formats('data.csv_group') == {'csv', 'tsv'}
    assert output_format('data.csv_group', {}) == 'csv'


def test_cli_composite_group_order_exact_keys_and_distinct_empty_numeric_values(tmp_path):
    source = sheet(tmp_path / '📂 私有明细.CSV', [
        ['id', '地区', '值', '不应读成分组列'],
        ['001', '甲', '+0.10', 'first'],
        ['1', '甲', '-2.50', 'count separately'],
        ['001', '甲', '0.20', 'second'],
        ['001', '乙', '3', 'different region'],
        ['001', '甲', '-0.30', 'zero sum'],
        [' ', '甲', '', 'whitespace key'],
        ['', '甲', '', 'empty key'],
        [' 001', '甲', '1.0100', 'not trimmed'],
        ['A', '甲', '4', 'case sensitive'],
        ['a', '甲', '5', 'separate'],
        ['é', '甲', '', 'not Unicode-normalized'],
        ['e\u0301', '甲', '6', 'separate'],
        ['Ａ', '甲', '7', 'not width-folded'],
        ['带"引号",逗号\r\n跨行', '甲', '8', 'logical record'],
    ], encoding='utf-8-sig')
    before = snapshot(source)
    status, result = cli(tmp_path, source, key_columns='["地区","id"]', sum_column='值')
    assert status == 0, result
    [path] = map(Path, result['files'])
    assert path.name == 'csv-grouped.csv'
    assert output_rows(path) == [
        ['地区', 'id', '记录数', '求和值', '空值数'],
        ['甲', '001', '3', '0', '0'],
        ['甲', '1', '1', '-2.5', '0'],
        ['乙', '001', '1', '3', '0'],
        ['甲', ' ', '1', '', '1'], ['甲', '', '1', '', '1'],
        ['甲', ' 001', '1', '1.01', '0'],
        ['甲', 'A', '1', '4', '0'], ['甲', 'a', '1', '5', '0'],
        ['甲', 'é', '1', '', '1'], ['甲', 'e\u0301', '1', '6', '0'],
        ['甲', 'Ａ', '1', '7', '0'],
        ['甲', '带"引号",逗号\r\n跨行', '1', '8', '0'],
    ]
    assert stats(result) == dict(schema_version=1, input_rows=14, input_columns=4, group_count=12,
                                 key_columns=2, output_columns=5, sum_enabled=True, summed_values=11,
                                 skipped_empty_values=3, protected_header_cells=0, protected_data_cells=0)
    assert set(path.parent.iterdir()) == {path}
    assert snapshot(source) == before


def test_gb18030_tsv_exact_high_precision_and_negative_numeric_bytes(tmp_path):
    big = '9' * 46
    largest = '9' * 64
    source = sheet(tmp_path / '旧编码汇总.tsv', [
        ['类型', '成交额'],
        ['亏损', '-' + big + '.123456789012345678'],
        ['对抵', big + '.000000000000000002'],
        ['亏损', '0.000000000000000001'],
        ['对抵', '-' + big + '.000000000000000001'],
        ['特别大', largest],
        ['特别大', '+1'],
    ], encoding='gb18030', delimiter='\t')
    initial = snapshot(source)
    status, result = cli(tmp_path, source, key_columns='["类型"]', sum_column='成交额', encoding='GB18030')
    assert status == 0, result
    path = Path(result['files'][0])
    assert output_rows(path) == [
        ['类型', '记录数', '求和值', '空值数'],
        ['亏损', '2', '-' + big + '.123456789012345677', '0'],
        ['对抵', '2', '0.000000000000000001', '0'],
        ['特别大', '2', '1' + ('0' * 64), '0'],
    ]
    assert ('"-' + big + '.123456789012345677"').encode() in path.read_bytes()
    assert stats(result)['protected_data_cells'] == 0
    assert snapshot(source) == initial


def test_count_only_does_not_parse_unselected_values_and_keeps_raw_keys_protected(tmp_path):
    source = sheet(tmp_path / '分号.csv', [
        ['=类别', '无要求'],
        ['-12.30', 'not a number'], ['=标题', '字面内容'], ['-12.30', '仍被统计'],
        ["'@已保护", '不重复保护'],
    ], delimiter=';')
    status, result = cli(tmp_path, source, key_columns='["=类别"]', delimiter='分号')
    assert status == 0, result
    path = Path(result['files'][0])
    assert output_rows(path) == [["'=类别", '记录数'], ["'-12.30", '2'], ["'=标题", '1'], ["'@已保护", '1']]
    assert stats(result)['sum_enabled'] is False
    assert stats(result)['skipped_empty_values'] == stats(result)['summed_values'] == 0
    assert stats(result)['protected_header_cells'] == 1 and stats(result)['protected_data_cells'] == 2
    refreshed = execute(req(tmp_path, path, key_columns=json.dumps(["'=类别"])), quiet)
    assert stats(refreshed)['protected_header_cells'] == stats(refreshed)['protected_data_cells'] == 0


@pytest.mark.parametrize('text', ['+1', '-0', '00', '0.0', '-0.10', '1e-2', '=-2', '-2+3', ' -1',
                                  '-1\n', '１', '−1', '١', '1.0\t', '9' * 97])
def test_generated_numeric_wrapper_rejects_noncanonical_or_unsafe_text(text):
    with pytest.raises(ValueError, match='非标准'):
        GeneratedDecimal(text)


@pytest.mark.parametrize('value', [
    ' ', ' 10', '10 ', '.5', '1.', 'NaN', 'Infinity', '1e2', '1E+2', '1,234', '０.１', '−1', '+',
    '1.0000000000000000001', '1' * 65, '=提取样例', "3'3",
])
def test_nonempty_invalid_numbers_reject_with_logical_record_not_contents(tmp_path, value):
    source = sheet(tmp_path / '私有.csv', [
        ['id', 'private-sum'], ['段\r\n还是同一行', '12'], ['另一键', value],
    ])
    initial = snapshot(source)
    with pytest.raises(ValueError, match='第 3 条逻辑记录.*受支持') as error:
        execute(req(tmp_path, source, sum_column='private-sum'), quiet)
    assert 'private-sum' not in str(error.value)
    assert '提取样例' not in str(error.value) and str(tmp_path) not in str(error.value)
    assert not list((tmp_path / 'out').glob('*'))
    assert snapshot(source) == initial


@pytest.mark.parametrize('params,part', [
    ({'key_columns': '[]'}, '分组键须为'),
    ({'key_columns': '"id"'}, '分组键须为'),
    ({'key_columns': '["id","id"]'}, '分组键须为'),
    ({'key_columns': json.dumps(list(map(str, range(17))))}, '1–16'),
    ({'key_columns': '["Id"]'}, '找不到所选分组键列'),
    ({'sum_column': ' 金额 '}, '找不到所选求和列'),
    ({'sum_column': ' '}, '求和列须为'),
    ({'key_columns': '["id","ID"]'}, '输出列名.*冲突'),
    ({'key_columns': '["记录数"]'}, '输出列名.*冲突'),
    ({'key_columns': '["求和值"]', 'sum_column': '金额'}, '输出列名.*冲突'),
])
def test_bad_column_selection_or_ambiguous_output_names(tmp_path, params, part):
    source = sheet(tmp_path / '表.csv', [['id', 'ID', '金额', '记录数', '求和值'], ['1', '2', '3', '4', '5']])
    with pytest.raises(ValueError, match=part):
        execute(req(tmp_path, source, **params), quiet)
    assert not list((tmp_path / 'out').glob('*'))


def test_distinct_groups_that_would_serialize_to_same_protected_key_are_rejected(tmp_path):
    source = sheet(tmp_path / '原.csv', [['id', 'value'], ['=样例', '1'], ["'=样例", '2']])
    with pytest.raises(ValueError, match='键在 CSV 公式保护后相同') as error:
        execute(req(tmp_path, source), quiet)
    assert '=样例' not in str(error.value)
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('raw,diagnostic', [
    (b'id,id\n1,2\n', '重复表头'), (b'id,a\n1,"truncated', 'CSV 格式'),
    (b'id,a\n1,2,3\n', '列数与表头不符'), (b'id,a\n1,\xff\n', '编码读取'),
    (b'id,a\n1,\x00\n', '空字符'),
])
def test_format_validation_has_no_partial_destination(tmp_path, raw, diagnostic):
    source = tmp_path / '原.csv'
    source.write_bytes(raw)
    with pytest.raises(ValueError, match=diagnostic):
        execute(req(tmp_path, source), quiet)
    assert not list((tmp_path / 'out').glob('*'))
    assert source.read_bytes() == raw


def test_empty_table_has_header_and_no_phantom_group(tmp_path):
    source = sheet(tmp_path / '空表.csv', [['id', '金额']])
    result = execute(req(tmp_path, source, sum_column='金额'), quiet)
    assert output_rows(Path(result['files'][0])) == [['id', '记录数', '求和值', '空值数']]
    assert stats(result)['group_count'] == stats(result)['input_rows'] == 0


def test_real_8mib_input_cap_and_output_width_cap(tmp_path):
    source = tmp_path / '超限.csv'
    with source.open('wb') as stream:
        stream.truncate(8 * 1024**2 + 1)
    with pytest.raises(ValueError, match='8 MiB'):
        execute(req(tmp_path, source), quiet)
    keys = [f'id{i}' for i in range(16)]
    # 17 source columns fit the input cell budget; 19 output columns do not.
    row_count = 1_000_000 // 19 + 1
    sheet(source, [[*keys, '金额'], *([str(i), *(['x'] * 15), '1'] for i in range(row_count))])
    with pytest.raises(ValueError, match='分组输出超过'):
        execute(req(tmp_path, source, key_columns=json.dumps(keys), sum_column='金额'), quiet)
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('fault', ['cancel', 'changed'])
def test_cancellation_and_detectable_source_change_keep_no_partial_result(tmp_path, fault):
    source = sheet(tmp_path / '原.csv', [['id', '金额'], ['1', '2']])
    before = snapshot(source)
    cancel = tmp_path / 'cancel'
    reached = []

    def progress(event, **args):
        if args.get('message') == '写入分组汇总 CSV':
            reached.append(event)
            if fault == 'cancel':
                cancel.write_bytes(b'1')
            else:
                source.write_bytes(before[0] + b'3,4\n')

    request = req(tmp_path, source, sum_column='金额') | {'cancel': str(cancel)}
    if fault == 'cancel':
        with pytest.raises(Cancelled):
            execute(request, progress)
        assert snapshot(source) == before
    else:
        with pytest.raises(ValueError, match='分组汇总期间发生变化'):
            execute(request, progress)
    assert reached == ['progress']
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('remote', ['https://example.invalid/汇总.csv', '//example.invalid/share/汇总.csv',
                                    r'\\example.invalid\share\汇总.csv', r'\\?\UNC\example.invalid\share\汇总.csv'])
def test_remote_inputs_never_reach_filesystem_validation(tmp_path, monkeypatch, remote):
    def never_stat(*_args, **_kwargs):
        pytest.fail('nonlocal paths must not reach checked_path')

    monkeypatch.setattr(csv_join, 'checked_path', never_stat)
    with pytest.raises(InvalidRequest, match='按键分组汇总.*不支持网址或网络共享'):
        execute(req(tmp_path, remote), quiet)
    assert not (tmp_path / 'out').exists()


def test_workflow_wide_to_long_to_group_produces_expected_aggregates(tmp_path):
    source = sheet(tmp_path / '月报.csv', [['地区', '一月', '二月'], ['甲', '0.02', '0.03'],
                                         ['甲', '0.10', '0.40'], ['乙', '-2', '']])
    initial = snapshot(source)
    work = dict(version=1, nodes=[
        dict(id='unpivot', kind='tool', tool='data.csv_unpivot', mode='each',
             **{'from': ['input']}, params=dict(id_columns='["地区"]', value_columns='["二月","一月"]')),
        dict(id='group', kind='tool', tool='data.csv_group', mode='each',
             **{'from': ['unpivot']}, params=dict(key_columns='["地区","字段"]', sum_column='值')),
    ])
    # The upstream spreadsheet-safe writer deliberately protects raw text
    # including "-2". Do not silently discard it or remove that protection.
    with pytest.raises(RuntimeError, match='受支持的十进制数'):
        execute(dict(workflow=work, inputs=[str(source)], output=str(tmp_path / 'out')), quiet)
    assert snapshot(source) == initial
    sheet(source, [['地区', '一月', '二月'], ['甲', '0.02', '0.03'], ['甲', '0.10', '0.40'], ['乙', '2', '']])
    initial = snapshot(source)
    result = execute(dict(workflow=work, inputs=[str(source)], output=str(tmp_path / 'out')), quiet)
    outputs = [Path(value) for value in result['files'] if Path(value).name == 'csv-grouped.csv']
    assert len(outputs) == 1
    assert output_rows(outputs[0]) == [
        ['地区', '字段', '记录数', '求和值', '空值数'],
        ['甲', '二月', '2', '0.43', '0'], ['甲', '一月', '2', '0.12', '0'],
        ['乙', '二月', '1', '', '1'], ['乙', '一月', '1', '2', '0'],
    ]
    assert snapshot(source) == initial
