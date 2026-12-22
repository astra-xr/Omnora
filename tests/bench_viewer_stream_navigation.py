"""Near-tail overlapping matches in a synthetic 32 MiB document (warm file cache).
Run with the project Python: python tests/bench_viewer_stream_navigation.py [--repo OTHER_CHECKOUT]
Reads/bytes are logical worker requests, not physical disk I/O. CLI includes a fresh
process, JSON IPC and result serialization each time; timings are 3-run medians.
"""
import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    repo = parser.parse_args().repo.resolve()
    worker = str(repo / 'worker')
    sys.path.insert(0, worker)
    from formabox import viewer_stream as reader

    env = dict(os.environ, PYTHONPATH=worker, PYTHONDONTWRITEBYTECODE='1')
    cli = [sys.executable, '-B', '-X', 'utf8', '-m', 'formabox', 'document-viewer']
    with TemporaryDirectory(prefix='omnora-viewer-bench-') as temp:
        path = Path(temp) / 'near-tail.txt'
        block = b'x' * (65536 - 6) + b'ABABA\n'
        with path.open('wb') as stream:
            for _ in range(512):
                stream.write(block)
        size = path.stat().st_size
        revision = reader.read_stream(path)['stream']['revision']
        print('direction hit_offset logical_reads requested_bytes core_ms cli_ms')
        for direction, offset, expected in ((1, size - 5, size - 4), (-1, size - 4, size - 6)):
            opts = dict(mode='text', revision=revision, query='ABA', offset=offset, direction=direction)
            request = json.dumps(dict(path=str(path), **opts)).encode()
            core_ms, cli_ms = [], []
            original = reader._read

            def counted(source, start, end):
                nonlocal calls, total
                calls += 1
                total += end - start
                return original(source, start, end)

            for _ in range(3):
                calls = total = 0
                with patch.object(reader, '_read', counted):
                    start = perf_counter()
                    result = reader.read_stream(path, **opts)
                    core_ms.append(1000 * (perf_counter() - start))
                assert result['stream']['hitOffset'] == expected
                start = perf_counter()
                proc = subprocess.run(cli, input=request, capture_output=True, check=True,
                                      timeout=30, cwd=repo, env=env)
                cli_ms.append(1000 * (perf_counter() - start))
                assert json.loads(proc.stdout)['result']['stream']['hitOffset'] == expected
            print(direction, expected, calls, total, round(median(core_ms), 2), round(median(cli_ms), 2))


if __name__ == '__main__':
    main()
