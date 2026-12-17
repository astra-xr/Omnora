"""End-to-end, bounded CSV header reading with no data-row disclosure."""

from contextlib import contextmanager
import csv
import json
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

from formabox import csv_header_preview as preview
from formabox import csv_join
from formabox.csv_append_rows import FILE_BYTES, MAX_CELLS, MAX_ROWS, read_csv
from formabox.protocol import InvalidRequest, PROTOCOL_VERSION


def table(path, rows, *, delimiter=',', encoding='utf-8'):
    with path.open('w', encoding=encoding, newline='') as stream:
        csv.writer(stream, delimiter=delimiter).writerows(rows)
    return path


def request(path, **kwargs):
    return {'path': str(path), **kwargs}


def cli(request):
    result = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'preview-csv-header'],
                            input=json.dumps(request, ensure_ascii=False).encode('utf-8'),
                            capture_output=True, timeout=15)
    assert not result.stderr
    return result.returncode, json.loads(result.stdout)


@pytest.mark.parametrize('extension,encoding,codec,delimiter,explicit', [
    ('.CSV', 'utf-8-sig', 'UTF-8', ',', None),
    ('.tsv', 'gb18030', 'GB18030', '\t', None),
    ('.csv', 'utf-8', 'utf-8', ';', '分号'),
    ('.tsv', 'utf-8', 'UTF-8', ',', '逗号'),
])
def test_cli_matches_execution_header_order_and_exact_quoting(tmp_path, extension, encoding, codec, delimiter, explicit):
    names = [' 原名 ', '标题"含引号"', '行\r\n间', '行\r之间', '下一\n行', f'含分隔{delimiter}符', '=字面名称']
    source = table(tmp_path / ('中文 样本' + extension), [names, ['仅正文'] * len(names)],
                   delimiter=delimiter, encoding=encoding)
    before = source.read_bytes(), source.stat().st_mtime_ns
    params = {'encoding': codec, 'protocol_version': PROTOCOL_VERSION}
    if explicit:
        params['delimiter'] = explicit
    status, reply = cli(request(source, **params))
    assert status == 0, reply
    assert reply['protocol_version'] == PROTOCOL_VERSION
    result = reply['result']
    assert set(result) == {'headers', 'revision', 'encoding', 'delimiter'}
    assert result['headers'] == names and result['encoding'] == codec.upper()
    assert result['delimiter'] == {',': '逗号', ';': '分号', '\t': '制表符'}[delimiter]
    assert re.fullmatch('[0-9a-f]{64}', result['revision'])
    actual, _, _, _ = read_csv(
        SimpleNamespace(check=lambda: None), source, 1,
        'gb18030' if encoding == 'gb18030' else 'utf-8-sig', delimiter,
        remaining_bytes=FILE_BYTES, remaining_rows=MAX_ROWS, remaining_cells=MAX_CELLS)
    assert list(actual) == names
    assert '仅正文' not in json.dumps(reply, ensure_ascii=False)
    assert str(source) not in json.dumps(reply, ensure_ascii=False)
    assert (source.read_bytes(), source.stat().st_mtime_ns) == before
    assert list(tmp_path.iterdir()) == [source]


def test_preview_never_decodes_or_returns_the_following_record(tmp_path):
    source = tmp_path / '仅表头.csv'
    data = b'\xef\xbb\xbffirst,"line\r\ninside",third\r\nSECRET-DATA-ROW\xff\x00\n'
    source.write_bytes(data)
    status, reply = cli(request(source))
    assert status == 0 and reply['result']['headers'] == ['first', 'line\r\ninside', 'third']
    assert 'SECRET-DATA-ROW' not in json.dumps(reply)
    assert source.read_bytes() == data and list(tmp_path.iterdir()) == [source]


def test_names_not_trimmed_or_case_or_unicode_folded(tmp_path):
    names = ['ID', 'id', '𝐀', 'A', ' é', 'e\u0301', '码' + '🙂' * 255]
    source = table(tmp_path / 'exact.csv', [names])
    result = preview.preview_header(request(source))
    assert result['headers'] == names


@pytest.mark.parametrize('data,headers', [
    (b'First,second', ['First', 'second']),
    (b'"First\r\nLine",second', ['First\r\nLine', 'second']),
    (b'A,B\rC,D', ['A', 'B']),
    (b'"A\rB",C\rE,F', ['A\rB', 'C']),
])
def test_no_newline_eof_or_cr_only_terminators_are_supported(tmp_path, data, headers):
    source = tmp_path / '样.csv'
    source.write_bytes(data)
    assert preview.preview_header(request(source))['headers'] == headers


def test_same_version_is_reusable_and_changed_path_encoding_and_delimiter_are_not(tmp_path):
    first = table(tmp_path / 'a.csv', [['id', 'name'], ['1', '张']])
    second = table(tmp_path / 'b.csv', [['id', 'name'], ['1', '张']])
    result = preview.preview_header(request(first))
    revision = result['revision']
    assert preview.preview_header(request(first, expectedRevision=revision)) == result
    assert preview.preview_header(request(first, delimiter='逗号', expectedRevision=revision)) == result
    for source, settings in [(second, {}), (first, {'encoding': 'GB18030'}), (first, {'delimiter': '分号'})]:
        with pytest.raises(ValueError, match='表头或文件已变化'):
            preview.preview_header(request(source, expectedRevision=revision, **settings))
    before = first.read_bytes()
    first.write_bytes(before.replace(b'id,name', b'id,Name', 1))
    status, reply = cli(request(first, expectedRevision=revision))
    assert status != 0 and '表头或文件已变化' in reply['error']


def test_revision_binds_header_bytes_even_if_stat_signature_is_unchanged(tmp_path, monkeypatch):
    source = tmp_path / '样.csv'
    source.write_bytes(b'first,second\nx,y\n')
    # Emulate a filesystem with an unchanged stat signature. The actual header
    # bytes still bind the token, and both iterations use stable local reads.
    monkeypatch.setattr(preview, 'file_stamp', lambda _info: (1, 7, 17, 15, 13))
    revision = preview.preview_header(request(source))['revision']
    source.write_bytes(b'First,second\nx,y\n')
    with pytest.raises(ValueError, match='表头或文件已变化'):
        preview.preview_header(request(source, expectedRevision=revision))


def test_mutation_during_read_invalidates_successful_parse(tmp_path, monkeypatch):
    source = table(tmp_path / '变了.csv', [['id', 'name'], ['1', 'a']])
    original = preview.read_stable_file

    @contextmanager
    def mutate_after_read(*args, **kw):
        with original(*args, **kw) as stable:
            yield stable
            source.write_bytes(b'updated,header\n')

    monkeypatch.setattr(preview, 'read_stable_file', mutate_after_read)
    with pytest.raises(ValueError, match='表头或文件已变化'):
        preview.preview_header(request(source))
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize('data,error', [
    (b'', '1–512'),
    (b',heading\n', '空名称'),
    (b'heading,  \n', '空名称'),
    (b'private-canary,private-canary\n', '重复表头'),
    (b'h,private-canary\0\n', '空字符'),
    (b'h,"unterminated-private-canary\n', '无法解析'),
    (b'h,private-canary\xff\n', '按所选编码'),
    (('a' * 257 + '\n').encode(), '256 字符'),
    ((','.join(f'h{i}' for i in range(513)) + '\n').encode(), '1–512'),
])
def test_invalid_headers_never_echo_names_path_or_data(tmp_path, data, error):
    source = tmp_path / 'path-private-canary.csv'
    source.write_bytes(data)
    with pytest.raises(ValueError, match=error) as failure:
        preview.preview_header(request(source))
    assert 'private-canary' not in str(failure.value) and str(tmp_path) not in str(failure.value)
    assert source.read_bytes() == data and list(tmp_path.iterdir()) == [source]


def test_bad_encoding_selection_explicitly_rejects_utf8_bom_for_gb18030(tmp_path):
    source = table(tmp_path / 'UTF.csv', [['实体', '值']], encoding='utf-8-sig')
    with pytest.raises(ValueError, match='UTF-8 BOM'):
        preview.preview_header(request(source, encoding='GB18030'))


def test_512_columns_and_256_codepoints_have_exact_limits(tmp_path):
    names = ['x' * 256] + [f'列{i}' for i in range(511)]
    source = table(tmp_path / '宽.csv', [names])
    assert preview.preview_header(request(source))['headers'] == names


def test_large_tail_does_not_expand_the_prefix_read(tmp_path, monkeypatch):
    source = tmp_path / '大正文.csv'
    source.write_bytes(b'id,sample\n' + b'1,DATA-SHOULD-NOT-APPEAR\n' * 15_000)
    read_calls = []
    original = preview.read_stable_file

    @contextmanager
    def count_read(*args, **kw):
        with original(*args, **kw) as (stream, size):
            def read(length):
                read_calls.append(length)
                return stream.read(length)
            yield SimpleNamespace(read=read, fileno=stream.fileno), size

    monkeypatch.setattr(preview, 'read_stable_file', count_read)
    assert preview.preview_header(request(source))['headers'] == ['id', 'sample']
    assert read_calls == [256 * 1024]


@pytest.mark.parametrize('newlines', ['', '\r\n'])
def test_long_first_record_is_not_accepted_as_a_partial_header(tmp_path, newlines):
    names = [f'列{i}' + newlines + ('中' * 240) for i in range(400)]
    source = table(tmp_path / '宽列.csv', [names])
    assert preview.MAX_HEADER_BYTES < source.stat().st_size < FILE_BYTES
    with pytest.raises(ValueError, match='256 KiB'):
        preview.preview_header(request(source))
    actual, *_ = read_csv(SimpleNamespace(check=lambda: None), source, 1, 'utf-8-sig', ',',
                          remaining_bytes=FILE_BYTES, remaining_rows=MAX_ROWS, remaining_cells=MAX_CELLS)
    assert list(actual) == names


def test_actual_file_size_cap_is_checked_before_preview_read(tmp_path):
    source = tmp_path / '超限.csv'
    with source.open('wb') as stream:
        stream.write(b'a,b\n')
        stream.truncate(FILE_BYTES + 1)
    with pytest.raises(ValueError, match='8 MiB'):
        preview.preview_header(request(source))


@pytest.mark.parametrize('remote', ['https://example.invalid/private.csv', 'file:///tmp/private.csv',
                                    '//example.invalid/share/private.csv', r'\\.\C:\device.csv',
                                    r'\\?\UNC\example.invalid\share\private.csv', 'relative.csv'])
def test_nonlocal_or_implicit_paths_are_refused_before_generic_access(monkeypatch, remote):
    def no_access(*_args, **_kwargs):
        pytest.fail('nonlocal or implicit path did not fail prior to filesystem check')

    monkeypatch.setattr(csv_join, 'checked_path', no_access)
    with pytest.raises(InvalidRequest, match='请选择本机'):
        preview.preview_header(request(remote))


@pytest.mark.parametrize('argument', [
    {'delimiter': '管道'}, {'encoding': 'ISO-8859-1'}, {'expectedRevision': 'bad'},
    {'expectedRevision': True}, {'requestOut': 'ignore.txt'},
])
def test_malformed_requests_reject_before_access(monkeypatch, argument):
    def no_access(*_args, **_kwargs):
        pytest.fail('bad request reached path validation')
    monkeypatch.setattr(preview, '_local_file', no_access)
    with pytest.raises(InvalidRequest):
        preview.preview_header(request('/something.csv', **argument))


def test_missing_symlink_directory_and_invalid_extension_do_not_echo_paths(tmp_path):
    real = table(tmp_path / 'private-real.csv', [['id']])
    directory = tmp_path / 'private-directory.csv'
    directory.mkdir()
    symlink = tmp_path / 'private-link.csv'
    try:
        symlink.symlink_to(real)
    except (OSError, NotImplementedError):
        symlink = None
    ordinary = tmp_path / 'private.txt'
    ordinary.write_text('name\n', encoding='utf-8')
    for source in [directory, ordinary, tmp_path / 'private-missing.tsv', *([symlink] if symlink else [])]:
        with pytest.raises(ValueError) as error:
            preview.preview_header(request(source))
        assert 'private' not in str(error.value) and str(tmp_path) not in str(error.value)


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='FIFO is a POSIX fixture')
def test_special_file_is_refused_before_open(tmp_path, monkeypatch):
    source = tmp_path / 'special.csv'
    os.mkfifo(source)

    def cannot_open(*_args, **_kwargs):
        pytest.fail('a special file must not be opened')

    monkeypatch.setattr(os, 'open', cannot_open)
    with pytest.raises(ValueError):
        preview.preview_header(request(source))
