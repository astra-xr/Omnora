"""Test the page-text protocol against real PDFs with known text layers."""

import json

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.pdfreader import read_pdf


# Force a real text layer with a mix of UTF-16 surrogate pairs and BMP scalars.
# The built-in PDF font only supplies glyphs; ToUnicode defines extraction.
CMAP = b"""
/CIDInit /ProcSet findresource begin
12 dict begin begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<00> <FF>
endcodespacerange
4 beginbfchar
<41> <D83DDE00>
<42> <4E2D>
<43> <00E9>
<78> <0078>
endbfchar
endcmap CMapName currentdict /CMap defineresource pop end end
"""


def write_pdf(path, *pages):
    writer = PdfWriter()
    cmap = DecodedStreamObject()
    cmap.set_data(CMAP)
    font = writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
        NameObject('/ToUnicode'): writer._add_object(cmap),
    }))
    for lines in pages:
        page = writer.add_blank_page(40000, 300)
        if not lines:
            continue
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/F1'): font}),
        })
        operations = [b'BT /F1 1 Tf 15 250 Td']
        for i, line in enumerate(lines):
            if i:
                operations.append(b'0 -30 Td')
            # Keep each PDF text operation below PDFium's per-operation cap.
            for start in range(0, len(line), 10000):
                operations.append(b'(' + line[start:start + 10000] + b') Tj')
        operations.append(b'ET')
        stream = DecodedStreamObject()
        stream.set_data(b'\n'.join(operations))
        page[NameObject('/Contents')] = writer._add_object(stream)
    writer.write(path)


def request_for(path):
    signature = read_pdf(dict(path=str(path), action='open'))['signature']
    return dict(path=str(path), action='text', signature=signature)


def test_verified_page_and_blank_success(tmp_path):
    path = tmp_path / '有文字和无文字.pdf'
    write_pdf(path, (b'ABC',), (), (b'BC',))
    request = request_for(path)
    assert read_pdf(dict(request, page=0)) == dict(request_signature(request), page=0, text='😀中é',
                                                 truncated=False)
    assert read_pdf(dict(request, page=1)) == dict(request_signature(request), page=1, text='',
                                                 truncated=False)
    assert read_pdf(dict(request, page=2)) == dict(request_signature(request), page=2, text='中é',
                                                 truncated=False)
    for page in [-1, 3, None, '0', 0.0, False]:
        with pytest.raises(ValueError, match='页码超出范围'):
            read_pdf(dict(request, page=page))
    with pytest.raises(ValueError, match='源 PDF 已变化'):
        read_pdf(dict(request, page=0, signature='not-the-opened-document'))


def request_signature(request):
    return {'signature': request['signature']}


def test_pdf_text_limit_is_unicode_safe_and_explicit(tmp_path):
    path = tmp_path / 'Unicode 边界.pdf'
    prefix = b'x' * 49999
    write_pdf(path, (prefix + b'A',), (prefix + b'AB',), (prefix, b'BC'))
    request = request_for(path)
    exact = 'x' * 49999 + '😀'
    assert read_pdf(dict(request, page=0)) == dict(request_signature(request), page=0, text=exact,
                                                 truncated=False)
    truncated = read_pdf(dict(request, page=1))
    assert truncated == dict(request_signature(request), page=1, text=exact, truncated=True)
    # Real worker IPC encodes JSON with ensure_ascii=False. Windows clipboard
    # uses UTF-16; neither transport may contain a lone surrogate after cutting.
    assert json.loads(json.dumps(truncated, ensure_ascii=False).encode('utf-8')) == truncated
    pasted = truncated['text'].encode('utf-16-le').decode('utf-16-le')
    assert pasted == exact and len(pasted) == 50000
    line_break = read_pdf(dict(request, page=2))
    assert line_break == dict(request_signature(request), page=2, text='x' * 49999, truncated=True)
