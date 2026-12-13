import codecs
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

from formabox.core import Cancelled, execute


def request(root, raw, **params):
    file = root / '私有源文件名.txt'
    file.write_bytes(raw.encode('utf-8') if isinstance(raw, str) else raw)
    return dict(tool='text.find_context', inputs=[str(file)], output=str(root / '报告'),
                params={'query': 'needle', **params})


def execute_report(req, callback=lambda *args, **kwargs: None):
    [path] = execute(req, callback)['files']
    return json.loads(Path(path).read_text(encoding='utf-8'))


def rows(report):
    return [line for block in report['blocks'] for line in block['lines']]


def test_real_cli_mixed_endings_literal_query_context_merge(tmp_path):
    content = 'head\r\n[ok].*\rfirst\n\r\n[ok].* again\nlast\nno\n gap \r\nnext [ok].* x\rEND'
    req = request(tmp_path, codecs.BOM_UTF8 + content.encode(), query='[ok].*', context=1)
    res = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'run', '--request', '-'],
                         input=json.dumps(req), capture_output=True, encoding='utf-8', timeout=30, check=True)
    [path] = json.loads(res.stdout.splitlines()[-1])['files']
    raw = Path(path).read_text(encoding='utf-8')
    result = json.loads(raw)
    assert result['lines_read'] == 10 and result['matching_lines'] == 3
    assert result['selected_lines'] == result['shown_lines'] == 9 and not result['omitted_lines']
    assert [[row['line'] for row in block['lines']] for block in result['blocks']] == [
        [1, 2, 3, 4, 5, 6], [8, 9, 10]]
    assert [row['line'] for row in rows(result) if row['match']] == [2, 5, 9]
    assert [row['ending'] for row in rows(result)] == [
        '\r\n', '\r', '\n', '\r\n', '\n', '\n', '\r\n', '\r', '']
    assert rows(result)[3]['text'] == ''
    assert '私有源文件名' not in raw and 'query' not in result and str(tmp_path) not in raw
    assert Path(req['inputs'][0]).read_bytes() == codecs.BOM_UTF8 + content.encode()


@pytest.mark.parametrize('encoding', ['utf-16', 'gb18030'])
def test_explicit_encoding_preserves_text(tmp_path, encoding):
    raw = '序号\r\n待检项\r下一行'.encode(encoding)
    result = execute_report(request(tmp_path, raw, query='待检项', encoding=encoding))
    assert [row['text'] for row in rows(result)] == ['序号', '待检项', '下一行']


def test_unicode_casefold_and_snip_near_hit(tmp_path):
    body = 'ß' + '前' * 500 + 'Straße' + '后' * 500
    req = request(tmp_path, body + '\r\nend', query='STRASSE', ignore_case=True, context=0)
    hit, = rows(execute_report(req))
    assert hit['match'] and hit['clipped'] and 'Straße' in hit['text']
    assert hit['column_start'] + hit['text'].index('Straße') == 502
    exact = execute_report(dict(req, params=dict(req['params'], ignore_case=False)))
    assert exact['matching_lines'] == 0 and exact['blocks'] == []


@pytest.mark.parametrize('raw,total', [('', 0), ('one\n\r\n', 2), ('a\u2028b x\n', 1)])
def test_no_hit_or_empty_file_has_valid_report(tmp_path, raw, total):
    report = execute_report(request(tmp_path, raw))
    assert report['lines_read'] == total
    assert report['matching_lines'] == report['selected_lines'] == 0 and report['blocks'] == []


def test_cap_does_not_undercount_matches_or_unshown_context(tmp_path):
    report = execute_report(request(tmp_path, 'needle' + '\n-' * 2 + ('\nneedle\n-' * 1300), context=1))
    assert report['matching_lines'] == 1301 and report['selected_lines'] == report['lines_read'] == 2603
    assert report['shown_lines'] == len(rows(report)) == 1000 and report['omitted_lines'] == 1603


def test_windows_against_simple_set_union(tmp_path):
    r = random.Random(355)
    from formabox.text_find_context import search
    from formabox.core import Context
    for n in range(70):
        text = ['needle' if r.random() < 0.15 else '-' for _ in range(n)]
        for context in (0, 1, 2, 20):
            hits = {i for i, line in enumerate(text, 1) if line == 'needle'}
            expected = {j for i in hits for j in range(max(1, i - context), min(n, i + context) + 1)}
            payload = search(Context(tmp_path), '\r'.join(text), 'needle', context, False)
            assert [row['line'] for row in rows(payload)] == sorted(expected)
            assert {row['line'] for row in rows(payload) if row['match']} == hits


@pytest.mark.parametrize('raw,params', [
    ('x', {'query': ''}), ('x', {'query': 'A\nB'}), ('x', {'query': 'a' * 257}),
    ('x', {'context': 21}), ('x', {'context': -1}), ('x', {'ignore_case': 'maybe'}),
    (b'bad\xff', {}), ('NUL\0', {}), ('无BOM'.encode('utf-16-le'), {'encoding': 'utf-16'}),
    (codecs.BOM_UTF8 + b'bad', {'encoding': 'gb18030'}), ('\n' * 1_000_001, {}),
    (' ' * (16 * 1024**2 + 1), {}),
])
def test_invalid_inputs_or_limit_fail_closed(tmp_path, raw, params):
    req = request(tmp_path, raw, **params)
    with pytest.raises(ValueError):
        execute_report(req)
    assert not list((tmp_path / '报告').iterdir())


@pytest.mark.parametrize('cancel', [True, False])
def test_source_mutation_or_cancel_has_no_published_report(tmp_path, cancel):
    req = request(tmp_path, 'before\nneedle')
    marker = tmp_path / 'cancel'
    req['cancel'] = str(marker)

    def callback(event, **fields):
        if fields.get('current') == 1:
            (marker if cancel else Path(req['inputs'][0])).write_text('no longer present')

    with pytest.raises(Cancelled if cancel else ValueError):
        execute_report(req, callback)
    assert not list((tmp_path / '报告').iterdir())
