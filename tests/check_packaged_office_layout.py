"""Installed DOCX redaction, using only a generated three-part test package."""
from pathlib import Path
import tempfile
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from unittest.mock import patch
from formabox import office_extract, office_sandbox
from formabox.core import execute


def main():
    assert office_sandbox.packaged_broker()
    w = office_extract.W
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'sample.docx'
        with ZipFile(path, 'w') as z:
            z.writestr('word/document.xml', f'''<document xmlns="{w[1:-1]}" xmlns:w="{w[1:-1]}"><body>
                <p><pPr><jc w:val="center"/></pPr><r><t>保留 机</t></r></p>
                <p><r><t>密文</t></r></p><sectPr><pgSz w:w="12000" w:h="16000"/></sectPr>
                </body></document>''')
            z.writestr('docProps/core.xml', '秘密属性')
            z.writestr('word/comments.xml', '秘密批注')
        original = path.read_bytes()
        req = dict(tool='privacy.office_copy', inputs=[str(path)], output=str(path.parent / 'out'),
                   params=dict(terms='机密文', layout=True, preview=False))
        with patch.object(office_extract, 'extract', side_effect=AssertionError):
            result = execute(req, lambda *a, **kw: None)
        assert path.read_bytes() == original
        doc, report = map(Path, result['files'])
        with ZipFile(doc) as z:
            assert set(z.namelist()) == {'[Content_Types].xml', '_rels/.rels', 'word/document.xml'}
            root = ET.fromstring(z.read('word/document.xml'))
            assert [t.text for t in root.iter(w+'t')] == ['保留 ████', '████']
            assert next(root.iter(w+'jc')).get(w+'val') == 'center'
            assert next(root.iter(w+'pgSz')).get(w+'w') == '12000'
        assert '机密文' not in report.read_text(encoding='utf8')
        print('PASS isolated DOCX layout, cross-paragraph redaction, source preservation')


if __name__ == '__main__':
    main()
