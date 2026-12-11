"""Qt desktop benchmarks with fresh isolated profiles (Linux, OS cache retained)."""
import argparse
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time


def run(app, flag, work):
    with tempfile.TemporaryDirectory(dir=work) as folder:
        root = Path(folder)
        env = os.environ.copy()
        for key, name in (('XDG_CONFIG_HOME', 'config'), ('XDG_DATA_HOME', 'data'), ('XDG_CACHE_HOME', 'cache')):
            (root / name).mkdir()
            env[key] = str(root / name)
        started = time.perf_counter()
        with (root / 'log').open('wb') as log:
            child = subprocess.Popen([app, flag], env=env, stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 100
                while time.monotonic() < deadline:
                    pid, status, usage = os.wait4(child.pid, os.WNOHANG)
                    if pid:
                        child.returncode = os.waitstatus_to_exitcode(status)
                        break
                    time.sleep(.005)
                else:
                    raise RuntimeError(f'{flag} timed out')
            finally:
                if child.returncode is None:
                    child.kill()
                    child.wait()
        output = (root / 'log').read_text(errors='replace')
        if child.returncode:
            raise RuntimeError(f'{flag} exit {child.returncode}:\n{output}')
        return (time.perf_counter() - started) * 1000, usage.ru_maxrss / 1024, output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('app', type=Path)
    parser.add_argument('--scratch', type=Path)
    parser.add_argument('--mode', choices=('all', 'startup', 'pdf'), default='all')
    config = parser.parse_args()
    app = str(config.app.resolve())
    if config.mode in ('all', 'startup'):
        # The installed-app self-check exits only once the QML root and tool
        # catalog are ready. Timing includes process start and teardown.
        timings = [run(app, '--verify-install', config.scratch) for _ in range(8)][1:]
        print(f'fresh startup n={len(timings)} median={statistics.median(x[0] for x in timings):.2f} ms '
              f'max={max(x[0] for x in timings):.2f} ms; app peak RSS={max(x[1] for x in timings):.2f} MiB')
    if config.mode in ('all', 'pdf'):
        for i in range(3):
            _, peak, output = run(app, '--bench-pdf-pages', config.scratch)
            record = next(line for line in output.splitlines() if line.startswith('PDF_BENCH '))
            print(f'run={i+1} {record}; app peak RSS={peak:.2f} MiB')


if __name__ == '__main__':
    main()
