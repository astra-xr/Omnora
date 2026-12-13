import codecs
import csv
import subprocess
import sys
from pathlib import Path

import pytest

WORKER = Path(__file__).resolve().parents[1] / 'worker'


def run(tmp_path, content, rows=1, delimiter='逗号', encoding='UTF-8'):
    source = tmp_path / '原件.csv'
    source.write_bytes(content)
    out = tmp_path / 'out'
    out.mkdir()
    result = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'apply', 'data.csv_split_rows',
                             '-i', str(source), '-o', str(out), '--param', f'rows_per_part={rows}',
                             '--param', f'delimiter={delimiter}', '--param', f'encoding={encoding}'],
                            cwd=WORKER, capture_output=True, timeout=45)
    assert source.read_bytes() == content
    return result, sorted(out.rglob('part-*.csv'))


def read(path):
    assert path.read_bytes().startswith(codecs.BOM_UTF8)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def test_csv_multiline_formula_and_header(tmp_path):
    result, files = run(tmp_path, '=列名;描述\r\n甲;"内嵌\r\n换行"\r\n乙;" =1+1"\r\n'.encode('utf-8-sig'), delimiter='分号')
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert [f.name for f in files] == ['part-001.csv', 'part-002.csv']
    assert read(files[0]) == [["'=列名", '描述'], ['甲', '内嵌\r\n换行']]
    assert read(files[1]) == [["'=列名", '描述'], ['乙', "' =1+1"]]


def test_csv_header_only(tmp_path):
    result, files = run(tmp_path, '列,备注\n'.encode('gb18030'), rows=50, encoding='GB18030')
    assert result.returncode == 0, result.stdout
    assert len(files) == 1 and read(files[0]) == [['列', '备注']]


@pytest.mark.parametrize('content,rows', [(b'a,b\n1,2\n3\n', 1), (b'a\n"open\n', 1),
                                         (b'a\n1\n', 0), (b'a\n'+b'x\n'*201, 1),
                                         (b"=a,'=a\n1,2\n", 1)])
def test_csv_abort_leaves_no_parts(tmp_path, content, rows):
    result, files = run(tmp_path, content, rows=rows)
    assert result.returncode != 0
    assert files == []
    assert not list((tmp_path / 'out').iterdir())
