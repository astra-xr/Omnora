"""Production worker and CLI checks for byte-preserving text line endings."""

import codecs
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from formabox import csv_join, text_normalize_newlines as tool
from formabox.core import Cancelled, Context, TOOLS, execute, register_tools
from formabox.flow_preview import accepted_formats, output_format, preview_workflow
from formabox.protocol import InvalidRequest


ID = 'text.normalize_newlines'
FORMATS = {'txt', 'text', 'log', 'md', 'markdown', 'mdown', 'mkd'}
PROFILES = (
    ('自动', 'utf-8', b''),
    ('UTF-8', 'utf-8', codecs.BOM_UTF8),
    ('自动', 'utf-16-le', codecs.BOM_UTF16_LE),
    ('UTF-16 BOM', 'utf-16-be', codecs.BOM_UTF16_BE),
    ('GB18030', 'gb18030', b''),
)
BREAK = re.compile(r'\r\n|\n|\r')


def quiet(*_args, **_fields):
    pass


def request(tmp, file, **params):
    return dict(tool=ID, inputs=[str(file)], output=str(tmp / 'out'), params=params)


def _reference(text, ending, policy):
    pieces = list(BREAK.finditer(text))
    before = {key: sum(each[0] == marker for each in pieces)
              for key, marker in [('crlf', '\r\n'), ('lf', '\n'), ('cr', '\r')]}
    target = '\n' if ending == 'LF' else '\r\n'
    rendered = BREAK.sub(target, text)
    final = 'unchanged'
    if rendered.endswith(target) and policy == '去掉最后一个':
        rendered = rendered[:-len(target)]
        final = 'removed'
    if rendered and not rendered.endswith(target) and policy == '缺少时补齐':
        rendered += target
        final = 'added'
    return rendered, before, rendered.count(target), final


def _read(result):
    [output] = map(Path, result['files'])
    return output, result['details'][0]['newline_normalization']


def test_catalog_formats_are_a_strict_subset_of_viewer_text_formats():
    register_tools()
    spec = TOOLS[ID][0]
    assert (spec['minimum'], spec['maximum'], spec['engines']) == (1, 1, [])
    assert {p['key']: p['default'] for p in spec['params']} == {
        'encoding': '自动', 'ending': 'LF', 'final_break': '保留',
    }
    assert accepted_formats(ID) == FORMATS
    assert output_format(ID, {}) is None  # Exact suffix inferred from each known input.
    groups = json.loads(Path(tool.__file__).with_name('viewer_formats.json').read_text(encoding='utf-8')).values()
    assert set(tool.EXTENSIONS) <= {suffix for group in groups if group['kind'] == 'text' for suffix in group['extensions']}


@pytest.mark.parametrize('extension', sorted(FORMATS))
def test_allowed_suffixes_and_output_contents(tmp_path, extension):
    source = tmp_path / ('课程.v1.' + extension.upper())
    raw = '课程\r\n\t笔记\r e\u0301　\n'.encode()
    source.write_bytes(raw)
    before = source.stat().st_mtime_ns
    product, stats = _read(execute(request(tmp_path, source), quiet))
    assert product.name == 'normalized-newlines.' + extension.upper()
    assert product.read_bytes() == '课程\n\t笔记\n e\u0301　\n'.encode()
    assert stats == dict(encoding='utf-8', bom=False, before=dict(crlf=1, lf=1, cr=1),
                         after=dict(ending='LF', count=3), final_change='unchanged')
    assert source.read_bytes() == raw and source.stat().st_mtime_ns == before


@pytest.mark.parametrize('select,codec,bom', PROFILES)
@pytest.mark.parametrize('size', [1, 2, 3, 7, 64])
def test_exact_unicode_and_bytes_across_read_boundaries(tmp_path, monkeypatch, select, codec, bom, size):
    monkeypatch.setattr(tool, 'BLOCK_SIZE', size)
    # The adjacent UTF-16 units contain raw CR/LF-looking byte sequences at
    # unaligned positions. NEL, VT, FF and Unicode separators stay literal.
    body = '  中文😀\t\u0d41\u0100\u0a42\u0200\r\n\r\t\u0085\v\f\u2028\u2029 \n\r\n\n'
    source = tmp_path / '中文.MDOWN'
    source.write_bytes(bom + body.encode(codec))
    stamp = source.stat().st_mtime_ns
    for ending, policy in (('LF', '保留'), ('CRLF', '去掉最后一个')):
        output, stats = _read(execute(request(tmp_path, source, encoding=select, ending=ending, final_break=policy), quiet))
        expected, before, count, final = _reference(body, ending, policy)
        assert output.read_bytes() == bom + expected.encode(codec)
        assert stats == dict(encoding=codec, bom=bool(bom), before=before,
                             after=dict(ending=ending, count=count), final_change=final)
        assert source.read_bytes() == bom + body.encode(codec) and source.stat().st_mtime_ns == stamp


@pytest.mark.parametrize('raw,policy,expected,change', [
    (b'', '缺少时补齐', b'', 'unchanged'),
    (codecs.BOM_UTF8, '缺少时补齐', codecs.BOM_UTF8, 'unchanged'),
    (codecs.BOM_UTF16_BE, '缺少时补齐', codecs.BOM_UTF16_BE, 'unchanged'),
    (b'  \t', '缺少时补齐', b'  \t\r\n', 'added'),
    (b'a\r', '缺少时补齐', b'a\r\n', 'unchanged'),
    (b'a\r\r\n', '去掉最后一个', b'a\r\n', 'removed'),
    (b'\r\n', '去掉最后一个', b'', 'removed'),
    (b'a\n  ', '去掉最后一个', b'a\r\n  ', 'unchanged'),
    (b'\r\r\n\n', '保留', b'\r\n\r\n\r\n', 'unchanged'),
])
def test_final_policy_never_strips_other_chars_or_all_blank_lines(tmp_path, raw, policy, expected, change):
    source = tmp_path / 'literal.txt'
    source.write_bytes(raw)
    output, stats = _read(execute(request(tmp_path, source, ending='CRLF', final_break=policy), quiet))
    assert output.read_bytes() == expected
    assert stats['final_change'] == change and source.read_bytes() == raw


def test_real_cli_writes_one_byte_exact_artifact_and_no_file_names_in_counts(tmp_path):
    source = tmp_path / '📁 标识仅留在原件.TXT'
    body = '甲\r\n乙\r末行😀'
    source.write_bytes(body.encode('gb18030'))
    cmd = [sys.executable, '-B', '-m', 'formabox', 'apply', ID, '-i', str(source), '-o', str(tmp_path / 'out'),
           '--param', 'encoding=GB18030', '--param', 'final_break=缺少时补齐']
    worker = subprocess.run(cmd, capture_output=True, encoding='utf-8', timeout=20,
                            env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    assert worker.returncode == 0 and not worker.stderr, worker.stdout
    result = json.loads(worker.stdout.splitlines()[-1])
    output, stats = _read(result)
    assert output.read_bytes() == '甲\n乙\n末行😀\n'.encode('gb18030')
    assert stats == dict(encoding='gb18030', bom=False, before=dict(crlf=1, lf=0, cr=1),
                         after=dict(ending='LF', count=3), final_change='added')
    assert source.name not in json.dumps(stats, ensure_ascii=False)
    assert set(output.parent.iterdir()) == {output} and source.read_bytes() == body.encode('gb18030')


@pytest.mark.parametrize('raw,encoding,message', [
    (b'\xff\xfe\x00\x00\x41\x00\x00\x00', '自动', 'UTF-32'),
    (b'A\x00', 'UTF-16 BOM', '字节序标记'),
    (b'A\x00', '自动', '控制字符'),
    (codecs.BOM_UTF16_BE + b'\x00\x41\x00', '自动', '编码不符'),
    (codecs.BOM_UTF8 + b'A\n', 'GB18030', 'BOM 不匹配'),
    ('中文'.encode('gb18030'), '自动', '选择该编码'),
    (b'hello\r\n\x00bad', 'UTF-8', '控制字符'),
    (b'%PDF-1.7\r\nASCII PDF', '自动', '不是可处理的纯文本'),
    (b'%!PS-Adobe-3.0\n', '自动', '不是可处理的纯文本'),
    (b'\x89PNG\r\n\x1a\n', 'GB18030', '不是可处理的纯文本'),
    (b'PK\x05\x06', '自动', '不是可处理的纯文本'),
])
def test_refuses_invalid_codec_and_binary_without_leaving_output(tmp_path, raw, encoding, message):
    source = tmp_path / 'seems.txt'
    source.write_bytes(raw)
    with pytest.raises(ValueError, match=message):
        execute(request(tmp_path, source, encoding=encoding), quiet)
    assert source.read_bytes() == raw
    assert not list((tmp_path / 'out').iterdir())


@pytest.mark.parametrize('suffix', ['csv', 'tsv', 'py', 'srt', 'json', 'docx', 'unknown'])
def test_no_implicit_semantic_transform_of_other_formats(tmp_path, suffix):
    source = tmp_path / f'source.{suffix}'
    source.write_bytes(b'this file might be valid text, but is outside scope\r\n')
    with pytest.raises(ValueError, match='Markdown'):
        execute(request(tmp_path, source), quiet)
    assert not list((tmp_path / 'out').iterdir())


def test_limits_and_regular_file_guard(tmp_path, monkeypatch):
    large = tmp_path / 'large.log'
    with large.open('wb') as stream:
        stream.truncate(tool.MAX_BYTES + 1)
    with pytest.raises(ValueError, match='16 MiB'):
        execute(request(tmp_path, large), quiet)
    normal = tmp_path / 'small.md'
    normal.write_bytes(b'\n\n\n\n')
    monkeypatch.setattr(tool, 'MAX_OUTPUT', 7)
    with pytest.raises(ValueError, match='输出大小上限'):
        execute(request(tmp_path, normal, ending='CRLF'), quiet)
    if os.name == 'posix':
        linked = tmp_path / 'alias.md'
        linked.symlink_to(normal)
        with pytest.raises(ValueError, match='重解析点|链接'):
            execute(request(tmp_path, linked), quiet)
        queue = tmp_path / 'device.md'
        os.mkfifo(queue)
        with pytest.raises(ValueError, match='普通文件'):
            execute(request(tmp_path, queue), quiet)
    directory = tmp_path / 'not-a-file.txt'
    directory.mkdir()
    with pytest.raises(ValueError, match='普通文件'):
        execute(request(tmp_path, directory), quiet)
    assert not list((tmp_path / 'out').iterdir())


def test_stable_snapshot_change_rejects_the_transaction(tmp_path):
    source = tmp_path / 'mutates.txt'
    old = b'private\r\n'
    source.write_bytes(old)

    def change(_event, **data):
        if data['current'] == 1:
            date = source.stat()
            if os.name == 'posix':
                # A same-size/same-mtime replacement still has a different inode.
                replacement = source.with_suffix('.other')
                replacement.write_bytes(b'altered\r\n')
                os.utime(replacement, ns=(date.st_atime_ns, date.st_mtime_ns))
                replacement.replace(source)
            else:
                # Windows may forbid moving a file while its read handle is open.
                source.write_bytes(b'altered\r\n')
                os.utime(source, ns=(date.st_atime_ns, date.st_mtime_ns - 2_000_000_000))

    with pytest.raises(ValueError, match='读取期间发生变化'):
        execute(request(tmp_path, source), change)
    assert source.read_bytes() == b'altered\r\n'
    assert not list((tmp_path / 'out').iterdir())


def test_inflight_cancellation_discards_partial_copy(tmp_path, monkeypatch):
    source = tmp_path / 'buffer.log'
    raw = b'body\n' * (tool.BLOCK_SIZE // 2)
    source.write_bytes(raw)
    cancellation = tmp_path / '.cancel'
    base_check = Context.check

    def cancel_after_block(context):
        partial = list(context.root.glob('normalized-newlines*'))
        if partial and partial[0].stat().st_size >= tool.BLOCK_SIZE:
            cancellation.touch()
        base_check(context)

    monkeypatch.setattr(Context, 'check', cancel_after_block)
    with pytest.raises(Cancelled, match='任务已取消'):
        execute(dict(request(tmp_path, source), cancel=str(cancellation)), quiet)
    assert cancellation.exists() and source.read_bytes() == raw
    assert not list((tmp_path / 'out').iterdir())


@pytest.mark.parametrize('path', ['https://example.invalid/content.txt', '//example.invalid/share/user.md',
                                  r'\\example.invalid\share\user.md', r'\\?\UNC\example.invalid\share\user.md'])
def test_no_filesystem_validation_of_rejected_remote_inputs(tmp_path, monkeypatch, path):
    register_tools()

    def never(*_args, **_fields):
        pytest.fail('nonlocal syntax must not reach the ordinary filesystem checker')

    monkeypatch.setattr(csv_join, 'checked_path', never)
    with pytest.raises(InvalidRequest, match='不支持网址、设备或网络共享'):
        execute(request(tmp_path, path), quiet)
    graph = dict(version=1, nodes=[{'id': 'fix', 'from': ['input'], 'kind': 'tool', 'tool': ID}])
    with pytest.raises(InvalidRequest, match='不支持网址、设备或网络共享'):
        preview_workflow(dict(workflow=graph, inputs=[path]), {})
    assert not (tmp_path / 'out').exists()


def test_workflow_preserves_type_for_filter_and_downstream_output(tmp_path):
    first, second = tmp_path / '课件.MD', tmp_path / '笔记.TXT'
    first.write_bytes('# 课件\r\n正文\r'.encode())
    second.write_bytes('笔记\r\n\t正文\r'.encode())
    graph = dict(version=1, nodes=[
        {'id': 'fix', 'from': ['input'], 'kind': 'tool', 'tool': ID},
        {'id': 'text', 'from': ['fix'], 'kind': 'filter', 'extensions': ['txt']},
        {'id': 'lines', 'from': ['text'], 'kind': 'tool', 'tool': 'text.number_lines'},
    ])
    register_tools()
    req = dict(workflow=graph, inputs=list(map(str, (first, second))), output=str(tmp_path / 'out'))
    before = [file.read_bytes() for file in (first, second)]
    preview = preview_workflow(req, {})
    assert len(preview['nodes']) == 3 and preview['nodes'][0]['formats'] == ['md', 'txt']
    assert preview['nodes'][1]['matched'] == 1
    assert not any(issue['blocking'] for node in preview['nodes'] for issue in node['issues'])
    result = execute(req, quiet)
    output, = map(Path, result['files'])
    assert output.read_bytes() == codecs.BOM_UTF8 + '1\t笔记\n2\t\t正文\n'.encode()
    assert [file.read_bytes() for file in (first, second)] == before
