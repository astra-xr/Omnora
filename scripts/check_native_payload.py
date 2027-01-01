"""Offline reconciliation of an Omnora native installer and a staged CycloneDX BOM."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile


def check(setup, root, bom):
    data = json.loads(bom.read_text(encoding='utf-8'))
    if data.get('bomFormat') != 'CycloneDX' or data.get('specVersion') != '1.6':
        raise ValueError('需要 CycloneDX 1.6')
    expected = {}
    for item in data['components']:
        if item['type'] != 'file' or item['bom-ref'].startswith('embedded:'):
            continue
        name = item['name']
        if name in expected:
            raise ValueError('清单中的文件名重复')
        digest, = [h['content'] for h in item['hashes'] if h['alg'] == 'SHA-256']
        expected[name] = digest
    names = set(expected)
    def match(name, digest):
        if expected.pop(name, None) != digest:
            raise ValueError('安装包文件与清单不一致 ' + name)
    with setup.open('rb') as raw:
        raw.seek(-16, 2)
        tag, packed = struct.unpack('<8sQ', raw.read(16))
        offset = raw.tell() - packed - 16
        if tag != b'OMNORAZ1' or not 0 < offset <= 64 * 1024**2:
            raise ValueError('安装包尾部标记或存根长度异常')
        raw.seek(0)
        match('Uninstall.exe', hashlib.sha256(raw.read(offset)).hexdigest())
        with ZipFile(raw) as archive:
            if min(info.header_offset for info in archive.infolist()) != offset:
                raise ValueError('安装包偏移量异常')
            for info in archive.infolist():
                if info.filename not in expected or info.is_dir():
                    raise ValueError('清单外或重复的安装文件 ' + info.filename)
                with archive.open(info) as stream:
                    match(info.filename, hashlib.file_digest(stream, 'sha256').hexdigest())
    match('.omnora-native-local', hashlib.sha256(b'local').hexdigest())
    inventory = '.omnora-native-files'
    content = (root / inventory).read_bytes()
    match(inventory, hashlib.sha256(content).hexdigest())
    tag, *files = content.decode('utf-8').splitlines()
    if (tag != 'Omnora managed files 1' or len(files) != len(set(files))
            or set(files) != names - {inventory} or expected):
        raise ValueError('安装目录清单与交付文件集合不匹配')
    return len(names)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('installer', 'staged', 'sbom'):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    print('Verified', check(args.installer, args.staged, args.sbom), 'files')
