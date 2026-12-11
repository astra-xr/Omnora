from xml.etree import ElementTree as XML
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.core import execute


def convert(tmp_path, lines):
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=520)
    n = NameObject
    page[n('/Resources')] = DictionaryObject({n('/Font'): DictionaryObject({
        n('/F1'): DictionaryObject({n('/Type'): n('/Font'), n('/Subtype'): n('/Type1'),
                                  n('/BaseFont'): n('/Courier')})})})
    stream = DecodedStreamObject()
    stream.set_data('\n'.join(f'BT /F1 10 Tf 1 0 0 1 {x} {y} Tm ({content}) Tj ET'
                              for y, cells in lines for x, content in cells).encode())
    page.replace_contents(stream)
    source = tmp_path / 'layout.pdf'
    writer.write(source)
    result = execute(dict(tool='pdf.docx', inputs=[str(source)], output=str(tmp_path / 'out'),
                          params={'tables': True}), lambda *_a, **_kw: None)
    with ZipFile(result['files'][0]) as package:
        return XML.fromstring(package.read('word/document.xml'))


NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}


def test_parallel_prose_remains_editable_in_column_reading_order(tmp_path):
    left = ['Left chapter starts on this line', 'Second left line is read next',
            'Third left line keeps its meaning']
    right = ['Right chapter starts after the left', 'Second right line follows that one',
             'Third right line closes the article']
    document = convert(tmp_path, [(440 - i * 16, [(35, a), (330, b)])
                                  for i, (a, b) in enumerate(zip(left, right))])
    assert document.find('.//w:tbl', NS) is None
    assert [t.text for t in document.findall('.//w:t', NS)] == left + right


def test_table_with_right_aligned_values_and_missing_middle_cell(tmp_path):
    source = [
        (440, [(35, 'Chapter'), (180, 'Group'), (396, 'Cost')]),
        (420, [(35, 'Intro'), (180, 'Markup'), (408, '42')]),
        (400, [(35, 'Trees'), (390, '12345')]),
        (380, [(35, 'Graphs'), (180, 'Algorithms'), (414, '1')]),
    ]
    document = convert(tmp_path, source)
    rows = [[(cell.findtext('.//w:t', default='', namespaces=NS) or '')
             for cell in row.findall('w:tc', NS)] for row in document.findall('.//w:tr', NS)]
    assert rows == [['Chapter', 'Group', 'Cost'], ['Intro', 'Markup', '42'],
                    ['Trees', '', '12345'], ['Graphs', 'Algorithms', '1']]
