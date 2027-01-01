"""Reader boundary tests. Real AppContainer coverage lives in check_packaged_pdf_reader.py."""
import json
from pathlib import Path

from PIL import Image
from pypdf import PdfWriter
from pypdf.annotations import Text
import pytest

from formabox import pdf_reader_sandbox as sandbox, pdf_sandbox, pdfreader
from formabox.core import Cancelled, Context, EngineFailed, MissingDependency


@pytest.fixture
def document(tmp_path):
    source = tmp_path / '私人文档.pdf'
    writer = PdfWriter()
    writer.add_blank_page(160, 100)
    writer.add_blank_page(140, 110).rotate(90)
    writer.add_annotation(1, Text(rect=(10, 20, 30, 40), text='阅读😀'))
    writer.add_outline_item(title='第二页', page_number=1)
    writer.write(source)
    cache = tmp_path / 'cache'
    cache.mkdir()
    return dict(path=str(source), output=str(cache), signature=pdfreader.revision(source), requestId='private')


@pytest.fixture
def broker(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(pdf_sandbox, 'packaged_broker', lambda: tmp_path / 'broker.exe')
    monkeypatch.setattr(pdf_sandbox, 'copy_runtime', lambda *a, **kw: None)
    original = pdfreader.pdfium.PdfDocument

    def forbidden(*args, **kwargs):
        pytest.fail('parent opened PDF')

    monkeypatch.setattr(pdfreader.pdfium, 'PdfDocument', forbidden)

    def run(ctx, args, *, cwd, stdout_file, **kw):
        assert args[1] == '--parser' and args[-2:] == ['reader', '.pdf']
        request = json.loads((cwd / 'request.json').read_bytes())
        assert not request.keys() & {'path', 'output', 'signature', 'requestId'}
        calls.append((cwd, request))
        with monkeypatch.context() as stage:
            stage.chdir(cwd)
            stage.setattr(pdfreader.pdfium, 'PdfDocument', original)
            reply = pdfreader.staged_reader(Path('document.pdf'))
        stdout_file.write(json.dumps(reply).encode('ascii'))

    monkeypatch.setattr(Context, 'run', run)
    return calls


def test_combined_open_and_cached_read(document, broker):
    result = pdfreader.read_pdf(dict(document, action='open', initial_page=100))
    assert len(broker) == 1 and broker[0][1] == {'action': 'open', 'initial_page': 100}
    assert result['sizes'] == [[160, 100], [110, 140]]
    assert result['outline'][0]['page'] == 1
    page, = result['pages']
    assert page['image'] == 'page-1.png' and page['page'] == 1
    assert page['annotations'] == [dict(kind='便签', text='阅读😀', editable=True, index=0)]
    cache = Path(document['output'])
    with Image.open(cache / page['image']) as image:
        assert image.size == (330, 420)
    before = (cache / page['image']).stat().st_mtime_ns
    repeated = pdfreader.read_pdf(dict(document, action='pages', pages=[1, 0, 1]))
    assert [i['page'] for i in repeated['pages']] == [1, 0]
    assert (cache / page['image']).stat().st_mtime_ns == before
    assert not any(root.exists() for root, _ in broker)


def test_open_without_hint_and_read_actions(document, broker):
    request = dict(document)
    request.pop('output')
    assert 'pages' not in pdfreader.read_pdf(dict(request, action='open'))
    assert pdfreader.read_pdf(dict(request, action='page-labels'))['labels'] == []
    assert pdfreader.read_pdf(dict(request, action='text', page=0))['text'] == ''
    assert not pdfreader.read_pdf(dict(request, action='search', query='find'))['matches']
    marks = [dict(page=1, rect=[10, 20, 30, 40], kind='note', text='添加', private='omit')]
    changes = [dict(page=1, index=0, operation='remove', text='omit')]
    result = pdfreader.read_pdf(dict(request, action='preflight', annotations=marks, bookmarks=[],
                                     existing_edits=changes))
    assert result['annotations_added'] == result['existing_removed'] == 1
    assert 'omit' not in str(broker[-1][1])
    pdfreader.read_pdf(dict(document, action='export-notes', annotations=marks, bookmarks=[]))
    assert broker[-1][1] == {'action': 'export-notes'}
    assert len(broker) == 6 and not any(root.exists() for root, _ in broker)


@pytest.mark.parametrize('bad', [
    dict(action='pages', pages=[True]), dict(action='pages', pages=[0] * 5),
    dict(action='open', initial_page=-1), dict(action='text', page=False),
    dict(action='search', query='x', start_page=1, end_page=0),
    dict(action='preflight', annotations=[dict(kind='box', rect=[0, 0, 10001, 20], page=0)], bookmarks=[]),
    dict(action='preflight', annotations=[], bookmarks=[], existing_edits=[dict(page=0, index=80, operation='remove')]),
    dict(action='preflight', annotations=[], bookmarks=[], existing_edits=[dict(page=0, index=0, operation='remove')] * 2),
    dict(action='pages', pages=[1], signature='stale'),
])
def test_refuse_before_launch(document, broker, bad):
    with pytest.raises(ValueError):
        pdfreader.read_pdf(dict(document, **bad))
    assert not broker


def test_missing_broker_does_not_fall_back(document, broker, monkeypatch):
    def absent():
        raise MissingDependency('missing')
    monkeypatch.setattr(pdf_sandbox, 'packaged_broker', absent)
    with pytest.raises(MissingDependency):
        pdfreader.read_pdf(dict(document, action='open'))


@pytest.mark.parametrize('change', ['short', 'extra', 'source', 'cancel', 'collision'])
def test_partial_images_never_committed(document, broker, monkeypatch, change):
    cache = Path(document['output'])
    occupied = cache / 'page-1.png'
    run = Context.run

    def altered(ctx, args, **kwargs):
        run(ctx, args, **kwargs)
        raw = kwargs['cwd'] / 'out/pages.rgb'
        if change == 'short':
            raw.write_bytes(b'')
        elif change == 'extra':
            with raw.open('ab') as dest:
                dest.write(b'!')
        elif change == 'source':
            with Path(document['path']).open('ab') as dest:
                dest.write(b'\n% modified')
        elif change == 'cancel':
            ctx.cancel = raw
        else:
            occupied.write_bytes(b'keep')

    monkeypatch.setattr(Context, 'run', altered)
    with pytest.raises({'source': ValueError, 'cancel': Cancelled}.get(change, EngineFailed)):
        pdfreader.read_pdf(dict(document, action='pages', pages=[0, 1]))
    assert not broker[0][0].exists()
    if change == 'collision':
        assert list(cache.iterdir()) == [occupied] and occupied.read_bytes() == b'keep'
    else:
        assert not list(cache.iterdir())


def page(**options):
    return dict(dict(page=0, width=10, height=20, annotations=[]), **options)


@pytest.mark.parametrize('row', [
    page(page=False), page(width=1802), page(height=0), page(image='../unsafe.png'),
    page(annotations=[dict(index=0, editable=True, kind='矩形框', text='')]),
    page(annotations=[dict(index=80, editable=True, kind='便签', text='')]),
    page(annotations=[dict(index=1, editable=True, kind='便签', text='')] * 2),
    page(annotations=[dict(index=1, editable=True, kind='便签', text='x' * 4096)]),
])
def test_untrusted_page_reply(row):
    with pytest.raises(EngineFailed):
        sandbox.validate_reply([1, dict(pages=[row])], dict(action='pages', pages=[0]))


@pytest.mark.parametrize('req,result', [
    (dict(action='open'), dict(sizes=[[1, float('nan')]], outline=[])),
    (dict(action='open'), dict(sizes=[[1, 2]], outline=[], pages=[page()])),
    (dict(action='open', initial_page=0), dict(sizes=[[1, 2]], outline=[], pages=[page(page=1)])),
    (dict(action='open'), dict(sizes=[[1, 2]], outline=[dict(title='x', page=1, level=0)])),
    (dict(action='text', page=0), dict(text='x', page=0, truncated=False, signature='foreign')),
    (dict(action='page-labels'), dict(page_count=1, labels=['\u202eabc'])),
    (dict(action='search', query='x'), dict(matches=[dict(page=0, boxes=[[0, 1, 2, 10001]], snippet='x')],
                                         limited=False, start_page=0, end_page=0)),
    (dict(action='preflight', annotations=[], bookmarks=[]),
     dict(annotations_added=True, bookmarks_added=0, existing_removed=0, existing_edited=0)),
    (dict(action='preflight', annotations=[], bookmarks=[dict(title='越界', page=1)]),
     dict(annotations_added=0, bookmarks_added=1, existing_removed=0, existing_edited=0)),
])
def test_untrusted_reader_reply(req, result):
    with pytest.raises(EngineFailed):
        sandbox.validate_reply([1, result], req)


@pytest.mark.parametrize('action', ['export', 'export-match-pages', 'export-review-bundle'])
def test_copy_verifier_stages_only_generated_document(document, broker, action):
    source = Path(document['path'])
    before = source.read_bytes()
    request = dict(document, action=action, annotations=[], bookmarks=[dict(title='书签', page=1)], pages=[1])
    result = pdfreader.read_pdf(request)
    assert len(broker) == 2 and broker[1][1] == dict(action='verify-copy', selected=action != 'export')
    assert broker[0][0] != broker[1][0] and not any(root.exists() for root, _ in broker)
    if action != 'export':
        assert broker[0][1] == dict(action='extract-pages', pages=[1])
    target = Path(document['output']) / result['export']
    assert target.stat().st_size == result['size'] > 0
    with pytest.raises(FileExistsError):
        pdfreader.read_pdf(request)
    assert len(broker) == 2 and source.read_bytes() == before


@pytest.mark.parametrize('fault', ['cancel', 'timeout', 'modify', 'replace', 'delete', 'capacity',
                                   'race', 'corrupt', 'wrong-layout', 'write', 'flush', 'commit'])
def test_no_delivery_after_failure(document, broker, monkeypatch, fault):
    source = Path(document['path'])
    before = source.read_bytes()
    cache = Path(document['output'])
    target = cache / 'matched-pages.pdf'
    original = sandbox.run_reader

    def fail(*args, **kwargs):
        raise OSError(28, 'controlled test quota')

    def stage(ctx, program, root, data):
        if data['action'] == 'verify-copy':
            if fault == 'cancel':
                raise Cancelled()
            if fault == 'timeout':
                raise TimeoutError()
            if fault == 'modify':
                source.write_bytes(before + b'changed')
            if fault == 'replace':
                temp = source.with_suffix('.replacement')
                temp.write_bytes(before)
                temp.replace(source)
            if fault == 'delete':
                source.unlink()
            if fault == 'race':
                target.write_bytes(b'owned elsewhere')
            if fault == 'commit':
                if sandbox.os.name == 'nt':
                    monkeypatch.setattr(Path, 'rename', fail)
                else:
                    monkeypatch.setattr(sandbox.os, 'link', fail)
        reply = original(ctx, program, root, data)
        if data['action'] == 'extract-pages':
            if fault == 'corrupt':
                (root / 'out/matched-pages.pdf').write_bytes(b'bad')
            if fault == 'write':
                monkeypatch.setattr(sandbox, 'transfer_stable_file', fail)
        elif fault == 'wrong-layout':
            reply[1]['layout'][0][2] = 180
        return reply

    if fault == 'capacity':
        monkeypatch.setattr(pdf_sandbox.shutil, 'disk_usage', lambda root: type('Usage', (), {'free': 0})())
    if fault == 'flush':
        monkeypatch.setattr(sandbox.os, 'fsync', fail)
    monkeypatch.setattr(sandbox, 'run_reader', stage)
    with pytest.raises((ValueError, EngineFailed, Cancelled, OSError)):
        pdfreader.read_pdf(dict(document, action='export-match-pages', pages=[1]))
    assert not any(root.exists() for root, _ in broker)
    if fault == 'race':
        assert list(cache.iterdir()) == [target] and target.read_bytes() == b'owned elsewhere'
    else:
        assert not list(cache.iterdir())
    if fault not in ('modify', 'delete'):
        assert source.read_bytes() == before
