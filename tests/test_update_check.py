"""Offline coverage of the same checker and HTTPS opener used by the app."""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib import request
from urllib.error import HTTPError

import pytest

from formabox import update_check as checker, update_release as source


VERSION = '3.0.10'
NAME = 'Omnora-3.0.10-Windows-x64-Full-Setup.exe'
URL = 'https://github.com/astra-xr/Omnora/releases/download/v3.0.10/' + NAME
PAGE = 'https://github.com/astra-xr/Omnora/releases/tag/v3.0.10'
API = 'https://api.github.com/repos/astra-xr/Omnora/releases/latest'
HASH = 'e09a' * 16
ASSET = dict(version=VERSION, name=NAME, url=URL, size=128, sha256=HASH)
CDN = 'https://release-assets.githubusercontent.com/github-production-release-asset/1/2?sig=secret'


class Response(BytesIO):
    def __init__(self, body=b'', status=200, headers=None):
        super().__init__(body)
        self.status = self.code = status
        self.headers = headers or {}

    def read(self, *args):
        pytest.fail('unexpected eager read of response body')


@pytest.fixture
def release():
    return dict(tag_name='v' + VERSION, html_url=PAGE, draft=False, prerelease=False,
                published_at='2026-12-14T17:13:01Z', assets=[
                    dict(name=NAME, state='uploaded', browser_download_url=URL,
                         size=128, digest='sha256:' + HASH)])


@pytest.fixture
def network(monkeypatch):
    """Keep actual urllib handlers, replacing only the transport."""
    calls, replies = [], []
    monkeypatch.setattr(request, 'getproxies', lambda: {})
    monkeypatch.setenv('GH_TOKEN', 'must-not-be-sent')

    def https_open(self, req):
        assert req.get_method() == 'GET' and not req.data and 0 < req.timeout <= 8
        assert not req.has_header('Authorization') and not req.has_header('Cookie')
        calls.append(req.full_url)
        if not replies:
            pytest.fail('extra network request')
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(request.HTTPSHandler, 'https_open', https_open)

    def queue(*values):
        replies.extend(Response(json.dumps(v).encode()) if isinstance(v, dict) else v for v in values)
        return calls
    return queue


@pytest.mark.parametrize('current,expected', [
    ('3.0.9', 'update'), (VERSION, 'current'), ('3.1.0', 'current'), ('4.0.0', 'current'),
])
def test_compare_numeric_stable_without_extra_fetch(release, network, current, expected):
    calls = network(release)
    result = checker.check_for_updates(current)
    assert calls == [API]
    assert (result['status'], result['version'], result['page']) == (expected, VERSION, PAGE)
    assert result.get('asset') == (ASSET if expected == 'update' else None)


@pytest.mark.parametrize('changes', [
    {'draft': True}, {'draft': 0}, {'prerelease': True}, {'prerelease': None},
    {'published_at': None}, {'published_at': 'not a date'}, {'html_url': PAGE + '/elsewhere'},
    {'tag_name': 'v4.0.0-rc1'}, {'tag_name': '3.0.10'}, {'tag_name': 'v3.0.10\n'},
])
def test_reject_nonpublic_or_malformed_release(release, network, changes):
    calls = network(dict(release, **changes))
    result = checker.check_for_updates('2.0.1')
    assert calls == [API] and result['status'] == 'error'
    assert not result['page'] and not result['version'] and 'asset' not in result


@pytest.mark.parametrize('value', ['v1.2.3', '01.2.3', '1.２.3', '1.2', '1.2.3.4', '1.2.1234567890',
                                   123, None, '../4.2.1', '1.2.3\n'])
def test_invalid_local_version_never_connects(network, value):
    calls = network()
    assert checker.check_for_updates(value)['status'] == 'error' and not calls


@pytest.mark.parametrize('change', [
    {'size': 0}, {'size': True}, {'size': 1.2}, {'size': source.MAX_INSTALLER_BYTES + 1},
    {'state': 'open'}, {'name': NAME.lower()}, {'browser_download_url': URL + '?extra'},
    {'browser_download_url': URL.replace('v3.0.10', 'v3.0.11')},
    {'digest': 'sha256:' + HASH + '0'}, {'digest': 'sha1:' + HASH}, {'digest': None},
])
def test_ineligible_installer_offers_official_page_only(network, release, change):
    release['assets'][0].update(change)
    calls = network(release)
    result = checker.check_for_updates('2.1.0')
    assert calls == [API] and result['status'] == 'manual' and result['page'] == PAGE
    assert 'asset' not in result


@pytest.mark.parametrize('duplicated', ['installer', 'sidecar'])
def test_duplicate_assets_rejected_before_read(network, release, duplicated):
    if duplicated == 'sidecar':
        release['assets'][0].pop('digest')
        release['assets'].append(dict(name=NAME + '.sha256', state='uploaded', size=108,
                                      browser_download_url=URL + '.sha256'))
    release['assets'].append(release['assets'][-1])
    calls = network(release)
    assert checker.check_for_updates('1.1.0')['status'] == 'manual'
    assert calls == [API]


@pytest.mark.parametrize('suffix,valid', [
    ('  ' + NAME + '\r\n', True), (' *' + NAME, True), ('  Other.exe', False),
    ('', False), ('  ' + NAME + '\n' + HASH + '  ' + NAME, False),
    ('  ' + NAME + '\n\n', False), ('  ./' + NAME, False),
])
def test_checksum_only_from_matching_same_release(network, release, suffix, valid):
    data = (HASH.upper() + suffix).encode()
    release['assets'][0]['digest'] = None
    release['assets'].append(dict(name=NAME + '.sha256', state='uploaded', size=len(data),
                                  browser_download_url=URL + '.sha256',
                                  digest='sha256:' + hashlib.sha256(data).hexdigest()))
    redirect = Response(status=302, headers={'Location': CDN})
    calls = network(release, redirect, Response(data))
    result = checker.check_for_updates('3.0.9')
    assert calls == [API, URL + '.sha256', CDN] and redirect.closed
    assert result['status'] == ('update' if valid else 'manual')
    assert result.get('asset') == (ASSET if valid else None)
    assert 'secret' not in json.dumps(result)


def test_checksum_digest_mismatch_and_cdn_error_are_manual(network, release):
    data = (HASH + '  ' + NAME + '\r\n').encode()
    release['assets'][0].pop('digest')
    release['assets'].append(dict(name=NAME + '.sha256', state='uploaded', size=len(data),
                                  browser_download_url=URL + '.sha256', digest='sha256:' + HASH))
    for reply in (Response(data), Response(status=403), TimeoutError('private')):
        network(release, reply)
        result = checker.check_for_updates('3.0.9')
        assert result['status'] == 'manual' and 'asset' not in result and 'private' not in result['message']


@pytest.mark.parametrize('location', [
    'https://github.com/another/repo', 'https://objects.githubusercontent.com.attacker.invalid/x',
    CDN.replace('https:', 'http:'), CDN.replace('https://', 'https://user@'),
    CDN.replace('.com/', '.com:443/'), CDN + '#fragment', CDN + '\n', 'file:///etc/hosts',
    'https://127.0.0.1/x', 'data:text/plain,foo', '//objects.githubusercontent.com/x', '',
])
def test_no_arbitrary_redirect_or_initial_url(network, location):
    calls = network(Response(status=302, headers={'Location': location}))
    with pytest.raises(ValueError):
        source.open_release(URL, 2)
    with pytest.raises(ValueError):
        source.open_release(location, 2)
    assert calls == [URL]


def test_limit_redirects_and_never_follow_api_redirect(network):
    calls = network(*(Response(status=302, headers={'Location': CDN}) for _ in range(4)))
    assert checker.check_for_updates('2.0.0')['status'] == 'error'
    with pytest.raises(HTTPError) as exc:
        source.open_release(URL, 3)
    assert calls == [API, URL, CDN, CDN] and 'secret' not in str(exc.value)


def test_limits_and_network_errors_do_not_disclose_details(network):
    for reply in (
        Response(status=429), Response(status=404), TimeoutError('/private'), OSError('private'),
        Response(b'{"draft":true,"draft":false}'), Response(b'\xff'), Response(b'[]'),
        Response(b' ' * (checker._API_LIMIT + 100)), Response(headers={'Content-Length': '99999999'}),
        Response(b'{}', headers={'Content-Length': '8'}), Response(headers={'Content-Encoding': 'gzip'}),
    ):
        network(reply)
        result = checker.check_for_updates('3.0.0')
        assert result['status'] == 'error' and 'asset' not in result
        assert 'private' not in json.dumps(result) and 'secret' not in json.dumps(result)
        if isinstance(reply, Response):
            assert reply.closed


@pytest.mark.parametrize('changes', [
    {'version': '1.2.3'}, {'version': '2.0.0'}, {'version': '3.0.11'},
    {'name': '../' + NAME}, {'url': URL.replace('https', 'http')}, {'url': URL + '#hash'},
    {'sha256': HASH + '\n'}, {'sha256': None}, {'size': True}, {'size': -1}, {'extra': 'y'},
])
def test_download_selection_rechecked(changes):
    assert source.validate_asset(ASSET, '2.0.0') == ASSET
    with pytest.raises(ValueError):
        source.validate_asset(dict(ASSET, **changes), '2.0.0')


def test_cli_single_utf8_json_no_sensitive_path(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'worker'),
               PYTHONIOENCODING='ascii')
    result = subprocess.run([sys.executable, '-B', '-m', 'formabox.update_check', '--current', 'private/path'],
                            env=env, cwd=tmp_path, capture_output=True, check=True, timeout=10)
    assert not result.stderr and b'private' not in result.stdout and result.stdout.count(b'\n') == 1
    assert json.loads(result.stdout.decode('utf-8'))['status'] == 'error'
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('current,manual,status', [
    ('3.0.1', False, 'update'), (VERSION, False, 'current'), ('3.0.1', True, 'manual'),
])
def test_release_notes_never_drive_download_or_navigation(network, release, current, manual, status):
    prose = f'<img src="https://invalid.test/x"> [link](file:///x) {HASH}  {NAME}'
    release['body'] = ' 新版\r\n\t\u202e\x01\x7f\x85\u200b\u2066\ud800' + prose
    if manual:
        release['assets'][0].pop('digest')
    calls = network(release)
    result = checker.check_for_updates(current)
    assert result['status'] == status and calls == [API]
    assert result['notes'] == '新版\n ' + prose and result['notes_truncated'] is False
    assert result['published_at'] == release['published_at'] and result['page'] == PAGE
    assert result.get('asset') == (ASSET if status == 'update' else None)
    json.dumps(result, ensure_ascii=False).encode('utf-8')


@pytest.mark.parametrize('body', [None, [], 123, {'url': URL}, ' \t\n\u202e\udfff'])
def test_empty_or_bad_notes_do_not_block_verified_asset(network, release, body):
    calls = network(dict(release, body=body))
    result = checker.check_for_updates('3.0.1')
    assert result['notes'] == '' and not result['notes_truncated']
    assert calls == [API] and result['asset'] == ASSET


@pytest.mark.parametrize('body,preview,truncated', [
    ('🪄' * 4096, '🪄' * 4096, False), ('🪄' * 4097, '🪄' * 4096, True),
    ('页\r' * 101, ('页\n' * 100).strip(), True),
], ids=['at-limit', 'scalar-limit', 'line-limit'])
def test_bounded_notes_preview(network, release, body, preview, truncated):
    calls = network(dict(release, body=body))
    result = checker.check_for_updates('3.0.1')
    assert result['notes'] == preview and result['notes_truncated'] is truncated
    assert calls == [API] and result['asset'] == ASSET
