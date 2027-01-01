"""The download tests stream inert test bytes. No real installer or live network."""
from email.message import Message
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from formabox import __version__, update_download as ud
from formabox.update_release import MAX_INSTALLER_BYTES, installer_name, installer_url, version_tuple


DATA = b'not a real installer' * 36_000
NEW = f'{version_tuple(__version__)[0] + 1}.0.0'


@pytest.fixture
def job(tmp_path):
    output = tmp_path / '临时 更新'
    output.mkdir()
    return dict(current=__version__, output=str(output), cancel=str(tmp_path / 'cancel'),
                asset=dict(version=NEW, name=installer_name(NEW), url=installer_url(NEW),
                           size=len(DATA), sha256=sha256(DATA).hexdigest()))


def response(body=DATA, headers=(), status=200):
    stream = BytesIO(body)
    stream.status = status
    stream.headers = Message()
    for name, value in headers:
        stream.headers[name] = value
    return stream


def run(monkeypatch, job, transport):
    incoming = (json.dumps(job, ensure_ascii=False) + '\n').encode()
    output = BytesIO()
    with monkeypatch.context() as patch:
        patch.setattr(sys, 'stdin', SimpleNamespace(buffer=BytesIO(incoming)))
        patch.setattr(sys, 'stdout', SimpleNamespace(buffer=output))
        rc = ud.main(transport=transport)
    lines = [json.loads(line) for line in output.getvalue().splitlines()]
    assert all(item['event'] == 'progress' for item in lines[:-1])
    assert rc == {'error': 1, 'cancelled': 2, 'result': 0}[lines[-1]['event']]
    if rc != 0:
        assert set(lines[-1]) == {'event', 'message'}
        assert job['output'] not in lines[-1]['message']
    return lines


@pytest.mark.parametrize('headers', [[], [('Content-Length', str(len(DATA)))], [('Transfer-Encoding', 'chunked')]])
def test_verified_private_download_with_real_jsonl_events(job, monkeypatch, headers):
    source = response(headers=headers)
    final = Path(job['output']) / job['asset']['name']

    def transport(url, timeout):
        assert url == job['asset']['url'] and 0 < timeout <= 15
        assert not final.exists()
        part, = final.parent.iterdir()
        assert part.suffix == '.part'
        if os.name != 'nt':
            assert part.stat().st_mode & 0o077 == 0
        return source

    *events, result = run(monkeypatch, job, transport)
    assert result == dict(event='result', path=str(final)) and source.closed
    assert events and events[-1]['received'] == len(DATA)
    assert all(set(e) == {'event', 'received', 'total'} and e['total'] == len(DATA) for e in events)
    assert [e['received'] for e in events] == sorted(set(e['received'] for e in events))
    assert list(final.parent.iterdir()) == [final] and final.read_bytes() == DATA
    assert final.stat().st_nlink == 1


@pytest.mark.parametrize('change', [
    dict(url='https://example.invalid/secret'), dict(url=installer_url(NEW) + '?query'),
    dict(name='../other.exe'), dict(version=__version__), dict(version='3.0.08'),
    dict(size=0), dict(size=True), dict(size=MAX_INSTALLER_BYTES + 1), dict(sha256='bad'),
])
def test_revalidates_asset_before_open(job, monkeypatch, change):
    job['asset'].update(change)
    assert run(monkeypatch, job, lambda *_: pytest.fail('must not open'))[-1]['event'] == 'error'
    assert not list(Path(job['output']).iterdir())


@pytest.mark.parametrize('issue', ['short', 'extra', 'digest', 'partial', 'compression', 'wrong_length',
                                   'ambiguous_length', 'conflicting_length', 'range', 'interrupted'])
def test_incomplete_or_wrong_installers_never_published(job, monkeypatch, issue):
    headers = {'compression': [('Content-Encoding', 'gzip')], 'wrong_length': [('Content-Length', '5')],
               'ambiguous_length': [('Content-Length', str(len(DATA)))] * 2,
               'conflicting_length': [('Content-Length', str(len(DATA))), ('Transfer-Encoding', 'chunked')],
               'range': [('Content-Range', 'bytes 0-10/555')]}
    payload = {'short': DATA[:-1], 'extra': DATA + b'x', 'digest': b'x' + DATA[1:]}.get(issue, DATA)
    source = response(payload, headers.get(issue, []), 206 if issue == 'partial' else 200)
    if issue == 'interrupted':
        def interrupted(limit):
            if source.tell():
                raise TimeoutError('private CDN token')
            return source.read(limit)
        source.read1 = interrupted
    result = run(monkeypatch, job, lambda *_: source)[-1]
    assert result['event'] == 'error' and 'token' not in result['message']
    assert source.closed and not list(Path(job['output']).iterdir())


@pytest.mark.parametrize('timing', ['before', 'middle', 'verify'])
def test_cancelled_download_does_not_publish_and_preserves_marker(job, timing, monkeypatch):
    marker = Path(job['cancel'])
    source = response()
    if timing == 'before':
        marker.touch()
    elif timing == 'middle':
        def cancel(limit):
            marker.touch()
            return source.read(limit)
        source.read1 = cancel
    else:
        monkeypatch.setattr(ud.os, 'fsync', lambda _: marker.touch())

    def transport(*args):
        assert timing != 'before'
        return source

    assert run(monkeypatch, job, transport)[-1]['event'] == 'cancelled'
    assert marker.exists() and not list(Path(job['output']).iterdir())


@pytest.mark.parametrize('timing', ['before', 'concurrent'])
def test_older_or_concurrent_file_never_replaced(job, monkeypatch, timing):
    target = Path(job['output']) / job['asset']['name']
    if timing == 'before':
        target.write_bytes(b'keep')

    def transport(*args):
        if timing == 'before':
            pytest.fail('must not download')
        target.write_bytes(b'keep')
        return response()

    assert run(monkeypatch, job, transport)[-1]['event'] == 'error'
    assert target.read_bytes() == b'keep' and list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize('kind', ['output', 'target'])
def test_symlink_and_dangling_symlink_are_rejected_before_transfer(job, monkeypatch, kind):
    folder = Path(job['output'])
    link = folder.parent / 'alias' if kind == 'output' else folder / job['asset']['name']
    try:
        link.symlink_to(folder if kind == 'output' else folder.parent / 'missing', target_is_directory=kind == 'output')
    except OSError:
        pytest.skip('link creation unavailable')
    if kind == 'output':
        job['output'] = str(link)
    assert run(monkeypatch, job, lambda *_: pytest.fail('must not download'))[-1]['event'] == 'error'
    assert link.is_symlink() and not (folder.parent / 'missing').exists()


def test_enforces_total_deadline_even_if_data_keeps_arriving(job, monkeypatch):
    clock = [0]
    monkeypatch.setattr(ud, 'monotonic', lambda: clock[0])
    source = response()

    def tick(limit):
        clock[0] += ud.DOWNLOAD_SECONDS
        return source.read(limit)

    source.read1 = tick
    result = run(monkeypatch, job, lambda *_: source)[-1]
    assert result['event'] == 'error' and '超时' in result['message']
    assert not list(Path(job['output']).iterdir())


def test_checks_disk_contents_not_just_received_bytes(job, monkeypatch):
    folder = Path(job['output'])

    def alter(_):
        part, = folder.iterdir()
        with part.open('r+b') as stream:
            stream.write(b'X')

    monkeypatch.setattr(ud.os, 'fsync', alter)
    result = run(monkeypatch, job, lambda *_: response())[-1]
    assert result['event'] == 'error' and not list(folder.iterdir())


def test_opaque_transport_error_omits_url_and_path(job, monkeypatch):
    def unavailable(*args):
        raise OSError(f"{job['output']}?token=secret")

    result = run(monkeypatch, job, unavailable)[-1]
    assert result['event'] == 'error' and 'secret' not in result['message']
    assert not list(Path(job['output']).iterdir())


@pytest.mark.parametrize('case', ['no_data', 'duplicate', 'wrong_local_version', 'too_long', 'cancel'])
def test_real_module_rejects_invalid_jobs_or_precancelled_without_network(job, case):
    Path(job['cancel']).touch()
    raw = json.dumps(job).encode()
    raw = {'no_data': b'', 'duplicate': b'{"current":"0.0.0",' + raw[1:],
           'wrong_local_version': json.dumps(dict(job, current='0.0.0')).encode(),
           'too_long': b' ' * ud.MAX_REQUEST + raw}.get(case, raw)
    proc = subprocess.run([sys.executable, '-B', '-m', 'formabox.update_download'],
                          input=raw + b'\n', capture_output=True, timeout=10)
    event = json.loads(proc.stdout)
    assert proc.returncode == (2 if case == 'cancel' else 1) and not proc.stderr
    assert event['event'] == ('cancelled' if case == 'cancel' else 'error')
    assert job['output'] not in event['message'] and not list(Path(job['output']).iterdir())


def test_explicit_zone_marking_failure_stops_instead_of_losing_provenance(tmp_path):
    # This tests the failure contract, not support for NTFS streams on Linux.
    with pytest.raises(ud.DownloadError, match='官方发布页'):
        ud._internet_zone(tmp_path / 'absent' / 'new.part', create=True)


@pytest.mark.skipif(os.name != 'nt', reason='Windows Internet zone stream requires Windows/NTFS')
def test_windows_download_keeps_internet_zone_on_final_exe(job, monkeypatch):
    result = run(monkeypatch, job, lambda *_: response())[-1]
    assert result['event'] == 'result'
    assert Path(result['path'] + ':Zone.Identifier').read_bytes() == b'[ZoneTransfer]\r\nZoneId=3\r\n'


@pytest.fixture
def previous(job, monkeypatch):
    root = Path(job['output']) / 'verified-updates'
    old, new = root / 'update-old001', root / 'update-New002'
    old.mkdir(parents=True)
    new.mkdir()
    job.update(output=str(old), cancel=str(old / 'cancel.request'))
    saved = run(monkeypatch, job, lambda *_: response())[-1]
    assert saved == dict(event='result', path=str(old / job['asset']['name']))
    job.update(output=str(new), cancel=str(new / 'cancel.request'), cache_id=old.name)
    return old / job['asset']['name']


def test_fresh_process_revalidates_exact_previous_package_no_download_or_copy(job, previous):
    # Start the real module with socket creation forbidden, not a patched verifier.
    entry = """import sys, runpy
def offline(event, args):
    if event.startswith('socket.'):
        raise AssertionError('unexpected network')
sys.addaudithook(offline)
runpy.run_module('formabox.update_download', run_name='__main__')
"""
    before = previous.stat()
    proc = subprocess.run([sys.executable, '-B', '-c', entry],
                          input=json.dumps(job).encode() + b'\n', capture_output=True, timeout=10)
    assert proc.returncode == 0 and not proc.stderr
    assert json.loads(proc.stdout) == dict(event='result', path=str(previous), reused=True)
    assert not list(Path(job['output']).iterdir())
    assert ud.file_stamp(previous.stat()) == ud.file_stamp(before) and previous.read_bytes() == DATA


def test_nearly_full_volume_can_reuse_but_cannot_fallback(job, previous, monkeypatch):
    monkeypatch.setattr(ud.shutil, 'disk_usage', lambda _: SimpleNamespace(free=1))
    forbidden = lambda *_: pytest.fail('not enough space for a download')
    assert run(monkeypatch, job, forbidden) == [dict(event='result', path=str(previous), reused=True)]
    previous.write_bytes(b'keep')
    result = run(monkeypatch, job, forbidden)[-1]
    assert result['event'] == 'error' and '空间不足' in result['message']
    assert previous.read_bytes() == b'keep' and not list(Path(job['output']).iterdir())


@pytest.mark.parametrize('reason', ['missing', 'size', 'digest', 'new_hash', 'different_version', 'no_hint'])
def test_unusable_cache_falls_back_once_without_mutating_it(job, previous, monkeypatch, reason):
    payload = DATA
    if reason == 'missing':
        previous.unlink()
    elif reason == 'size':
        previous.write_bytes(b'keep')
    elif reason == 'digest':
        stamp = previous.stat()
        previous.write_bytes(b'x' + DATA[1:])
        os.utime(previous, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    elif reason == 'new_hash':
        payload = DATA[:-1] + b'z'
        job['asset']['sha256'] = sha256(payload).hexdigest()
    elif reason == 'different_version':
        other = f'{version_tuple(NEW)[0] + 1}.0.0'
        job['asset'].update(version=other, name=installer_name(other), url=installer_url(other))
    else:
        job.pop('cache_id')
    original = previous.read_bytes() if previous.exists() else None
    calls = []
    def transport(url, _):
        calls.append(url)
        return response(payload)
    *progress, result = run(monkeypatch, job, transport)
    target = Path(job['output']) / job['asset']['name']
    assert calls == [job['asset']['url']] and result == dict(event='result', path=str(target))
    assert progress[-1]['received'] == len(payload) and target.read_bytes() == payload
    assert (previous.read_bytes() if previous.exists() else None) == original


@pytest.mark.parametrize('hint', ['../update-old001', '/tmp/update-old001', r'X:\update-old001',
                                  'update-New002', 'update-new002', 'update-old001\n', None, 1])
def test_cache_id_never_selects_an_external_path_or_current_staging(job, previous, hint, monkeypatch):
    job['cache_id'] = hint
    monkeypatch.setattr(ud, '_verify_disk', lambda *_: pytest.fail('must not open'))
    assert run(monkeypatch, job, lambda *_: pytest.fail('must not download'))[-1]['event'] == 'error'
    assert previous.read_bytes() == DATA


@pytest.mark.parametrize('problem', ['other_root', 'marker_elsewhere', 'untrusted_asset'])
def test_reuse_requires_a_valid_release_and_a_private_sibling(job, previous, problem, monkeypatch):
    if problem == 'other_root':
        fake = previous.parent.parent.parent / 'elsewhere' / 'update-new123'
        fake.mkdir(parents=True)
        job.update(output=str(fake), cancel=str(fake / 'cancel.request'))
    elif problem == 'marker_elsewhere':
        job['cancel'] = str(previous.parent / 'cancel.request')
    else:
        job['asset']['url'] = 'https://invalid.test/installer'
    monkeypatch.setattr(ud, '_verify_disk', lambda *_: pytest.fail('must not open'))
    assert run(monkeypatch, job, lambda *_: pytest.fail('must not download'))[-1]['event'] == 'error'


@pytest.mark.parametrize('link', ['hardlink', 'file', 'folder'])
def test_cache_links_never_read_or_repaired(job, previous, monkeypatch, link):
    external = previous.parent.parent.parent / 'external'
    try:
        if link == 'hardlink':
            os.link(previous, external)
        elif link == 'file':
            previous.rename(external)
            previous.symlink_to(external)
        else:
            previous.parent.rename(external)
            previous.parent.symlink_to(external, target_is_directory=True)
    except OSError:
        pytest.skip('link creation unavailable')
    monkeypatch.setattr(ud, 'read_stable_file', lambda *_a, **_k: pytest.fail('must not read link'))
    monkeypatch.setattr(ud.shutil, 'disk_usage', lambda _: SimpleNamespace(free=1))
    result = run(monkeypatch, job, lambda *_: pytest.fail('must not download'))[-1]
    assert result['event'] == 'error' and '空间不足' in result['message']
    assert previous.read_bytes() == DATA and not list(Path(job['output']).iterdir())


@pytest.mark.parametrize('cause', ['cancel', 'timeout', 'changed'])
def test_cache_check_interrupted_before_handoff(job, previous, monkeypatch, cause):
    verify = ud._verify_disk
    clock = [0]
    monkeypatch.setattr(ud, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(ud.shutil, 'disk_usage', lambda _: SimpleNamespace(free=1))
    def interrupted(*args):
        info = verify(*args)
        if cause == 'cancel':
            Path(job['cancel']).touch()
        elif cause == 'timeout':
            clock[0] += ud.DOWNLOAD_SECONDS
        else:
            previous.write_bytes(b'keep')
        return info
    monkeypatch.setattr(ud, '_verify_disk', interrupted)
    result = run(monkeypatch, job, lambda *_: pytest.fail('must not download'))[-1]
    assert result['event'] == ('cancelled' if cause == 'cancel' else 'error')
    if cause == 'timeout':
        assert '超时' in result['message']
    assert previous.read_bytes() == (b'keep' if cause == 'changed' else DATA)


@pytest.mark.skipif(os.name != 'nt', reason='Windows Internet zone stream requires Windows/NTFS')
@pytest.mark.parametrize('zone', [None, b'[ZoneTransfer]\r\nZoneId=1\r\n'])
def test_missing_or_changed_zone_is_a_miss_never_repaired(job, previous, monkeypatch, zone):
    stream = ud.extended_path(Path(str(previous) + ':Zone.Identifier'))
    if zone is None:
        stream.unlink()
    else:
        stream.write_bytes(zone)
    monkeypatch.setattr(ud.shutil, 'disk_usage', lambda _: SimpleNamespace(free=1))
    result = run(monkeypatch, job, lambda *_: pytest.fail('must not download'))[-1]
    assert result['event'] == 'error' and '空间不足' in result['message']
    assert (stream.read_bytes() if stream.exists() else None) == zone
