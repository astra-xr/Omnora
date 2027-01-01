import hashlib
import json
from io import BytesIO
import struct
from zipfile import ZipFile
import pytest
from scripts.check_native_payload import check


@pytest.mark.parametrize('fault', ['ok', 'body', 'stub', 'marker', 'extra', 'missing', 'inventory'])
def test_payload_is_exact(tmp_path, fault):
    names = {'Omnora.exe': b'app', 'Uninstall.exe': b'stub', '.omnora-native-local': b'local'}
    inventory = 'Omnora managed files 1\n' + '\n'.join(names)
    names['.omnora-native-files'] = inventory.encode()
    (tmp_path / '.omnora-native-files').write_bytes(inventory.encode() + (b'!' if fault == 'inventory' else b''))
    payload = BytesIO()
    with ZipFile(payload, 'w') as archive:
        if fault != 'missing':
            archive.writestr('Omnora.exe', b'bad' if fault == 'body' else b'app')
        if fault == 'extra':
            archive.writestr('other', b'extra')
    footer = struct.pack('<8sQ', b'incorrect' if fault == 'marker' else b'OMNORAZ1', len(payload.getvalue()))
    exe = tmp_path / 'setup.exe'
    exe.write_bytes((b'BAD!' if fault == 'stub' else b'stub') + payload.getvalue() + footer)
    bom = tmp_path / 'manifest.json'
    components = [{'type': 'file', 'name': key, 'bom-ref': 'file:' + key,
                   'hashes': [{'alg': 'SHA-256', 'content': hashlib.sha256(v).hexdigest()}]}
                  for key, v in names.items()]
    bom.write_text(json.dumps(dict(components=components, bomFormat='CycloneDX', specVersion='1.6')))
    if fault == 'ok':
        assert check(exe, tmp_path, bom) == 4
    else:
        with pytest.raises(ValueError):
            check(exe, tmp_path, bom)
