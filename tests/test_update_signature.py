"""Offline release verification. Each fixture uses a fresh, untrusted test identity."""
import hashlib
from email.message import Message
import io
import json
from pathlib import Path
import runpy
import secrets

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from formabox import __version__, update_check, update_download, update_release, update_signature


@pytest.fixture
def signed(tmp_path, monkeypatch):
    version = str(update_release.version_tuple(__version__)[0] + 1) + '.0.0'
    installer = tmp_path / update_release.installer_name(version)
    installer.write_bytes(b'Offline package fixture, never executed')
    private = Ed25519PrivateKey.generate()
    monkeypatch.setattr(update_signature, 'PINNED_KEY_HEX', private.public_key().public_bytes_raw().hex())
    password = secrets.token_bytes(24).hex().encode()
    key = tmp_path / 'test.pem'
    key.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.BestAvailableEncryption(password)))
    module = Path(__file__).resolve().parents[1] / 'scripts/sign_update_manifest.py'
    sign = runpy.run_path(str(module))['create_manifest']
    path = sign(installer, version, key, password, 2)
    raw = path.read_bytes()
    with pytest.raises(FileExistsError):
        sign(installer, version, key, password, 2)
    assert path.read_bytes() == raw
    url = update_release.installer_url(version)
    asset = dict(version=version, name=installer.name, url=url, size=installer.stat().st_size,
                 sha256=hashlib.sha256(installer.read_bytes()).hexdigest(), proof=json.loads(raw))
    assets = [dict(name=p.name, state='uploaded', size=p.stat().st_size,
                   browser_download_url=url + suffix, digest='sha256:' + hashlib.sha256(p.read_bytes()).hexdigest())
              for p, suffix in [(installer, ''), (path, update_signature.SUFFIX)]]
    release = dict(tag_name='v' + version, html_url=f'{update_release.RELEASES}/tag/v{version}',
                   draft=False, prerelease=False, published_at='2026-12-01T00:00:00Z', assets=assets)
    output = tmp_path / 'verified'
    output.mkdir()
    request = dict(asset=asset, current=__version__, output=str(output), cancel=str(tmp_path / 'cancel'))
    return request, release, raw, installer.read_bytes()


class Reply(io.BytesIO):
    headers = Message()
    status = 200


def test_verified_release_check_download_and_cache(signed, monkeypatch, tmp_path):
    request, release, raw, data = signed
    replies = {update_release.LATEST_URL: json.dumps(release).encode(),
               request['asset']['url'] + update_signature.SUFFIX: raw}
    monkeypatch.setattr(update_check, 'open_release', lambda url, timeout: Reply(replies.pop(url)))
    result = update_check.check_for_updates(__version__)
    assert not replies and result['status'] == 'update' and result['asset'] == request['asset']
    root = tmp_path / 'verified-updates'
    folder = root / 'update-abc123'
    folder.mkdir(parents=True)
    request.update(output=str(folder), cancel=str(folder / 'cancel.request'))
    saved = update_download.download(request, lambda *_: None, transport=lambda *_: Reply(data))
    assert Path(saved).read_bytes() == data
    other = root / 'update-xyz987'
    other.mkdir()
    request.update(output=str(other), cancel=str(other / 'cancel.request'), cache_id=folder.name)
    offline = lambda *_: pytest.fail('unexpected network')
    assert update_download.download(request, lambda *_: None, transport=offline) == saved
    monkeypatch.setattr(update_signature, 'time', lambda: request['asset']['proof']['expires'])
    with pytest.raises(update_download.DownloadError):
        update_download.download(request, lambda *_: None, transport=offline)
    assert Path(saved).read_bytes() == data and not list(other.iterdir())


@pytest.mark.parametrize('case', ['wrong_key', 'missing_pin', 'missing_proof', 'changed_size', 'digest',
                                   'future', 'expired', 'time_changed', 'tag', 'unknown_field', 'signature'])
def test_invalid_signed_asset_never_downloaded(signed, monkeypatch, case):
    request, _, _, _ = signed
    asset = request['asset']
    proof = asset['proof']
    if case == 'wrong_key':
        monkeypatch.setattr(update_signature, 'PINNED_KEY_HEX',
                            Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex())
    elif case == 'missing_pin':
        monkeypatch.setattr(update_signature, 'PINNED_KEY_HEX', None)
    elif case == 'missing_proof':
        asset.pop('proof')
    elif case == 'changed_size':
        asset['size'] += 1
    elif case == 'digest':
        asset['sha256'] = 'a' * 64
    elif case == 'future':
        monkeypatch.setattr(update_signature, 'time', lambda: proof['issued'] - 1)
    elif case == 'expired':
        monkeypatch.setattr(update_signature, 'time', lambda: proof['expires'])
    elif case == 'time_changed':
        proof['expires'] += 1
    elif case == 'tag':
        asset.update(version='99.1.0', name=update_release.installer_name('99.1.0'),
                     url=update_release.installer_url('99.1.0'))
    elif case == 'unknown_field':
        proof['public_key'] = update_signature.PINNED_KEY_HEX
    else:
        proof['signature'] = '0' * 128
    with pytest.raises(update_download.DownloadError):
        update_download.download(request, lambda *_: None, transport=lambda *_: pytest.fail('unexpected download'))
    assert not list(Path(request['output']).iterdir())


def test_expiry_during_transfer_does_not_publish(signed, monkeypatch):
    request, _, _, data = signed
    def incoming(*_):
        monkeypatch.setattr(update_signature, 'time', lambda: request['asset']['proof']['expires'])
        return Reply(data)
    with pytest.raises(update_download.DownloadError, match='失效'):
        update_download.download(request, lambda *_: None, transport=incoming)
    assert not list(Path(request['output']).iterdir())


@pytest.mark.parametrize('case', ['missing', 'duplicate', 'bad_signature', 'unprovisioned'])
def test_unverifiable_release_has_no_download_button(signed, monkeypatch, case):
    _, release, raw, _ = signed
    assets = release['assets']
    if case == 'missing':
        assets.pop()
    elif case == 'unprovisioned':
        monkeypatch.setattr(update_signature, 'PINNED_KEY_HEX', None)
    else:
        raw = b'{"issued":1,' + raw[1:] if case == 'duplicate' else raw.replace(b'"signature": "', b'"signature": "a')
        assets[-1].update(size=len(raw), digest='sha256:' + hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(update_check, 'open_release', lambda url, timeout:
                        Reply(json.dumps(release).encode() if url == update_release.LATEST_URL else raw))
    result = update_check.check_for_updates(__version__)
    assert result['status'] == 'manual' and 'asset' not in result
