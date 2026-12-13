"""Run an already built Omnora executable, using its configured worker and Qt runtime."""
import hashlib, os, pathlib, platform, statistics, subprocess, sys, tempfile, time

exe = pathlib.Path(sys.argv[1]).resolve(strict=True)
print(platform.platform(), hashlib.sha256(exe.read_bytes()).hexdigest(), flush=True)
runs = []
for i in range(3):
    with tempfile.TemporaryDirectory() as d:
        env = os.environ.copy()
        for key in ('XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_CONFIG_HOME', 'HOME'):
            p = pathlib.Path(d, key)
            p.mkdir()
            env[key] = str(p)
        peak = 0
        with tempfile.TemporaryFile() as log:
            with subprocess.Popen([str(exe), '--bench-pdf-pages'], env=env, stdout=log, stderr=log) as child:
                start = time.monotonic()
                status = pathlib.Path(f'/proc/{child.pid}/status')
                while child.poll() is None:
                    if time.monotonic() - start > 180:
                        child.kill()
                        raise TimeoutError('PDF benchmark exceeded 180 seconds')
                    try:
                        for line in status.read_text().splitlines():
                            if line.startswith('VmHWM:'):
                                peak = max(peak, int(line.split()[1]))
                    except OSError:
                        pass
                    time.sleep(0.05)
            log.seek(0)
            output = log.read().decode(errors='replace')
        print(output, 'desktop RSS high-water MiB:', round(peak / 1024, 2) if peak else 'n/a', flush=True)
        if child.returncode or 'PDF_BENCH ' not in output:
            raise SystemExit('Benchmark failed or no metrics emitted')
        runs.append(dict(s.split('=') for s in output.split('PDF_BENCH ')[1].splitlines()[0].split()))
for key in ('open_ms', 'jump_median_ms', 'next_median_ms'):
    print(key, statistics.median(float(r[key]) for r in runs))
