"""Document preview entry, IPC, format declarations and read-only boundaries."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import document_viewer as viewer
from formabox.protocol import PROTOCOL_VERSION
from formabox.viewer_ebook import EBOOK_EXTENSIONS
from formabox.viewer_office import OFFICE_EXTENSIONS
from formabox.viewer_text import TEXT_EXTENSIONS


def test_picker_matches_every_reader():
    expected = ('.pdf', *OFFICE_EXTENSIONS, *EBOOK_EXTENSIONS, *TEXT_EXTENSIONS)
    assert len(set(viewer.EXTENSIONS)) == len(expected) == len(viewer.EXTENSIONS)
    assert set(viewer.EXTENSIONS) == set(expected)
    assert len(expected) >= 80
    assert all(x[0] == '.' and x.isascii() and x == x.lower() for x in expected)


def _run(request):
    cmd = [sys.executable, '-X', 'utf8', '-B', '-m', 'formabox', 'document-viewer']
    result = subprocess.run(cmd, input=json.dumps(request).encode(), capture_output=True, timeout=15)
    reply = json.loads(result.stdout)
    assert reply['protocol_version'] == PROTOCOL_VERSION
    assert not result.stderr
    assert result.returncode == (0 if 'result' in reply else 1)
    return reply


def test_cli_reads_unicode_path_without_creating_tasks_or_modifying_input(tmp_path):
    document = tmp_path / '考试 计划.MD'
    data = '# 复习\n\n**一**\n'.encode()
    document.write_bytes(data)
    before = document.stat()
    result = _run({'path': str(document), 'protocol_version': PROTOCOL_VERSION})['result']
    assert result['name'] == document.name and Path(result['path']) == document.resolve()
    assert result['kind'] == 'text' and result['sections'][1]['text'] == data.decode()
    assert document.read_bytes() == data and before.st_mtime_ns == document.stat().st_mtime_ns
    assert list(tmp_path.iterdir()) == [document]


def test_cli_does_not_read_with_bad_protocol(tmp_path):
    error = _run({'protocol_version': PROTOCOL_VERSION + 1, 'path': str(tmp_path / '不存在.txt')})
    assert error['error_code'] == 'unsupported_protocol'


@pytest.mark.parametrize('value', [None, 0, [], '文档.md', '/bad\x00.txt', 'file:///tmp/example.json',
                                   'https://example.invalid/demo', '//server/tmp/readme.md',
                                   r'\\.\C:\aux.txt', r'\\server\shared\readme.txt'])
def test_reject_nonlocal_requests_before_stat(monkeypatch, value):
    monkeypatch.setattr(viewer, 'checked_path', lambda p: pytest.fail('not a local path'))
    with pytest.raises(ValueError, match='本机'):
        viewer.read_document({'path': value})


def test_missing_directory_and_link(tmp_path):
    target = tmp_path / '空白.txt'
    for value in [tmp_path, target]:
        with pytest.raises(ValueError) as exc:
            viewer.read_document({'path': str(value)})
        assert str(tmp_path) not in str(exc.value)
    target.write_text('正文', encoding='utf-8')
    link = tmp_path / '快捷.txt'
    try:
        link.symlink_to(target)
    except (NotImplementedError, OSError):
        pytest.skip('creating a symlink is unavailable here')
    with pytest.raises(ValueError, match='链接'):
        viewer.read_document({'path': str(link)})


@pytest.mark.parametrize(('extension', 'hint'), [('.doc', 'DOCX'), ('.xls', 'XLSX'), ('.ppt', 'PPTX'),
                                                 ('.docm', 'DOCX'), ('.xlsb', 'XLSX'), ('.wps', 'DOCX')])
def test_unsupported_does_not_echo_content(tmp_path, extension, hint):
    path = tmp_path / ('not-for-output' + extension)
    path.write_bytes(b'private text must not appear in diagnostics')
    result = _run({'path': str(path)})
    assert hint in result['error']
    assert 'private' not in result['error'] and 'not-for-output' not in result['error']


def test_pdf_routes_only_with_a_header_and_never_claims_to_render(tmp_path):
    path = tmp_path / '讲义.PDF'
    path.write_bytes(b'not a document')
    with pytest.raises(ValueError, match='PDF'):
        viewer.read_document({'path': str(path)})
    path.write_bytes(b'%PDF-1.7\n')
    doc = viewer.read_document({'path': str(path)})
    assert doc['kind'] == 'pdf' and not doc['sections'] and doc['name'] == path.name
    from formabox.pdfreader import read_pdf
    with pytest.raises(ValueError, match='PDF 格式异常'):
        read_pdf({'path': str(path), 'action': 'open'})


def test_passive_html_with_structure_and_literal_source(tmp_path):
    path = tmp_path / '网页样本.HTM'
    html = ('<!doctype html><html lang="zh"><head><title>测试</title>'
            '<script>neverExecute()</script><style>body { display: none; }</style></head>'
            '<body><h1>🎁 主标题</h1><p>正文 <a href="https://example.invalid/private">保留链接文字</a></p>'
            '<table><tr><td>项</td><td>值</td></tr><tr><td>甲</td><td>乙</td></tr></table>'
            '<iframe src="file:///ignored.txt"></iframe><input value="不显示的值"></body></html>')
    path.write_text(html, encoding='utf-8')
    result = _run({'path': str(path)})['result']
    assert result['layout'] == 'reflow' and result['canStream']
    reading, raw = result['sections']
    assert reading['outline'][0]['title'] == '🎁 主标题'
    assert any(b['kind'] == 'table' for b in reading['blocks'])
    assert '甲\t乙' in reading['text'] and '保留链接文字' in reading['text']
    assert not any(s in reading['text'] for s in
                   ('neverExecute', 'example.invalid', 'ignored.txt', '不显示的值'))
    assert raw['text'] == html
    assert path.read_text(encoding='utf-8') == html


@pytest.mark.parametrize('options', [
    {'mode': 'auto', 'offset': -1}, {'mode': 'auto', 'offset': True},
    {'mode': 'text', 'offset': 2}, {'query': 'abc\0'}, {'query': 'x' * 257},
    {'encoding': ['utf-8']}, {'mode': 'falso'}, {'direction': 0},
    {'write': '/not/an/output'}
])
def test_reject_non_cursor_and_active_options(monkeypatch, options):
    monkeypatch.setattr(viewer, '_local_file', lambda p: pytest.fail('malformed options must not read files'))
    with pytest.raises(ValueError):
        viewer.read_document({'path': '/test.md', **options})


def test_unknown_text_and_binary_without_writes(tmp_path):
    plain = tmp_path / '无后缀文档'
    binary = tmp_path / '样本.unknown'
    samples = {plain: '匿名文本; read only.\n'.encode(), binary: b'\0\x01\x02\xff\x99' * 64}
    for path, data in samples.items():
        path.write_bytes(data)
    text = _run({'path': str(plain)})['result']
    raw = _run({'path': str(binary)})['result']
    assert text['layout'] == 'stream-text' and text['stream']['mode'] == 'text'
    assert '匿名文本' in text['sections'][0]['text']
    assert raw['layout'] == 'hex' and raw['stream']['mode'] == 'hex'
    assert '00 01 02 FF' in raw['sections'][0]['text'].upper()
    for path, data in samples.items():
        assert path.read_bytes() == data
    assert set(tmp_path.iterdir()) == set(samples)


def test_large_source_full_search_past_preview(tmp_path):
    path = tmp_path / '多页.txt'
    payload = b'a' * (2 * 1024 * 1024 + 150) + b'\n' + '很远的命中'.encode()
    path.write_bytes(payload)
    preview = _run({'path': str(path)})['result']
    assert preview['layout'] == 'stream-text' and preview['stream']['next'] > 0
    assert '很远的命中' not in preview['sections'][0]['text']
    hit = _run({'path': str(path), 'mode': 'text', 'query': '很远的命中',
                'revision': preview['stream']['revision']})['result']
    assert hit['stream']['hitOffset'] > 2 * 1024 * 1024
    assert '很远的命中' in hit['sections'][0]['text']
    assert path.read_bytes() == payload


def test_manual_hex_on_known_source(tmp_path):
    path = tmp_path / '先打开源码.go'
    path.write_text('package sample\n', encoding='utf-8')
    result = _run({'path': str(path), 'mode': 'hex'})['result']
    assert result['layout'] == 'hex' and result['stream']['encoding'] in ('', 'auto', 'hex')
    assert '70 61 63 6B' in result['sections'][0]['text'].upper()
    assert path.read_text(encoding='utf-8') == 'package sample\n'


def test_undecodable_registered_text_has_manual_recovery(tmp_path):
    path = tmp_path / '手动编码.txt'
    expected = 'hello from UTF-16\n'
    data = expected.encode('utf-16-be')  # Deliberately no BOM.
    path.write_bytes(data)
    first = _run({'path': str(path)})['result']
    assert first['stream']['mode'] == 'hex' and 'utf-16-be' in first['encodingOptions']
    assert '无法可靠解码' in first['notice']
    second = _run({'path': str(path), 'mode': 'text', 'encoding': 'utf-16-be',
                   'revision': first['stream']['revision']})['result']
    assert second['sections'][0]['text'] == expected
    assert path.read_bytes() == data
