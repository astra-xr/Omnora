"""Optional release signing policy. Only a reviewed build may set the public key."""
import json
import re
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


# No independent release identity has been provisioned for the local build.
# Never take this value from a server, CLI argument, setting or environment.
PINNED_KEY_HEX = None
# Reviewed build policy. Set REQUIRE_SIGNATURE before rolling out the first
# key. During rotation, accept the previous key only in [start, retire) UTC.
# Revocations take precedence over every key, including the primary.
REQUIRE_SIGNATURE = False
PREVIOUS_KEYS = ()  # (lowercase raw key hex, earliest issued, retirement)
REVOKED_KEYS = ()
PUBLISHER_CERT_SHA256 = None
SUFFIX = '.update.json'
MAX_BYTES = 4096
MAX_LIFETIME = 90 * 24 * 3600


def required():
    return (REQUIRE_SIGNATURE is not False or PINNED_KEY_HEX is not None
            or PREVIOUS_KEYS != () or REVOKED_KEYS != () or PUBLISHER_CERT_SHA256 is not None)


def _key(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


def _trusted_keys(issued, now):
    if (not _key(PINNED_KEY_HEX) or not isinstance(REQUIRE_SIGNATURE, bool)
            or not isinstance(PREVIOUS_KEYS, tuple) or not isinstance(REVOKED_KEYS, tuple)
            or not all(map(_key, REVOKED_KEYS)) or PINNED_KEY_HEX in REVOKED_KEYS
            or (PUBLISHER_CERT_SHA256 is not None and not _key(PUBLISHER_CERT_SHA256))):
        raise ValueError('发布签名策略无效或主密钥已吊销')
    keys = [PINNED_KEY_HEX]
    seen = set(keys)
    for entry in PREVIOUS_KEYS:
        if not isinstance(entry, tuple) or len(entry) != 3:
            raise ValueError('发布密钥轮换配置无效')
        key, start, retire = entry
        if (not _key(key) or key in seen or type(start) is not int or type(retire) is not int
                or not 0 <= start < retire):
            raise ValueError('发布密钥轮换配置无效')
        seen.add(key)
        if start <= issued <= now < retire and key not in REVOKED_KEYS:
            keys.append(key)
    return keys


def payload(asset, issued, expires):
    data = dict(format='Omnora.Windows.x64.stable.v1', asset=asset, issued=issued, expires=expires)
    return json.dumps(data, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(',', ':')).encode('ascii')


def verify(asset, proof):
    if not isinstance(proof, dict) or set(proof) != {'issued', 'expires', 'signature'}:
        raise ValueError('更新签名清单不完整')
    issued, expires, signature = proof['issued'], proof['expires'], proof['signature']
    now = time()
    if (type(issued) is not int or type(expires) is not int or not 0 <= issued <= now < expires
            or expires - issued > MAX_LIFETIME or not isinstance(signature, str)
            or not re.fullmatch('[0-9a-f]{128}', signature)):
        raise ValueError('更新签名或有效期无效')
    message = payload(asset, issued, expires)
    for trusted in _trusted_keys(issued, now):
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(trusted))
        try:
            key.verify(bytes.fromhex(signature), message)
            return
        except InvalidSignature:
            continue
    raise ValueError('更新签名不匹配')
