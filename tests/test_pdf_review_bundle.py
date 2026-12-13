"""The review bundle is one atomic, local, selected-page artifact."""
from io import BytesIO
import os
import tempfile
from zipfile import ZipFile

import pytest
from pypdf import PdfReader

from formabox.pdfreader import read_pdf
from test_pdf_match_pages_export import match_pages  # noqa: F401 - imported fixture


@pytest.mark.parametrize('action', ['export-review-bundle', 'export-match-pages', 'export-notes'])
def test_denied_export_fails_on_first_write_and_can_retry(match_pages, monkeypatch, action):
    source, out, args = match_pages
    args.update(action=action, annotations=[], bookmarks=[dict(page=0, title='复习')])
    before = source.read_bytes()
    denied = []

    def deny(path, *args, **kwargs):
        denied.append(path)
        raise PermissionError('blocked export')

    with monkeypatch.context() as patch:
        patch.setattr(tempfile, 'TMP_MAX', 3)
        patch.setattr(os, 'mkdir' if action == 'export-review-bundle' else 'open', deny)
        with pytest.raises(PermissionError, match='blocked export'):
            read_pdf(args)
    assert len(denied) == 1 and not list(out.iterdir())
    result = read_pdf(args)
    assert (out / result['export']).stat().st_size == result['size']
    assert source.read_bytes() == before


def test_review_zip_contents_and_privacy(match_pages):
    source, out, args = match_pages
    original = source.read_bytes()
    args.update(action='export-review-bundle',
                annotations=[dict(page=2, kind='note', color='yellow', rect=[500, 500, 1000, 1000], text='选中复习稿')],
                bookmarks=[dict(page=0, title='保留书签'), dict(page=1, title='UNSELECTED_DRAFT_ONLY')],
                existing_edits=[dict(page=0, index=1, operation='text', text='SOURCE_EDIT_ONLY')],
                include_source_name=True)
    result = read_pdf(args)
    target = out / 'reading-review.zip'
    assert result == dict(export=target.name, size=target.stat().st_size, pages=[0, 2],
                          page_count=2, signature=args['signature'])
    with ZipFile(target) as z:
        assert z.testzip() is None
        assert z.namelist() == ['selected-pages.pdf', 'reading-notes.md', 'page-map.csv']
        notes = z.read('reading-notes.md').decode()
        assert '保留书签' in notes and '选中复习稿' in notes
        assert 'UNSELECTED_DRAFT_ONLY' not in notes and 'SOURCE_EDIT_ONLY' not in notes
        assert source.name not in notes and str(source) not in notes
        assert z.read('page-map.csv') == b'source_page,bundle_page\n1,1\n3,2\n'
        pdf = PdfReader(BytesIO(z.read('selected-pages.pdf')))
        assert [p.extract_text().strip() for p in pdf.pages] == ['HIT_FIRST', 'HIT_THIRD']
        assert pdf.pages[1].rotation == 90 and not pdf.attachments and not pdf.outline
    assert source.read_bytes() == original and list(out.iterdir()) == [target]


def test_review_bundle_empty_notes_and_rejected_export_has_no_side_effects(match_pages):
    source, out, args = match_pages
    args['action'] = 'export-review-bundle'
    target = out / read_pdf(args)['export']
    before = target.read_bytes()
    with ZipFile(target) as z:
        assert '没有本次新增' in z.read('reading-notes.md').decode()
    with pytest.raises(ValueError):
        read_pdf(dict(args, pages=[2, 0]))
    with pytest.raises(ValueError):
        read_pdf(dict(args, annotations=[dict(page=0)]))
    with pytest.raises(ValueError, match='已变化'):
        read_pdf(dict(args, signature='gone'))
    assert list(out.iterdir()) == [target] and target.read_bytes() == before


def test_review_bundle_unicode_long_source_and_blocked_destination(tmp_path, match_pages):
    source, out, args = match_pages
    from formabox.core import extended_path
    folder = tmp_path.joinpath(*[('复习资料_' + str(i)) * 10 for i in range(6)])
    extended_path(folder).mkdir(parents=True)
    long_source = folder / '课堂 讲义 📖.pdf'
    content = source.read_bytes()
    extended_path(long_source).write_bytes(content)
    assert len(str(long_source)) > 260
    request = dict(args, path=str(long_source), action='export-review-bundle',
                   signature=read_pdf(dict(path=str(long_source), action='open'))['signature'])
    blocked = out / 'existing-file'
    blocked.write_bytes(b'unchanged')
    with pytest.raises((OSError, ValueError)):
        read_pdf(dict(request, output=str(blocked)))
    assert blocked.read_bytes() == b'unchanged' and list(out.iterdir()) == [blocked]
    target = out / read_pdf(request)['export']
    assert target.is_file() and extended_path(long_source).read_bytes() == content
