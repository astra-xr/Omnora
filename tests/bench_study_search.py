"""Compare two trusted workers on the same disposable Chinese FTS5 cache.

Run `python tests/bench_study_search.py --baseline-worker <R13 tree>/worker`.
No network or real library. Times include the per-request worker process.
"""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


def query(directory, files, cache, term):
    request = {'query': term, 'libraryId': 'bench', 'paths': [str(files)]}
    env = {**os.environ, 'PYTHONPATH': str(directory), 'FORMABOX_LIBRARY_INDEX': str(cache)}
    env.pop('FORMABOX_PROJECT_INDEX', None)
    started = perf_counter()
    process = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'formabox', 'search-project'],
                             cwd=directory, input=json.dumps(request).encode(), capture_output=True,
                             env=env, timeout=90, check=True)
    elapsed = (perf_counter() - started) * 1000
    result = json.loads(process.stdout)['result']
    if result['skipped'] or not result['indexed'] or result['issues'] or result['scanned'] != 144:
        raise RuntimeError('incomplete search')
    return result, round(elapsed, 2)


def compare(baseline, candidate, root, rounds):
    files = root / '三科 讲义'
    files.mkdir()
    cache = root / '复习.sqlite'
    line = '大学数学笔记复习资料与讲义 School 2012 甲乙丙丁 按照第一步 开始验证\n'
    source = {}
    for i in range(144):
        path = files / f'{i}.txt'
        path.write_bytes((line * 900 + ('积分' if i % 15 == 0 else '')).encode())
        source[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    first, _ = query(baseline, files, cache, '积分')
    if first['reused'] or len(first['matches']) != 10:
        raise RuntimeError('unexpected initial index')
    results = {}
    for term, hits in [('积分', 10), ('数', 100), ('未有', 0), ('SCHOOL', 100)]:
        previous = None
        timings = {'baseline': [], 'candidate': []}
        implementations = [('baseline', baseline), ('candidate', candidate)]
        for run in range(rounds):
            for key, worker in implementations[::1 if run % 2 == 0 else -1]:
                result, ms = query(worker, files, cache, term)
                if previous is not None and result != previous:
                    raise RuntimeError('results differ between workers')
                if (result['reused'] != len(source) or len(result['matches']) != hits
                        or result['limited'] != (hits == 100)):
                    raise RuntimeError('cache reuse, search count or truncation mismatch')
                previous = result
                timings[key].append(ms)
        results[term] = {'matches': hits, 'samples_ms': timings,
                         'median_ms': {k: round(median(v), 2) for k, v in timings.items()}}
    if any(hashlib.sha256(path.read_bytes()).hexdigest() != digest for path, digest in source.items()):
        raise RuntimeError('an input changed')
    return {'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version, 'os': platform.system(),
            'files': len(source), 'input_bytes': sum(x.stat().st_size for x in source), 'results': results}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-worker', type=Path, required=True)
    parser.add_argument('--rounds', type=int, choices=range(2, 31), default=8)
    args = parser.parse_args()
    current = Path(__file__).resolve().parents[1] / 'worker'
    old = args.baseline_worker.resolve()
    if old == current or not (old / 'formabox' / '__main__.py').is_file():
        parser.error('Specify a different, trusted baseline worker source directory')
    with TemporaryDirectory() as scratch:
        print(json.dumps(compare(old, current, Path(scratch).resolve(), args.rounds), ensure_ascii=False, indent=2))
