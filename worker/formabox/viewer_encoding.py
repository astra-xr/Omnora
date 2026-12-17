"""Deterministic, bounded text encoding selection shared by both preview paths."""

import codecs
from dataclasses import dataclass
import re


_LABELS = {
    'utf-8': 'UTF-8',
    'utf-16-le': 'UTF-16 LE',
    'utf-16-be': 'UTF-16 BE',
    'gb18030': 'GB18030',
    'big5': 'Big5',
    'windows-1252': 'Windows-1252',
}
VALID_ENCODINGS = ('auto', *_LABELS)
_BOMS = (
    (codecs.BOM_UTF8, 'utf-8'),
    (codecs.BOM_UTF16_LE, 'utf-16-le'),
    (codecs.BOM_UTF16_BE, 'utf-16-be'),
)
_BINARY_CONTROL = re.compile(r'[\x00-\x08\x0b\x0e-\x1f\x7f]')


class TextEncodingError(ValueError):
    """No usable text decoding under the selected encoding."""


@dataclass(frozen=True)
class TextEncoding:
    codec: str
    label: str
    bom_length: int = 0

    def metadata(self):
        return {
            'encoding': self.codec,
            'encodingLabel': self.label,
            'encodingOptions': list(VALID_ENCODINGS),
        }


def validate_text(text: str) -> None:
    if _BINARY_CONTROL.search(text):
        raise TextEncodingError('文件包含二进制内容或不支持的控制字符')


def _probe(data: bytes, codec: str, truncated: bool) -> None:
    # If this is a sample of a larger file, an incomplete last code point may
    # be completed by later bytes. Do not accept an invalid internal sequence.
    decoder = codecs.getincrementaldecoder(codec)()
    decoder.decode(data, final=not truncated)


def detect_text_encoding(data: bytes, override: str = 'auto', *,
                         truncated: bool = False) -> TextEncoding:
    if not isinstance(override, str) or override not in VALID_ENCODINGS:
        raise TextEncodingError('编码选项不受支持，请选择自动或列表中的编码')
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        raise TextEncodingError('暂不支持 UTF-32 文本，请另存为 UTF-8 后打开')

    for prefix, codec in _BOMS:
        if not data.startswith(prefix):
            continue
        if override != 'auto' and override != codec:
            raise TextEncodingError('指定编码与文件的 BOM 标记不匹配，请选择自动或匹配的编码')
        try:
            _probe(data[len(prefix):], codec, truncated)
        except UnicodeDecodeError:
            raise TextEncodingError('文本内容与 BOM 标记不符，无法读取') from None
        return TextEncoding(codec, _LABELS[codec] + ' BOM', len(prefix))

    if override != 'auto':
        try:
            _probe(data, override, truncated)
        except UnicodeDecodeError:
            raise TextEncodingError(f'无法按 {_LABELS[override]} 读取，请选择正确的编码') from None
        return TextEncoding(override, _LABELS[override])

    # Big5 and Windows-1252 are explicit only. Guessing a permissive single-
    # byte codec here would silently show corrupt or binary files as text.
    for codec, label in (('utf-8', 'UTF-8'), ('gb18030', '按 GB18030 尝试解码')):
        try:
            _probe(data, codec, truncated)
        except UnicodeDecodeError:
            continue
        return TextEncoding(codec, label)
    raise TextEncodingError('无法自动识别文本编码，请从列表中手动选择正确的编码')


def decode_text(data: bytes, override: str = 'auto') -> tuple[str, TextEncoding]:
    encoding = detect_text_encoding(data, override)
    source = data[encoding.bom_length:].decode(encoding.codec)
    validate_text(source)
    return source, encoding
