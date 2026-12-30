"""Windows regression probe. Run using the packaged Python, never a configured Office."""
from pathlib import Path
import os
import sys
import tempfile
from zipfile import ZipFile


def check():
    package = Path(sys.executable).resolve().parents[1]
    os.environ.pop('FORMABOX_SOFFICE', None)
    from formabox import textops, office_sandbox
    from formabox.core import Cancelled, Context, EngineFailed, execute
    from pypdf import PdfReader
    from openpyxl import Workbook, load_workbook

    assert Path(textops.__file__).resolve().is_relative_to(package / 'worker')
    assert office_sandbox.broker_for(textops.office_engine()) == package / 'OmnoraOcrSandbox.exe'
    with tempfile.TemporaryDirectory(prefix='omnora-qa-') as folder:
        root = Path(folder)
        source = root / '中文 原件.xlsx'
        book = Workbook()
        book.active.append(['保留文字', 7, '=B1+2'])
        book.save(source)
        original = source.read_bytes()

        def run(tool, path=None, **params):
            request = dict(tool=tool, inputs=[str(path)] if path else [], params=params, output=str(root / 'results'))
            return list(map(Path, execute(request, lambda *_a, **_kw: None)['files']))

        ods, = run('doc.office_convert', source, format='ods')
        with ZipFile(ods) as content:
            assert content.testzip() is None and '保留文字' in content.read('content.xml').decode('utf-8')
        xlsx, = run('doc.office_convert', ods, format='xlsx')
        restored = load_workbook(xlsx, read_only=True)
        try:
            assert next(restored.active.values) == ('保留文字', 7, '=B1+2')
        finally:
            restored.close()
        print('PASS worksheet round trip', flush=True)
        txt, report = run('privacy.office_copy', source, terms='保留', preview=False)
        assert txt.read_text(encoding='utf-8').splitlines() == ['████文字', '7']
        assert '保留' not in report.read_text(encoding='utf-8')
        print('PASS isolated extraction', flush=True)
        pdf, = run('doc.markdown', draft='# Omnora 314\n\nOffice QA', format='pdf')
        assert 'Omnora 314' in PdfReader(pdf).pages[0].extract_text()
        print('PASS HTML to PDF', flush=True)
        damaged = root / '损坏.pdf'
        damaged.write_bytes(b'%PDF-1.7\n%%EOF')
        ctx = Context(root, progress=lambda *_a, **_kw: None)
        broker = office_sandbox.required_broker()
        try:
            office_sandbox.run_parser(ctx, broker, damaged, 'verify')
        except EngineFailed as error:
            assert '损坏' not in str(error)
        else:
            raise AssertionError('Invalid PDF accepted')
        print('PASS damaged PDF rejected', flush=True)
        # Trigger cancellation only after launching the real broker.
        work = []
        def cancel_after_start(args, **kwargs):
            if args[1] == '--office':
                work.append(kwargs['cwd'])
                kwargs['poll'] = lambda: setattr(ctx, 'cancel', source)
            return Context.run(ctx, args, **kwargs)
        ctx.run = cancel_after_start
        try:
            textops.office_export(ctx, [source], 'pdf')
        except Cancelled:
            assert work and not work[0].exists()
            assert not list(root.glob('0001-*.pdf'))
        else:
            raise AssertionError('Cancellation ignored')
        assert source.read_bytes() == original
        print('PASS cancelled and cleaned, input unchanged', flush=True)


if __name__ == '__main__':
    check()
