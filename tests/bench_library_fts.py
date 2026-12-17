"""PYTHONPATH=worker python tests/bench_library_fts.py

Fresh SQLite FTS5 databases, not a cold OS cache. No real library is opened.
Timing covers search_project only, including validation and committing the cache.
"""
import json
import os
from pathlib import Path
import platform
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from formabox.core import Context
from formabox.local_index import search_project
from formabox.pdfconversion import write_word


def pdf_sample(path, label):
    with PdfWriter() as writer:
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                 NameObject('/Subtype'): NameObject('/Type1'),
                                 NameObject('/BaseFont'): NameObject('/Helvetica')})
        for text in ('Contents', label):
            page = writer.add_blank_page(width=400, height=600)
            page[NameObject('/Resources')] = DictionaryObject({
                NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
            stream = DecodedStreamObject()
            stream.set_data(f'BT /F1 14 Tf 30 500 Td ({text}) Tj ET'.encode('ascii'))
            page[NameObject('/Contents')] = writer._add_object(stream)
        writer.write(path)


def samples(root):
    ctx = Context(root)
    expected = set()
    for suffix, count, step in [('txt', 480, 24), ('docx', 64, 8), ('pdf', 48, 12)]:
        for number in range(count):
            path = root / f'样本-{number:03d}.{suffix}'
            hit = number % step == 0
            label = f'{"OMNORA" if hit else "FOLDER"} {number:03d}'
            if hit:
                expected.add((path.name, 2 if suffix == 'pdf' else None))
            if suffix == 'pdf':
                pdf_sample(path, label)
                continue
            text = label + '\n' + ''.join(f'学习笔记 {number:03d} section {i:03d} archive\n' for i in range(64))
            if suffix == 'txt':
                path.write_bytes(text.encode('utf-8'))
            else:
                write_word(ctx, path, [text])
    return expected


def rewrite(path, marker):
    before = path.stat()
    with path.open('r+b') as stream:
        stream.write(marker)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    if (after.st_size, after.st_mtime_ns, after.st_ino) != (before.st_size, before.st_mtime_ns, before.st_ino):
        raise RuntimeError('Fixture must preserve size, mtime and file identity')


def measure(root, rounds=5):
    sources = root / '资料'
    sources.mkdir()
    expected = samples(sources)
    changed = sources / '样本-001.txt'
    request = {'paths': [str(sources)], 'query': 'omnora'}
    results = []

    def check(phase, index, reused, hits):
        start = perf_counter()
        reply = search_project(request, library_index_path=index)
        elapsed = (perf_counter() - start) * 1000
        matches = reply['matches']
        if (reply['limited'] or reply['skipped'] or reply['issues'] or reply['scanned'] != 592
                or reply['indexed'] != bool(index) or reply['reused'] != reused or len(matches) != len(hits)
                or {(m['name'], m['page']) for m in matches} != hits
                or any('OMNORA' not in m['excerpt'] for m in matches)):
            raise RuntimeError(f'{phase}: invalid matches, page numbers, coverage, or reuse')
        row[phase] = round(elapsed, 3)

    for run in range(rounds):
        row = {}
        cache = root / f'library-{run}.sqlite'
        check('direct', None, 0, expected)
        check('fresh', cache, 0, expected)
        check('warm', cache, 592, expected)
        rewrite(changed, b'OMNORA')
        check('changed', cache, 591, expected | {(changed.name, None)})
        check('reused_change', cache, 592, expected | {(changed.name, None)})
        rewrite(changed, b'FOLDER')
        check('restored', cache, 591, expected)
        results.append(row)
    return {'python': platform.python_version(), 'platform': platform.system(), 'sqlite': sqlite3.sqlite_version,
            'files': 592, 'input_bytes': sum(f.stat().st_size for f in sources.iterdir()),
            'final_cache_bytes': cache.stat().st_size, 'samples_ms': results,
            'median_ms': {k: median(r[k] for r in results) for k in results[0]}}


if __name__ == '__main__':
    with TemporaryDirectory() as folder:
        print(json.dumps(measure(Path(folder).resolve()), indent=2))
