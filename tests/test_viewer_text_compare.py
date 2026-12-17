"""Real local reader, exact bounded line edits, and truthful display caps."""

import codecs
import hashlib
import itertools
import json
import os
import random
import socket
import subprocess

import pytest

from formabox import file_snapshot
from formabox import viewer_text_compare as diff


def _put(tmp, name, value, codec='utf-8'):
    path = tmp / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(value.encode(codec) if isinstance(value, str) else value)
    return path


def _run(a, b):
    return diff.compare_text({'paths': [str(a), str(b)]})


def _data(rows):
    return [(row['kind'], row['oldLine'], row['newLine'], row['text']) for row in rows]


def test_real_chinese_whitespace_literal_and_no_side_effects(tmp_path, monkeypatch):
    a = _put(tmp_path, '秘密目录/文本.MD', '# 文档\r\n  原始🧭\t\r等同\n页脚 ')
    b = _put(tmp_path, '另方/文本.MD', '# 文档\n新行🧭\n等同\r\n页脚 ')
    state = {p: (hashlib.sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns) for p in (a, b)}
    monkeypatch.setattr(socket, 'socket', lambda *_a, **_k: pytest.fail('local only'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *_a, **_k: pytest.fail('no external parser'))
    result = _run(a, b)
    assert result['kind'] == 'raw-text-lines' and result['schemaVersion'] == 1
    assert not result['sameNormalizedText'] and not result['sameDecodedText']
    assert result['added'] == result['removed'] == result['totalHunks'] == 1
    assert result['left']['newlineCounts'] == {'crlf': 1, 'cr': 1, 'lf': 1}
    assert result['right']['newlineCounts'] == {'crlf': 1, 'cr': 0, 'lf': 2}
    assert result['left']['lineCount'] == result['right']['lineCount'] == 4
    assert not result['left']['finalNewline'] and not result['right']['finalNewline']
    assert _data(result['rows']) == [
        ('equal', 1, 1, '# 文档'), ('delete', 2, 0, '  原始🧭\t'),
        ('insert', 0, 2, '新行🧭'), ('equal', 3, 3, '等同'), ('equal', 4, 4, '页脚 '),
    ]
    assert not result['limited'] and not result['omittedRows']
    serialized = json.dumps(result, ensure_ascii=False)
    assert str(tmp_path) not in serialized and all(key not in result for key in ('path', 'paths', 'output', 'query'))
    assert '秘密目录' not in serialized and '另方' not in serialized
    assert {p: (hashlib.sha256(p.read_bytes()).digest(), p.stat().st_mtime_ns) for p in (a, b)} == state
    assert {p for p in tmp_path.rglob('*') if p.is_file()} == {a, b}


@pytest.mark.parametrize(('left', 'right', 'normalized', 'decoded', 'lines', 'newline', 'changes'), [
    ('', '', True, True, (0, 0), (False, False), (0, 0)),
    ('', '\n', False, False, (0, 1), (False, True), (1, 0)),
    ('字', '字\n', False, False, (1, 1), (False, True), (0, 0)),
    ('甲\r\n乙\r', '甲\n乙\n', True, False, (2, 2), (True, True), (0, 0)),
    ('甲\n乙\r\n尾', '甲\r\n乙\n尾', True, False, (3, 3), (False, False), (0, 0)),
    ('a\n\n', 'a\n', False, False, (2, 1), (True, True), (0, 1)),
    ('a\u2028b', 'a\nb', False, False, (1, 2), (False, False), (2, 1)),
])
def test_normalization_terminal_newline_not_an_ordinary_line(tmp_path, left, right, normalized, decoded,
                                                              lines, newline, changes):
    result = _run(_put(tmp_path, 'f.txt', left), _put(tmp_path, 'r.txt', right))
    assert result['sameNormalizedText'] is normalized and result['sameDecodedText'] is decoded
    assert tuple(result[name]['lineCount'] for name in ('left', 'right')) == lines
    assert tuple(result[name]['finalNewline'] for name in ('left', 'right')) == newline
    assert (result['added'], result['removed']) == changes
    if not any(changes):
        assert result['rows'] == [] and result['totalHunks'] == 0


@pytest.mark.parametrize(('bom', 'codec', 'marker'), [
    (codecs.BOM_UTF8, 'utf-8', 'UTF-8 BOM'),
    (codecs.BOM_UTF16_LE, 'utf-16-le', 'UTF-16 LE BOM'),
    (codecs.BOM_UTF16_BE, 'utf-16-be', 'UTF-16 BE BOM'),
    (b'', 'gb18030', '按 GB18030 尝试解码'),
])
def test_bom_and_auto_gb18030_same_decoded_text_not_byte_claim(tmp_path, bom, codec, marker):
    text = '中文名称\n收尾🧭\n'
    a = _put(tmp_path, '编码.txt', bom + text.encode(codec))
    b = _put(tmp_path, '统一.txt', text)
    result = _run(a, b)
    assert result['left']['encoding'] == codec and result['left']['encodingLabel'] == marker
    assert result['sameNormalizedText'] and result['sameDecodedText']
    assert result['rows'] == [] and not result['limited']


@pytest.mark.parametrize(('path', 'left'), [
    ('片段.html', '<img src="file:///tmp/unopened">\n<script>neverRun()</script>'),
    ('万象.PY', 'import sys\nprint("this was not executed")'),
    ('A.csv', '"含换行\n字段",第二列\n结束'),
    ('A.tsv', '列\t保持\t位置'),
    ('Makefile', 'all:\n\tmake never-run'),
    ('DOCKERFILE', 'FROM scratch\nRUN do-not-run'),
    ('.gitignore', '# literal #\n*.tmp'),
    ('json.json', '{"literal" : [1, 2]}'),
])
def test_registered_raw_content_never_parsed_or_executed(tmp_path, monkeypatch, path, left):
    monkeypatch.setattr(socket, 'socket', lambda *_a, **_k: pytest.fail('network forbidden'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *_a, **_k: pytest.fail('not executable'))
    result = _run(_put(tmp_path, path, left), _put(tmp_path, 'empty.txt', ''))
    assert result['removed'] == len(left.split('\n')) and result['added'] == 0
    assert [row['text'] for row in result['rows']] == left.split('\n')


@pytest.mark.parametrize('name', [
    '二进制.bin', 'a.pdf', 'a.docx', 'a.xlsx', 'a.doc', 'a.epub', 'a.xhtml', 'a.zip', '.txt', 'READ_ME',
])
def test_no_unregistered_or_non_source_including_unknown_fallback(tmp_path, monkeypatch, name):
    t = _put(tmp_path, 'allowed.md', 'looks readable')
    u = _put(tmp_path, name, 'also looks readable')
    monkeypatch.setattr(diff, 'read_stable_file', lambda *_a, **_k: pytest.fail('blocked pair not opened'))
    with pytest.raises(ValueError, match='右侧文件不是.*文本格式'):
        _run(t, u)


@pytest.mark.parametrize('raw', [
    b'visible\x00 binary', codecs.BOM_UTF32_LE + '文本'.encode('utf-32-le'),
    codecs.BOM_UTF16_BE + b'\xff', b'%PDF-1.7\n%%EOF\n',
    b'PK\x03\x04 content renamed as txt', b'\xff\xfeBAD \x00\x00',
])
def test_recognized_suffix_does_not_turn_binary_or_bad_bom_into_text(tmp_path, raw):
    a = _put(tmp_path, '说明.txt', raw)
    b = _put(tmp_path, 'other.txt', '文本')
    with pytest.raises(ValueError, match='左侧文件包含二进制内容或无法用自动编码读取') as exc:
        _run(a, b)
    assert str(tmp_path) not in str(exc.value)


def test_reject_nonlocal_symlink_directory_and_same_source(tmp_path):
    a = _put(tmp_path, 'allowed.txt', '1')
    for other in ('https://example.invalid/data.txt', r'\\server\share\file.txt', 'relative.csv'):
        with pytest.raises(ValueError, match='请选择两个不同') as exc:
            _run(a, other)
        assert other not in str(exc.value) and str(a) not in str(exc.value)
    with pytest.raises(ValueError, match='两个不同'):
        _run(a, a)
    directory = tmp_path / 'dir.txt'
    directory.mkdir()
    with pytest.raises(ValueError, match='右侧文件不存在'):
        _run(a, directory)
    try:
        alias = tmp_path / 'hard.txt'
        os.link(a, alias)
    except OSError:
        pass
    else:
        with pytest.raises(ValueError, match='两个不同'):
            _run(a, alias)
    try:
        alias = tmp_path / 'link.txt'
        alias.symlink_to(a)
    except OSError:
        pass
    else:
        with pytest.raises(ValueError, match='右侧文件不存在'):
            _run(a, alias)


@pytest.mark.parametrize('input_request', [None, {}, {'paths': []}, {'paths': [1, 'x']},
                                  {'paths': ['a', 'b'], 'encoding': 'utf-8'}])
def test_contract_only_two_paths(input_request):
    with pytest.raises(ValueError):
        diff.compare_text(input_request)


def test_size_and_line_boundaries_no_partial_miss_or_unbounded_split(tmp_path):
    right = _put(tmp_path, 'right.txt', '')
    exact = _put(tmp_path, 'raw.txt', b'X' * diff.MAX_FILE_BYTES)
    result = _run(exact, right)
    assert result['removed'] == 1 and result['limited']
    assert result['rows'][0]['text'] == 'X' * diff.MAX_LINE_CHARS and result['rows'][0]['clipped']
    with exact.open('ab') as f:
        f.write(b'!')
    with pytest.raises(ValueError, match='超过 512 KiB'):
        _run(exact, right)
    exact.write_bytes(b'x\r\n' * diff.MAX_LINES)
    result = _run(exact, right)
    assert result['removed'] == result['left']['lineCount'] == diff.MAX_LINES
    assert len(result['rows']) == diff.MAX_ROWS and result['omittedRows'] == diff.MAX_LINES - diff.MAX_ROWS
    with exact.open('ab') as f:
        f.write(b'z')
    with pytest.raises(ValueError, match='超过 4000 行'):
        _run(exact, right)


def test_matches_bounded_exact_for_repeated_context_and_middle_replacement(tmp_path):
    original = ['重复段落'] * 4000
    edited = original.copy()
    edited[1999], edited[2001] = '替换一', '替换二'
    a = _put(tmp_path, '原文.md', '\n'.join(original))
    b = _put(tmp_path, '修订.md', '\n'.join(edited))
    result = _run(a, b)
    assert result['added'] == result['removed'] == 2
    assert any(row['newLine'] == 2000 and row['text'] == '替换一' for row in result['rows'])
    assert any(row['newLine'] == 2002 and row['text'] == '替换二' for row in result['rows'])
    assert result['totalHunks'] <= 2


def test_unified_context_gap_and_hunk_caps_preserve_full_counts(tmp_path):
    left = [f'共同行 {i}' for i in range(1500)]
    right = list(left)
    for i in range(4, len(right), 14):
        right[i] = f'右侧变化 {i}'
    a = _put(tmp_path, 'original.txt', '\n'.join(left))
    b = _put(tmp_path, 'updated.txt', '\n'.join(right))
    result = _run(a, b)
    expected = len(range(4, len(right), 14))
    assert result['added'] == result['removed'] == result['totalHunks'] == expected
    assert result['totalHunks'] > diff.MAX_HUNKS and result['limited']
    gaps = [row for row in result['rows'] if row['kind'] == 'gap']
    assert gaps and all(row['skippedOld'] == row['skippedNew'] == 7 for row in gaps)
    assert max(row['hunk'] for row in result['rows']) == diff.MAX_HUNKS
    assert len(result['rows']) <= diff.MAX_ROWS
    assert result['omittedRows'] == 8 * (expected - diff.MAX_HUNKS)

    # Display row cap independently of the hunk cap.
    a.write_text('\n'.join(f'只左 {n}' for n in range(380)), encoding='utf-8')
    b.write_text('\n'.join(f'只右 {n}' for n in range(405)), encoding='utf-8')
    result = _run(a, b)
    assert result['totalHunks'] == 1 and result['limited']
    assert (result['added'], result['removed'], len(result['rows']), result['omittedRows']) == (405, 380, 600, 185)


def test_clipped_lines_preserve_counts_even_for_hidden_difference(tmp_path):
    a = _put(tmp_path, 'old.txt', '🧭' * 512 + '尾甲\n')
    b = _put(tmp_path, 'new.txt', '🧭' * 512 + '尾乙\n')
    result = _run(a, b)
    assert result['removed'] == result['added'] == 1
    assert result['limited'] and result['omittedRows'] == 0
    assert all(row['clipped'] and row['text'] == '🧭' * 512 for row in result['rows'])


def _oracle(a, b):
    previous = [0] * (len(b) + 1)
    for left in a:
        current = [0]
        for j, right in enumerate(b):
            current.append(previous[j] + 1 if left == right else max(previous[j + 1], current[j]))
        previous = current
    return previous[-1]


def test_independent_lcs_oracle_thousands_of_adversarial_short_inputs():
    tiny = [bits for length in range(5) for bits in itertools.product(('a', 'b'), repeat=length)]
    cases = list(itertools.product(tiny, tiny))
    rng = random.Random(412)
    alphabet = ('a', '', ' ', '🎁', '[文字]')
    cases += [([rng.choice(alphabet) for _ in range(rng.randrange(35))],
               [rng.choice(alphabet) for _ in range(rng.randrange(35))]) for _ in range(2000)]
    for a, b in cases:
        align = diff._matches(a, b)
        assert len(align) == _oracle(a, b)
        assert all(a[i] == b[j] for i, j in align)
        assert all(i1 < i2 and j1 < j2 for (i1, j1), (i2, j2) in zip(align, align[1:]))
        prior_i = prior_j = 0
        reconstructed = []
        for kind, i, end, j, stop in diff._opcodes(a, b, align):
            assert (i, j) == (prior_i, prior_j)
            if kind == 'equal':
                assert a[i:end] == b[j:stop]
                reconstructed.extend(a[i:end])
            elif kind == 'insert':
                assert i == end and j < stop
                reconstructed.extend(b[j:stop])
            else:
                assert kind == 'delete' and j == stop and i < end
            prior_i, prior_j = end, stop
        assert (prior_i, prior_j) == (len(a), len(b))
        assert reconstructed == list(b)


def test_changed_while_other_input_read_rejects_pair(tmp_path, monkeypatch):
    a = _put(tmp_path, 'left.txt', '原文')
    b = _put(tmp_path, 'right.txt', '另一版本')
    original = diff._decode

    def edit_a_when_b_read(source, side):
        result = original(source, side)
        if source[1].name == b.name:
            a.write_text('同文件被编辑，拒绝旧快照', encoding='utf-8')
        return result

    monkeypatch.setattr(diff, '_decode', edit_a_when_b_read)
    with pytest.raises(ValueError, match='比较期间发生变化') as exc:
        _run(a, b)
    assert str(a) not in str(exc.value)


def test_same_size_edit_with_restored_mtime_is_reproved(tmp_path, monkeypatch):
    a = _put(tmp_path, 'left.txt', b'aaaa')
    b = _put(tmp_path, 'right.txt', b'bbbb')
    before = a.stat()
    original = diff._decode

    # Exercise the reproof even on Linux, where ctime usually detects this.
    # Do not claim an actual Windows pass from the simulated stamp model.
    def weak_stamp(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, 0

    def same_stamp_edit(source, side):
        result = original(source, side)
        if source[1].name == b.name:
            a.write_bytes(b'cccc')
            os.utime(a, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert weak_stamp(before) == weak_stamp(a.stat())
        return result

    monkeypatch.setattr(file_snapshot, 'file_stamp', weak_stamp)
    monkeypatch.setattr(diff, 'file_stamp', weak_stamp)
    monkeypatch.setattr(diff, '_decode', same_stamp_edit)
    with pytest.raises(ValueError, match='比较期间发生变化'):
        _run(a, b)


def test_worst_serialized_rows_remain_under_two_mib(tmp_path):
    a = _put(tmp_path, 'worst.txt', ('🧭' * 512 + '\n') * 245)
    b = _put(tmp_path, 'more.txt', ('\t' * 512 + '\n') * 1020)
    result = _run(a, b)
    assert len(result['rows']) == diff.MAX_ROWS and result['limited']
    assert len(json.dumps(result, ensure_ascii=False).encode('utf-8')) < 2 * 1024**2
