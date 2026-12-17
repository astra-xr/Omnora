"""Check the registered Markdown splitter through the CLI and the worker transaction."""

from codecs import BOM_UTF8
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import csv_join, split_markdown as tool
from formabox.core import Cancelled, execute, register_tools
from formabox.flow_preview import accepted_formats, output_format, preview_workflow
from formabox.protocol import InvalidRequest


ID = 'doc.split_markdown'


def quiet(*_args, **_kwargs):
    pass


def request(source, **params):
    return dict(tool=ID, inputs=[str(source)], output=str(source.parent / 'out'), params=params)


def split(source, **params):
    return list(map(Path, execute(request(source, **params), quiet)['files']))


def cli(*args):
    process = subprocess.run([sys.executable, '-B', '-m', 'formabox', *map(str, args)],
                             capture_output=True, encoding='utf-8', timeout=30,
                             env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    assert not process.stderr and process.returncode == 0, (process.stderr, process.stdout)
    return process.stdout


def test_runtime_contract_is_one_markdown_and_no_external_engine():
    [spec] = [item for item in json.loads(cli('list', '--check-engines')) if item['id'] == ID]
    assert (spec['minimum'], spec['maximum'], spec['engines'], spec['missing_engines']) == (1, 1, [], [])
    assert {p['key']: p['default'] for p in spec['params']} == {
        'level': '2', 'include_higher': 'false', 'include_index': 'false'}
    assert spec['params'][0]['choices'] == list('123456')
    extensions = json.loads(Path(tool.__file__).with_name('viewer_formats.json').read_text('utf-8'))['markdown']
    expected = sorted(s[1:] for s in extensions['extensions'])
    assert spec['input_contract'] == dict(kind='file', strict=True, suffixes=expected)
    assert spec['flow_accepts'] == sorted(accepted_formats(ID)) == expected
    assert spec['flow_produces'] == output_format(ID, {}) == 'md'
    assert output_format(ID, {'include_index': True}) is None


def test_real_cli_keeps_preamble_mixed_endings_and_links_without_exposing_titles(tmp_path):
    source = tmp_path / '私密讲义📎.MARKDOWN'
    sections = [BOM_UTF8 + '前言\r\n# 总论\r'.encode(),
                '## ../../私密标题:CON?#\n![示意图](../图.png)\r\n~~~md\n## 假标题\r~~~\n'.encode(),
                '## ../../私密标题:CON?#\r[相对链接](#词条)\r末行无换行😀'.encode()]
    raw = b''.join(sections)
    source.write_bytes(raw)
    modified = source.stat().st_mtime_ns
    reply = cli('apply', ID, '-i', source, '-o', tmp_path / 'out', '--param', 'include_index=true')
    assert all(word not in reply for word in ['私密', '总论', '相对链接', '假标题'])
    result = json.loads(reply.splitlines()[-1])
    assert result['event'] == 'result' and 'details' not in result
    *documents, index = map(Path, result['files'])
    assert set(index.parent.iterdir()) == {*documents, index} and index.name == 'section-index.json'
    assert [p.name for p in documents] == ['section-001.md', 'section-002.md', 'section-003.md']
    assert [p.read_bytes() for p in documents] == sections
    assert json.loads(index.read_text('utf-8')) == {'sections': [
        dict(part=1, level=0, start_line=1, end_line=2),
        dict(part=2, level=2, start_line=3, end_line=7),
        dict(part=3, level=2, start_line=8, end_line=10)]}
    assert source.read_bytes() == raw and source.stat().st_mtime_ns == modified


@pytest.mark.parametrize('suffix', ['md', 'MARKDOWN', 'MdOwn', 'mkd'])
@pytest.mark.parametrize('marker', [b'', BOM_UTF8])
def test_first_heading_has_no_phantom_preamble_or_trailing_line(tmp_path, suffix, marker):
    source = tmp_path / ('讲义.' + suffix)
    sections = [marker + b'##\r\n### nested\n\n', b'   ##\t\tB ###\r', b'## C\r\n']
    source.write_bytes(b''.join(sections))
    docs = split(source)
    assert [p.read_bytes() for p in docs] == sections
    assert set(docs[0].parent.iterdir()) == set(docs)
    [*_, index] = split(source, include_index=True)
    assert json.loads(index.read_text('utf-8'))['sections'][-1] == dict(part=3, level=2, start_line=5, end_line=5)


def test_only_valid_atx_lines_outside_matching_fences_split(tmp_path):
    source = tmp_path / 'test.md'
    sections = [
        '## 首节\n   ````python\n## 例子\n```\n## 短围栏\n~~~~\n## 不同字符\n'
        '```` trailing\n## 尾部不是空白\n    ````\n## 缩进过多\n  ````` \t\n',
        '## 二\n~~~ `info`\n## 保留\n~~~\n    ## 缩进\n\t## 制表符缩进\n##无空格\n'
        '##\u00a0非 ASCII 空格\n\\## 转义\n> ## 引用\n####### 七级\n下划线\n===\n'
        '\u0085## 不分行\v## 不分行\f## 不分行\u2028## 不分行\u2029## 不分行\n'
        '```md`invalid\n',
        '## 三\r~~~\r## 未闭合，保留至结尾']
    source.write_bytes(''.join(sections).encode())
    assert [p.read_bytes() for p in split(source)] == [part.encode() for part in sections]


@pytest.mark.parametrize('level', range(1, 7))
def test_level_exact_or_including_higher_titles(tmp_path, level):
    source = tmp_path / 'notes.md'
    lines = [b'#' * depth + b' heading\n' for depth in range(1, 7)] * 2
    source.write_bytes(b''.join(lines))
    expected = [b''.join(group) for group in (lines[:level-1], lines[level-1:level+5], lines[level+5:]) if group]
    assert [p.read_bytes() for p in split(source, level=str(level))] == expected
    docs = split(source, level=level, include_higher=True)
    assert [p.read_bytes() for p in docs] == (lines[:level-1] + [b''.join(lines[level-1:6])]) * 2


@pytest.mark.parametrize('raw, reason', [
    (b'', '未找到'), (BOM_UTF8, '未找到'), (b'# H1\n### H3\n', '未找到'),
    (b'## Title\nonly one section', '只能得到一份'),
    (b'~~~\n## fenced\n## fenced', '未找到'),
    (b'## A\n## B\n\xff', 'UTF-8'), ('## 中文\n## 结束'.encode('utf-16'), 'UTF-8'),
    (b'## A\n## B\0', '控制字符'), (BOM_UTF8 + b'%PDF-1.7\n## A\n## B', '纯文本'),
    (b'pre\n' + b'## A\n' * 200, '200 份')])
def test_rejected_sources_never_publish_partial_outputs(tmp_path, raw, reason):
    source = tmp_path / 'test.md'
    source.write_bytes(raw)
    with pytest.raises(ValueError, match=reason):
        split(source, include_index=True)
    assert source.read_bytes() == raw and not list((tmp_path / 'out').iterdir())


@pytest.mark.parametrize('params', [{'level': v} for v in [0, 7, True, 'x', 2.6]] +
                         [{'include_higher': 'maybe'}, {'include_index': 1}, {'overwrite': True}])
def test_bad_parameters_are_not_downgraded_to_defaults(tmp_path, params):
    source = tmp_path / 'test.md'
    source.write_bytes(b'## A\n## B')
    with pytest.raises(ValueError):
        split(source, **params)
    assert not list((tmp_path / 'out').iterdir())


def test_real_limits_and_maximum_number_of_sections(tmp_path):
    source = tmp_path / 'notes.md'
    with source.open('wb') as output:
        output.truncate(tool.MAX_BYTES + 1)
    with pytest.raises(ValueError, match='16 MiB'):
        split(source)
    source.write_bytes(b'## A\n## B\n' + b'\r' * (tool.MAX_LINES - 1))
    with pytest.raises(ValueError, match='100 万'):
        split(source)
    assert not list((tmp_path / 'out').iterdir())
    raw = b'\n' + b'## A\n' * 199
    source.write_bytes(raw)
    docs = split(source)
    assert len(docs) == 200 and docs[-1].name == 'section-200.md'
    assert b''.join(p.read_bytes() for p in docs) == raw


def test_regular_markdown_only_no_directory_scan_or_overwrite(tmp_path):
    fake = tmp_path / 'notes.txt'
    fake.write_bytes(b'## A\n## B')
    with pytest.raises(ValueError, match='Markdown'):
        split(fake)
    directory = tmp_path / 'docs.md'
    directory.mkdir()
    source = directory / 'section-001.md'
    source.write_bytes(fake.read_bytes())
    with pytest.raises(ValueError, match='普通文件'):
        split(directory)
    if os.name == 'posix':
        alias = tmp_path / 'alias.md'
        alias.symlink_to(source)
        with pytest.raises(ValueError, match='链接|重解析点'):
            split(alias)
        pipe = tmp_path / 'pipe.md'
        os.mkfifo(pipe)
        with pytest.raises(ValueError, match='普通文件'):
            split(pipe)
    assert not list((tmp_path / 'out').iterdir())
    job = dict(request(source), output_commit_id='1' * 32)
    result = execute(job, quiet)
    first = Path(result['files'][0])
    first.write_bytes(b'never overwrite me')
    with pytest.raises(FileExistsError):
        execute(job, quiet)
    assert first.read_bytes() == b'never overwrite me' and source.read_bytes() == fake.read_bytes()


@pytest.mark.parametrize('remote', ['https://example.invalid/file.md', '//example.invalid/unc/file.md',
                                    r'\\server\share\file.md', r'\\?\UNC\server\share\file.md'])
def test_remote_input_output_and_preview_rejected_before_access(tmp_path, remote, monkeypatch):
    register_tools()
    source = tmp_path / 'local.md'
    source.write_bytes(b'## A\n## B')
    checked = csv_join.checked_path

    def guard(path, **kwargs):
        assert path != remote
        return checked(path, **kwargs)

    monkeypatch.setattr(csv_join, 'checked_path', guard)
    with pytest.raises(InvalidRequest, match='不支持网址'):
        execute(dict(request(source), inputs=[remote]), quiet)
    with pytest.raises(InvalidRequest, match='不支持网址'):
        execute(dict(request(source), output=remote), quiet)
    graph = dict(version=1, nodes=[{'id': 'split', 'from': ['input'], 'kind': 'tool', 'tool': ID}])
    with pytest.raises(InvalidRequest, match='不支持网址'):
        preview_workflow(dict(inputs=[remote], workflow=graph), {})
    assert not (tmp_path / 'out').exists()


@pytest.mark.parametrize('problem', ['cancel', 'edit', 'write_failure'])
def test_mid_task_failure_discards_every_section_and_index(tmp_path, problem, monkeypatch):
    source = tmp_path / 'notes.md'
    flag = tmp_path / 'cancel'
    raw = b'## abc\n## def\n'
    source.write_bytes(raw)
    write = tool._write

    def intercept(ctx, name, content):
        if name == 'section-index.json':
            assert (ctx.root / 'section-002.md').is_file()
            if problem == 'cancel':
                flag.touch()
            elif problem == 'edit':
                stamp = source.stat()
                source.write_bytes(raw.upper())
                os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            else:
                raise OSError('test disk error')
        return write(ctx, name, content)

    monkeypatch.setattr(tool, '_write', intercept)
    exc, reason = {'cancel': (Cancelled, '已取消'), 'edit': (ValueError, '发生变化'),
                   'write_failure': (OSError, 'test disk error')}[problem]
    with pytest.raises(exc, match=reason):
        execute(dict(request(source, include_index=True), cancel=str(flag)), quiet)
    assert source.read_bytes() == (raw.upper() if problem == 'edit' else raw)
    assert not list((tmp_path / 'out').iterdir())


def test_workflow_preview_and_real_filter_route_keep_json_out_of_text_step(tmp_path):
    register_tools()
    source = tmp_path / 'notes.mkd'
    raw = b'## A\r\n## B\r'
    source.write_bytes(raw)
    graph = dict(version=1, nodes=[
        {'id': 'split', 'from': ['input'], 'kind': 'tool', 'tool': ID, 'params': {'include_index': True}},
        {'id': 'markdown', 'from': ['split'], 'kind': 'filter', 'extensions': ['md']},
        {'id': 'lf', 'from': ['markdown'], 'kind': 'tool', 'tool': 'text.normalize_newlines'},
    ])
    job = dict(inputs=[str(source)], workflow=graph, output=str(tmp_path / 'out'))
    preview = preview_workflow(job, {})
    assert preview['nodes'][0]['formats'] == []  # With index: not just one known format.
    assert not any(issue['blocking'] for item in preview['nodes'] for issue in item['issues'])
    assert [Path(p).read_bytes() for p in execute(job, quiet)['files']] == [b'## A\n', b'## B\n']
    assert source.read_bytes() == raw
