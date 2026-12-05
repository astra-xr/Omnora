import hashlib
import json
import os
from pathlib import Path
import sqlite3

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
import pytest

from formabox.core import execute, find_executable
from formabox.scan_library import INDEX, REPORT
from smoke_tools import text_pdf


def run_task(output, tool, inputs, **params):
    return execute(dict(tool=tool, inputs=list(map(str, inputs)), output=str(output), params=params),
                   lambda *_args, **_kwargs: None)


def run_tool(output, tool, inputs, **params):
    return list(map(Path, run_task(output, tool, inputs, **params)['files']))


def retry_scan(output, record, selected, report_hash):
    return run_task(output, 'pdf.scan_library', [record], retry_paths=json.dumps([str(selected)]),
                    retry_report_sha256=report_hash)


def lookup(output, index, query):
    result, = run_tool(output, 'file.index_search', [index], query=query, scope='content')
    return json.loads(result.read_text(encoding='utf-8'))['matches']


def test_independent_retry_carries_existing_copies_and_merges_index(tmp_path):
    original = tmp_path / '第一份.pdf'
    bad = tmp_path / '第二份.pdf'
    other = tmp_path / '第三份.pdf'
    text_pdf(original, 'Previously indexed document')
    for source in (bad, other):
        source.write_bytes(b'%PDF-1.7\ninvalid')
    output = tmp_path / 'results'
    initial = run_task(output, 'pdf.scan_library', [original, bad, other])
    index, record, copy = map(Path, initial['files'])
    assert index.name == INDEX and record.name == REPORT
    snapshot = json.loads(record.read_text(encoding='utf-8'))
    assert [entry['output'] is not None for entry in snapshot['documents']] == [True, False, False]
    assert all(entry.get('error') for entry in snapshot['documents'][1:])
    assert lookup(output, index, 'previously')[0]['openPath'] == str(copy)
    old_copy = copy.read_bytes()
    original.rename(tmp_path / 'moved-original.pdf')
    text_pdf(bad, 'Recovered searchable page')
    retry = retry_scan(output, record, bad, initial['details'][1]['scan_report_sha256'])
    new_index, new_record, carried, retried = map(Path, retry['files'])
    assert carried.read_bytes() == old_copy == copy.read_bytes()
    assert record.read_text(encoding='utf-8') != new_record.read_text(encoding='utf-8')
    remaining = json.loads(new_record.read_text(encoding='utf-8'))
    assert [entry['output'] is not None for entry in remaining['documents']] == [True, True, False]
    assert lookup(output, new_index, 'previously')[0]['openPath'] == str(carried)
    assert lookup(output, new_index, 'recovered')[0]['openPath'] == str(retried)
    assert 'search_origin' not in retry['details'][2]
    assert retry['details'][3]['search_origin']['path'] == str(bad)

    portable = tmp_path / '移动后的资料'
    new_index.parent.rename(portable)
    assert lookup(output, portable / INDEX, 'recovered')[0]['openPath'] == str(portable / retried.name)


def test_retry_revalidates_original_bytes_without_discarding_searchable_copies(tmp_path):
    same = tmp_path / '未变.pdf'
    changed = tmp_path / '已改.pdf'
    bad = tmp_path / '待重试.pdf'
    text_pdf(same, 'Original held steady')
    text_pdf(changed, 'My original document')
    bad.write_bytes(b'%PDF-1.7\ninvalid')
    output = tmp_path / 'results'
    initial = run_task(output, 'pdf.scan_library', [same, changed, bad])
    record = Path(initial['files'][1])
    report_hash = initial['details'][1]['scan_report_sha256']
    assert hashlib.sha256(record.read_bytes()).hexdigest() == report_hash

    before = changed.stat()
    content = changed.read_bytes()
    replacement = content.replace(b'My original document', b'My modified document')
    assert replacement != content and len(replacement) == len(content)
    changed.write_bytes(replacement)
    os.utime(changed, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert changed.stat().st_mtime_ns == before.st_mtime_ns
    text_pdf(bad, 'Recovered searchable page')

    retried = retry_scan(output, record, bad, report_hash)
    index, _, carried_same, carried_changed, _ = map(Path, retried['files'])
    assert retried['details'][2]['search_origin'] == initial['details'][2]['search_origin']
    assert 'search_origin' not in retried['details'][3]
    assert lookup(output, index, 'held steady')[0]['openPath'] == str(carried_same)
    assert lookup(output, index, 'original document')[0]['openPath'] == str(carried_changed)


def test_report_replacement_is_rejected_and_legacy_report_stays_retryable(tmp_path):
    good = tmp_path / 'original.pdf'
    bad = tmp_path / 'repair.pdf'
    text_pdf(good, 'Previously indexed document')
    bad.write_bytes(b'%PDF-1.7\ninvalid')
    output = tmp_path / 'results'
    initial = run_task(output, 'pdf.scan_library', [good, bad])
    record = Path(initial['files'][1])
    saved = record.read_bytes()
    report_hash = initial['details'][1]['scan_report_sha256']
    changed = saved.replace(b'"layout": "6"', b'"layout": "3"')
    stamp = record.stat()
    assert changed != saved and len(changed) == len(saved)
    record.write_bytes(changed)
    os.utime(record, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    text_pdf(bad, 'Recovered searchable page')
    before = set(output.iterdir())
    with pytest.raises(ValueError, match='扫描入库记录已变化'):
        retry_scan(output, record, bad, report_hash)
    assert set(output.iterdir()) == before

    unpinned = retry_scan(output, record, bad, '')
    assert 'search_origin' not in unpinned['details'][2]
    assert 'source_sha256' not in json.loads(Path(unpinned['files'][1]).read_bytes())['documents'][0]
    legacy = json.loads(saved)
    legacy['documents'][0].pop('source_sha256')
    record.write_text(json.dumps(legacy), encoding='utf-8')
    retried = retry_scan(output, record, bad, '')
    assert len(retried['files']) == 4
    assert 'search_origin' not in retried['details'][2]
    assert retried['details'][3]['search_origin']['path'] == str(bad)


def test_all_failures_keep_retry_record_and_reject_unrelated_sources(tmp_path):
    broken = tmp_path / '损坏.pdf'
    broken.write_bytes(b'%PDF-1.7\ninvalid')
    output = tmp_path / 'results'
    record, = run_tool(output, 'pdf.scan_library', [broken])
    assert record.name == REPORT and not (record.parent / INDEX).exists()
    other = tmp_path / 'other.pdf'
    text_pdf(other, 'A document unrelated to this batch')
    with pytest.raises(ValueError, match='只可重试'):
        run_tool(output, 'pdf.scan_library', [record], retry_paths=json.dumps([str(other)]))


def test_scan_index_rejects_non_sibling_path(tmp_path):
    original = tmp_path / '合规.pdf'
    text_pdf(original, 'Searchable content')
    output = tmp_path / 'results'
    index, _, _ = run_tool(output, 'pdf.scan_library', [original])
    with sqlite3.connect(index) as database:
        database.execute("UPDATE files SET path='../outside.pdf'")
    result, = run_tool(output, 'file.index_search', [index], query='合规', scope='filename')
    matches = json.loads(result.read_text(encoding='utf-8'))['matches']
    assert len(matches) == 1 and matches[0]['openPath'] == ''


@pytest.mark.skipif(not find_executable('tesseract'), reason='requires Tesseract')
def test_chinese_raster_pdf_search_keeps_page_number(tmp_path):
    candidates = [Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'Fonts' / 'simsun.ttc',
                  Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')]
    font_path = next((path for path in candidates if path.is_file()), None)
    if font_path is None:
        pytest.skip('requires a Chinese font for the raster fixture')
    from formabox.core import Context
    from formabox.imageops import ocr_engine
    from formabox.protocol import MissingDependency

    try:
        ocr_engine(Context(tmp_path), 'chi_sim')
    except MissingDependency:
        pytest.skip('requires Simplified Chinese OCR data')
    font = ImageFont.truetype(str(font_path), 75)
    with Image.new('RGB', (1400, 980), 'white') as first, Image.new('RGB', (1400, 980), 'white') as second:
        ImageDraw.Draw(second).text((130, 300), '中文资料搜索测试', font=font, fill='black')
        path = tmp_path / '实测扫描资料.pdf'
        first.save(path, save_all=True, append_images=[second], resolution=150)
    original = path.read_bytes()
    output = tmp_path / 'results'
    index, _, rendered = run_tool(output, 'pdf.scan_library', [path])
    assert len(PdfReader(rendered).pages) == 2 and path.read_bytes() == original
    rows = lookup(output, index, '资料搜索')
    assert [(row['page'], row['openPath']) for row in rows] == [(2, str(rendered))]
