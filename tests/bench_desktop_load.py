"""Linux: PYTHONPATH=worker python tests/bench_desktop_load.py build/bin/Omnora

Compare the real Qt reader with and without concurrent *external* engine load.
Not a measurement of queue scheduling, presentation FPS or physical input.
Needs Tesseract (eng), FFmpeg (libx264) and the project's Python dependencies.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep

from PIL import Image, ImageDraw, ImageFont
import pypdfium2 as pdfium

from bench_desktop_linux import run
from bench_library_fts import pdf_sample


def loads(root):
    pdf = root / 'book.pdf'
    pdf_sample(pdf, 'DOCUMENT PROCESSING TEST 2026')
    png = root / 'page.png'
    with Image.new('L', (1050, 650), 255) as page:
        ImageDraw.Draw(page).multiline_text((20, 20), 'DOCUMENT PROCESSING TEST 2026\n' * 10,
                                            font=ImageFont.load_default(size=38), fill=0)
        page.save(png)

    def ocr():
        text = subprocess.check_output(['tesseract', png, 'stdout', '-l', 'eng', '--psm', '6'],
                                       env={**os.environ, 'OMP_THREAD_LIMIT': '2'}, timeout=30)
        if b'DOCUMENT PROCESSING TEST' not in text:
            raise RuntimeError('OCR fixture not recognized')

    def encode():
        progress = subprocess.check_output([
            'ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=960x540:rate=25',
            '-frames:v', '25', '-c:v', 'libx264', '-threads', '2', '-preset', 'medium',
            '-progress', 'pipe:1', '-f', 'null', '-'], timeout=30)
        if b'frame=25' not in progress.splitlines() or b'progress=end' not in progress.splitlines():
            raise RuntimeError('Video fixture did not finish encoding')

    def render():
        with closing(pdfium.PdfDocument(str(pdf))) as document, closing(document[1]) as page:
            with closing(page.render(scale=3)) as image:
                if (image.width, image.height) != (1200, 1800):
                    raise RuntimeError('PDF fixture did not render')

    return {'ocr_pages': ocr, 'x264_clips': encode, 'pdf_renders': render}


def probe(app, root, jobs):
    stop = Event()
    counts = {key: 0 for key in jobs}

    def repeat(key, job):
        while not stop.is_set():
            job()
            counts[key] += 1

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(repeat, key, job) for key, job in jobs.items()]
        try:
            deadline = monotonic() + 45
            while not all(counts.values()):
                for task in futures:
                    if task.done():
                        task.result()
                if monotonic() > deadline:
                    raise TimeoutError('Background engines did not start')
                sleep(.01)
            start = counts.copy()
            _, peak, output = run(app, '--bench-pdf-pages', root)
            completed = {k: v - start[k] for k, v in counts.items()}
        finally:
            stop.set()
        for task in futures:
            task.result()
    if not all(completed.values()):
        raise RuntimeError(f'Insufficient engine overlap: {completed}')
    record = next(line for line in output.splitlines() if line.startswith('PDF_BENCH '))
    stats = dict(pair.split('=') for pair in record.split()[1:])
    if stats['n'] != '12' or stats['pages'] != '240':
        raise RuntimeError('Unexpected PDF benchmark sample size')
    return {'load_completions': completed, 'app_peak_mib': round(peak, 2),
            **{key: float(value) for key, value in stats.items() if key.endswith('_ms')}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    config = parser.parse_args()
    with TemporaryDirectory() as folder:
        root = Path(folder)
        jobs = loads(root)
        for turn in range(3):
            for group in (({}, jobs) if turn % 2 == 0 else (jobs, {})):
                print(json.dumps(probe(str(config.app.resolve()), root, group)), flush=True)
