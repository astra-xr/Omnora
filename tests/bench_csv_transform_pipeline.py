"""Linux comparison of independent, real CSV worker processes on generated data.

Usage: python tests/bench_csv_transform_pipeline.py BEFORE_TREE AFTER_TREE [--runs 5]
Uses this Python and the worker from each named checkout. No existing user file
is opened. Row counts, output hashes, counters and the source hashes are checked.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter


def write(path, headers, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inputs(root):
    metrics = [f'm{i:02d}' for i in range(40)]
    ids = ['编号', '年级', '班级', '学期', '城市']
    wide = root / '宽表.csv'
    write(wide, ids + metrics, (
        [f'{n:08d}', '一', '甲', '春', '杭州'] +
        [str((n + i) % 100) if i % 7 else '=1' for i in range(40)]
        for n in range(2500)))
    left, right = root / '左表.csv', root / '右表.csv'
    write(left, ['id', 'label', 'score'], (
        [str(n % 2500), '短文本' if n % 2 else '=1', str(n % 17)]
        for n in range(70000)))
    write(right, ['id', '地区', '状态', '类别', 'text'], (
        [str(i), '华北', '就绪', '普通', '表格'] for i in range(2000)))
    grouped = root / '组.csv'
    write(grouped, ['id', '额'], ((f'号{i:06d}', str(i % 1234)) for i in range(60000)))
    return [
        ('data.csv_unpivot', [wide], {'id_columns': json.dumps(ids), 'value_columns': json.dumps(metrics)}, 100001),
        ('data.csv_join', [left, right], {'left_keys': '["id"]', 'include_report': 'false'}, 70001),
        ('data.csv_group', [grouped], {'key_columns': '["id"]', 'sum_column': '额'}, 60001),
    ]


def run(tree, target, tool, paths, params, expected_rows):
    request = dict(tool=tool, inputs=list(map(str, paths)), params=params, output=str(target / 'out'))
    req = target / 'request.json'
    req.write_text(json.dumps(request, ensure_ascii=False), encoding='utf-8')
    with (target / 'log').open('w+') as log:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(tree / 'worker'),
                   PYTHONUTF8='1', OMP_THREAD_LIMIT='1', OPENBLAS_NUM_THREADS='1')
        start = perf_counter()
        with subprocess.Popen([sys.executable, '-B', '-m', 'formabox', 'run', '--request', str(req)],
                              stdout=log, stderr=subprocess.STDOUT, env=env, cwd=target) as child:
            _, status, stats = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = perf_counter() - start
        log.seek(0)
        text = log.read()
        if child.returncode:
            raise RuntimeError(text[-3000:])
    final = json.loads(text.splitlines()[-1])
    assert final['event'] == 'result' and len(final['files']) == 1
    path = Path(final['files'][0])
    with path.open(encoding='utf-8-sig', newline='') as f:
        assert sum(1 for _ in csv.reader(f)) == expected_rows
    return elapsed, stats.ru_maxrss / 1024, digest(path), final['details'][0][tool.removeprefix('data.')]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('before', type=Path)
    p.add_argument('after', type=Path)
    p.add_argument('--runs', type=int, default=5)
    a = p.parse_args()
    if not sys.platform.startswith('linux') or not 1 <= a.runs <= 30:
        p.error('Requires Linux wait4 RSS (KiB) and 1–30 repetitions.')
    trees = {'before': a.before.resolve(), 'after': a.after.resolve()}
    with tempfile.TemporaryDirectory(prefix='omnora-csv-perf-') as tmp:
        root = Path(tmp)
        cases = inputs(root)
        original = {path: digest(path) for _, paths, _, _ in cases for path in paths}
        for tool, paths, params, rows in cases:
            samples = {key: [] for key in trees}
            signature = None
            for rep in range(a.runs + 1):
                for key in (list(trees) if rep % 2 else list(trees)[::-1]):
                    with tempfile.TemporaryDirectory(dir=root) as out:
                        elapsed, mib, sha, details = run(trees[key], Path(out), tool, paths, params, rows)
                    if signature is None:
                        signature = sha, details
                    assert (sha, details) == signature, 'Output or summary differs'
                    if rep:
                        samples[key].append((elapsed, mib))
            print(json.dumps(dict(tool=tool, rows=rows - 1, samples=samples, sha256=signature[0],
                                  medians={key: [statistics.median(v) for v in zip(*items)]
                                           for key, items in samples.items()})), flush=True)
        assert all(digest(path) == sha for path, sha in original.items())


if __name__ == '__main__':
    main()
