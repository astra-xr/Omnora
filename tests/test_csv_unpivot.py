"""Worker and CLI tests for ordered, bounded local table unpivoting."""

from codecs import BOM_UTF8
import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import csv_join, csv_unpivot
from formabox.core import Cancelled, TOOLS, execute
from formabox.protocol import InvalidRequest


def sheet(path, rows, *, encoding='utf-8', delimiter=','):
    with path.open('w', encoding=encoding, newline='') as stream:
        csv.writer(stream, delimiter=delimiter).writerows(rows)
    return path


def snapshot(path):
    return path.read_bytes(), path.stat().st_mtime_ns


def read_sheet(path):
    assert path.read_bytes().startswith(BOM_UTF8)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def req(root, source, **params):
    return dict(tool='data.csv_unpivot', inputs=[str(source)], output=str(root / 'out'),
                params={'value_columns': '["数值"]', **params})


def ignore(*_args, **_kwargs):
    pass


def cli(root, source, **params):
    command = [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_unpivot',
               '-i', str(source), '-o', str(root / 'out')]
    for name, value in params.items():
        command.extend(['--param', f'{name}={value}'])
    process = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=20)
    assert not process.stderr
    return process.returncode, json.loads(process.stdout.splitlines()[-1])


def counts(result):
    return result['details'][0]['csv_unpivot']


def test_tool_uses_one_file_and_no_extra_engine():
    spec = TOOLS['data.csv_unpivot'][0]
    assert (spec['minimum'], spec['maximum'], spec['engines']) == (1, 1, [])
    assert set(p['key'] for p in spec['params']) == {
        'id_columns', 'value_columns', 'field_column', 'value_column', 'skip_empty', 'encoding', 'delimiter',
    }


def test_actual_cli_keeps_requested_column_order_quoted_multiline_and_exact_fields(tmp_path):
    source = sheet(tmp_path / '📚私有宽表.CSV', [
        ['编号', '地区', '一月', '二月', '不带到输出'],
        ['0001', '甲', '包含"引号",和逗号\r\n还跨行', '007', '私有内容'],
        ['0002', '乙', '', '0', '不应出现在输出'],
    ], encoding='utf-8-sig')
    before = snapshot(source)
    status, result = cli(tmp_path, source, id_columns='["地区","编号"]', value_columns='["二月","一月"]',
                         field_column='指标', value_column='明细')
    assert status == 0 and result['event'] == 'result' and len(result['files']) == 1
    [path] = map(Path, result['files'])
    assert path.name == 'csv-unpivoted.csv'
    assert read_sheet(path) == [
        ['地区', '编号', '指标', '明细'],
        ['甲', '0001', '二月', '007'], ['甲', '0001', '一月', '包含"引号",和逗号\r\n还跨行'],
        ['乙', '0002', '二月', '0'], ['乙', '0002', '一月', ''],
    ]
    assert counts(result) == dict(schema_version=1, input_rows=2, input_columns=5, fixed_columns=2,
                                  metric_columns=2, output_rows=4, output_columns=4, skipped_empty_values=0,
                                  protected_header_cells=0, protected_data_cells=0)
    assert set(path.parent.iterdir()) == {path}
    assert snapshot(source) == before


def test_cli_tsv_gb18030_and_skip_exact_empty_not_whitespace_or_zero(tmp_path):
    source = sheet(tmp_path / '实测中文.tsv', [
        ['分组', '昨天', '今天'], ['东区', '', '0'], ['西区', ' ', 'NULL'], ['南区', '甲\t乙', ''],
    ], encoding='gb18030', delimiter='\t')
    before = snapshot(source)
    status, result = cli(tmp_path, source, value_columns='["今天","昨天"]', encoding='GB18030', skip_empty='true')
    assert status == 0
    assert read_sheet(Path(result['files'][0])) == [
        ['字段', '值'], ['今天', '0'], ['今天', 'NULL'], ['昨天', ' '], ['昨天', '甲\t乙'],
    ]
    assert counts(result)['skipped_empty_values'] == 2
    assert counts(result)['fixed_columns'] == 0
    assert snapshot(source) == before


def test_cli_explicit_semicolon_overrides_suffix(tmp_path):
    source = sheet(tmp_path / '分号.csv', [['编号', '数据'], ['001', 'a;b']], delimiter=';')
    status, result = cli(tmp_path, source, id_columns='["编号"]', value_columns='["数据"]', delimiter='分号')
    assert status == 0
    assert read_sheet(Path(result['files'][0])) == [['编号', '字段', '值'], ['001', '数据', 'a;b']]


def test_safe_csv_output_neutralizes_once_through_two_real_transformations(tmp_path):
    source = sheet(tmp_path / '本机样本.csv', [
        ['=编号', '=指标名', '普通指标'],
        ['+001', ' ＠样本', "'=已保护"],
    ])
    first = execute(req(tmp_path, source, id_columns='["=编号"]', value_columns='["=指标名","普通指标"]',
                        field_column='=字段'), ignore)
    first_path = Path(first['files'][0])
    before_second = snapshot(first_path)
    assert read_sheet(first_path) == [
        ["'=编号", "'=字段", '值'],
        ["'+001", "'=指标名", "' ＠样本"],
        ["'+001", '普通指标', "'=已保护"],
    ]
    assert counts(first)['protected_header_cells'] == 2
    assert counts(first)['protected_data_cells'] == 4
    second = execute(req(tmp_path, first_path, id_columns=json.dumps(["'=编号", "'=字段"]),
                         value_columns='["值"]', field_column='项目', value_column='内容'), ignore)
    assert read_sheet(Path(second['files'][0])) == [
        ["'=编号", "'=字段", '项目', '内容'],
        ["'+001", "'=指标名", '值', "' ＠样本"],
        ["'+001", '普通指标', '值', "'=已保护"],
    ]
    assert counts(second)['protected_header_cells'] == counts(second)['protected_data_cells'] == 0
    assert snapshot(first_path) == before_second


@pytest.mark.parametrize('options,message', [
    ({'value_columns': ''}, '转行列须为'),
    ({'value_columns': '[]'}, '转行列须为'),
    ({'value_columns': '"数值"'}, '转行列须为'),
    ({'value_columns': '["数值","数值"]'}, '转行列须为'),
    ({'id_columns': '["id","id"]'}, '固定列须为'),
    ({'id_columns': '["id"]', 'value_columns': '["id","数值"]'}, '不得重叠'),
    ({'id_columns': '["ID"]'}, '固定列中有未找到'),
    ({'value_columns': '["數值"]'}, '转行列中有未找到'),
    ({'id_columns': '["id"]', 'field_column': 'ＩＤ'}, '长表表头.*重名'),
    ({'field_column': '名称', 'value_column': ' 名称 '}, '长表表头.*重名'),
    ({'field_column': 'key列', 'value_column': 'KEY列'}, '长表表头.*重名'),
    ({'field_column': 'é', 'value_column': 'e\u0301'}, '长表表头.*重名'),
    ({'field_column': '=字段', 'value_column': "'=字段"}, '长表表头.*重名'),
    ({'field_column': '=' + 'x' * 255}, '公式保护后超过 256'),
    ({'value_column': '名字\n换行'}, '单行名称'),
    ({'value_column': ' \t '}, '非空'),
    ({'value_column': '\ud800'}, '单行名称'),
])
def test_reject_exact_selection_or_ambiguous_output_names(tmp_path, options, message):
    source = sheet(tmp_path / '原.csv', [['id', '数值'], ['a', '1']])
    before = snapshot(source)
    with pytest.raises(ValueError, match=message):
        execute(req(tmp_path, source, **options), ignore)
    assert not list((tmp_path / 'out').glob('*'))
    assert snapshot(source) == before


@pytest.mark.parametrize('case', [
    b'id,id,values\n1,2,3\n',
    'id,ID,数值\n1,2,3\n'.encode(),
    'é,e\u0301,数值\n1,2,3\n'.encode(),
    '=指标,\'=指标,数值\n1,2,3\n'.encode(),
    b'id,values\none,"unterminated',
    b'id,values\none,2,3\n',
    b'id,values\none,\xff\n',
    b'id,values\none,\x00\n',
])
def test_bad_input_never_commits_partial_output(tmp_path, case):
    source = tmp_path / '原.csv'
    source.write_bytes(case)
    before = snapshot(source)
    with pytest.raises(ValueError):
        execute(req(tmp_path, source), ignore)
    assert not list((tmp_path / 'out').glob('*'))
    assert snapshot(source) == before


@pytest.mark.parametrize('rows', [[['数值']], [['数值'], ['']]])
def test_valid_empty_result_still_has_headers(tmp_path, rows):
    source = sheet(tmp_path / '原.csv', rows)
    result = execute(req(tmp_path, source, skip_empty=True), ignore)
    assert read_sheet(Path(result['files'][0])) == [['字段', '值']]
    assert counts(result)['output_rows'] == 0
    assert counts(result)['skipped_empty_values'] == len(rows) - 1


def test_skip_empty_budget_counts_emitted_rows_not_hypothetical(tmp_path, monkeypatch):
    source = sheet(tmp_path / '原.csv', [['x', 'y', 'z'], ['a', '', ''], ['', '', '']])
    monkeypatch.setattr(csv_unpivot, 'MAX_ROWS', 3)
    result = execute(req(tmp_path, source, value_columns='["x","y","z"]', skip_empty=True), ignore)
    assert read_sheet(Path(result['files'][0])) == [['字段', '值'], ['x', 'a']]
    assert counts(result)['skipped_empty_values'] == 5


def test_actual_input_and_output_expansion_limits(tmp_path):
    source = tmp_path / '原.csv'
    with source.open('wb') as stream:
        stream.truncate(8 * 1024**2 + 1)
    with pytest.raises(ValueError, match='8 MiB'):
        execute(req(tmp_path, source), ignore)
    sheet(source, [['数值', '第二项'], *(['a', 'b'] for _ in range(50_001))])
    with pytest.raises(ValueError, match='输出超过 10 万'):
        execute(req(tmp_path, source, value_columns='["数值","第二项"]'), ignore)
    fixed = [f'id{i}' for i in range(330)]
    metrics = ['甲', '乙', '丙', '丁']
    row = ['x'] * 334
    sheet(source, [[*fixed, *metrics], *([row] * 1000)])
    with pytest.raises(ValueError, match='100 万数据格'):
        execute(req(tmp_path, source, id_columns=json.dumps(fixed), value_columns=json.dumps(metrics)), ignore)
    assert not list((tmp_path / 'out').glob('*'))


def test_actual_64_mib_write_budget_rolls_back(tmp_path):
    fixed = 'x' * 130_000  # Fits the CSV parser's per-field bound.
    metrics = [f'批次{i}' for i in range(12)]
    row = [fixed, *(['x'] * len(metrics))]
    source = sheet(tmp_path / '原.csv', [['组', *metrics], *([row] * 55)])
    initial = snapshot(source)
    assert len(initial[0]) < 8 * 1024**2
    with pytest.raises(ValueError, match='64 MiB'):
        execute(req(tmp_path, source, id_columns='["组"]', value_columns=json.dumps(metrics)), ignore)
    assert not list((tmp_path / 'out').glob('*'))
    assert snapshot(source) == initial


@pytest.mark.parametrize('fault', ['cancel', 'source-changed'])
def test_cancel_or_source_change_during_write_never_commits(tmp_path, fault):
    source = sheet(tmp_path / '原.csv', [['数值'], ['a']])
    marker = tmp_path / 'cancel'
    before = snapshot(source)
    reached = []

    def progress(event, **kw):
        if kw.get('message') == '写入长表 CSV':
            reached.append(event)
            if fault == 'cancel':
                marker.write_bytes(b'1')
            else:
                source.write_bytes(before[0] + b'changed\n')

    if fault == 'cancel':
        with pytest.raises(Cancelled):
            execute(req(tmp_path, source) | {'cancel': str(marker)}, progress)
        assert snapshot(source) == before
    else:
        with pytest.raises(ValueError, match='在转长表期间发生变化'):
            execute(req(tmp_path, source) | {'cancel': str(marker)}, progress)
    assert reached == ['progress']
    assert not list((tmp_path / 'out').glob('*'))


@pytest.mark.parametrize('remote', ['https://example.invalid/表.csv', '//example.invalid/share/表.csv',
                                    r'\\example.invalid\share\表.csv', r'\\?\UNC\example.invalid\share\表.csv'])
def test_remote_path_syntax_rejected_without_access(tmp_path, monkeypatch, remote):
    def must_not_check(*_args, **_kwargs):
        pytest.fail('nonlocal input should be rejected before a stat')

    monkeypatch.setattr(csv_join, 'checked_path', must_not_check)
    with pytest.raises(InvalidRequest, match='宽表转长表.*不支持网址或网络共享'):
        execute(req(tmp_path, remote), ignore)
    assert not (tmp_path / 'out').exists()
