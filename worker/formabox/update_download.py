"""Explicit GitHub Release download for the desktop. Never launches an installer.

The release SHA-256 checks integrity, not publisher identity or Authenticode.
This is deliberately not a tool: workflows and rules cannot initiate downloads.
"""
from hashlib import sha256
from http.client import HTTPException
import json
from contextlib import suppress
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from time import monotonic

from . import __version__, update_authenticode, update_signature
from .core import Cancelled, checked_path, display_path, extended_path, stat_is_link
from .file_snapshot import file_stamp, read_stable_file
from .update_release import open_release, validate_asset


MAX_REQUEST = 64 * 1024
BLOCK = 256 * 1024
TIMEOUT = 15
DOWNLOAD_SECONDS = 30 * 60
CHANGED = '下载暂存文件已变化，请重新下载。'
ZONE = b'[ZoneTransfer]\r\nZoneId=3\r\n'
ZONE_ERROR = '更新目录不支持或无法保存 Windows 网络来源标记，请改用官方发布页下载。'
CACHE_ID = re.compile(r'update-[a-zA-Z0-9]{6}')


class DownloadError(Exception):
    """Only locally authored, path-free messages may cross the JSONL boundary."""


def _directory(value):
    if not isinstance(value, str) or not value or '\0' in value:
        raise ValueError
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts or value.startswith('//'):
        raise ValueError
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        anchor = display_path(path).anchor
        if anchor.startswith('\\\\'):
            raise ValueError
        drive_type = ctypes.WinDLL('kernel32').GetDriveTypeW
        drive_type.argtypes = [wintypes.LPCWSTR]
        drive_type.restype = wintypes.UINT
        if drive_type(anchor) not in {2, 3, 6}:  # removable, fixed, RAM
            raise ValueError
    directory = checked_path(value)
    if not directory.is_dir():
        raise ValueError
    return directory


def _destination(request, asset):
    try:
        folder = _directory(request['output'])
        marker = Path(request['cancel'])
        if not marker.name or marker.name == '..' or '\0' in marker.name or ':' in marker.name:
            raise ValueError
        cancel = _directory(str(marker.parent)) / marker.name
        target = folder / asset['name']
        if cancel == target:
            raise ValueError
    except (OSError, TypeError, ValueError):
        raise DownloadError('请使用本机的独立更新目录，不能使用链接或共享路径。') from None
    if os.path.lexists(target):
        raise DownloadError('安装包已存在，不会覆盖原文件。')
    return target, cancel


def _internet_zone(part, *, create=False):
    # Mark only our fresh staging file, never an existing user's file. Keep
    # Windows' Internet provenance even though a browser did not do the download.
    # The stream suffix can exceed MAX_PATH even when the EXE itself fits.
    zone = extended_path(Path(str(part) + ':Zone.Identifier'))
    try:
        if create:
            with zone.open('xb') as stream:
                stream.write(ZONE)
        with zone.open('rb') as stream:
            if stream.read(len(ZONE) + 1) != ZONE:
                raise DownloadError(ZONE_ERROR)
    except OSError:
        raise DownloadError(ZONE_ERROR) from None


def _headers(response, total):
    headers = response.headers
    lengths = headers.get_all('Content-Length', [])
    transfers = [v.lower() for v in headers.get_all('Transfer-Encoding', [])]
    encodings = [v.lower() for v in headers.get_all('Content-Encoding', [])]
    if (response.status != 200 or 'Content-Range' in headers
            or lengths not in ([], [str(total)]) or encodings not in ([], ['identity'])
            or transfers not in ([], ['chunked']) or (lengths and transfers)):
        raise DownloadError('服务器返回的安装包大小或传输格式不符。')


def _receive(stream, asset, transport, check, progress):
    total, received, last = asset['size'], 0, 0
    checksum = sha256()
    try:
        response = transport(asset['url'], TIMEOUT)
    except (HTTPException, OSError, ValueError):
        check()
        raise DownloadError('无法连接官方发布服务，请检查网络或重新检查更新。') from None
    with response:
        check()
        _headers(response, total)
        while True:
            check()
            try:
                # A single buffered read yields regularly even on a slow transfer.
                block = response.read1(min(BLOCK, total - received + 1))
            except (HTTPException, OSError):
                check()
                raise DownloadError('安装包传输中断，请检查网络后重试。') from None
            check()
            if not block:
                break
            received += len(block)
            if received > total:
                raise DownloadError('下载内容超过了公布的大小。')
            if stream.write(block) != len(block):
                raise DownloadError('安装包未能完整写入磁盘。')
            checksum.update(block)
            if received == total or (received - last) * 200 >= total:
                progress(received, total)
                last = received
    check()
    if received != total or checksum.hexdigest() != asset['sha256']:
        raise DownloadError('安装包不完整或 SHA-256 校验失败，请重新检查更新。')
    stream.flush()
    os.fsync(stream.fileno())


def _verify_disk(part, original, asset, check):
    # Check the bytes on disk too, not only the incoming network stream.
    info = part.lstat()
    if (stat_is_link(info) or not stat.S_ISREG(info.st_mode) or not os.path.samestat(original, info)
            or info.st_nlink != 1 or info.st_size != asset['size']):
        raise DownloadError(CHANGED)
    checksum = sha256()
    with read_stable_file(part, CHANGED, expected=info) as (stream, size):
        while size:
            check()
            block = stream.read(min(BLOCK, size))
            if not block:
                raise DownloadError(CHANGED)
            checksum.update(block)
            size -= len(block)
    if checksum.hexdigest() != asset['sha256']:
        raise DownloadError(CHANGED)
    return info


def _recheck(cache_id, target, cancel, asset, check):
    # One untrusted basename, never an absolute path or directory search. The
    # only allowed filename comes from this session's validated release.
    folder = target.parent
    if (not isinstance(cache_id, str) or not CACHE_ID.fullmatch(cache_id)
            or not CACHE_ID.fullmatch(folder.name) or folder.parent.name != 'verified-updates'
            or cache_id.casefold() == folder.name.casefold() or cancel != folder / 'cancel.request'):
        raise DownloadError('更新缓存标识无效，请重新检查更新。')
    cached = folder.parent / cache_id
    package = cached / target.name
    try:
        before = _directory(str(cached)).stat()
        if os.path.samestat(before, folder.stat()):
            return None
        verified = _verify_disk(package, package.lstat(), asset, check)
        if os.name == 'nt':
            _internet_zone(package)  # Never add or repair a mark on a pre-existing file.
        if not os.path.samestat(before, _directory(str(cached)).stat()):
            return None
        current = package.lstat()
        if stat_is_link(current) or current.st_nlink != 1 or file_stamp(current) != file_stamp(verified):
            return None
    except (OSError, ValueError, DownloadError):
        # A miss is not permission to remove or alter an older file. Timeout
        # and cancellation are rechecked by the caller before any fallback.
        return None
    return package, verified, before


def download(request, progress, *, transport=open_release):
    if (not isinstance(request, dict) or set(request) - {'cache_id'} != {'asset', 'current', 'output', 'cancel'}
            or request['current'] != __version__):
        raise DownloadError('更新请求与当前版本不匹配，请重新检查更新。')
    try:
        asset = validate_asset(request['asset'], request['current'])
    except ValueError:
        raise DownloadError('未找到可信的较新版本安装包，请重新检查更新。') from None

    signed_start = update_signature.time() if 'proof' in asset else None

    def revalidate():
        # A long transfer or a cache check may straddle signature expiry.
        try:
            if signed_start is not None and update_signature.time() + 2 < signed_start:
                raise ValueError
            validate_asset(asset, request['current'])
        except ValueError:
            raise DownloadError('安装包的更新签名已失效，请重新检查更新。') from None

    target, cancel = _destination(request, asset)
    folder = target.parent
    before = folder.stat()
    deadline = monotonic() + DOWNLOAD_SECONDS

    def check():
        with suppress(FileNotFoundError):
            cancel.lstat()
            raise Cancelled
        if monotonic() >= deadline:
            raise DownloadError('下载已超时，请稍后重试。')

    def finish(package, verified, directory):
        pin = update_signature.PUBLISHER_CERT_SHA256
        if pin is not None:
            try:
                update_authenticode.verify(package, pin)
            except (OSError, ValueError, subprocess.SubprocessError):
                raise DownloadError('无法验证安装包的 Windows 发布者证书及时间戳。') from None
        revalidate()
        check()
        if not os.path.samestat(directory, _directory(str(package.parent)).stat()):
            raise DownloadError(CHANGED)
        if os.name == 'nt':
            _internet_zone(package)
        current = package.lstat()
        if stat_is_link(current) or current.st_nlink != 1 or file_stamp(current) != file_stamp(verified):
            raise DownloadError(CHANGED)
        return str(package)

    check()
    if 'cache_id' in request:
        cached = _recheck(request['cache_id'], target, cancel, asset, check)
        check()
        if not os.path.samestat(before, _directory(str(folder)).stat()):
            raise DownloadError(CHANGED)
        if cached:
            return finish(*cached)
    # No second full-size allocation is required to reuse a verified package.
    if shutil.disk_usage(folder).free < asset['size']:
        raise DownloadError('可用空间不足，无法下载完整安装包。')
    if 'cache_id' in request:
        progress(0, asset['size'])
    check()
    # The desktop owns the dedicated parent directory. Use an exclusive private
    # file in that directory; a failed or interrupted transfer is never an EXE.
    part = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.omnora-', suffix='.part', delete=False) as stream:
            original = os.fstat(stream.fileno())
            part = Path(stream.name)
            if os.name == 'nt':
                _internet_zone(part, create=True)
            _receive(stream, asset, transport, check, progress)
        verified = _verify_disk(part, original, asset, check)
        if os.name == 'nt':
            _internet_zone(part)
        if (not os.path.samestat(before, _directory(str(folder)).stat())
                or file_stamp(part.lstat()) != file_stamp(verified)):
            raise DownloadError(CHANGED)
        check()
        revalidate()
        # No replace(): a concurrent writer must win without being overwritten.
        if os.name == 'nt':
            os.rename(part, target)
        else:
            os.link(part, target, follow_symlinks=False)
    except FileExistsError:
        raise DownloadError('安装包已存在，不会覆盖原文件。') from None
    finally:
        if part is not None:
            with suppress(FileNotFoundError):
                pending = part.lstat()
                if not stat_is_link(pending) and os.path.samestat(original, pending):
                    part.unlink()
    try:
        # Re-open the final name after no-replace publication. Verify both file
        # identity and bytes even on filesystems with coarse modification times.
        if not os.path.samestat(before, _directory(str(folder)).stat()):
            raise DownloadError(CHANGED)
        return finish(target, _verify_disk(target, verified, asset, check), before)
    except Exception:
        with suppress(OSError, ValueError):
            pending = target.lstat()
            if (not stat_is_link(pending) and pending.st_nlink == 1
                    and os.path.samestat(original, pending)
                    and os.path.samestat(before, _directory(str(folder)).stat())):
                target.unlink()
        raise


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def main(*, transport=open_release):
    def emit(event, **data):
        line = json.dumps(dict(event=event, **data), ensure_ascii=False) + '\n'
        sys.stdout.buffer.write(line.encode('utf-8'))
        sys.stdout.buffer.flush()

    def progress(received, total):
        emit('progress', received=received, total=total)

    try:
        raw = sys.stdin.buffer.readline(MAX_REQUEST + 1)
        if len(raw) > MAX_REQUEST:
            raise ValueError
        request = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
        path = download(request, progress, transport=transport)
    except Cancelled:
        emit('cancelled', message='已取消下载。')
        return 2
    except DownloadError as error:
        emit('error', message=str(error))
    except (ValueError, RecursionError):
        emit('error', message='更新请求或暂存文件无效，请重新检查更新。')
    except Exception:
        # OSError, TLS and HTTP exceptions may contain local paths or CDN tokens.
        emit('error', message='无法完成下载，请检查网络、磁盘空间和目录权限。')
    else:
        if request.get('cache_id') == Path(path).parent.name:
            emit('result', path=path, reused=True)
        else:
            emit('result', path=path)
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
