"""Tests use real file packaging, not a stub preview provider."""

import hashlib
import json
import socket
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from formabox.viewer_ebook import read_ebook
from formabox.viewer_markup import parse_markup
from formabox.viewer_office import PreviewError

_P = 'http://www.idpf.org/2007/opf'
_F = 'http://www.gribuser.ru/xml/fictionbook/2.0'
_X = 'http://www.w3.org/1999/xhtml'
_C = 'urn:oasis:names:tc:opendocument:xmlns:container'


def _book(path, *, legacy=False, external=False, extra=None):
    items = [
        ('c1', 'Text/first.xhtml', 'application/xhtml+xml', ''),
        ('c2', 'Text/第%20二.xhtml' if not external else 'https://example.invalid/x.xhtml',
         'application/xhtml+xml', ''),
    ]
    items.append(('toc', 'toc.ncx', 'application/x-dtbncx+xml', '') if legacy else
                 ('toc', 'nav.xhtml', 'application/xhtml+xml', 'nav'))
    manifest = '\n'.join(f'<item id="{key}" href="{href}" media-type="{typ}" properties="{prop}"/>'
                         for key, href, typ, prop in items)
    parts = {
        'META-INF/container.xml': f'<container xmlns="{_C}"><rootfiles>'
        '<rootfile media-type="application/oebps-package+xml" full-path="EPUB/content.opf"/>'
        '</rootfiles></container>',
        'EPUB/content.opf': f'<package xmlns="{_P}"><manifest>{manifest}</manifest>'
        '<spine toc="toc"><itemref idref="c2"/><itemref idref="c1"/></spine></package>',
        'EPUB/Text/第 二.xhtml': f'<!DOCTYPE html><html xmlns="{_X}"><head><title>文件标题</title></head>'
        '<body><p>🧭</p><h2>段落二</h2><p>测试切换导航</p></body></html>',
        'EPUB/Text/first.xhtml': f'<html xmlns="{_X}"><head><title>文件一</title></head><body>'
        '<h1>标题甲</h1><script>active script</script><table><tr><td>一</td><td>二</td></tr></table>'
        '<p><img src="https://example.invalid/a" alt="图注"/><a href="file:///no">链接'
        '</a></p><p hidden="hidden">隐藏</p></body></html>',
    }
    if legacy:
        parts['EPUB/toc.ncx'] = '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap><navPoint>' \
            '<navLabel><text>目录甲</text></navLabel><content src="Text/first.xhtml"/>' \
            '</navPoint></navMap></ncx>'
    else:
        parts['EPUB/nav.xhtml'] = f'<html xmlns="{_X}" xmlns:epub="http://www.idpf.org/2007/ops">' \
            '<nav epub:type="toc"><ol><li><a href="Text/first.xhtml">目录甲</a></li>' \
            '<li><a href="Text/第%20二.xhtml#top">目录乙</a></li></ol></nav></html>'
    with ZipFile(path, 'w', ZIP_DEFLATED) as book:
        book.writestr('mimetype', 'application/epub+zip', compress_type=ZIP_STORED)
        for key, value in (parts | (extra or {})).items():
            book.writestr(key, value)
    return path


@pytest.mark.parametrize('legacy', [False, True])
def test_epub_spine_nav_and_unicode_offsets(tmp_path, monkeypatch, legacy):
    path = _book(tmp_path / '测试书.epub', legacy=legacy)
    source = hashlib.sha256(path.read_bytes()).digest()
    monkeypatch.setattr(socket, 'socket', lambda *a, **k: pytest.fail('unexpected network'))
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('unexpected process'))
    reply = read_ebook(path)
    second, first = reply['sections']
    assert second['title'] == ('文件标题' if legacy else '目录乙')
    assert second['outline'] == [dict(offset=3, title='段落二', level=2)]
    assert first['title'] == '目录甲'
    assert first['text'] == '标题甲\n一\t二\n〔图片：图注〕链接'
    assert [block['kind'] for block in first['blocks']] == ['heading', 'table', 'paragraph']
    assert not reply['limited']
    assert hashlib.sha256(path.read_bytes()).digest() == source


@pytest.mark.parametrize('mode', ['external', 'encrypted', 'outside', 'dtd', 'mimetype'])
def test_bad_epub_does_not_resolve_references(tmp_path, mode):
    extra = {}
    if mode == 'encrypted':
        extra['META-INF/encryption.xml'] = '<encryption/>'
    elif mode == 'outside':
        extra['../../not-readable'] = 'invalid package name'
    elif mode == 'dtd':
        extra['META-INF/container.xml'] = '<!DOCTYPE container><container/>'
    elif mode == 'mimetype':
        path = tmp_path / '伪装.epub'
        with ZipFile(path, 'w', ZIP_DEFLATED) as package:
            package.writestr('mimetype', 'not an epub')
    if mode != 'mimetype':
        path = _book(tmp_path / '坏书.epub', external=mode == 'external', extra=extra)
    with pytest.raises(PreviewError):
        read_ebook(path)


def test_fictionbook_chapters_nested_heading_and_notes(tmp_path):
    path = tmp_path / '书签.fb2'
    path.write_text(f'<FictionBook xmlns="{_F}"><body><section><title><p>章节</p></title><p>正文</p>'
                    '<section><title><p>子节</p></title><p>说明</p></section></section></body>'
                    '<body name="notes"><section><p>尾注</p></section></body>'
                    '<binary id="picture">not-a-picture</binary></FictionBook>', encoding='utf-8')
    reply = read_ebook(path)
    sect, = reply['sections']
    assert sect['title'] == '章节' and sect['text'] == '章节\n正文\n子节\n说明'
    assert sect['outline'] == [dict(level=1, offset=0, title='章节'),
                              dict(level=2, offset=6, title='子节')]
    assert '尾注' not in str(sect) and 'not-a-picture' not in str(sect)


def test_xhtml_layout_is_inert(tmp_path):
    path = tmp_path / '文章.xhtml'
    path.write_bytes((f'<!DOCTYPE html><html xmlns="{_X}"><head><title>例句</title><base href="file:///tmp/"/>'
                      '</head><body><h1>一章</h1><p>解释&nbsp;词 <b>强调</b></p><ol start="3"><li>'
                      '泡茶<ul><li>添水</li></ul></li></ol><pre>  不能吃掉的缩进</pre>'
                      '<a href="https://example.invalid" onclick="action()">只显示文本</a>'
                      '<div aria-hidden="true"><h3>不可见</h3></div></body></html>').encode('utf-16'))
    sect, original = read_ebook(path)['sections']
    assert original['text'] == path.read_bytes().decode('utf-16')
    assert sect['title'] == '例句' and sect['outline'][0]['title'] == '一章'
    assert '3. 泡茶' in sect['text'] and '• 添水' in sect['text']
    assert '\n  不能吃掉的缩进\n' in sect['text']
    assert '不可见' not in sect['text'] and '只显示文本' in sect['text'] and 'onclick' not in str(sect)


def test_semantic_markup_limits():
    title, layout = parse_markup('<article><h1>样本</h1><p>' + '字'*100 + '</p></article>', 20)
    assert title == '样本' and layout.limited and len(layout.fields()['text']) == 20
    with pytest.raises(ValueError):
        parse_markup('<div>' * 130 + '正文' + '</div>' * 130)


def test_rtf_utf16_cjk_group_table_and_inert_destinations(tmp_path, monkeypatch):
    path = tmp_path / '富文本文档.rtf'
    path.write_bytes(
        br'{\rtf1\ansi\ansicpg936\uc1{\fonttbl{\f0 Song;}}{\colortbl ;\red0\green0\blue0;}'
        br"\outlinelevel0 \u26631?\u39064?\par\pard {\b \'d6\'d0\'ce\'c4}"
        br'\tab\u-10178?\u-8761?\par{\v invisible}{\*\private private destination}'
        br'{\field{\*\fldinst HYPERLINK "file:///missing"}{\fldrslt ignore_result}}'
        br'{\object\objdata \bin4 {}}x}'
        br'\trowd\intbl Left\cell Right\cell\row\pard bottom}'
    )
    monkeypatch.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('unexpected process'))
    reply = read_ebook(path)
    sect, = reply['sections']
    assert sect['text'] == '标题\n中文\t🧇\nLeft\tRight\nbottom'
    assert sect['outline'] == [dict(level=1, title='标题', offset=0)]
    assert any(block['kind'] == 'table' for block in sect['blocks'])
    assert json.dumps(reply, ensure_ascii=False).encode('utf-8')


@pytest.mark.parametrize('malformed', [
    br'{\rtf1 \bin10 a}', br'{\rtf1 truncated', br'{\rtf1 valid} trailing',
    br'{\rtf1 \uc99\u0 }', br'{\rtf1 \ansicpg99999 file}', b'ordinary.txt',
])
def test_invalid_rtf_reports_safe_error(tmp_path, malformed):
    path = tmp_path / '不完整.rtf'
    path.write_bytes(malformed)
    with pytest.raises(PreviewError) as exc:
        read_ebook(path)
    assert str(path) not in str(exc.value)


def test_rtf_stylesheet_headings_are_metadata_not_body(tmp_path):
    path = tmp_path / '另存样本.rtf'
    path.write_bytes(br'{\rtf1\ansi{\stylesheet{\s0 Normal;}{\s1\sbasedon0 heading 1;}'
                     br'{\s2\outlinelevel1 custom;}{\*\cs18 Heading 1 Char;}}'
                     br'\pard\s1 First heading\par\pard\s2 Second heading\par\pard plain text}')
    sect, = read_ebook(path)['sections']
    assert sect['text'] == 'First heading\nSecond heading\nplain text'
    assert sect['outline'] == [dict(offset=0, level=1, title='First heading'),
                              dict(offset=14, level=2, title='Second heading')]
