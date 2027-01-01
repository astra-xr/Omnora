"""Exercise two local Windows builds with synthetic files and ephemeral credentials."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile


def worker(package, *args, password=None):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('PYTHON', 'FORMABOX_'))}
    data = json.dumps({'password': password}).encode() if password else b''
    return subprocess.run([package / 'python/python.exe', '-B', '-X', 'utf8', '-m', 'formabox', *args],
                          cwd=package, env=env, input=data, capture_output=True, timeout=240)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


def apply(package, mode, source, folder, password, *, rejection=False):
    folder.mkdir()
    result = worker(package, 'apply', 'privacy.' + mode, '-i', source, '-o', folder,
                    '--params-stdin', password=password)
    if password.encode() in result.stdout + result.stderr:
        raise RuntimeError('Credential appeared in subprocess output')
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if rejection:
        if (not result.returncode or not events or events[-1].get('event') != 'error'
                or any(folder.iterdir())):
            raise RuntimeError('Invalid input was not cleanly rejected')
        return
    if result.returncode or not events or events[-1].get('event') != 'result':
        raise RuntimeError(f'{mode} did not complete')
    output, = events[-1]['files']
    path = Path(output).resolve(strict=True)
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise RuntimeError('Unexpected publication path')
    return path


def check(writer, reader, size):
    with tempfile.TemporaryDirectory(prefix='万象 兼容测试 ') as directory:
        root = Path(directory)
        source = root / '原件 样本.bin'
        with source.open('xb') as f:
            for _ in range(size):
                f.write(os.urandom(1024 * 1024))
            f.write(b'boundary')
        original = digest(source)
        password = secrets.token_urlsafe(24)
        encrypted = apply(writer, 'encrypt', source, root / 'encrypted', password)
        stored = digest(encrypted)
        restored = apply(reader, 'decrypt', encrypted, root / 'restored', password)
        if digest(restored) != original:
            raise RuntimeError('Round trip mismatch')
        apply(reader, 'decrypt', encrypted, root / 'wrong', secrets.token_urlsafe(24), rejection=True)
        truncated = root / 'truncated.fbx'
        with encrypted.open('rb') as src, truncated.open('xb') as dst:
            dst.write(src.read(80))
        apply(reader, 'decrypt', truncated, root / 'damaged', password, rejection=True)
        if digest(source) != original or digest(encrypted) != stored:
            raise RuntimeError('Input changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('packages', nargs=2, type=Path)
    parser.add_argument('--mib', type=int, default=8)
    args = parser.parse_args()
    if not 1 <= args.mib <= 1024:
        parser.error('Choose 1 to 1024 MiB')
    packages = [p.resolve(strict=True) for p in args.packages]
    versions = []
    for package in packages:
        process = worker(package, '--version')
        process.check_returncode()
        versions.append(process.stdout.decode().strip())
    if not all(versions) or versions[0] == versions[1]:
        parser.error('Two distinct versions are required')
    for a, b in ((0, 1), (1, 0)):
        check(packages[a], packages[b], args.mib)
        print(f'{versions[a]} -> {versions[b]}: {args.mib} MiB + 8 bytes, round trip, '
              'wrong password, truncated input, original preservation passed')
