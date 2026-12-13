"""Real CLI and transaction tests for bounded local CSV append."""

from codecs import BOM_UTF8
import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest


def sheet(path, rows, *, encoding='utf-8', delimiter=','):
    with path.open('w', encoding=encoding, newline='') as stream:
        csv.writer(stream, delimiter=delimiter).writerows(rows)
    return path


def read_rows(path):
    assert path.read_bytes().startswith(BOM_UTF8)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def cli(tmp, sources, **params):
    command = [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_append_rows',
               '-o', str(tmp / 'out')]
    for source in sources:
        command.extend(['-i', str(source)])
    for key, value in params.items():
        command.extend(['--param', f'{key}={value}'])
    process = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=15)
    return process.returncode, json.loads(process.stdout.splitlines()[-1])


def expect_error(tmp, sources, reason, **params):
    status, final = cli(tmp, sources, **params)
    assert status != 0 and final['event'] == 'error'
    assert reason in final['message']
    assert not list((tmp / 'out').glob('*'))
    return final['message']


def test_cli_strict_alignment_input_order_and_default_formula_protection(tmp_path):
    a = sheet(tmp_path / '源甲.csv', [['id', '=说明'], ['001', '=1+1'], ['002', ' ＠note']], encoding='utf-8-sig')
    b = sheet(tmp_path / '源乙.csv', [['=说明', 'id'], ['\tplain', '003'], ['保留",\n第二行', '004']])
    c = sheet(tmp_path / '源丙.csv', [['id', '=说明'], ['000', '-123'], ['005', ' +123']])
    before = [file.read_bytes() for file in (a, b, c)]
    status, final = cli(tmp_path, [a, b, c])
    assert status == 0 and final['event'] == 'result' and len(final['files']) == 1
    assert read_rows(Path(final['files'][0])) == [
        ['id', "'=说明"], ['001', "'=1+1"], ['002', "' ＠note"], ['003', "'\tplain"],
        ['004', '保留",\n第二行'], ['000', "'-123"], ['005', "' +123"],
    ]
    assert [file.read_bytes() for file in (a, b, c)] == before


def test_cli_gb18030_tsv_union_first_seen_order_and_count_report(tmp_path):
    a = sheet(tmp_path / '私有旧路径.tsv', [['专用名', '编号'], ['甲私有值', '01'], ['乙私有值', '02']],
              encoding='gb18030', delimiter='\t')
    b = sheet(tmp_path / '私有新路径.tsv', [['编号', '新列'], ['03', '@测试值']],
              encoding='gb18030', delimiter='\t')
    c = sheet(tmp_path / '私有空文件.tsv', [['第三列', '编号']], encoding='gb18030', delimiter='\t')
    expect_error(tmp_path, [a, b, c], '表头与第一份不同', encoding='GB18030', delimiter='制表符')
    status, final = cli(tmp_path, [a, b, c], encoding='GB18030', delimiter='制表符',
                        allow_new_columns='true', include_report='true')
    assert status == 0 and final['event'] == 'result' and len(final['files']) == 2
    output, report = map(Path, final['files'])
    assert read_rows(output) == [
        ['专用名', '编号', '新列', '第三列'],
        ['甲私有值', '01', '', ''], ['乙私有值', '02', '', ''], ['', '03', "'@测试值", ''],
    ]
    report_text = report.read_text(encoding='utf-8')
    assert json.loads(report_text) == dict(input_files=3, input_rows=[2, 1, 0],
                                          output_rows=3, output_columns=4, protected_header_cells=0,
                                          protected_data_cells=1, missing_cells_filled=6)
    for private in ('私有', '测试值', '专用名', '编号', '新列', '第三列', str(tmp_path)):
        assert private not in report_text


@pytest.mark.parametrize(('payload', 'reason'), [
    (b'id,id\nsecret,a', '重复表头'),
    (b'id, \nsecret,a', '空表头'),
    (b'id,value\nsecret', '列数与表头不符'),
    (b'id,value\nsecret,"unfinished', '物理行'),
    (b'id,value\nsecret,\0', '包含空字符'),
    (b'id,value\nsecret,\xff', '所选编码'),
    (b'', '需要 1'),
])
def test_malformed_second_input_never_publishes_first_file_rows(tmp_path, payload, reason):
    a = sheet(tmp_path / 'a.csv', [['id', 'value'], ['01', 'legitimate']])
    b = tmp_path / 'b.csv'
    b.write_bytes(payload)
    assert 'secret' not in expect_error(tmp_path, [a, b], reason, allow_new_columns='true')


def test_protected_headers_cannot_turn_into_duplicate_names(tmp_path):
    a = sheet(tmp_path / 'a.csv', [['id', '=risk', "'=risk"], ['01', 'value', 'second value']])
    b = sheet(tmp_path / 'b.csv', [['id', '=risk', "'=risk"]])
    expect_error(tmp_path, [a, b], '启用公式保护后表头冲突', include_report='true')


def test_limits_and_cancellation_while_writing_leave_no_partial_file(tmp_path, monkeypatch):
    from formabox import csv_append_rows as append
    from formabox.core import Cancelled, execute

    paths = [sheet(tmp_path / name, [['id', 'value'], ['01', 'text'], ['02', 'other text']])
             for name in ('a.csv', 'b.csv')]
    req = dict(tool='data.csv_append_rows', inputs=[str(path) for path in paths],
               params={'include_report': True}, output=str(tmp_path / 'out'))
    for limit, value, reason in [
        ('FILE_BYTES', 10, '上限'), ('TOTAL_BYTES', 50, '上限'), ('MAX_ROWS', 3, '100000'),
        ('MAX_CELLS', 7, '单元格'), ('OUTPUT_BYTES', 40, '64 MiB'),
    ]:
        with monkeypatch.context() as patch:
            patch.setattr(append, limit, value)
            with pytest.raises(ValueError, match=reason):
                execute(req, lambda *args, **kw: None)
        assert not list((tmp_path / 'out').glob('*'))

    cancel = tmp_path / 'cancel'
    protect = append.csv_field
    calls = 0

    def cancel_during_write(value):
        nonlocal calls
        calls += 1
        if calls == 4:
            cancel.touch()
        return protect(value)

    monkeypatch.setattr(append, 'csv_field', cancel_during_write)
    with pytest.raises(Cancelled):
        execute(dict(req, cancel=str(cancel)), lambda *args, **kw: None)
    assert calls >= 4 and not list((tmp_path / 'out').glob('*'))


def test_projected_grid_and_changing_source_are_rejected(tmp_path, monkeypatch):
    from formabox import csv_append_rows as append
    from formabox.core import execute

    a = sheet(tmp_path / 'a.csv', [['id', 'old'], ['01', 'a'], ['02', 'b']])
    b = sheet(tmp_path / 'b.csv', [['id', 'new'], ['03', 'c']])
    req = dict(tool='data.csv_append_rows', inputs=[str(a), str(b)],
               params={'allow_new_columns': True}, output=str(tmp_path / 'out'))
    with monkeypatch.context() as patch:
        patch.setattr(append, 'MAX_CELLS', 7)  # 6 input cells, but 9 projected output cells.
        with pytest.raises(ValueError, match='输出数据超过'):
            execute(req, lambda *args, **kw: None)
    assert not list((tmp_path / 'out').glob('*'))

    def mutate(event, **fields):
        if fields['current'] == 2:
            sheet(tmp_path / 'replacement.csv', [['id', 'old']]).replace(a)

    with pytest.raises(ValueError, match='合并期间发生变化'):
        execute(req, mutate)
    assert not list((tmp_path / 'out').glob('*'))
