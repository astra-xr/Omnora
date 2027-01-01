"""Offline maintainer utility. No upload, code signing, key creation or key discovery."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from time import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from formabox.core import Context, checked_path
from formabox.file_snapshot import read_stable_file, transfer_stable_file
from formabox.update_release import MAX_INSTALLER_BYTES, installer_name, installer_url
from formabox import update_signature as policy
from formabox import update_authenticode


def create_manifest(installer, version, private_key, password, days):
    if not policy.PINNED_KEY_HEX or not 1 <= days <= 90:
        raise ValueError('Release key must be pinned and lifetime set to 1–90 days')
    installer = checked_path(str(installer))
    if installer.name != installer_name(version) or not password:
        raise ValueError('Invalid installer or key password')
    with read_stable_file(private_key, 'Invalid signing key') as (stream, size):
        if not 1 <= size <= 8192:
            raise ValueError('Invalid signing key size')
        key = load_pem_private_key(stream.read(size), password=password)
    if (not isinstance(key, Ed25519PrivateKey)
            or key.public_key().public_bytes_raw().hex() != policy.PINNED_KEY_HEX):
        raise ValueError('Unexpected signing identity')
    info = installer.stat()
    if not 0 < info.st_size <= MAX_INSTALLER_BYTES:
        raise ValueError('Invalid installer size')
    if policy.PUBLISHER_CERT_SHA256 is not None:
        update_authenticode.verify(installer, policy.PUBLISHER_CERT_SHA256)
    length, digest = transfer_stable_file(Context(installer.parent), installer, 'Installer changed',
                                          expected=info, hash_bytes=True)
    asset = dict(version=version, name=installer.name, url=installer_url(version), size=length, sha256=digest)
    issued = int(time())
    expires = issued + days * 86400
    signature = key.sign(policy.payload(asset, issued, expires))
    proof = dict(issued=issued, expires=expires, signature=signature.hex())
    policy.verify(asset, proof)
    target = installer.with_name(installer.name + policy.SUFFIX)
    with tempfile.TemporaryDirectory(dir=installer.parent, prefix='.signature-') as folder:
        staged = Path(folder) / 'manifest.json'
        with staged.open('xb') as f:
            f.write((json.dumps(proof, sort_keys=True) + '\n').encode('ascii'))
            f.flush()
            os.fsync(f.fileno())
        if os.name == 'nt':
            staged.rename(target)
        else:
            os.link(staged, target)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('installer', type=Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--signing-key', required=True, type=Path)
    parser.add_argument('--days', type=int, default=30)
    args = parser.parse_args()
    if not policy.PINNED_KEY_HEX:
        parser.error('No publisher public key pinned in this build')
    if sys.stdin.isatty():
        parser.error('Supply the encrypted PEM password on stdin')
    try:
        password = sys.stdin.buffer.readline(4097).rstrip(b'\r\n')
        if len(password) > 4096:
            raise ValueError
        path = create_manifest(args.installer, args.version, args.signing_key, password, args.days)
    except Exception:
        parser.error('Signing failed. Check identity, input, expiry, and output conflicts.')
    print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())
