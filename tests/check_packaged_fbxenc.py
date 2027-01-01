"""Local interoperability check using the installed cryptography library and synthetic data."""
from pathlib import Path
import secrets
import tempfile
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from formabox.core import Context
from formabox.privacyops import encrypt, decrypt


def run():
    # NIST GCM, AES-256 with empty input and AAD. This exercises only the library.
    assert AESGCM(bytes(32)).encrypt(bytes(12), b'', b'').hex() == '530f8afbc74536b9a963b4f1c4cb738b'
    with tempfile.TemporaryDirectory() as scratch:
        seen = set()
        for i, length in enumerate((0, 1, 15, 16, 17, 1048575, 1048576, 1048577)):
            root = Path(scratch) / str(i)
            root.mkdir()
            ctx = Context(root)
            password = secrets.token_urlsafe(24)
            source = root / 'input.dat'
            payload = secrets.token_bytes(length)
            source.write_bytes(payload)
            result, = encrypt(ctx, [source], dict(password=password))
            raw = result.read_bytes()
            header = raw[:35]
            assert len(raw) == 35 + length + 16 and header.startswith(b'FBXENC\x01')
            salt, nonce = header[7:23], header[23:]
            assert (salt, nonce) not in seen
            seen.add((salt, nonce))
            key = Scrypt(salt=salt, length=32, n=32768, r=8, p=1).derive(password.encode('utf-8'))
            library = AESGCM(key)
            assert library.decrypt(nonce, raw[35:], header) == payload
            other_nonce = secrets.token_bytes(12)
            assert other_nonce != nonce
            other_header = header[:23] + other_nonce
            reference = root / 'library.fbx'
            reference.write_bytes(other_header + library.encrypt(other_nonce, payload, other_header))
            copy, = decrypt(ctx, [reference], dict(password=password))
            assert copy.read_bytes() == source.read_bytes() == payload
    print('PASS AES-256-GCM library known answer and 8 FBXENC v1 boundary round trips')


if __name__ == '__main__':
    run()
