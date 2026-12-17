import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from formabox import delivery_verify
from formabox.core import Cancelled, execute


def run(root, tool, *paths, progress=lambda *a, **kw: None):
    result = execute(dict(tool=tool, inputs=list(map(str, paths)), output=str(root), params={}), progress)
    file, = map(Path, result['files'])
    return file


def evidence(path):
    return json.loads(path.read_text(encoding='utf-8'))


@pytest.fixture
def source(tmp_path):
    data = tmp_path / '我的交付'
    data.mkdir()
    (data / '保持.txt').write_bytes(b'keep')
    (data / '改动.txt').write_bytes(b'old')
    (data / '缺少.txt').touch()
    (data / '长度.txt').write_bytes(b'12345')
    (data / '空目录').mkdir()
    return data


def test_real_cli_verifies_generated_zip_without_extraction(tmp_path, source):
    archive = run(tmp_path / 'package', 'file.zip_handoff', source)
    initial = archive.read_bytes()
    out = tmp_path / 'checks'
    cli = subprocess.run(
        [sys.executable, '-m', 'formabox', 'apply', 'file.verify_zip_handoff', '-i', str(archive), '-o', str(out)],
        capture_output=True, check=True, text=True, encoding='utf-8',
    )
    path, = map(Path, json.loads(cli.stdout.splitlines()[-1])['files'])
    data = evidence(path)
    assert data['verdict'] == 'match' and data['counts']['matched'] == 4 and not data['details']
    assert archive.read_bytes() == initial
    assert not list(out.rglob('*.txt')) and str(tmp_path) not in path.read_text(encoding='utf-8')


def test_folder_report_find_all_difference_types_and_order_inputs(tmp_path, source):
    manifest = run(tmp_path/'manifests', 'folder.file_hash_manifest', source)
    (source / '改动.txt').write_bytes(b'new')
    (source / '多余.txt').write_bytes(b'extra')
    (source / '缺少.txt').unlink()
    (source / '长度.txt').write_bytes(b'1')
    results = tmp_path/'results'
    report = run(results, 'folder.verify_hash_manifest', manifest, source)
    data = evidence(report)
    assert data['verdict'] == 'differences' and '有差异' in report.name
    assert {r['path']: r['status'] for r in data['details']} == {
        '改动.txt': 'hash_mismatch', '多余.txt': 'extra', '缺少.txt': 'missing', '长度.txt': 'size_mismatch',
    }
    assert data['counts']['matched'] == 1 and data['omitted_details'] == 0
    assert evidence(run(results, 'folder.verify_hash_manifest', source, manifest)) == data
    assert str(tmp_path) not in report.read_text(encoding='utf-8')


def verify_fixture(zip_path, rows, entries):
    with ZipFile(zip_path, 'w', ZIP_DEFLATED) as packed:
        packed.writestr(delivery_verify.MANIFEST,
                        json.dumps(dict(version=1, algorithm='sha256', files=rows), ensure_ascii=False))
        for name, contents in entries:
            packed.writestr(name, contents)


def row(path, source):
    return dict(path=path, bytes=len(source), sha256=hashlib.sha256(source).hexdigest())


def test_zip_distinguishes_content_difference_even_when_zip_crc_is_valid(tmp_path):
    archive = tmp_path/'incoming.zip'
    original = [('files/变更.txt', b'123'), ('files/缺少.txt', b''), ('files/长度变化.txt', b'123')]
    verify_fixture(archive, [row(n, data) for n, data in original],
                   [('files/变更.txt', b'987'), ('files/额外.txt', b''), ('files/长度变化.txt', b'a')])
    with ZipFile(archive) as handle:
        assert handle.testzip() is None
    result = evidence(run(tmp_path/'out', 'file.verify_zip_handoff', archive))
    assert result['verdict'] == 'differences'
    assert {r['status'] for r in result['details']} == {'hash_mismatch', 'missing', 'extra', 'size_mismatch'}


@pytest.mark.parametrize('name', ['files/../unsafe.txt', '/absolute.txt', 'files/CON.txt',
                                   'files/../x/../../a', 'files/a\u202eb'])
def test_bad_relative_name_never_becomes_an_output(tmp_path, name):
    archive = tmp_path/'unsafe.zip'
    verify_fixture(archive, [], [(name, b'X')])
    out = tmp_path/'out'
    with pytest.raises(ValueError):
        run(out, 'file.verify_zip_handoff', archive)
    assert list(out.iterdir()) == []


def test_collision_and_duplicate_manifest_do_not_produce_report(tmp_path):
    archive = tmp_path/'incoming.zip'
    out = tmp_path/'out'
    verify_fixture(archive, [], [('files/Café/d.txt', b'a'), ('files/Cafe\u0301/e.txt', b'b')])
    with pytest.raises(ValueError, match='Unicode'):
        run(out, 'file.verify_zip_handoff', archive)
    verify_fixture(archive, [], [])
    with ZipFile(archive, 'a') as handle, pytest.warns(UserWarning):
        handle.writestr(delivery_verify.MANIFEST, b'{}')
    with pytest.raises(ValueError, match='重复'):
        run(out, 'file.verify_zip_handoff', archive)
    assert not list(out.iterdir())


def test_bounded_manifest_metadata_and_report_truncation(tmp_path, monkeypatch):
    archive = tmp_path/'incoming.zip'
    out = tmp_path/'out'
    rows = [row(f'files/缺少-{n}.txt', b'none') for n in range(3)]
    verify_fixture(archive, rows, [])
    monkeypatch.setattr(delivery_verify, 'MAX_DETAILS', 1)
    result = evidence(run(out, 'file.verify_zip_handoff', archive))
    assert result['counts']['missing'] == 3 and len(result['details']) == 1 and result['omitted_details'] == 2
    monkeypatch.setattr(delivery_verify, 'MAX_ZIP_DIRECTORY', 30)
    other = tmp_path/'other'
    with pytest.raises(ValueError, match='目录记录'):
        run(other, 'file.verify_zip_handoff', archive)
    assert not list(other.iterdir())


def test_cancellation_never_publishes_a_partial_verdict(tmp_path, source):
    archive = run(tmp_path / 'package', 'file.zip_handoff', source)
    cancel = tmp_path / 'cancel'
    out = tmp_path / 'results'
    with pytest.raises(Cancelled):
        execute(dict(tool='file.verify_zip_handoff', inputs=[str(archive)], output=str(out), params={},
                     cancel=str(cancel)), lambda *args, **kw: cancel.touch())
    assert list(out.iterdir()) == []


def test_folder_changes_after_hash_prevent_report(tmp_path, source):
    manifest = run(tmp_path/'manifests', 'folder.file_hash_manifest', source)
    tested = tmp_path/'out'

    def mutate(event, **data):
        if event == 'progress' and data['current'] == 2:
            (source/'late.txt').touch()

    with pytest.raises(ValueError, match='发生变化'):
        run(tested, 'folder.verify_hash_manifest', source, manifest, progress=mutate)
    assert not list(tested.iterdir())


def test_folder_skipped_symlink_marked_incomplete(tmp_path, source):
    manifest = run(tmp_path/'manifests', 'folder.file_hash_manifest', source)
    try:
        (source/'link').symlink_to(source/'保持.txt')
    except OSError:
        pytest.skip('test needs link privileges')
    result = evidence(run(tmp_path/'out', 'folder.verify_hash_manifest', source, manifest))
    assert result['verdict'] == 'incomplete' and result['skipped_special'] == 1
    assert result['source_skipped_special'] == 0 and result['receiver_skipped_special'] == 1


def test_link_only_on_sender_survives_folder_verification_and_anonymous_review(tmp_path, source):
    link = source/'私人链接'
    try:
        link.symlink_to(source/'保持.txt')
    except OSError:
        pytest.skip('test needs link privileges')
    manifest = run(tmp_path/'manifests', 'folder.file_hash_manifest', source)
    both = evidence(run(tmp_path/'out', 'folder.verify_hash_manifest', source, manifest))
    assert both['skipped_special'] == 2 and both['verdict'] == 'incomplete'
    link.unlink()
    path = run(tmp_path/'out', 'folder.verify_hash_manifest', source, manifest)
    data = evidence(path)
    assert data['verdict'] == 'incomplete' and '含未核验项' in path.name
    assert data['source_skipped_special'] == data['skipped_special'] == 1
    assert data['receiver_skipped_special'] == 0 and data['counts']['matched'] == 4
    assert not data['details'] and not data['omitted_details']
    txt = run(tmp_path/'out', 'file.collect_delivery_reports', path).read_text(encoding='utf-8')
    assert '含未核验项' in txt and '源端 1、接收端 0' in txt
    assert '私人链接' not in txt and '保持.txt' not in txt and str(tmp_path) not in txt


@pytest.mark.parametrize('bad', [None, True, -1, 10_001, 1.0, '0'])
def test_folder_verification_rejects_invalid_source_skip_counts(tmp_path, source, bad):
    path = run(tmp_path/'manifests', 'folder.file_hash_manifest', source)
    path.write_text(json.dumps(dict(evidence(path), skipped_special=bad)), encoding='utf-8')
    with pytest.raises(ValueError, match='清单'):
        run(tmp_path/'out', 'folder.verify_hash_manifest', source, path)
    assert not list((tmp_path/'out').iterdir())


def test_damaged_crc_reported_unreadable(tmp_path):
    archive = tmp_path / 'incoming.zip'
    unique = b'single recognizable file body in this local test'
    name = 'files/a.txt'
    with ZipFile(archive, 'w') as packed:
        packed.writestr(delivery_verify.MANIFEST, json.dumps({
            'version': 1, 'algorithm': 'sha256', 'files': [row(name, unique)],
        }))
        packed.writestr(name, unique)
    wire = archive.read_bytes()
    assert wire.count(unique) == 1
    archive.write_bytes(wire.replace(unique, b'?' * len(unique)))
    result = evidence(run(tmp_path / 'out', 'file.verify_zip_handoff', archive))
    assert result['details'] == [{'path': name, 'status': 'unreadable'}]
    assert result['verdict'] == 'differences'


def test_nonempty_directory_record_is_not_an_ordinary_file(tmp_path):
    archive = tmp_path / 'incoming.zip'
    verify_fixture(archive, [], [('files/empty/', b'not actually empty')])
    out = tmp_path / 'out'
    with pytest.raises(ValueError, match='特殊条目'):
        run(out, 'file.verify_zip_handoff', archive)
    assert not list(out.iterdir())
