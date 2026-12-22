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


def query(directory, files, cache, term, count=144):
    request = {'query': term, 'paths': [str(files)]}
    env = {**os.environ, 'PYTHONPATH': str(directory)}
    env.pop('FORMABOX_LIBRARY_INDEX', None)
    env.pop('FORMABOX_PROJECT_INDEX', None)
    if cache is not None:
        request['libraryId'] = 'bench'
        env['FORMABOX_LIBRARY_INDEX'] = str(cache)
    started = perf_counter()
    process = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'formabox', 'search-project'],
                             cwd=directory, input=json.dumps(request).encode(), capture_output=True,
                             env=env, timeout=90, check=True)
    elapsed = (perf_counter() - started) * 1000
    result = json.loads(process.stdout)['result']
    if result['skipped'] or result['indexed'] != (cache is not None) or result['issues'] or result['scanned'] != count:
        raise RuntimeError('incomplete search')
    return result, round(elapsed, 2)


def peak_on_miss(directory, file, cache):
    # Measure a separate process, never mix allocator tracing with wall times.
    # RSS is in KiB on Linux; tracemalloc counts only Python allocations.
    sample = """
import json, os, sys, tracemalloc
from formabox.local_index import search_project
from formabox.library_index import LibraryIndex
tracemalloc.start()
result = search_project({'paths': [sys.argv[1]], 'query': '无此长词'}, library_index_path=sys.argv[2])
_, peak = tracemalloc.get_traced_memory()
rss = None
if sys.platform.startswith('linux'):
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps([result, peak, rss]))
"""
    completed = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', sample, str(file), str(cache)],
                               cwd=directory, env={**os.environ, 'PYTHONPATH': str(directory)},
                               capture_output=True, check=True, timeout=90)
    return json.loads(completed.stdout)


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
    def measure(label, term, hits, path=files, index=cache, count=144):
        previous = None
        timings = {'baseline': [], 'candidate': []}
        implementations = [('baseline', baseline), ('candidate', candidate)]
        for run in range(rounds):
            for key, worker in implementations[::1 if run % 2 == 0 else -1]:
                result, ms = query(worker, path, index, term, count)
                if previous is not None and result != previous:
                    raise RuntimeError('results differ between workers')
                if (result['reused'] != (count if index else 0) or len(result['matches']) != hits
                        or result['limited'] != (hits == 100)):
                    raise RuntimeError('cache reuse, search count or truncation mismatch')
                previous = result
                timings[key].append(ms)
        results[label] = {'matches': hits, 'samples_ms': timings,
                         'median_ms': {k: round(median(v), 2) for k, v in timings.items()}}

    for term, hits in [('积分', 10), ('数', 100), ('未有', 0), ('SCHOOL', 100), ('验证积分', 10), ('无此长词', 0)]:
        measure(term, term, hits)
    small = root / '独立小笔记.txt'
    small.write_bytes('计划：归档笔记'.encode('utf-16'))
    measure('无索引单个小TXT', '归档笔记', 1, small, None, 1)
    expanded = root / '不同语言.txt'
    expanded.write_text('Aßİﬃ' * 160_000 + 'TARGET', encoding='utf-8')
    expanded_cache = root / '不同语言.sqlite'
    first_expanded, _ = query(baseline, expanded, expanded_cache, 'target', count=1)
    if first_expanded['reused'] or len(first_expanded['matches']) != 1:
        raise RuntimeError('unexpected expanded-text index')
    measure('折叠展开后文末命中', 'target', 1, expanded, expanded_cache, 1)
    big = root / '大份讲义.txt'
    big.write_bytes(('普通数学笔记。' * 750_000).encode())
    big_cache = root / '大份讲义.sqlite'
    first_big, _ = query(baseline, big, big_cache, '无此长词', count=1)
    if first_big['reused'] or first_big['matches']:
        raise RuntimeError('unexpected big-text index')
    cold_metrics = {}
    prev = None
    for label, worker in [('baseline', baseline), ('candidate', candidate)]:
        reply, peak, rss = peak_on_miss(worker, big, big_cache)
        if (reply['scanned'] != 1 or reply['reused'] != 1 or reply['matches'] or reply['limited']
                or reply['skipped'] or reply['issues'] or (prev is not None and reply != prev)):
            raise RuntimeError('large warm noncandidate changed results')
        prev = reply
        cold_metrics[label] = {'python_traced_peak_B': peak, 'linux_peak_rss_KiB': rss}
    if any(hashlib.sha256(path.read_bytes()).hexdigest() != digest for path, digest in source.items()):
        raise RuntimeError('an input changed')
    return {'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version, 'os': platform.system(),
            'files': len(source), 'input_bytes': sum(x.stat().st_size for x in source), 'results': results,
            'warm_miss_large_file_bytes': big.stat().st_size, 'warm_miss_memory': cold_metrics}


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
