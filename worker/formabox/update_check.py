"""Check for an Omnora stable release on explicit request. No install or disk I/O."""
from datetime import datetime
import hashlib
from http.client import HTTPException
import json
import re
import sys
from time import monotonic
import unicodedata
from urllib.error import HTTPError

from . import update_signature
from .update_release import (
    LATEST_URL, MAX_INSTALLER_BYTES, RELEASES, installer_name, installer_url,
    open_release, validate_asset, version_tuple,
)


_API_LIMIT = 512 * 1024
_CHECKSUM_LIMIT = 4096
_NOTES_LIMIT = 4096
_NOTES_LINES = 100
_TIME_LIMIT = 15.0


def _fetch(url: str, limit: int, deadline: float) -> bytes:
    """Read at most limit + 1 bytes, including chunked responses. Never retry."""
    with open_release(url, min(8.0, deadline - monotonic())) as response:
        if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
            raise ValueError
        length = response.headers.get('Content-Length')
        if length is not None and (not re.fullmatch('[0-9]{1,10}', length) or int(length) > limit):
            raise ValueError
        body = bytearray()
        while True:
            if monotonic() >= deadline:
                raise TimeoutError
            chunk = response.read1(min(16384, limit + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > limit:
                raise ValueError
        if length is not None and len(body) != int(length):
            raise ValueError
        return bytes(body)


def _unique_object(items):
    value = dict(items)
    if len(value) != len(items):
        raise ValueError
    return value


def _stable_version(release: dict) -> str:
    if (not isinstance(release, dict) or release.get('draft') is not False
            or release.get('prerelease') is not False
            or not isinstance(release.get('published_at'), str)
            or not isinstance(release.get('tag_name'), str)):
        raise ValueError
    datetime.strptime(release['published_at'], '%Y-%m-%dT%H:%M:%SZ')
    tag = release['tag_name']
    version = tag.removeprefix('v')
    version_tuple(version)
    if tag != 'v' + version or release.get('html_url') != f'{RELEASES}/tag/{tag}':
        raise ValueError
    return version


def _notes(body) -> tuple[str, bool]:
    """Display-only prose from the already bounded API reply, never an asset source."""
    if not isinstance(body, str):
        return '', False
    body = body.replace('\r\n', '\n').replace('\r', '\n').replace('\t', ' ')
    text = ''.join(ch for ch in body if ch == '\n' or unicodedata.category(ch)
                   not in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'}).strip()
    preview = '\n'.join(text[:_NOTES_LIMIT].split('\n')[:_NOTES_LINES]).rstrip()
    return preview, len(preview) < len(text)


def _attachment(assets: list, name: str, url: str, limit: int) -> dict:
    if not isinstance(assets, list) or any(not isinstance(a, dict) for a in assets):
        raise ValueError
    matches = [a for a in assets if a.get('name') == name or a.get('browser_download_url') == url]
    if len(matches) != 1:
        raise ValueError
    asset = matches[0]
    if (asset.get('name') != name or asset.get('browser_download_url') != url
            or asset.get('state') != 'uploaded' or type(asset.get('size')) is not int
            or not 0 < asset['size'] <= limit):
        raise ValueError
    return asset


def _digest(asset: dict) -> str | None:
    value = asset.get('digest')
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch('sha256:[a-fA-F0-9]{64}', value):
        raise ValueError
    return value[7:].lower()


def _sidecar(assets: list, name: str, url: str, deadline: float) -> str:
    # Only for older assets without an API digest. Never parse checksums from
    # release prose, arbitrary links, or a different version's attachment.
    sidecar_url = url + '.sha256'
    sidecar = _attachment(assets, name + '.sha256', sidecar_url, _CHECKSUM_LIMIT)
    expected = _digest(sidecar)
    data = _fetch(sidecar_url, sidecar['size'], deadline)
    if len(data) != sidecar['size'] or (expected and hashlib.sha256(data).hexdigest() != expected):
        raise ValueError
    match = re.fullmatch(r'([a-fA-F0-9]{64}) [ *]' + re.escape(name) + r'(?:\r?\n)?',
                         data.decode('ascii'))
    if not match:
        raise ValueError
    return match[1].lower()


def _error(message: str) -> dict:
    return dict(status='error', version='', page='', message=message)


def check_for_updates(current: str) -> dict:
    try:
        local = version_tuple(current)
    except ValueError:
        return _error('本机版本号无效，未联网检查。')
    deadline = monotonic() + _TIME_LIMIT
    try:
        raw = _fetch(LATEST_URL, _API_LIMIT, deadline)
        release = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
        version = _stable_version(release)
    except HTTPError as exc:
        if exc.code in (403, 429):
            return _error('GitHub 暂时限制访问，请稍后再试。')
        return _error('未能读取 GitHub 正式发布信息，请稍后重试。')
    except (OSError, HTTPException):
        return _error('无法连接 GitHub，请检查网络或稍后重试。')
    except (ValueError, RecursionError):
        return _error('无法确认官方稳定版信息，已停止检查。')

    notes, truncated = _notes(release.get('body'))
    result = dict(version=version, page=f'{RELEASES}/tag/v{version}',
                  published_at=release['published_at'], notes=notes, notes_truncated=truncated)
    remote = version_tuple(version)
    if local >= remote:
        message = ('当前已是最新稳定版。' if local == remote
                   else f'当前版本高于公开稳定版 {version}，不会降级。')
        return dict(result, status='current', message=message)

    assets = release.get('assets')
    name, url = installer_name(version), installer_url(version)
    try:
        installer = _attachment(assets, name, url, MAX_INSTALLER_BYTES)
    except ValueError:
        return dict(result, status='manual', message='未找到可确认的 Windows x64 完整安装包，请查看发布页。')
    try:
        digest = _digest(installer) or _sidecar(assets, name, url, deadline)
        asset = dict(version=version, name=name, url=url, size=installer['size'], sha256=digest)
    except (ValueError, OSError, HTTPException):
        return dict(result, status='manual', message='无法确认安装包的 SHA-256，已停用内置下载，请查看发布页。')
    suffix = update_signature.SUFFIX
    signed = update_signature.PINNED_KEY_HEX is not None or any(
        a.get('name') == name + suffix or a.get('browser_download_url') == url + suffix for a in assets)
    try:
        if signed:
            info = _attachment(assets, name + suffix, url + suffix, update_signature.MAX_BYTES)
            if update_signature.PINNED_KEY_HEX is None:
                raise ValueError
            data = _fetch(url + suffix, info['size'], deadline)
            expected = _digest(info)
            if len(data) != info['size'] or (expected and hashlib.sha256(data).hexdigest() != expected):
                raise ValueError
            asset['proof'] = json.loads(data.decode('utf-8'), object_pairs_hook=_unique_object)
        asset = validate_asset(asset, current)
    except (ValueError, RecursionError, OSError, HTTPException):
        return dict(result, status='manual', message='无法验证更新签名或有效期，已停止内置下载，请核对官方发布。')
    note = '发布签名已验证' if signed else '未验证独立发布签名'
    return dict(result, status='update', message=f'发现稳定版 {version}，{note}。下载后将校验大小和 SHA-256。', asset=asset)


def main() -> None:
    args = sys.argv[1:]
    try:
        result = check_for_updates(args[1] if len(args) == 2 and args[0] == '--current' else '')
    except Exception:
        # This is a process boundary: do not forward exception text, paths,
        # proxy settings, server responses or signed redirect URLs to the UI.
        result = _error('检查更新未完成，请稍后再试。')
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8'))


if __name__ == '__main__':
    main()
