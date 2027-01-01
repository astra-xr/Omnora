"""Offline hygiene checks for the unsigned local Windows native package.

Report categories and ordinal entry numbers only. No paths or matched content
are included, even when the input itself contains sensitive names.
"""
import argparse
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile


def findings(name, stream):
    item = PurePosixPath(name.replace('\\', '/').lower())
    if (item.suffix in {'.pfx', '.p12', '.kdbx', '.sqlite', '.sqlite3', '.key', '.dmp'}
            or item.name in {'.env', '.netrc', 'cookies', 'login data', 'history', 'id_rsa', 'id_ed25519'}
            or {'.ssh', '.git', '.aws', 'user data'} & set(item.parts)):
        yield 'private-file-name'
    tail = b''
    detected = set()
    while block := stream.read(1024 * 1024):
        content = tail + block
        if b'PRIVATE KEY-----' in content and re.search(
                rb'-----BEGIN (?:[A-Z0-9 ]{0,32})PRIVATE KEY-----\s+[A-Za-z0-9+/=]{32}', content):
            detected.add('private-key')
        if b'gh' in content and re.search(rb'(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{35,}', content):
            detected.add('credential-pattern')
        if b'AKIA' in content and re.search(rb'AKIA[A-Z0-9]{16}', content):
            detected.add('access-key-pattern')
        tail = content[-192:]
    yield from sorted(detected)


def audit(executable):
    issues = []
    count = 0
    with ZipFile(executable) as archive:
        entries = archive.infolist()
        if not entries or len(entries) > 100000 or sum(x.file_size for x in entries) > 8 * 1024**3:
            raise ValueError('Unexpected package size')
        for count, item in enumerate(entries, 1):
            with archive.open(item) as source:
                issues.extend((count, category) for category in findings(item.filename, source))
    return count, issues


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('installer', type=Path)
    files, hits = audit(parser.parse_args().installer)
    print('Payload entries:', files, 'findings:', len(hits))
    for number, kind in hits:
        print(number, kind)
    raise SystemExit(bool(hits))
