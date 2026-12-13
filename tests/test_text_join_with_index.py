import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run(tmp_path, sources, encoding='utf-8', extra=()):
    paths = []
    for i, data in enumerate(sources):
        path = tmp_path / f'敏感文件{i}.txt'
        path.write_bytes(data)
        paths.extend(['-i', str(path)])
    out = tmp_path / 'out'
    out.mkdir()
    command = [sys.executable, '-B', '-m', 'formabox', 'apply', 'text.join_with_index',
               '-o', str(out), '--param', f'encoding={encoding}', *extra, *paths]
    proc = subprocess.run(command, cwd=ROOT / 'worker', capture_output=True,
                          env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=45)
    for i, data in enumerate(sources):
        assert (tmp_path / f'敏感文件{i}.txt').read_bytes() == data
    return proc, out


@pytest.mark.parametrize('encoding,codec', [('utf-8','utf-8-sig'), ('gb18030','gb18030'), ('utf-16','utf-16')])
def test_utf_and_chinese_index(tmp_path, encoding, codec):
    proc, out = run(tmp_path, ['甲\r\n乙'.encode(codec), b'', '丙\r\r'.encode(codec)], encoding,
                    ('--param','blank_line=true'))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    [output] = out.rglob('merged.txt')
    [index] = out.rglob('line-index.json')
    assert output.read_bytes() == '甲\n乙\n\n丙\n\n'.encode()
    assert json.loads(index.read_bytes()) == {'total_lines':5, 'sources':[
        {'input':1,'start_line':1,'end_line':2}, {'input':2,'start_line':None,'end_line':None},
        {'input':3,'start_line':4,'end_line':5}]}


@pytest.mark.parametrize('encoding,bad', [('utf-8',b'\xff'), ('utf-16','甲'.encode('utf-16le')), ('utf-8',b'a\0b')])
def test_reject_invalid_input_without_artifacts(tmp_path, encoding, bad):
    proc, out = run(tmp_path, [b'', bad], encoding)
    assert proc.returncode != 0
    assert not list(out.iterdir())


def test_empty_sources_and_unicode_separators(tmp_path):
    proc, out = run(tmp_path, [b'', '一\u2028二'.encode(), b'', b'last'])
    assert proc.returncode == 0
    assert next(out.rglob('merged.txt')).read_bytes() == '一\u2028二\nlast\n'.encode()
    index = json.loads(next(out.rglob('line-index.json')).read_bytes())
    assert index['total_lines'] == 2
    assert [(row['start_line'], row['end_line']) for row in index['sources']] == [(None,None),(1,1),(None,None),(2,2)]
