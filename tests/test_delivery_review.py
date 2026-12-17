import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import delivery_review
from formabox.core import Cancelled, execute


def run(root, tool, paths, **params):
    result = execute(dict(tool=tool, inputs=list(map(str, paths)), output=str(root), params=params),
                     lambda *_a, **_k: None)
    return Path(result['files'][0])


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def payload(paths, skipped=0):
    return {'version': 1, 'algorithm': 'sha256', 'file_count': len(paths), 'skipped_special': skipped,
            'total_bytes': sum(map(len, paths.values())),
            'files': [dict(path=name, bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
                      for name, body in sorted(paths.items())]}


def write(path, body):
    path.write_text(json.dumps(body, ensure_ascii=False), encoding='utf-8')
    return path


def comparison(tmp_path, old, new, *, details=False):
    before = write(tmp_path/'秘密旧清单.json', old)
    after = write(tmp_path/'新清单.json', new)
    output = run(tmp_path/'compare', 'folder.compare_hash_manifests', [before, after], include_paths=details)
    return output


def test_changes_and_same_content_moves_only_when_unique(tmp_path):
    old = {'保留': b'same', '变更': b'before', '旧名': b'abc',
           '重复甲': b'dup', '重复乙': b'dup', '空旧': b'', '独占旧': b'one'}
    new = {'保留': b'same', '变更': b'after!', '新名': b'abc',
           '重复丙': b'dup', '空新': b'', '独占新': b'two'}
    out = comparison(tmp_path, payload(old), payload(new), details=True)
    report = read(out)
    assert report['counts'] == dict(unchanged=1, changed=1, possible_moves=1, added=3, removed=4)
    assert [r for r in report['details'] if r['status'] == 'possible_move'] == [
        dict(status='possible_move', old_path='旧名', new_path='新名'),
    ]
    assert report['input_file_counts'] == [7, 6]
    raw = out.read_text(encoding='utf-8')
    assert str(tmp_path) not in raw and '秘密旧清单' not in raw
    assert hashlib.sha256(b'abc').hexdigest() not in raw


def test_anonymous_comparison_keeps_direction_without_private_paths(tmp_path):
    old, new = payload({'私人文件': b'a'}), payload({'另一项': b'b', '保留期': b'c'})
    out = comparison(tmp_path, old, new)
    data = read(out)
    assert data['counts']['removed'] == 1 and data['counts']['added'] == 2
    assert data['details'] == [] and data['omitted_details'] == 3
    assert '私人文件' not in out.read_text(encoding='utf-8')
    swapped = read(comparison(tmp_path, new, old))
    assert swapped['counts']['removed'] == 2 and swapped['counts']['added'] == 1


def test_unchanged_copy_prevents_guessing_move_and_skipped_paths_mark_limit(tmp_path):
    out = comparison(tmp_path, payload({'prev': b'shared', 'same': b'shared'}),
                     payload({'next': b'shared', 'same': b'shared'}), details=True)
    assert read(out)['counts']['possible_moves'] == 0
    out = comparison(tmp_path, payload({'x': b'1'}, skipped=1), payload({'x': b'1'}))
    assert read(out)['verdict'] == 'incomplete'
    stale = payload({'x': b'1'})
    stale.pop('skipped_special')
    assert read(comparison(tmp_path, stale, payload({'x': b'1'})))['verdict'] == 'incomplete'


def test_manifest_cli_round_trip_does_not_need_original_directory(tmp_path):
    source = tmp_path/'目录'
    source.mkdir()
    file = source/'旧文件.txt'
    file.write_bytes(b'stable')
    old = run(tmp_path/'manifests', 'folder.file_hash_manifest', [source])
    file.rename(source/'新文件.txt')
    new = run(tmp_path/'manifests', 'folder.file_hash_manifest', [source])
    source.rename(tmp_path/'已移走')
    reply = subprocess.run(
        [sys.executable, '-m', 'formabox', 'apply', 'folder.compare_hash_manifests',
         '-i', str(old), '-i', str(new), '-o', str(tmp_path/'cli'), '--param', 'include_paths=true'],
        capture_output=True, check=True, encoding='utf-8',
        env=os.environ | {'PYTHONIOENCODING': 'utf-8'},
    )
    path, = map(Path, json.loads(reply.stdout.splitlines()[-1])['files'])
    assert read(path)['counts']['possible_moves'] == 1


@pytest.fixture
def verifications(tmp_path):
    source = tmp_path/'本地绝对目录'
    source.mkdir()
    (source/'秘密保持.txt').write_bytes(b'ok')
    (source/'秘密删除.txt').write_bytes(b'no')
    (source/'秘密改动.txt').write_bytes(b'one')
    package = run(tmp_path/'stage', 'file.zip_handoff', [source])
    manifest = run(tmp_path/'stage', 'folder.file_hash_manifest', [source])
    zip_verdict = run(tmp_path/'stage', 'file.verify_zip_handoff', [package])
    (source/'秘密删除.txt').unlink()
    (source/'秘密改动.txt').write_bytes(b'two')
    (source/'秘密多余.txt').touch()
    folder_verdict = run(tmp_path/'stage', 'folder.verify_hash_manifest', [source, manifest])
    return zip_verdict, folder_verdict


def test_collect_real_zip_and_folder_reports_anonymously(tmp_path, verifications):
    out = run(tmp_path/'review', 'file.collect_delivery_reports', verifications)
    text = out.read_text(encoding='utf-8')
    assert out.suffix == '.txt' and '有差异' in out.name and '一致 4' in text
    assert '报告 1（交付 ZIP）' in text and '报告 2（目录清单）' in text
    assert '秘密' not in text and '本地绝对目录' not in text and '交付核验-一致.json' not in text
    assert '不是唯一文件数' in text


def test_legacy_reports_unknown_source_not_zero_and_zip_unchanged(tmp_path, verifications):
    stage = tmp_path/'stage'
    receiver = tmp_path/'收件'
    receiver.mkdir()
    manifest = write(tmp_path/'空目录.json', payload({}))
    current = run(stage, 'folder.verify_hash_manifest', [receiver, manifest])
    reports = [current, verifications[0]]
    for path in reports.copy():
        old = read(path)
        assert old.pop('source_skipped_special') == old.pop('receiver_skipped_special') == 0
        reports.append(write(tmp_path/(old['source'] + '.json'), old))
    clean = read(run(stage, 'file.collect_delivery_reports', [*reports[:2], reports[3]], format='json'))
    assert clean['verdict'] == 'match' and clean['skipped_special'] == 0
    assert clean['unknown_source_reports'] == 0
    source = payload({}, skipped=3)
    reports.append(run(stage, 'folder.verify_hash_manifest', [receiver, write(manifest, source)]))
    source.pop('skipped_special')
    unknown = run(stage, 'folder.verify_hash_manifest', [receiver, write(manifest, source)])
    assert read(unknown)['verdict'] == 'incomplete' and read(unknown)['source_skipped_special'] is None
    reports.append(unknown)
    summary = read(run(stage, 'file.collect_delivery_reports', reports, format='json'))
    assert [r['verdict'] for r in summary['reports']] == [
        'match', 'match', 'incomplete', 'match', 'incomplete', 'incomplete']
    assert summary['verdict'] == 'incomplete' and summary['unknown_source_reports'] == 2
    assert summary['skipped_special'] is summary['source_skipped_special'] is None
    assert summary['known_source_skipped_special'] == 3 and summary['receiver_skipped_special'] == 0
    assert '旧报告' in summary['scope'] and '未记录' in summary['scope']
    text = run(stage, 'file.collect_delivery_reports', [reports[2]]).read_text(encoding='utf-8')
    assert '含未核验项' in text and '源端 未知' in text and '旧报告' in text and '接收端 0' in text


def test_difference_precedes_skips_and_does_not_disclose_extra_paths(tmp_path, verifications):
    old = read(verifications[1])
    old.pop('source_skipped_special')
    old.pop('receiver_skipped_special')
    old.update(skipped_special=7, details=[], omitted_details=3)
    new = dict(old, source_skipped_special=9999, receiver_skipped_special=9998, skipped_special=19997)
    reports = [write(tmp_path/'旧.json', old), write(tmp_path/'新.json', new)]
    for detail in ('匿名摘要', '全部差异'):
        out = run(tmp_path/'review', 'file.collect_delivery_reports', reports, format='json', detail=detail)
        data = read(out)
        assert data['verdict'] == 'differences' and data['unknown_source_reports'] == 1
        assert data['receiver_skipped_special'] == 10005 and data['known_source_skipped_special'] == 9999
        assert data['reports'][0]['source_skipped_special'] is None
        assert data['filtered_count'] == data['omitted_details'] == (0 if detail == '匿名摘要' else 6)
        assert not data['details'] and '秘密' not in out.read_text(encoding='utf-8')


@pytest.mark.parametrize('fields', [
    dict(source_skipped_special=True), dict(receiver_skipped_special=False), dict(skipped_special=0.0),
    dict(source_skipped_special=1), dict(receiver_skipped_special=10_001, skipped_special=10_001),
    dict(source_skipped_special=None), dict(source_skipped_special=1, skipped_special=1, source='zip_handoff'),
])
def test_inconsistent_side_counts_not_summarized(tmp_path, verifications, fields):
    path = write(tmp_path/'bad.json', dict(read(verifications[1]), **fields))
    with pytest.raises(ValueError, match='报告'):
        run(tmp_path/'review', 'file.collect_delivery_reports', [path])
    assert not list((tmp_path/'review').iterdir())


@pytest.mark.parametrize('label,status,path', [('只看缺失', 'missing', '秘密删除.txt'),
    ('只看改动', 'hash_mismatch', '秘密改动.txt'), ('只看多余', 'extra', '秘密多余.txt')])
def test_filter_limits_output_to_selected_category(tmp_path, verifications, label, status, path):
    out = run(tmp_path/'review', 'file.collect_delivery_reports', verifications, detail=label, format='json')
    data = read(out)
    assert data['counts'][status] == data['filtered_count'] == 1
    assert data['details'] == [dict(report=2, status=status, path=path)]
    assert not data['omitted_details']


def test_omissions_preserve_prior_report_counts_and_bound_export(tmp_path, verifications, monkeypatch):
    original = read(verifications[1])
    original['details'] = original['details'][:1]
    original['omitted_details'] = 2
    shortened = write(tmp_path/'partial.json', original)
    data = read(run(tmp_path/'out', 'file.collect_delivery_reports', [shortened], detail='全部差异', format='json'))
    assert data['filtered_count'] == 3 and data['omitted_details'] == 2
    # Force the aggregate budget below one row without changing the input schema limit.
    monkeypatch.setattr(delivery_review, 'MAX_DETAIL_BYTES', 1)
    data = read(run(tmp_path/'out', 'file.collect_delivery_reports', [shortened], detail='全部差异', format='json'))
    assert data['filtered_count'] == data['omitted_details'] == 3 and not data['details']


@pytest.mark.parametrize('edit', [
    lambda d: d.update(verdict='match'),
    lambda d: d['counts'].update(missing=True),
    lambda d: d.update(omitted_details=42),
    lambda d: d['details'][0].update(path='../private.txt'),
    lambda d: d['details'][0].update(status='matched'),
    lambda d: d.update(source=[]),
])
def test_invalid_reports_fail_without_publishing(tmp_path, verifications, edit):
    bad = read(verifications[1])
    edit(bad)
    path = write(tmp_path/'bad.json', bad)
    output = tmp_path/'out'
    with pytest.raises(ValueError, match='报告'):
        run(output, 'file.collect_delivery_reports', [verifications[0], path])
    assert not list(output.iterdir())


def test_cancellation_and_concurrent_report_change_prevent_output(tmp_path, verifications):
    target = tmp_path/'out'
    marker = tmp_path/'cancel'
    req = dict(tool='file.collect_delivery_reports', inputs=list(map(str, verifications)),
               output=str(target), params={}, cancel=str(marker))
    with pytest.raises(Cancelled):
        execute(req, lambda *_a, **_k: marker.touch())
    assert not list(target.iterdir())
    marker.unlink()

    def modify(_event, **info):
        if info['current'] == 2:
            with verifications[0].open('ab') as stream:
                stream.write(b' ')

    with pytest.raises(ValueError, match='发生变化'):
        execute(req, modify)
    assert not list(target.iterdir())
