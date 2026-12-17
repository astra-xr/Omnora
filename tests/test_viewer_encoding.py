"""Deterministic auto detection and explicit read-only codec overrides."""

import codecs

import pytest

from formabox import viewer_text
from formabox.viewer_encoding import (
    TextEncodingError, VALID_ENCODINGS, decode_text, detect_text_encoding, validate_text,
)


@pytest.mark.parametrize('codec,bom,label,value', [
    ('utf-8', b'', 'UTF-8', '你好 café 😃'),
    ('utf-8', codecs.BOM_UTF8, 'UTF-8 BOM', '你好'),
    ('utf-16-le', codecs.BOM_UTF16_LE, 'UTF-16 LE BOM', '你好 😃'),
    ('utf-16-be', codecs.BOM_UTF16_BE, 'UTF-16 BE BOM', '你好 😃'),
    ('gb18030', b'', '按 GB18030 尝试解码', '你好 𠮷'),
])
def test_auto_order_and_bom_handling(codec, bom, label, value):
    text, result = decode_text(bom + value.encode(codec))
    assert text == value
    assert (result.codec, result.bom_length, result.label) == (codec, len(bom), label)
    assert result.metadata() == {'encoding': codec, 'encodingLabel': label,
                                 'encodingOptions': list(VALID_ENCODINGS)}


@pytest.mark.parametrize('codec,source', [
    ('utf-8', 'UTF-8 周刊'),
    ('utf-16-le', 'A 文档 😃'),
    ('utf-16-be', 'A 目录 😃'),
    ('gb18030', '大陆简体 𠮷'),
    ('big5', '繁體中文、書籤'),
    ('windows-1252', 'Café — 12 €'),
])
def test_manual_codec_reads_real_file_without_bom(tmp_path, codec, source):
    path = tmp_path / '预览.txt'
    data = source.encode(codec)
    path.write_bytes(data)
    assert viewer_text.read_text(path, encoding=codec)['sections'][0]['text'] == source
    assert viewer_text.read_text(path, encoding=codec)['encoding'] == codec
    assert path.read_bytes() == data
    if codec in ('utf-16-le', 'utf-16-be', 'windows-1252'):
        with pytest.raises(TextEncodingError):
            viewer_text.read_text(path)
    if codec == 'big5':
        assert viewer_text.read_text(path)['encoding'] == 'gb18030'  # auto is explicitly not Big5


@pytest.mark.parametrize('data,override,detail', [
    (codecs.BOM_UTF8 + b'abc', 'gb18030', 'BOM'),
    (codecs.BOM_UTF16_LE + '你好'.encode('utf-16-le'), 'utf-16-be', 'BOM'),
    (codecs.BOM_UTF16_BE + b'\0', 'auto', 'BOM'),
    ('你好'.encode('utf-32'), 'auto', 'UTF-32'),
    (b'\x81', 'windows-1252', 'Windows-1252'),
    (b'\xff', 'auto', '无法自动识别'),
    (b'contains-user-secret', 'not-an-encoding', '编码选项不受支持'),
    (b'contains-user-secret', True, '编码选项不受支持'),
    (b'head\x00tail', 'windows-1252', '二进制'),
])
def test_decode_failures_do_not_echo_bytes_or_invalid_options(data, override, detail):
    with pytest.raises(TextEncodingError, match=detail) as exc:
        decode_text(data, override)
    assert not any(token in str(exc.value) for token in ('secret', 'not-an-encoding', 'head'))


@pytest.mark.parametrize('sample,requested,detected', [
    (codecs.BOM_UTF8 + '目'.encode()[:2], 'auto', 'utf-8'),
    (codecs.BOM_UTF16_LE + '🙂'.encode('utf-16-le')[:3], 'auto', 'utf-16-le'),
    ('界'.encode('utf-8')[:2], 'utf-8', 'utf-8'),
    ('汉'.encode('gb18030')[:1], 'auto', 'gb18030'),
    ('書'.encode('big5')[:1], 'big5', 'big5'),
])
def test_stream_detection_handles_chunk_boundary_without_accepting_a_bad_complete_file(sample, requested, detected):
    assert detect_text_encoding(sample, requested, truncated=True).codec == detected
    with pytest.raises(TextEncodingError):
        detect_text_encoding(sample, requested)


def test_truncated_sample_does_not_tolerate_internal_encoding_error():
    with pytest.raises(TextEncodingError):
        detect_text_encoding(b'first \xc3( tail', 'utf-8', truncated=True)
    validate_text('TAB\tCR\rLF\nFF\f 末尾')
    with pytest.raises(TextEncodingError, match='控制字符'):
        validate_text('正文\x1b')
    # An ambiguous incomplete sample follows the same UTF-8-first rule.
    assert detect_text_encoding(b'\xd6', truncated=True).codec == 'utf-8'


def test_codec_error_is_not_used_for_size_or_extension_failures(tmp_path):
    path = tmp_path / 'over_limit.txt'
    with path.open('wb') as stream:
        stream.truncate(viewer_text.MAX_BYTES + 1)
    with pytest.raises(ValueError) as exc:
        viewer_text.read_text(path)
    assert type(exc.value) is ValueError and '2 MiB' in str(exc.value)
    with pytest.raises(ValueError) as exc:
        viewer_text.read_text(tmp_path / 'random.fake')
    assert type(exc.value) is ValueError
