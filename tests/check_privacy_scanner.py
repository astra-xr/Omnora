"""Use generated non-credentials to exercise the offline package scanner."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_package_privacy import audit, findings


def main():
    assert list(findings('normal.txt', BytesIO(b'no private material'))) == []
    assert list(findings('a/.env', BytesIO())) == ['private-file-name']
    with TemporaryDirectory() as folder:
        fixture = Path(folder) / 'fixture.zip'
        with ZipFile(fixture, 'w') as z:
            z.writestr('a', b'.' * (1024**2 - 5) + b'-----BEGIN PRIVATE KEY-----\n' + b'x' * 48)
            z.writestr('b', b'ghp_' + b'a' * 40)
            z.writestr('c', b'AKIA' + b'A' * 16)
            z.writestr('d', b'ordinary contents')
        assert audit(fixture) == (4, [(1, 'private-key'), (2, 'credential-pattern'), (3, 'access-key-pattern')])
    print('PASS clean entry, private path, split marker and generated credential patterns')


if __name__ == '__main__':
    main()
