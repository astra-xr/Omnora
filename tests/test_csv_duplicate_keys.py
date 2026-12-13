import json
from pathlib import Path
import subprocess
import sys

import pytest

WORKER = Path(__file__).resolve().parents[1] / 'worker'


def run(root, content, columns='["地区","编号"]', encoding='UTF-8'):
    source = root / '不能出现在报告里.csv'
    data = content.encode('utf-8-sig' if encoding == 'UTF-8' else 'gb18030')
    source.write_bytes(data)
    out = root / 'out'
    out.mkdir()
    cmd = [sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_duplicate_keys', '-i', str(source), '-o',
           str(out), '--param', f'key_columns={columns}', '--param', f'encoding={encoding}']
    proc = subprocess.run(cmd, cwd=WORKER, capture_output=True, timeout=45)
    assert source.read_bytes() == data
    return proc, list(out.rglob('csv-duplicate-keys.json'))


@pytest.mark.parametrize('encoding', ['UTF-8', 'GB18030'])
def test_composite_key_positions_and_privacy(tmp_path, encoding):
    r, files = run(tmp_path, '地区,编号,值\r\n隐私秘密,01,"一\r\n二"\r\n隐私秘密,1,第三\r\n'
                            '隐私秘密,01,第四\r\n另一个,01,第五\r\n,01,空值\r\n', encoding=encoding)
    assert r.returncode == 0, (r.stdout, r.stderr)
    [file] = files
    text = file.read_text(encoding='utf-8')
    for private in ('隐私秘密', '另一个', '不能出现在报告里', '地区', '编号', str(tmp_path)):
        assert private not in text
    data = json.loads(text)
    assert (data['data_rows'], data['blank_key_rows'], data['duplicate_group_count'], data['duplicate_row_count']) == (5, 1, 1, 2)
    assert data['groups'] == [{'count': 2, 'positions_truncated': False, 'positions': [
        {'record': 2, 'line_start': 2, 'line_end': 3}, {'record': 4, 'line_start': 5, 'line_end': 5}]}]


@pytest.mark.parametrize('content,columns', [
    ('地区,编号\n甲,1\n乙\n','["地区","编号"]'),
    ('地区,地区\n甲,乙\n','["地区"]'),
    ('地区,编号\n甲,乙\n','["不存在"]'),
    ('地区,编号\n甲,乙\n','["地区","地区"]'),
])
def test_invalid_no_report(tmp_path, content, columns):
    r, files = run(tmp_path, content, columns)
    assert r.returncode != 0 and files == []


def test_truncated_examples_keep_exact_totals(tmp_path):
    r, files = run(tmp_path, '地区,编号\n' + ''.join(f'A,{i}\n' * 31 for i in range(101)))
    assert r.returncode == 0, (r.stdout, r.stderr)
    [file] = files
    payload = json.loads(file.read_text(encoding='utf-8'))
    assert payload['duplicate_group_count'] == 101 and payload['duplicate_row_count'] == 3131
    assert payload['groups_truncated'] and len(payload['groups']) == 100
    assert len(payload['groups'][0]['positions']) == 30 and payload['groups'][0]['positions_truncated']
