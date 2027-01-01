"""Run with the packaged Windows interpreter, real AppContainer and disposable PDFs."""
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader, PdfWriter
from io import BytesIO
from zipfile import ZipFile
from pypdf.annotations import Text, Rectangle
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
import pypdfium2 as pdfium

from formabox.core import Cancelled, Context
from formabox.pdf_sandbox import packaged_broker
from formabox.pdfreader import read_pdf, read_view, revision


def fixture(path):
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
    }))
    for i in range(5):
        page = writer.add_blank_page(340 + i, 500)
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
        stream = DecodedStreamObject()
        stream.set_data(b'1 0 0 rg 0 0 50 120 re f 0 0 1 rg BT /F1 16 Tf 35 400 Td (Omnora page %d) Tj ET' % i)
        page[NameObject('/Contents')] = writer._add_object(stream)
        page.rotate(i % 4 * 90)
    writer.add_annotation(1, Text(rect=(10, 20, 30, 40), text='中文便签😀'))
    writer.add_annotation(1, Rectangle((40, 50, 120, 170)))
    writer.add_outline_item(title='目录', page_number=1)
    writer.set_page_label(0, 4, style='/r')
    writer.write(path)


def check():
    broker = packaged_broker()
    assert broker == Path(sys.executable).resolve().parents[1] / 'OmnoraOcrSandbox.exe'
    with tempfile.TemporaryDirectory(prefix='reader-check-') as directory:
        root = Path(directory)
        source = root / '私人阅读样本 甲.pdf'
        fixture(source)
        original = source.read_bytes()
        cache = root / '阅读缓存'
        cache.mkdir()
        reference = root / 'reference'
        reference.mkdir()
        base = dict(path=str(source), signature=revision(source), output=str(cache), requestId='private-request-id')
        actions = [
            dict(action='open'), dict(action='pages', pages=[3, 1, 0, 2]),
            dict(action='pages', pages=[4, 1, 4]), dict(action='page-labels'),
            dict(action='search', query='Omnora', start_page=1, end_page=3, whole_word=True),
            dict(action='text', page=1),
            dict(action='preflight', annotations=[dict(page=1, kind='highlight', rect=[10, 30, 2000, 4000])],
                 bookmarks=[dict(page=3, title='重点')], existing_edits=[
                     dict(operation='text', page=1, index=0, text='新便签'),
                     dict(operation='remove', page=1, index=1)]),
        ]
        with closing(pdfium.PdfDocument(str(source))) as document:
            expected = [read_view(document, source, dict(req, output=str(reference))) for req in actions]
        assert len(expected[4]['matches']) == 3 and expected[5]['text'] == 'Omnora page 1'
        assert expected[1]['pages'][1]['annotations'][0]['text'] == '中文便签😀'
        assert expected[3]['labels'] == ['i', 'ii', 'iii', 'iv', 'v']
        assert expected[6]['existing_edited'] == expected[6]['existing_removed'] == 1
        workspaces = []
        run = Context.run

        def trace(ctx, args, **kw):
            assert args[0] == broker and args[-2:] == ['reader', '.pdf']
            folder = kw['cwd']
            workspaces.append(folder)
            request = json.loads((folder / 'request.json').read_bytes())
            assert not {'requestId', 'output', 'path', 'signature'} & request.keys()
            assert source.name not in str(args) and source.name not in str(request)
            if request['action'] == 'export-notes':
                assert request == {'action': 'export-notes'}
            return run(ctx, args, **kw)

        with patch.object(Context, 'run', trace), patch.object(pdfium, 'PdfDocument', side_effect=AssertionError):
            started = perf_counter()
            merged = read_pdf(dict(base, action='open', initial_page=1))
            assert len(workspaces) == 1 and not workspaces[0].exists()
            assert merged == dict(expected[0], signature=base['signature'], pages=[expected[1]['pages'][1]])
            page = cache / 'page-1.png'
            assert page.read_bytes() == (reference / page.name).read_bytes()
            elapsed = perf_counter() - started
            print(f'PASS open with first view in one parser {elapsed:.2f}s', flush=True)
            split_cache = root / 'two-requests'
            split_cache.mkdir()
            started = perf_counter()
            read_pdf(dict(base, action='open'))
            read_pdf(dict(base, action='pages', pages=[1], output=str(split_cache)))
            elapsed = perf_counter() - started
            assert len(workspaces) == 3 and not any(folder.exists() for folder in workspaces)
            assert page.read_bytes() == (split_cache / page.name).read_bytes()
            print(f'PASS identical separate open and page {elapsed:.2f}s', flush=True)
            workspaces.clear()
            for req, ref in zip(actions, expected, strict=True):
                started = perf_counter()
                actual = read_pdf(dict(base, **req))
                assert actual == dict(ref, signature=base['signature']), req
                if req['action'] == 'pages':
                    for row in actual['pages']:
                        with Image.open(cache / row['image']) as image, Image.open(reference / row['image']) as saved:
                            assert image.size == saved.size and image.convert('RGB').tobytes() == saved.convert('RGB').tobytes()
                assert not workspaces[-1].exists()
                print(f"PASS {req['action']} {perf_counter() - started:.2f}s", flush=True)
            notes = read_pdf(dict(base, action='export-notes', annotations=[], bookmarks=actions[-1]['bookmarks']))
            assert '重点' in (cache / notes['export']).read_text('utf-8')
            assert len(workspaces) == 8 and not any(folder.exists() for folder in workspaces)
            print('PASS notes stay outside parser, all workspaces removed', flush=True)

            other = root / '另一份.pdf'
            writer = PdfWriter()
            writer.add_blank_page(180, 220)
            writer.write(other)
            assert read_pdf(dict(path=str(other), action='open'))['sizes'] == [[180, 220]]
            try:
                read_pdf(dict(base, action='pages', path=str(other), pages=[0]))
            except ValueError as exc:
                assert '变化' in str(exc) and len(workspaces) == 9
            else:
                raise AssertionError('stale signature accepted')
            print('PASS document switch and stale signature rejection', flush=True)

            damaged = root / '损坏.pdf'
            damaged.write_bytes(b'%PDF-1.7\ntruncated')
            locked = root / '加密.pdf'
            writer.encrypt('test-only')
            writer.write(locked)
            for pdf, hint in ((damaged, '异常'), (locked, '解密')):
                try:
                    read_pdf(dict(path=str(pdf), action='open'))
                except ValueError as exc:
                    assert hint in str(exc), exc
                else:
                    raise AssertionError('unexpected open')
            print('PASS damaged and encrypted inputs', flush=True)

        def cancel(ctx, args, **kw):
            kw['poll'] = lambda: setattr(ctx, 'cancel', source)
            return trace(ctx, args, **kw)

        empty = root / 'cancel'
        empty.mkdir()
        with patch.object(Context, 'run', cancel):
            try:
                read_pdf(dict(base, action='pages', pages=[4], output=str(empty)))
            except Cancelled:
                assert len(workspaces) == 12 and not any(folder.exists() for folder in workspaces)
                assert not list(empty.iterdir())
            else:
                raise AssertionError('ignored cancellation')
        assert source.read_bytes() == original
        print('PASS cancellation after launch, cache empty, source intact', flush=True)

        for action in ('export', 'export-match-pages', 'export-review-bundle'):
            req = dict(base, **actions[-1], pages=[1, 3])
            req['action'] = action
            workspaces.clear()
            with patch.object(Context, 'run', trace), patch.object(pdfium, 'PdfDocument', side_effect=AssertionError), \
                    patch('pypdf.PdfReader', side_effect=AssertionError):
                result = read_pdf(req)
            assert len(workspaces) == 2 and workspaces[0] != workspaces[1]
            assert not any(p.exists() for p in workspaces)
            out = cache / result['export']
            payload = out.read_bytes()
            assert result['size'] == len(payload)
            if action == 'export-review-bundle':
                with ZipFile(out) as archive:
                    assert set(archive.namelist()) == {'selected-pages.pdf', 'reading-notes.md', 'page-map.csv'}
                    assert '重点' in archive.read('reading-notes.md').decode('utf8')
                    assert archive.read('page-map.csv') == b'source_page,bundle_page\n2,1\n4,2\n'
                    payload = archive.read('selected-pages.pdf')
            copy = PdfReader(BytesIO(payload), strict=True)
            if action == 'export':
                assert len(copy.pages) == 5 and len(copy.pages[1]['/Annots']) == 2
                assert copy.pages[1]['/Annots'][0].get_object()['/Contents'] == '新便签'
                assert copy.pages[1]['/Annots'][1].get_object()['/Subtype'] == '/Highlight'
                assert copy.outline[-1][0].title == '重点'
            else:
                assert [p.rotation for p in copy.pages] == [90, 270]
                assert [p.extract_text() for p in copy.pages] == ['Omnora page 1', 'Omnora page 3']
                assert all('/Annots' not in p for p in copy.pages)
            assert source.read_bytes() == original
            print('PASS isolated generation and independent validation', action, flush=True)


if __name__ == '__main__':
    check()
