"""Append a local ZIP payload to the native Windows installer stub."""

from pathlib import Path
import shutil
import stat
import struct
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


def wrap(stub, payload, target):
    with TemporaryDirectory(prefix='native-setup-', dir=target.parent) as directory:
        staging = Path(directory)
        archive = staging / 'payload.zip'
        with ZipFile(archive, 'x', compression=ZIP_DEFLATED, compresslevel=4) as packed:
            for entry in sorted(payload.rglob('*')):
                info = entry.lstat()
                if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError(f'Linked installer path: {entry}')
                if entry.is_file():
                    relative = entry.relative_to(payload).as_posix()
                    if any(ord(char) < 32 for char in relative):
                        raise ValueError(f'Invalid installer path: {relative!r}')
                    packed.write(entry, relative)
        executable = staging / target.name
        with executable.open('xb') as output:
            for source in (stub, archive):
                with source.open('rb') as data:
                    shutil.copyfileobj(data, output, length=1024 * 1024)
            output.write(struct.pack('<8sQ', b'OMNORAZ1', archive.stat().st_size))
        executable.replace(target)


if __name__ == '__main__':
    wrap(*map(Path, sys.argv[1:]))
