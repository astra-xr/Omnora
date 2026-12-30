"""The shared, closed set of sources accepted by the checker and downloader."""
import re
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPErrorProcessor, Request, build_opener

from . import update_signature

RELEASES = 'https://github.com/astra-xr/Omnora/releases'
LATEST_URL = 'https://api.github.com/repos/astra-xr/Omnora/releases/latest'
MAX_INSTALLER_BYTES = 2 * 1024**3
_COMPONENT = r'(?:0|[1-9][0-9]{0,8})'
_VERSION = re.compile(rf'{_COMPONENT}\.{_COMPONENT}\.{_COMPONENT}')
_CDN = {'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}


def version_tuple(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        raise ValueError('无效的万象版本号')
    major, minor, patch = value.split('.')
    return int(major), int(minor), int(patch)


def installer_name(version: str) -> str:
    version_tuple(version)
    return f'Omnora-{version}-Windows-x64-Full-Setup.exe'


def installer_url(version: str) -> str:
    return f'{RELEASES}/download/v{version}/{installer_name(version)}'


def validate_asset(asset: dict, current: str) -> dict:
    """Re-check even a previously validated selection at the download boundary."""
    if not isinstance(asset, dict) or set(asset) - {'proof'} != {'version', 'name', 'url', 'size', 'sha256'}:
        raise ValueError('安装包信息不完整')
    version, size, digest = asset['version'], asset['size'], asset['sha256']
    if (version_tuple(version) <= version_tuple(current)
            or asset['name'] != installer_name(version) or asset['url'] != installer_url(version)
            or type(size) is not int or not 0 < size <= MAX_INSTALLER_BYTES
            or not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise ValueError('安装包信息无效或不是较新版本')
    result = asset.copy()
    if update_signature.PINNED_KEY_HEX is not None or 'proof' in result:
        proof = result.pop('proof', None)
        update_signature.verify(result, proof)
        result['proof'] = proof.copy()
    return result


class _RawStatus(HTTPErrorProcessor):
    # urllib's built-in redirect handler drains the entire response body and
    # reuses headers before the caller can inspect the new origin.
    def https_response(self, request, response):
        return response


def _cdn_location(location: str) -> str:
    if (not location or len(location) > 8192 or not location.isascii()
            or any(ord(c) < 33 or ord(c) == 127 or c in '\\#' for c in location)):
        raise ValueError('无效的发布服务器地址')
    parts = urlsplit(location)
    if parts.scheme != 'https' or parts.netloc not in _CDN or not parts.path.startswith('/'):
        raise ValueError('拒绝非官方发布服务器')
    return location


def open_release(url: str, timeout: float):
    """Return an open HTTP 200 stream. Caller owns it and bounds the body."""
    api = url == LATEST_URL
    if not api:
        version = url.removeprefix(f'{RELEASES}/download/v').partition('/')[0]
        official = installer_url(version)
        if url not in (official, official + '.sha256', official + update_signature.SUFFIX):
            raise ValueError('拒绝非官方安装包地址')
    headers = {'User-Agent': 'Omnora-Update', 'Accept-Encoding': 'identity',
               'Accept': 'application/vnd.github+json' if api else 'application/octet-stream'}
    deadline = monotonic() + timeout
    opener = build_opener(_RawStatus())
    for hop in range(3):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        response = opener.open(Request(url, headers=headers), timeout=remaining)
        if response.status == 200:
            return response
        with response:
            if not api and hop < 2 and response.status in {301, 302, 303, 307, 308}:
                url = _cdn_location(response.headers.get('Location', ''))
            else:
                # Signed CDN URLs, proxy details and response bodies are private.
                raise HTTPError('', response.status, 'GitHub 请求未成功', {}, None)
