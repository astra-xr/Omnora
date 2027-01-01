"""Fault injection on synthetic files. Never use the user's task directories."""
from contextlib import contextmanager
from pathlib import Path
import errno
import os
import subprocess
import sys
import json
import time

import pytest

from formabox import core, pdf_sandbox, privacyops


def request(root):
    source = root / '样本.txt'
    source.write_bytes(b'local fixture')
    return dict(tool='file.split', inputs=[str(source)], output=str(root / 'out'),
                output_commit_id='bc' * 16)


@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_forced_stop_at_directory_commit(tmp_path, boundary):
    req = request(tmp_path)
    marker = tmp_path / 'gate'
    child = """
from pathlib import Path
import json, sys, time
from formabox import core
req = json.loads(sys.argv[1])
real = Path.rename
def pause(path, target):
    if not path.name.startswith('.formabox-'):
        return real(path, target)
    if sys.argv[2] == 'after':
        real(path, target)
    Path(sys.argv[3]).touch()
    time.sleep(120)
    raise RuntimeError('gate expired')
Path.rename = pause
core.execute(req, lambda *a, **k: None)
"""
    env = dict(os.environ, PYTHONPATH=str(Path(core.__file__).resolve().parents[1]))
    with subprocess.Popen([sys.executable, '-B', '-c', child, json.dumps(req), boundary, str(marker)],
                          cwd=tmp_path, env=env, stdin=subprocess.DEVNULL) as process:
        try:
            end = time.monotonic() + 60
            while not marker.exists() and process.poll() is None and time.monotonic() < end:
                time.sleep(.05)
            assert marker.exists()
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
    final = tmp_path / 'out' / ('Omnora-' + req['output_commit_id'])
    if boundary == 'before':
        assert not final.exists()
        orphan, = (tmp_path / 'out').glob('.formabox-*')
        # The test fixture owns this tree. The application must not adopt a
        # staging directory solely because a receipt is present.
        assert (orphan / '.omnora-commit.json').is_file()
        core.execute(req)
        assert orphan.is_dir()
    else:
        with pytest.raises(FileExistsError):
            core.execute(req)
    receipt = json.loads((final / '.omnora-commit.json').read_text(encoding='utf-8'))
    assert receipt['task_id'] == req['output_commit_id']
    assert (final / receipt['outputs'][1]['path']).read_bytes() == b'local fixture'


@pytest.mark.parametrize('stage', ['create', 'write', 'flush', 'rename', 'receipt'])
def test_no_partial_delivery(tmp_path, monkeypatch, stage):
    req = request(tmp_path)
    def fault(*args, **kwargs):
        raise OSError(errno.ENOSPC, 'test quota')
    with monkeypatch.context() as m:
        target, key = {'create': (core.tempfile, 'mkdtemp'), 'write': (core.json, 'dump'),
                       'flush': (os, 'fsync'), 'rename': (Path, 'rename'),
                       'receipt': (__import__('formabox.file_snapshot', fromlist=['']), 'transfer_stable_file')}[stage]
        m.setattr(target, key, fault)
        with pytest.raises(OSError) as exc:
            core.execute(req)
        assert exc.value.errno == errno.ENOSPC
    assert not list((tmp_path / 'out').iterdir())
    assert (tmp_path / '样本.txt').read_bytes() == b'local fixture'
    assert len(core.execute(req)['files']) == 2


@pytest.mark.parametrize('swap', ['folder', 'file'])
def test_replacement_at_delivery_is_never_removed(tmp_path, monkeypatch, swap):
    req = request(tmp_path)
    output = tmp_path / 'out'
    @contextmanager
    def replace():
        nonlocal sentinel
        folder, = output.glob('.formabox-*')
        if swap == 'folder':
            folder.rename(tmp_path / 'ours')
            folder.mkdir()
            sentinel = folder / 'someone-else'
        else:
            sentinel = next(p for p in folder.iterdir() if p.name != '.omnora-commit.json')
            sentinel.rename(tmp_path / 'ours')
        sentinel.write_bytes(b'foreign')
        yield
    sentinel = None
    monkeypatch.setattr(core, 'nullcontext', replace)
    with pytest.raises(RuntimeError, match='停止交付'):
        core.execute(req)
    assert sentinel.read_bytes() == b'foreign'
    assert not list(output.glob('Omnora-*'))


def test_parser_retries_busy_dll_without_losing_cancellation(monkeypatch):
    remove = pdf_sandbox.shutil.rmtree
    attempts = []
    def busy(path):
        attempts.append(path)
        if len(attempts) == 1:
            raise PermissionError('mapped DLL')
        return remove(path)
    monkeypatch.setattr(pdf_sandbox.shutil, 'rmtree', busy)
    with pytest.raises(core.Cancelled), pdf_sandbox._parser_directory() as folder:
        (folder / 'mapped.dll').touch()
        raise core.Cancelled()
    assert attempts == [folder, folder] and not folder.exists()


@pytest.mark.parametrize('damage', ['tag', 'append', 'truncate', 'header', 'password'])
def test_ciphertext_only_before_authentication(tmp_path, monkeypatch, damage):
    source = tmp_path / 'sample'
    payload = os.urandom(1024 * 1024 + 1)
    source.write_bytes(payload)
    ctx = core.Context(tmp_path)
    params = dict(password='synthetic fixture')
    encrypted, = privacyops.encrypt(ctx, [source], params)
    data = bytearray(encrypted.read_bytes())
    if damage == 'append':
        data.extend(b'extra')
    elif damage == 'truncate':
        data.pop()
    elif damage == 'password':
        params['password'] += '?'
    else:
        data[8 if damage == 'header' else -1] ^= 1
    encrypted.write_bytes(data)
    temp = privacyops.tempfile.TemporaryFile
    snapshots = []
    @contextmanager
    def observe(*args, **kwargs):
        with temp(*args, **kwargs) as stream:
            try:
                yield stream
            finally:
                stream.seek(0)
                snapshots.append(stream.read())
    monkeypatch.setattr(privacyops.tempfile, 'TemporaryFile', observe)
    with pytest.raises(ValueError):
        privacyops.decrypt(ctx, [encrypted], params)
    assert snapshots == [data[len(privacyops.MAGIC) + 28:]]
    assert set(tmp_path.iterdir()) == {source, encrypted}
