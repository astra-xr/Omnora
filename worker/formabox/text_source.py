"""Local path and text checks shared by byte-preserving text tools."""

import re

from .csv_join import local_path
from .protocol import InvalidRequest


NON_TEXT_SIGNATURES = (b'%PDF-', b'%!PS-Adobe-', b'PK\x03\x04', b'PK\x05\x06', b'\x89PNG\r\n\x1a\n')
# Tabs, vertical tabs, form feeds and Unicode whitespace are not line
# endings here. Other low control characters make a bad text candidate.
BINARY_CONTROLS = re.compile(r'[\x00-\x08\x0e-\x1f\x7f]')


def local_text_path(value, *, allow_missing=False, message):
    if isinstance(value, str) and any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise InvalidRequest(message)
    return local_path(value, allow_missing=allow_missing, message=message)
