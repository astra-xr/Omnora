import json
from pathlib import Path
import subprocess
import sys

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

from formabox.core import execute


def request(path, output):
    return dict(tool='pdf.page_labels_index', inputs=[str(path)], output=str(output))


def run(path, out):
    result = execute(request(path, out), lambda *a, **kw: None)
    file, = map(Path, result['files'])
    return json.loads(file.read_text(encoding='utf-8'))


def pdf(count):
    writer = PdfWriter()
    for number in range(count):
        writer.add_blank_page(300 + number, 400)
    writer.add_metadata({'/Title': 'PRIVATE-RECORD'})
    writer.add_attachment('hidden.txt', b'PRIVATE-ATTACHMENT')
    return writer


def test_page_labels_actual_worker_cli(tmp_path):
    source = tmp_path / '秘密资料.pdf'
    writer = pdf(8)
    writer.set_page_label(0, 1, style='/r', start=1)
    writer.set_page_label(2, 3, style='/D', prefix='讲义-', start=1)
    writer.set_page_label(4, 4, prefix='附录😀')
    writer.set_page_label(5, 7, style='/A', start=26)
    writer.write(source)
    original = source.read_bytes()
    proc = subprocess.run([sys.executable, '-m', 'formabox', 'run', '--request', '-'],
                          input=json.dumps(request(source, tmp_path/'输出'), ensure_ascii=False),
                          capture_output=True, encoding='utf-8', timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    event = json.loads(proc.stdout.splitlines()[-1])
    assert event['event'] == 'result'
    output, = map(Path, event['files'])
    assert output.name == 'page-labels.json'
    raw = output.read_text(encoding='utf-8')
    labels = ['i', 'ii', '讲义-1', '讲义-2', '附录😀', 'Z', 'AA', 'BB']
    assert json.loads(raw) == dict(version=1, page_count=8, label_source='pdf_page_labels',
        pages=[dict(physical_page=n, page_label=value) for n, value in enumerate(labels, 1)])
    assert source.name not in raw and str(source) not in raw and 'PRIVATE-' not in raw
    assert source.read_bytes() == original


def test_sparse_kids_limits_describe_keys_not_covered_pages(tmp_path):
    writer = pdf(5)
    def leaf(first, prefix, style=None, start=None):
        defs = DictionaryObject({NameObject('/P'): TextStringObject(prefix)})
        if style:
            defs[NameObject('/S')] = NameObject(style)
        if start:
            defs[NameObject('/St')] = NumberObject(start)
        return writer._add_object(DictionaryObject({
            NameObject('/Limits'): ArrayObject([NumberObject(first), NumberObject(first)]),
            NameObject('/Nums'): ArrayObject([NumberObject(first), defs]),
        }))
    writer._root_object[NameObject('/PageLabels')] = DictionaryObject({
        NameObject('/Kids'): ArrayObject([leaf(0, '封页'), leaf(2, '卷-', '/D', 4)]),
    })
    path = tmp_path / 'split-label-tree.pdf'
    writer.write(path)
    result = run(path, tmp_path / 'out')
    assert [row['page_label'] for row in result['pages']] == ['封页', '封页', '卷-4', '卷-5', '卷-6']


def test_absent_labels_fall_back(tmp_path):
    standard = tmp_path / 'no-label.pdf'
    pdf(2).write(standard)
    assert run(standard, tmp_path / 'standard') == dict(version=1, page_count=2, label_source='physical_index_fallback',
        pages=[{'physical_page': 1, 'page_label': '1'}, {'physical_page': 2, 'page_label': '2'}])


@pytest.mark.parametrize('number,style,error', [
    (0, '/Q', 'PageLabels'), (1, '/D', 'PageLabels'), (0, '/R', '过长'),
])
def test_malformed_explicit_is_not_misrepresented(tmp_path, number, style, error):
    writer = pdf(2)
    node = DictionaryObject({NameObject('/S'): NameObject(style), NameObject('/St'): NumberObject(999999)})
    writer._root_object[NameObject('/PageLabels')] = DictionaryObject({
        NameObject('/Nums'): ArrayObject([NumberObject(number), node]),
    })
    malformed = tmp_path / 'bad.pdf'
    writer.write(malformed)
    out = tmp_path / 'reject'
    with pytest.raises(ValueError, match=error):
        run(malformed, out)
    assert not list(out.iterdir())
