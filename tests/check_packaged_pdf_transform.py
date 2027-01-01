"""Exercise six fixed PDF routes with the installed Windows broker."""
from pathlib import Path
import tempfile
from unittest.mock import patch
from pypdf import PdfReader, PdfWriter
from formabox.core import execute
from formabox.pdf_sandbox import packaged_broker


def main():
    assert packaged_broker()
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        a, b = root / '原件.pdf', root / '副本.pdf'
        writer = PdfWriter()
        for size in (200, 300, 400):
            writer.add_blank_page(size, 500)
        writer.write(a)
        original = a.read_bytes()
        b.write_bytes(original)
        for name, params, widths in [
                ('select', dict(pages='3,1,1', rotate='90'), [[400, 200, 200]]),
                ('split', dict(pages='2,1'), [[300], [200]]),
                ('split_groups', dict(groups='3,1|2'), [[400, 200], [300]]),
                ('merge', {}, [[200, 300, 400] * 2]),
                ('compress', {}, [[200, 300, 400]]), ('text', {}, [])]:
            inputs = [str(a), str(b)] if name == 'merge' else [str(a)]
            with patch('formabox.pdfops.PdfReader', side_effect=AssertionError), \
                    patch('pypdf.PdfReader', side_effect=AssertionError):
                result = execute(dict(tool='pdf.' + name, inputs=inputs, params=params,
                                      output=str(root / 'out')))
            files = list(map(Path, result['files']))
            if widths:
                docs = [PdfReader(file, strict=True) for file in files]
                assert [[p.mediabox.width for p in d.pages] for d in docs] == widths
                if name == 'select':
                    assert all(p.rotation == 90 for p in docs[0].pages)
            else:
                assert len(files) == 1 and 'Page 3' in files[0].read_text('utf-8')
            assert a.read_bytes() == b.read_bytes() == original
            print('PASS', name, flush=True)


if __name__ == '__main__':
    main()
