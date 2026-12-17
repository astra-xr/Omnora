"""Reader labels are an on-demand catalog lookup, never physical page guesses."""
import json
import subprocess
import sys

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

from formabox.pdfreader import read_pdf


def document():
    writer = PdfWriter()
    for i in range(8):
        writer.add_blank_page(200 + i, 300)
    writer.add_metadata({'/Title': 'PRIVATE-METADATA'})
    return writer


def lookup(path):
    opened = read_pdf(dict(path=str(path), action='open'))
    assert 'labels' not in opened and len(opened['sizes']) == 8
    return dict(path=str(path), action='page-labels', signature=opened['signature'])


def test_reader_labels_real_cli_distinct_physical_pages(tmp_path):
    source = tmp_path / '私人练习题.pdf'
    writer = document()
    writer.set_page_label(0, 1, style='/r')
    writer.set_page_label(2, 3, style='/D')
    writer.set_page_label(4, 5, style='/D')
    writer.set_page_label(6, 7, style='/A', prefix='附录😀-', start=26)
    writer.write(source)
    original = source.read_bytes()
    request = lookup(source)
    process = subprocess.run([sys.executable, '-m', 'formabox', 'preview-pdf-reader'],
                             input=json.dumps(request), capture_output=True, encoding='utf-8', timeout=20)
    assert process.returncode == 0, process.stdout + process.stderr
    assert json.loads(process.stdout)['result'] == dict(
        page_count=8, signature=request['signature'], labels=['i', 'ii', '1', '2', '1', '2', '附录😀-Z', '附录😀-AA'])
    assert source.name not in process.stdout and 'PRIVATE-' not in process.stdout
    assert source.read_bytes() == original and list(tmp_path.iterdir()) == [source]


def test_reader_absent_labels_and_stale_document(tmp_path):
    source = tmp_path / 'plain.pdf'
    document().write(source)
    request = lookup(source)
    assert read_pdf(request) == dict(signature=request['signature'], page_count=8, labels=[])
    with source.open('ab') as stream:
        stream.write(b'\n% changed\n')
    with pytest.raises(ValueError, match='已变化'):
        read_pdf(request)


@pytest.mark.parametrize('style,prefix,reason', [
    ('/Q', 'invalid', 'PageLabels'), ('/D', 'x' * 256, '过长'),
    ('/D', 'x\u202ey', '控制字符'), ('/D', 'x\n', '控制字符'),
])
def test_bad_catalog_does_not_break_open_or_render(tmp_path, style, prefix, reason):
    source = tmp_path / 'bad.pdf'
    writer = document()
    header = DictionaryObject({NameObject('/S'): NameObject(style), NameObject('/P'): TextStringObject(prefix)})
    writer._root_object[NameObject('/PageLabels')] = DictionaryObject({
        NameObject('/Nums'): ArrayObject([NumberObject(0), header])})
    writer.write(source)
    before = source.read_bytes()
    request = lookup(source)
    with pytest.raises(ValueError, match=reason):
        read_pdf(request)
    page, = read_pdf(dict(request, action='pages', pages=[1], output=str(tmp_path)))['pages']
    assert (tmp_path / page['image']).read_bytes().startswith(b'\x89PNG')
    assert source.read_bytes() == before
