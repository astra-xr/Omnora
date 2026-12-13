"""Local CLI and chunk-boundary regressions for TXT line selection."""

import codecs
import json
from pathlib import Path
import subprocess
import sys

import pytest


def request(tmp, data, ranges, encoding='utf-8'):
    source = tmp / '私有文档.TXT'
    source.write_bytes(data)
    return dict(tool='text.extract_lines', inputs=[str(source)], output=str(tmp / 'out'),
                params=dict(ranges=ranges, encoding=encoding))


def cli(req):
    command = [sys.executable, '-B', '-m', 'formabox', 'apply', req['tool'],
               '-i', req['inputs'][0], '-o', req['output']]
    for name, value in req['params'].items():
        command.extend(['--param', f'{name}={value}'])
    completed = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=20)
    final = json.loads(completed.stdout.splitlines()[-1])
    return completed.returncode, final


def assert_no_output(req):
    assert not list(Path(req['output']).glob('*'))


@pytest.mark.parametrize(('encoding', 'codec'), [
    ('utf-8', 'utf-8-sig'), ('gb18030', 'gb18030'), ('utf-16', 'utf-16'), ('utf-16', 'utf-16-be'),
])
def test_real_cli_preserves_selected_bytes_in_order(tmp_path, encoding, codec):
    source = '甲\r\n要留乙\r要留𠀀\n要留丁\r\n删戊\r末行'
    raw = source.encode(codec)
    if codec == 'utf-16-be':
        raw = codecs.BOM_UTF16_BE + raw
    req = request(tmp_path, raw, '６，３-４；２—３,2', encoding)
    status, final = cli(req)
    assert status == 0, final
    assert final['event'] == 'result' and len(final['files']) == 1
    target = Path(final['files'][0])
    assert target.name == 'extracted-lines.txt'
    assert target.read_bytes() == '要留乙\r要留𠀀\n要留丁\r\n末行'.encode('utf-8-sig')
    assert Path(req['inputs'][0]).read_bytes() == raw


@pytest.mark.parametrize(('data', 'range_', 'encoding', 'reason'), [
    (b'a\r\n', '1-2', 'utf-8', '实际 1 行'),
    (b'', '1', 'utf-8', '实际 0 行'),
    (codecs.BOM_UTF8, '1', 'utf-8', '实际 0 行'),
    (b'ok\nprivate\xff', '1', 'utf-8', '不是所选编码'),
    (b'ok\nprivate\0', '1', 'utf-8', 'NUL'),
    ('私有'.encode('utf-16le'), '1', 'utf-16', '需有 BOM'),
    ('私有'.encode('utf-8-sig'), '1', 'gb18030', '含 UTF-8 BOM'),
])
def test_cli_invalid_source_or_range_never_publishes_partial_result(tmp_path, data, range_, encoding, reason):
    req = request(tmp_path, data, range_, encoding)
    status, final = cli(req)
    assert status != 0 and final['event'] == 'error' and reason in final['message']
    assert 'private' not in final['message'] and '私有' not in final['message']
    assert_no_output(req)


@pytest.mark.parametrize('bad', ['', '0', '10-2', '1,,2', '1-', '-2', '1.5', '1000001',
                                ','.join(['1'] * 201)])
def test_ranges_are_strict_and_bounded(bad):
    from formabox.text_extract_lines import parse_ranges

    with pytest.raises(ValueError):
        parse_ranges(bad)


@pytest.mark.parametrize('chunk_size', [1, 2, 3, 5, 8, 11])
def test_crlf_character_and_bom_can_cross_every_chunk(tmp_path, monkeypatch, chunk_size):
    from formabox import text_extract_lines as extract
    from formabox.core import execute

    monkeypatch.setattr(extract, 'CHUNK_BYTES', chunk_size)
    source = '一\r\n\r\n三𠀀\u2028不是换行\r第四\n终\r'
    req = request(tmp_path, source.encode('utf-8-sig'), '2,3,5')
    [path] = execute(req, lambda *args, **kwargs: None)['files']
    assert Path(path).read_bytes() == '\r\n三𠀀\u2028不是换行\r终\r'.encode('utf-8-sig')


def test_oversized_line_work_is_streamed_and_cancel_leaves_no_result(tmp_path):
    from formabox.core import Cancelled, execute

    size = 2 * 1024**2
    req = request(tmp_path, b'a' * size + b'\r\nlast', '1')
    marker = tmp_path / 'cancel'
    checks = []

    def cancel_mid_read(_, **fields):
        now = fields['current']
        checks.append(now)
        if 0 < now < size:
            marker.touch()

    with pytest.raises(Cancelled):
        execute(dict(req, cancel=str(marker)), cancel_mid_read)
    assert len(checks) == 2 and 0 < checks[-1] < size
    assert_no_output(req)

    [path] = execute(req, lambda *args, **kwargs: None)['files']
    assert Path(path).read_bytes() == codecs.BOM_UTF8 + b'a' * size + b'\r\n'


def test_size_line_and_output_caps_leave_no_result(tmp_path, monkeypatch):
    from formabox import text_extract_lines as extract
    from formabox.core import execute

    req = request(tmp_path, b'aa\nbb\ncc\n', '1')
    for key, bound, message in [('MAX_BYTES', 6, '16 MiB'), ('MAX_LINES', 2, '100 万行'),
                                ('MAX_OUTPUT', 5, '32 MiB')]:
        with monkeypatch.context() as patch:
            patch.setattr(extract, key, bound)
            with pytest.raises(ValueError, match=message):
                execute(req, lambda *args, **kwargs: None)
        assert_no_output(req)
