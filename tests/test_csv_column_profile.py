import json
import subprocess
import sys

import pytest

from formabox.core import execute


def invoke(tmp_path, text, **params):
    path = tmp_path / '身份秘密.tsv'
    path.write_bytes(text.encode('gb18030'))
    prior = path.read_bytes()
    req = dict(tool='data.csv_column_profile', inputs=[str(path)], output=str(tmp_path/'报告'),
               params=dict(encoding='GB18030', delimiter='制表符', **params))
    result = subprocess.run([sys.executable, '-m', 'formabox', 'run', '--request', '-'],
                            input=json.dumps(req), capture_output=True, encoding='utf-8', timeout=25)
    assert path.read_bytes() == prior
    return result, list((tmp_path/'报告').rglob('*.json'))


def test_actual_cli_anonymous_stats_and_original_column_order(tmp_path):
    result, files = invoke(tmp_path, '私密甲\t私密乙\r\n保密\t" 带\r\n行 "\r\n\t \r\n保\t净\r\n',
                           columns='["私密乙","私密甲"]')
    assert result.returncode == 0, result.stdout + result.stderr
    [out] = files
    raw = out.read_text(encoding='utf-8')
    assert all(s not in raw for s in ('私密甲', '私密乙', '身份秘密', '保密', str(tmp_path)))
    data = json.loads(raw)
    assert data['data_rows'] == 3
    assert data['columns'] == [
        dict(column=2, blank=1, nonblank=2, outer_whitespace=2, min_codepoints=1,
             max_codepoints=6, first_blank_record=3),
        dict(column=1, blank=1, nonblank=2, outer_whitespace=0, min_codepoints=1,
             max_codepoints=2, first_blank_record=3),
    ]


def test_header_only(tmp_path):
    result, files = invoke(tmp_path, 'A\tB\n')
    assert result.returncode == 0, result.stdout
    [out] = files
    data = json.loads(out.read_text(encoding='utf-8'))
    assert data['data_rows'] == 0
    assert all(c['min_codepoints'] is None and c['first_blank_record'] is None for c in data['columns'])


@pytest.mark.parametrize('columns', ['["不存在"]', '["A","A"]', '{}'])
def test_invalid_column_selection_no_report(tmp_path, columns):
    result, files = invoke(tmp_path, 'A\tB\n1\t2\n', columns=columns)
    assert result.returncode != 0 and not files
    assert not list((tmp_path/'报告').iterdir())


def test_source_change_rejected(tmp_path, monkeypatch):
    from formabox import csv_column_profile as module
    path = tmp_path/'data.csv'
    path.write_bytes(b'head\nfirst\n')
    real = module.read_csv

    def mutate(*args, **kwargs):
        result = real(*args, **kwargs)
        path.write_bytes(b'head\nsecond\n')
        return result

    monkeypatch.setattr(module, 'read_csv', mutate)
    out = tmp_path/'out'
    with pytest.raises(ValueError, match='发生变化'):
        execute(dict(tool='data.csv_column_profile', inputs=[str(path)], output=str(out)),
                lambda *_args, **_kwargs: None)
    assert not list(out.iterdir())
