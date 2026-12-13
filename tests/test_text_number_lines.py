import codecs
import json
import subprocess
import sys
from pathlib import Path

import pytest

from formabox.core import Cancelled, execute


def cli(tmp_path, raw, **params):
    path = tmp_path / '原文本.txt'
    path.write_bytes(raw)
    out = tmp_path / '结果'
    cmd = [sys.executable, '-m', 'formabox', 'run', '--request', '-']
    request = dict(tool='text.number_lines', inputs=[str(path)], output=str(out), params=params)
    run = subprocess.run(cmd, input=json.dumps(request), encoding='utf-8', capture_output=True, timeout=20)
    assert path.read_bytes() == raw
    return run, list(out.rglob('*.txt'))


def test_actual_cli_physical_line_endings_and_positions(tmp_path):
    run, files = cli(tmp_path, codecs.BOM_UTF8 + '甲\r\n  \n\r乙\u2028丙'.encode(),
                     start=9, pad=3, separator='冒号', blank=False)
    assert run.returncode == 0, run.stdout + run.stderr
    [p] = files
    assert p.read_bytes() == codecs.BOM_UTF8 + '009: 甲\r\n  \n\r012: 乙\u2028丙'.encode()


@pytest.mark.parametrize('codec,raw', [
    ('gb18030', '第一行\r尾'.encode('gb18030')),
    ('utf-16', '第一行\r尾'.encode('utf-16')),
])
def test_encoding_and_tab(tmp_path, codec, raw):
    run, files = cli(tmp_path, raw, encoding=codec)
    assert run.returncode == 0, run.stdout + run.stderr
    [p] = files
    assert p.read_bytes() == codecs.BOM_UTF8 + '1\t第一行\r2\t尾'.encode()


@pytest.mark.parametrize('bad',[b'', b'x\0y', b'\xff'])
def test_refuse_bad_sources(tmp_path, bad):
    run, files = cli(tmp_path, bad)
    assert run.returncode != 0
    assert not files
    assert not any((tmp_path / '结果').iterdir())


def test_no_published_copy_when_cancelled(tmp_path):
    source = tmp_path / 'input.txt'
    source.write_text('a\n' * 1000, encoding='utf-8')
    target = tmp_path / 'out'
    mark = tmp_path / 'cancel'
    def stop(event, **fields):
        mark.touch()
    with pytest.raises(Cancelled):
        execute(dict(tool='text.number_lines', inputs=[str(source)], output=str(target), cancel=str(mark)), stop)
    assert not list(target.iterdir())
