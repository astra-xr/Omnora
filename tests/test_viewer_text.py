"""Literal, offline previews from real local files (including malformed ones)."""

import codecs
import json
from pathlib import Path
import socket

import pytest

from formabox import viewer_text as reader


def preview(tmp_path, ext, data):
    raw = data.encode() if isinstance(data, str) else data
    file = tmp_path / ('本地 预览' + ext)
    file.write_bytes(raw)
    result = reader.read_text(file)
    assert file.read_bytes() == raw
    assert list(tmp_path.iterdir()) == [file]
    assert len(json.dumps(result, ensure_ascii=False).encode()) < 4 * 1024**2
    assert all(section['title'] for section in result['sections'])
    return result


@pytest.mark.parametrize('ext', ['.md', '.MARKDOWN'])
def test_markdown_reading_mode_and_literal_source(tmp_path, ext, monkeypatch):
    monkeypatch.setattr(socket, 'socket', lambda *args: pytest.fail('reader must not use a socket'))
    original = ('# 专题 **页表**\r\n- [x] 已复习\r\n  - [ ] 继续\n'
                '> [链接](https://example.invalid) ![配图](file:///private.jpg)\n'
                '- 列表\n~~~js\nconst t="**保留**";\n~~~\n'
                '<img src="https://example.invalid/a">\n`**原样**`\n')
    obj = preview(tmp_path, ext, original)
    assert obj['kind'] == 'text'
    reading, raw = obj['sections']
    assert raw['text'] == original
    assert reading['text'] == ('▍专题 页表\n☑ 已复习\n  ☐ 继续\n│ 链接 〔图片：配图〕\n'
                               '• 列表\n\n    const t="**保留**";\n\n'
                               '<img src="https://example.invalid/a">\n**原样**\n')
    assert '不加载' in obj['notice']


def test_markdown_outline_matches_utf16_offsets_in_lf_normalized_reading_view(tmp_path):
    source = '🙂绪论\r\n# 主标题 ###\r\n~~~js\r\n# 非标题\r\n~~~\r\n## **🪐分节**\r'
    reading, raw = preview(tmp_path, '.md', source)['sections']
    lead, nested = reading['outline']
    assert '\r' not in reading['text'] and raw['text'] == source
    assert 'outline' not in raw
    assert (lead['level'], lead['title']) == (1, '主标题')
    assert (nested['level'], nested['title']) == (2, '🪐分节')
    content = reading['text'].encode('utf-16-le')
    for heading in reading['outline']:
        assert content[heading['offset'] * 2:].decode('utf-16-le').startswith('▍' + heading['title'])


def test_markdown_outline_is_bounded_and_not_generated_after_source_clip(tmp_path):
    many = '# ' + '标题' * reader.MAX_HEADING_CHARS + '\n'
    obj = preview(tmp_path, '.markdown', many * (reader.MAX_HEADINGS + 40))
    outline = obj['sections'][0]['outline']
    assert len(outline) == reader.MAX_HEADINGS
    assert all(len(entry['title']) == reader.MAX_HEADING_CHARS for entry in outline)
    source = ('界' * (reader.MAX_CHARS - 1)) + '\n\n# 超界'
    obj = preview(tmp_path, '.markdown', source)
    assert obj['sourceLimited'] and obj['limited']
    assert 'outline' not in obj['sections'][0]


def test_json_exact_tokens_duplicates_precision_escaped_and_nested(tmp_path):
    original = (r' { "n": -0, "n": 1.237000e-129, "中": [true, false, '
                r'"a,b: { } \\ \" hi \\","\u4e00", null, {}, []]} ')
    obj = preview(tmp_path, '.JSON', original)
    pretty, raw = obj['sections']
    assert raw['text'] == original
    assert '\n  "n": -0,\n  "n": 1.237000e-129,' in pretty['text']
    assert r'"a,b: { } \\ \" hi \\"' in pretty['text']
    assert r'"\u4e00"' in pretty['text']
    assert json.loads(pretty['text']) == json.loads(original)
    assert preview(tmp_path, '.JSON', '9' * 10000)['sections'][0]['text'] == '9' * 10000


@pytest.mark.parametrize('original', [
    '["缺少括号",', 'NaN', 'Infinity', '[' * 70 + '1' + ']' * 70,
    '[' * 1500 + '1' + ']' * 1500,
    '[' * 63 + '0,' * 2000 + '1' + ']' * 63,
])
def test_json_invalid_or_oversize_formatting_keeps_original(tmp_path, original):
    obj = preview(tmp_path, '.json', original)
    assert '仅显示原文' in obj['notice']
    assert obj['sections'] == [{'text': original, 'title': 'JSON 原文'}]


@pytest.mark.parametrize('ext,separator', [('.CSV', ','), ('.tsv', '\t')])
def test_table_literal_cells_empty_records_and_quoted_newlines(tmp_path, ext, separator):
    source = f'名字{separator}值\r\n"甲{separator}乙"{separator}"一\r\n二"\n\n=SUM(A1){separator}"a""b"\n1'
    obj = preview(tmp_path, ext, source)
    assert obj['kind'] == 'table'
    assert obj['sections'][0]['rows'] == [
        ['名字', '值'], ['甲' + separator + '乙', '一\r\n二'], [''], ['=SUM(A1)', 'a"b'], ['1'],
    ]


def test_table_invalid_or_too_large_labels_fallback(tmp_path):
    invalid = preview(tmp_path, '.csv', 'A,B\n"open\n')
    assert invalid['kind'] == 'text' and '仅显示原文' in invalid['notice']
    assert invalid['sections'][0]['text'] == 'A,B\n"open\n'
    long_row = ','.join(['列'] * 101) + '\n'
    table = preview(tmp_path, '.csv', long_row * 301)
    assert '前 100 列' in table['notice'] and '前 300 行' in table['notice']
    assert table['limited'] and not table['sourceLimited']
    assert len(table['sections'][0]['rows']) == 300
    assert max(map(len, table['sections'][0]['rows'])) == 100
    many = preview(tmp_path, '.csv', '列\n' * 5001)
    assert len(many['sections'][0]['rows']) == 5000 and '前 5000 行' in many['notice']


@pytest.mark.parametrize('encoding,prefix', [
    ('utf-8', b''), ('utf-8-sig', b''), ('utf-16-le', codecs.BOM_UTF16_LE),
    ('utf-16-be', codecs.BOM_UTF16_BE), ('gb18030', b''),
])
def test_text_encodings(tmp_path, encoding, prefix):
    body = '汉字、引号“和”\t末尾\r\n'
    obj = preview(tmp_path, '.txt', prefix + body.encode(encoding))
    assert obj['sections'][0]['text'] == body
    if encoding == 'gb18030':
        assert 'GB18030' in obj['notice']


@pytest.mark.parametrize('suffix', [
    '.txt', '.log', '.xml', '.html', '.htm', '.ini', '.cfg', '.yaml',
    '.yml', '.toml', '.jsonl', '.ndjson', '.srt', '.vtt',
])
def test_source_only_never_renders_or_resolves_references(tmp_path, suffix, monkeypatch):
    monkeypatch.setattr(socket, 'socket', lambda *args: pytest.fail('network access'))
    source = '<!DOCTYPE root><img src="file:///private.jpg"><script>window.alert("1")</script>'
    result = preview(tmp_path, suffix, source)
    assert result['kind'] == 'text'
    assert result['sections'] == [{'title': suffix[1:].upper() + ' 原文', 'text': source}]


@pytest.mark.parametrize('raw', [b'head\0tail', b'\x07', b'\xff', b'\xef\xbb\xbf\xff',
                                 codecs.BOM_UTF16_LE + b'1', '正文'.encode('utf-32')])
def test_rejects_bad_encodings_and_binary_without_exposing_bytes(tmp_path, raw):
    with pytest.raises(ValueError) as exc:
        preview(tmp_path, '.txt', raw)
    assert 'head' not in str(exc.value) and str(tmp_path) not in str(exc.value)


def test_source_limits_and_unknown_format(tmp_path):
    obj = preview(tmp_path, '.txt', '😀' * (reader.MAX_CHARS + 1))
    assert '截断' in obj['notice'] and len(obj['sections'][0]['text']) == reader.MAX_CHARS
    obj = preview(tmp_path, '.txt', b'')
    assert obj['sections'][0]['text'] == '' and '空' in obj['notice']
    with pytest.raises(ValueError, match='2 MiB'):
        preview(tmp_path, '.txt', b'1' * (reader.MAX_BYTES + 1))
    with pytest.raises(ValueError, match='不支持'):
        reader.read_text(Path('other.unknown'))
