"""Run the installed Windows browser self-test in a disposable, bounded process tree.

The extra Job is a test fixture. Report surviving browser processes separately
from the application's own exit status. Never enumerate or kill by browser name.
"""
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


class BasicLimits(ct.Structure):
    _fields_ = [
        ('process_time', ct.c_int64), ('job_time', ct.c_int64), ('flags', wt.DWORD),
        ('min_ws', ct.c_size_t), ('max_ws', ct.c_size_t), ('count', wt.DWORD),
        ('affinity', ct.c_size_t), ('priority', wt.DWORD), ('scheduling', wt.DWORD),
    ]


class Limits(ct.Structure):
    _fields_ = [('basic', BasicLimits), ('io', ct.c_uint64 * 6), ('memory', ct.c_size_t * 4)]


class Accounting(ct.Structure):
    _fields_ = [('times', ct.c_int64 * 4), ('faults', wt.DWORD), ('total', wt.DWORD),
                ('active', wt.DWORD), ('terminated', wt.DWORD)]


def check(app, scratch):
    kernel = ct.WinDLL('kernel32', use_last_error=True)

    def bind(name, result, *args):
        func = getattr(kernel, name)
        func.argtypes, func.restype = args, result

        def call(*values):
            value = func(*values)
            if not value:
                raise ct.WinError(ct.get_last_error())
            return value
        return call

    close = bind('CloseHandle', wt.BOOL, wt.HANDLE)
    assign = bind('AssignProcessToJobObject', wt.BOOL, wt.HANDLE, wt.HANDLE)
    configure = bind('SetInformationJobObject', wt.BOOL, wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD)
    query = bind('QueryInformationJobObject', wt.BOOL, wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD, ct.c_void_p)
    stop = bind('TerminateJobObject', wt.BOOL, wt.HANDLE, wt.UINT)
    job = bind('CreateJobObjectW', wt.HANDLE, ct.c_void_p, wt.LPCWSTR)(None, None)
    stats = Accounting()

    def active():
        query(job, 1, ct.byref(stats), ct.sizeof(stats), None)
        return stats.active

    try:
        limits = Limits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        configure(job, 9, ct.byref(limits), ct.sizeof(limits))
        env = dict(os.environ, TEMP=scratch, TMP=scratch, USERPROFILE=scratch,
                   APPDATA=scratch, LOCALAPPDATA=scratch, QT_FORCE_STDERR_LOGGING='1')
        env.pop('OMNORA_TEST_HANDOFF', None)
        # Child cannot start the UI before its process handle is in our Job.
        with subprocess.Popen([sys.executable, '-I', '-B', __file__, '--child', str(app)],
                              stdin=subprocess.PIPE, env=env, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            try:
                assign(job, int(proc._handle))
                proc.communicate(input=b'1', timeout=340)
            finally:
                if proc.poll() is None:
                    proc.kill()
        deadline = time.monotonic() + 12
        while active() and time.monotonic() < deadline:
            time.sleep(.25)
        remaining = active()
        print('Self-test exit', proc.returncode, 'remaining processes after grace period', remaining, flush=True)
        if remaining:
            stop(job, 1)
        deadline = time.monotonic() + 15
        while active():
            if time.monotonic() > deadline:
                raise TimeoutError('browser fixture did not drain')
            time.sleep(.1)
        print('Test job empty, total processes', stats.total, flush=True)
        return proc.returncode or (2 if remaining else 0)
    finally:
        close(job)


if __name__ == '__main__':
    if os.name != 'nt' or sys.maxsize <= 2**32:
        sys.exit('Windows x64 required')
    if sys.argv[1] == '--child':
        if sys.stdin.buffer.read(1) != b'1':
            sys.exit(3)
        exe = Path(sys.argv[2])
        sys.exit(subprocess.call([exe, '--verify-shiguang'], cwd=exe.parent, stdin=subprocess.DEVNULL))
    exe = (Path(sys.argv[1]) / 'Omnora.exe').resolve(strict=True)
    directory = tempfile.mkdtemp(prefix='omnora-browser-test-')
    scratch = Path(directory)
    identity = scratch.stat(follow_symlinks=False)
    try:
        status = check(exe, directory)
    finally:
        # Job accounting can reach zero before Windows finishes releasing
        # mapped browser cache files. Allow those handles to drain.
        deadline = time.monotonic() + 30
        while scratch.exists():
            if not os.path.samestat(identity, scratch.stat(follow_symlinks=False)):
                raise RuntimeError('test directory changed')
            try:
                shutil.rmtree(scratch)
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.5)
    print('Disposable browser directory removed')
    sys.exit(status)
