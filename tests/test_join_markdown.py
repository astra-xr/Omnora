"""Registered Markdown join, its local transaction and genuine splitter output."""

from codecs import BOM_UTF8
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import csv_join, join_markdown as tool
from formabox.core import Cancelled, execute, register_tools
from formabox.flow_preview import preview_workflow
from formabox.protocol import InvalidRequest


ID = 'doc.join_markdown'


def quiet(*_args, **_kwargs):
    pass


def write(root, name, data):
    path = root / name
    path.write_bytes(data)
    return path


def request(root, paths, **params):
    return dict(tool=ID, inputs=list(map(str, paths)), output=str(root / 'out'), params=params)


def join(root, paths, **params):
    response = execute(request(root, paths, **params), quiet)
    [output] = map(Path, response['files'])
    assert output.name == 'joined.md' and set(output.parent.iterdir()) == {output}
    return output.read_bytes()


def cli(*args, status=0):
    process = subprocess.run([sys.executable, '-B', '-m', 'formabox', *map(str, args)],
                             capture_output=True, encoding='utf-8', timeout=30,
                             env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    assert process.returncode == status and not process.stderr, (process.stdout, process.stderr)
    return process.stdout


def test_screen_contract_is_multi_markdown_and_no_extra_engine():
    [spec] = [entry for entry in json.loads(cli('list', '--check-engines')) if entry['id'] == ID]
    assert (spec['minimum'], spec['maximum'], spec['engines'], spec['missing_engines']) == (2, 200, [], [])
    assert [(item['key'], item['kind'], item['default']) for item in spec['params']] == [
        ('reassemble', 'bool', 'false')]
    suffixes = ['markdown', 'md', 'mdown', 'mkd']
    assert spec['input_contract'] == dict(kind='file', strict=True, suffixes=suffixes)
    assert spec['flow_accepts'] == suffixes and spec['flow_produces'] == 'md'


def test_real_cli_follows_supplied_order_without_exposing_names_or_contents(tmp_path):
    names = ['私密-10.MARKDOWN', '私密-2.mdown', '私密-1.MKD', '私密-9.md']
    first = BOM_UTF8 + '首讲\n![示例](../插图.png)'.encode()
    middle = '第二讲\ufeff\r\n'.encode()
    sources = [first, BOM_UTF8 + middle, b'\n## B\r', BOM_UTF8 + b'### C']
    paths = [write(tmp_path, name, data) for name, data in zip(names, sources)]
    stamps = [path.stat().st_mtime_ns for path in paths]
    joined = cli('apply', ID, *(arg for path in paths for arg in ('-i', path)), '-o', tmp_path / 'out')
    assert all(word not in joined for word in ['私密', '首讲', '插图', '第二讲'])
    event = json.loads(joined.splitlines()[-1])
    assert event['event'] == 'result' and 'details' not in event
    [output] = map(Path, event['files'])
    assert output.read_bytes() == first + b'\n\n' + middle + b'\n## B\r\r### C'
    assert [path.read_bytes() for path in paths] == sources
    assert [path.stat().st_mtime_ns for path in paths] == stamps


@pytest.mark.parametrize('left,right,expected', [
    (b'', b'', b'\n\n'), (b'\r', b'\n', b'\r\r\n'), (b'\r\n', b'', b'\r\n\r\n'),
    (b'\n', b'\n', b'\n\n'), (b'', b'\r\n', b'\n\r\n'), (b'\r', b'\r', b'\r\r'),
    (b'\r\n\r\n', b'\n', b'\r\n\r\n\n'), (b'\n\r', b'\n', b'\n\r\n')])
def test_paragraph_join_preserves_existing_endings_and_final_eof(tmp_path, left, right, expected):
    sources = [write(tmp_path, 'a.md', b'A' + left), write(tmp_path, 'b.md', BOM_UTF8 + right + b'B')]
    assert join(tmp_path, sources) == b'A' + expected + b'B'


@pytest.mark.parametrize('raw,level,higher', [
    (BOM_UTF8 + '引言📒\r\n## 第一章\r~~~md\n## 示例\n~~~\r\n   ##\t第二章\n尾行'.encode(), 2, False),
    (b'\n##\r\n## X\n##\r', 2, False),
    (BOM_UTF8 + b'# A\r\n### deep\n##\tB\n# C\r### D', 3, True),
    (b'### A\r# B\n## C\n# D', 3, True),
    (b'## A\r# B', 2, True),
    (b'## A\n# Parent\r## B\n# C', 2, False),
    (b'### A\n~~~\n### hidden\n~~~\n### B\n~~~\n### open', 3, False),
])
def test_reassembles_real_split_and_ignores_unselected_files(tmp_path, raw, level, higher):
    original = write(tmp_path, '讲义.md', raw)
    split = dict(tool='doc.split_markdown', inputs=[str(original)], output=str(tmp_path / 'parts'),
                 params=dict(level=level, include_higher=higher, include_index=True))
    *sections, index = map(Path, execute(split, quiet)['files'])
    index.write_bytes(b'ignored index')
    write(index.parent, 'section-199.md', b'an unrelated file')
    assert join(tmp_path, sections, reassemble=True) == raw
    assert original.read_bytes() == b''.join(item.read_bytes() for item in sections) == raw
    if len(sections) > 2:
        # No source digest/part count is supplied. This is *not* proof of completeness.
        assert join(tmp_path, sections[:2], reassemble='true') == b''.join(p.read_bytes() for p in sections[:2])


@pytest.mark.parametrize('problem', ['out-of-order', 'gap', 'start', 'folder', 'name', 'json',
                                     'newline', 'bom', 'bad-heading', 'fence', 'extra-boundary'])
def test_reassembly_rejects_invalid_sequence_or_split_boundaries(tmp_path, problem):
    first, second, third = [write(tmp_path, f'section-{i:03d}.md', f'## {i}\r\n'.encode()) for i in range(1, 4)]
    paths = [first, second]
    if problem == 'out-of-order':
        paths.reverse()
    elif problem == 'gap':
        paths = [first, third]
    elif problem == 'start':
        paths = [second, third]
    elif problem == 'folder':
        other = tmp_path / 'other'
        other.mkdir()
        paths[1] = write(other, second.name, second.read_bytes())
    elif problem in {'name', 'json'}:
        paths[1] = write(tmp_path, 'section-2.md' if problem == 'name' else 'section-index.json', b'## 2')
    elif problem == 'newline':
        first.write_bytes(b'## 1')
    elif problem == 'bom':
        second.write_bytes(BOM_UTF8 + b'## 2')
    elif problem == 'bad-heading':
        second.write_bytes(b'    ## 2')
    elif problem == 'fence':
        first.write_bytes(b'## 1\n~~~\n')
    else:
        first.write_bytes(b'## 1\n## Extra\n')
    with pytest.raises(ValueError):
        join(tmp_path, paths, reassemble=True)
    assert not list((tmp_path / 'out').iterdir())


@pytest.mark.parametrize('data,reason', [(b'', '没有正文'), (BOM_UTF8, '没有正文'), (b'\xff\xfe', 'UTF-8'),
                                         (b'word\x00', '控制字符'), (BOM_UTF8 + b'%PDF-1.7', '纯文本')])
def test_bad_notes_do_not_leave_output_or_echo_private_names(tmp_path, data, reason):
    a = write(tmp_path, '私密第一.md', b'first')
    b = write(tmp_path, '私密第二.md', data)
    reply = cli('apply', ID, '-i', a, '-i', b, '-o', tmp_path / 'out', status=1)
    assert reason in reply and '私密' not in reply and '第 2 份' in reply
    assert not list((tmp_path / 'out').iterdir())


def test_regular_distinct_markdown_only_and_strict_request_limits(tmp_path):
    first, second = [write(tmp_path, f'{i}.md', b'## A\n') for i in (1, 2)]
    directory = tmp_path / 'folder.md'
    directory.mkdir()
    wrong = write(tmp_path, 'text.txt', b'## B\n')
    for paths, reason in [([first], '数量'), ([first] * 201, '数量'), ([first, first], '重复'),
                          ([first, wrong], 'Markdown'), ([directory, second], '普通文件')]:
        with pytest.raises(ValueError, match=reason):
            join(tmp_path, paths)
    for params in ({'reassemble': 1}, {'reassemble': 'maybe'}, {'overwrite': True}):
        with pytest.raises(ValueError):
            join(tmp_path, [first, second], **params)
    with second.open('wb') as output:
        output.truncate(tool.MAX_BYTES)
    with pytest.raises(ValueError, match='16 MiB'):
        join(tmp_path, [first, second])
    if os.name == 'posix':
        hard = tmp_path / 'dup.md'
        os.link(first, hard)
        with pytest.raises(ValueError, match='重复'):
            join(tmp_path, [first, hard])
        alias = tmp_path / 'private-link.md'
        alias.symlink_to(first)
        reply = cli('apply', ID, '-i', first, '-i', alias, '-o', tmp_path / 'out', status=1)
        assert '链接' in reply and 'private-link' not in reply
    assert not list((tmp_path / 'out').iterdir())


def test_two_hundred_numbered_sections_and_existing_transaction_are_safe(tmp_path):
    paths = [write(tmp_path, f'section-{i:03d}.md', b'## H\n') for i in range(1, 201)]
    job = dict(request(tmp_path, paths, reassemble=True), output_commit_id='1' * 32)
    [output] = map(Path, execute(job, quiet)['files'])
    assert output.read_bytes() == b'## H\n' * 200
    output.write_bytes(b'protected')
    with pytest.raises(FileExistsError):
        execute(job, quiet)
    assert output.read_bytes() == b'protected'


@pytest.mark.parametrize('remote', ['https://example.invalid/a.md', '//example.invalid/unc/file.md',
                                    r'\\server\share\a.md', r'\\?\UNC\server\share\a.md'])
def test_local_validation_precedes_io_in_preview_and_execution(tmp_path, remote, monkeypatch):
    register_tools()
    checked = csv_join.checked_path

    def guard(path, **kwargs):
        assert path != remote
        return checked(path, **kwargs)

    monkeypatch.setattr(csv_join, 'checked_path', guard)
    sources = [write(tmp_path, f'{i}.md', b'## A\n') for i in (1, 2)]
    job = request(tmp_path, sources)
    with pytest.raises(InvalidRequest, match='不支持网址'):
        execute(dict(job, output=remote), quiet)
    job['inputs'][1] = remote
    with pytest.raises(InvalidRequest, match='不支持网址'):
        execute(job, quiet)
    node = {'id': 'merge', 'tool': ID, 'kind': 'tool', 'from': ['input'], 'mode': 'batch'}
    with pytest.raises(InvalidRequest, match='不支持网址'):
        preview_workflow(dict(inputs=job['inputs'], workflow=dict(version=1, nodes=[node])), {})
    assert not (tmp_path / 'out').exists()


@pytest.mark.parametrize('failure', ['cancel', 'same-size-edit', 'replace', 'delete'])
def test_transaction_checks_sources_after_output_write(tmp_path, failure):
    first, second = [write(tmp_path, f'{i}.md', b'## A\n') for i in (1, 2)]
    flag = tmp_path / 'cancel'

    def change(_event, *, current, total, message):
        if current == 3:
            assert len(list((tmp_path / 'out').glob('.formabox-*/joined.md'))) == 1
            if failure == 'cancel':
                flag.touch()
            elif failure == 'same-size-edit':
                original = first.stat()
                first.write_bytes(b'## B\n')
                os.utime(first, ns=(original.st_atime_ns, original.st_mtime_ns))
            elif failure == 'replace':
                write(tmp_path, 'other.md', b'## A\n').replace(first)
            else:
                first.unlink()

    with pytest.raises(Cancelled if failure == 'cancel' else ValueError):
        execute(dict(request(tmp_path, [first, second]), cancel=str(flag)), change)
    assert not list((tmp_path / 'out').iterdir())


def test_batch_workflow_filters_the_index_and_round_trips_real_sections(tmp_path):
    register_tools()
    raw = BOM_UTF8 + '前言\r\n## 理论\r## 实验\n\n'.encode()
    source = write(tmp_path, '课程.md', raw)
    graph = dict(version=1, nodes=[
        {'id': 'split', 'kind': 'tool', 'tool': 'doc.split_markdown', 'from': ['input'],
         'params': {'include_index': True}},
        {'id': 'notes', 'kind': 'filter', 'from': ['split'], 'extensions': ['md']},
        {'id': 'merge', 'kind': 'tool', 'tool': ID, 'mode': 'batch', 'from': ['notes'],
         'params': {'reassemble': True}},
    ])
    job = dict(inputs=[str(source)], workflow=graph, output=str(tmp_path / 'out'))
    preview = preview_workflow(job, {})
    assert preview['nodes'][-1]['formats'] == ['md']
    assert not any(issue['blocking'] for node in preview['nodes'] for issue in node['issues'])
    [output] = map(Path, execute(job, quiet)['files'])
    assert source.read_bytes() == output.read_bytes() == raw
