"""Windows: lose a worker while its isolated fixture is running, then verify both exits."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def worker(broker, root):
    child = subprocess.Popen([broker, '--parser', '-I', '-B', '-X', 'utf8', '-m',
                              'formabox.office_guard', 'verify', '.pdf'], cwd=root,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(child.pid, flush=True)
    sys.stdin.readline()
    os._exit(44)


def check(broker):
    from formabox.core import Context
    from formabox.office_sandbox import copy_runtime, python_files
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    with tempfile.TemporaryDirectory(prefix='omnora-parser-') as folder:
        root = Path(folder)
        (root / 'out').mkdir()
        copy_runtime(Context(root), Path(sys.executable).parent, root / 'runtime', python_files)
        package = root / 'worker/formabox'
        package.mkdir(parents=True)
        (package / '__init__.py').touch()
        (package / 'office_guard.py').write_text(
            "import os,time,pathlib\npathlib.Path('out/pid').write_text(str(os.getpid()))\ntime.sleep(45)\n",
            encoding='ascii')
        with subprocess.Popen([sys.executable, '-B', __file__, broker, root], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as parent:
            handles = []
            try:
                broker_pid = int(parent.stdout.readline())
                for _ in range(150):
                    marker = root / 'out/pid'
                    if marker.exists() and marker.stat().st_size:
                        break
                    time.sleep(.1)
                for pid in (broker_pid, int(marker.read_text())):
                    handle = kernel.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
                    if not handle:
                        raise ctypes.WinError(ctypes.get_last_error())
                    handles.append(handle)
                    assert kernel.WaitForSingleObject(handle, 0) == 258
                parent.kill()
                parent.wait(timeout=5)
                assert all(kernel.WaitForSingleObject(h, 10000) == 0 for h in handles)
                print('PASS worker killed, broker and isolated child exited')
            finally:
                if parent.poll() is None:
                    parent.kill()
                for handle in handles:
                    kernel.CloseHandle(handle)


if __name__ == '__main__':
    if len(sys.argv) == 3:
        worker(Path(sys.argv[1]), Path(sys.argv[2]))
    check(Path(sys.argv[1]).resolve())
