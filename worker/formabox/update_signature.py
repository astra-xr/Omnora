"""Optional release signing policy. Only a reviewed build may set the public key."""
import json
import re
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


# No independent release identity has been provisioned for the local build.
# Never take this value from a server, CLI argument, setting or environment.
PINNED_KEY_HEX = None
SUFFIX = '.update.json'
MAX_BYTES = 4096
MAX_LIFETIME = 90 * 24 * 3600


def payload(asset, issued, expires):
    data = dict(format='Omnora.Windows.x64.stable.v1', asset=asset, issued=issued, expires=expires)
    return json.dumps(data, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(',', ':')).encode('ascii')


def verify(asset, proof):
    if not isinstance(PINNED_KEY_HEX, str) or not re.fullmatch('[0-9a-f]{64}', PINNED_KEY_HEX):
        raise ValueError('未配置发布签名公钥')
    if not isinstance(proof, dict) or set(proof) != {'issued', 'expires', 'signature'}:
        raise ValueError('更新签名清单不完整')
    issued, expires, signature = proof['issued'], proof['expires'], proof['signature']
    if (type(issued) is not int or type(expires) is not int or not 0 <= issued <= time() < expires
            or expires - issued > MAX_LIFETIME or not isinstance(signature, str)
            or not re.fullmatch('[0-9a-f]{128}', signature)):
        raise ValueError('更新签名或有效期无效')
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(PINNED_KEY_HEX))
    try:
        key.verify(bytes.fromhex(signature), payload(asset, issued, expires))
    except InvalidSignature:
        raise ValueError('更新签名不匹配') from None
