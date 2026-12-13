"""Filename opt-in is per export, basename-only, and literal Markdown text."""

import os
from pathlib import PureWindowsPath

import pytest
from pypdf import PdfWriter

from formabox.docworkbench import markdown_html
from formabox.pdfreader import prepare_reading_notes, read_pdf


def create_request(tmp_path, filename):
    parent = tmp_path / 'NOT-EXPORTED-PARENT'
    parent.mkdir()
    path = parent / filename
    writer = PdfWriter()
    writer.add_blank_page(320, 240)
    writer.add_metadata({'/Title': 'NOT-EXPORTED-PDF-TITLE'})
    writer.write(path)
    result = read_pdf(dict(action='open', path=str(path)))
    output = tmp_path / 'notes'
    output.mkdir()
    request = dict(action='export-notes', path=str(path), output=str(output), signature=result['signature'],
                   annotations=[], bookmarks=[dict(page=0, title='个人书签')])
    return path, output / 'reading-notes.md', request


def test_source_filename_is_deliberate_per_export_and_never_contains_parents(tmp_path):
    path, out, request = create_request(tmp_path, '[讲义] (参考) #A_2 👩\u200d💻.pdf')
    original = path.read_bytes()
    private = read_pdf(request)
    private_bytes = out.read_bytes()
    assert path.name not in private_bytes.decode('utf-8')
    assert read_pdf(dict(request, include_source_name=False)) == private
    assert out.read_bytes() == private_bytes
    include = read_pdf(dict(request, include_source_name=True,
                            source_name='NOT-EXPORTED-CLIENT-LABEL'))
    body = out.read_text(encoding='utf-8')
    assert '## 来源文件名\n\n```\n    ' + path.name + '\n```\n' in body
    assert 'NOT-EXPORTED-' not in body
    assert str(path) not in body
    assert include == dict(private, size=len(out.read_bytes()))
    assert path.name in markdown_html(body)
    assert read_pdf(request) == private and out.read_bytes() == private_bytes
    assert path.read_bytes() == original


@pytest.mark.skipif(os.name == 'nt', reason='This filename is legal on Unix but not Windows')
def test_multiline_source_name_stays_in_fence_and_control_characters_are_removed(tmp_path):
    path, out, request = create_request(tmp_path, 'Unicode \u202e题\n```\n# 假标题\n<img src=picture.jpg>.pdf')
    read_pdf(dict(request, include_source_name=True))
    body = out.read_text(encoding='utf-8')
    assert '    Unicode 题\n    ```\n    # 假标题\n    <img src=picture.jpg>.pdf\n' in body
    assert '\u202e' not in body
    rendered = markdown_html(body)
    assert '<img' not in rendered and '<h1>假标题</h1>' not in rendered
    assert '&lt;img src=picture.jpg&gt;.pdf' in rendered


@pytest.mark.parametrize('value', [None, 'yes', 'false', 0, 1, [], {}])
def test_non_boolean_never_turns_on_source_name(tmp_path, value):
    _, out, request = create_request(tmp_path, '保密.pdf')
    read_pdf(request)
    previous = out.read_bytes()
    with pytest.raises(ValueError, match='布尔值'):
        read_pdf(dict(request, include_source_name=value))
    assert out.read_bytes() == previous


@pytest.mark.parametrize('path', [
    r'C:\NOT-PUBLISHED\讲义.pdf',
    r'\\server\share\NOT-PUBLISHED\讲义.pdf',
    r'\\?\C:\NOT-PUBLISHED\讲义.pdf',
    r'\\?\UNC\server\share\NOT-PUBLISHED\讲义.pdf',
])
def test_basename_semantics_for_native_windows_path_model(path):
    payload, _ = prepare_reading_notes(PureWindowsPath(path), 1, dict(
        include_source_name=True, annotations=[], bookmarks=[dict(page=0, title='个人书签')]))
    assert '    讲义.pdf\n' in payload.decode('utf-8')
    assert b'NOT-PUBLISHED' not in payload and str(PureWindowsPath(path)).encode() not in payload
