import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox.core import Cancelled, display_path, execute
from formabox.delivery_review import RECEIPT
from formabox.delivery_supplement import ASSEMBLE, PREPARE, RECHECK
from formabox import delivery_supplement, file_snapshot
from formabox.flow_preview import output_format


TOOL = 'folder.verify_hash_manifest'
COLLECT = 'file.collect_delivery_reports'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def run(tmp_path, *paths, mode=None, tool=TOOL, cancel=None, progress=lambda *a, **k: None):
    request = dict(tool=tool, inputs=list(map(str, paths)), output=str(tmp_path/'out'),
                   params={} if mode is None else {'mode': mode})
    if cancel:
        request['cancel'] = str(cancel)
    path, = execute(request, progress)['files']
    return Path(path)


def receipt(tmp_path, *reports, fmt='json', progress=lambda *_a, **_k: None, cancel=None):
    request = dict(tool=COLLECT, inputs=list(map(str, reports)), output=str(tmp_path/'receipts'),
                   params=dict(detail=RECEIPT, format=fmt))
    if cancel:
        request['cancel'] = str(cancel)
    path, = execute(request, progress)['files']
    return Path(path)


def sample(tmp_path):
    root = tmp_path/'私有交付位置'
    root.mkdir()
    (root/'留存.txt').write_bytes(b'keep')
    (root/'缺失.txt').touch()
    (root/'长度.txt').write_bytes(b'long')
    (root/'嵌套').mkdir()
    (root/'嵌套'/'改动').write_bytes(b'foo')
    manifest = run(tmp_path, root, tool='folder.file_hash_manifest')
    (root/'缺失.txt').unlink()
    (root/'长度.txt').write_bytes(b'no')
    (root/'嵌套'/'改动').write_bytes(b'bar')
    (root/'本机多余文件').write_bytes(b'private')
    return root, manifest


def sender(tmp_path):
    root = tmp_path/'原始发送目录'
    (root/'嵌套').mkdir(parents=True)
    (root/'嵌套'/'改动').write_bytes(b'foo')
    (root/'缺失.txt').touch()
    (root/'长度.txt').write_bytes(b'long')
    (root/'其他同内容.txt').write_bytes(b'foo')
    return root


def test_real_cli_prepares_only_changes_and_rechecks_separate_folder(tmp_path):
    root, manifest = sample(tmp_path)
    normal = read(run(tmp_path, root, manifest))
    assert normal['verdict'] == 'differences' and 'requested' not in normal

    def cli(first, second, mode, status=0):
        before = set((tmp_path/'out').iterdir())
        reply = subprocess.run(
            [sys.executable, '-B', '-m', 'formabox', 'apply', TOOL, '-i', str(first), '-i', str(second),
             '-o', str(tmp_path/'out'), '--param', 'mode=' + mode, '--cancel', str(tmp_path/'stop')],
            capture_output=True, encoding='utf-8', timeout=30)
        assert reply.returncode == status, reply.stdout
        result = json.loads(reply.stdout.splitlines()[-1])
        if status:
            assert result['event'] == {1: 'error', 2: 'cancelled'}[status]
            assert before == set((tmp_path/'out').iterdir())
            return
        output, = result['files']
        return Path(output)

    order = cli(manifest, root, PREPARE)
    ticket = read(order)
    assert ticket['request_count'] == 3 and ticket['request_bytes'] == 7
    assert ticket['original']['counts'] == normal['counts']
    rows = {r['path']: r for r in ticket['requested']}
    assert {p: r['reason'] for p, r in rows.items()} == {
        '长度.txt': 'size_mismatch', '嵌套/改动': 'hash_mismatch', '缺失.txt': 'missing'}
    assert rows['嵌套/改动']['sha256'] == hashlib.sha256(b'foo').hexdigest()
    raw = order.read_text(encoding='utf-8')
    assert not any(name in raw for name in ('私有交付位置', '本机多余文件', '留存.txt', str(tmp_path),
                                              hashlib.sha256(b'bar').hexdigest()))
    source = sender(tmp_path)
    cli(root, order, ASSEMBLE, status=1)
    retry = cli(order, source, ASSEMBLE)
    assert retry.name == '补交副本' and retry.is_dir() and not retry.is_relative_to(source)
    assert {path.relative_to(retry).as_posix() for path in retry.rglob('*') if path.is_file()} == set(rows)
    assert all(not (source/name).samefile(retry/name) for name in rows)
    assert order.read_text(encoding='utf-8') == raw
    receipt = cli(retry, order, RECHECK)
    result = read(receipt)
    assert result['verdict'] == 'subset_match' and result['counts']['matched'] == 3
    assert result['original']['counts']['extra'] == 1 and '原清单' in result['scope']
    assert (root/'嵌套'/'改动').read_bytes() == b'bar' and not (root/'缺失.txt').exists()
    with pytest.raises(ValueError, match='报告'):
        run(tmp_path, receipt, tool='file.collect_delivery_reports')
    (retry/'嵌套'/'改动').write_bytes(b'err')
    (retry/'无关秘密').touch()
    (retry/'长度.txt').unlink()
    path = run(tmp_path, order, retry, mode=RECHECK)
    result = read(path)
    assert result['verdict'] == 'subset_differences'
    assert result['counts']['hash_mismatch'] == result['counts']['missing'] == result['counts']['extra'] == 1
    assert result['omitted_details'] == 1 and '无关秘密' not in path.read_text(encoding='utf-8')
    assert (source/'嵌套'/'改动').read_bytes() == b'foo' and (source/'长度.txt').read_bytes() == b'long'
    (tmp_path/'stop').touch()
    cli(source, order, ASSEMBLE, status=2)


def test_no_silent_truncation_at_ordinary_report_cap(tmp_path):
    root = tmp_path/'空'
    root.mkdir()
    manifest = tmp_path/'源.json'
    data = [dict(path=f'{i}.txt', bytes=0, sha256=hashlib.sha256(b'').hexdigest()) for i in range(520)]
    manifest.write_text(json.dumps(dict(version=1, algorithm='sha256', files=data, file_count=520,
                                       total_bytes=0, skipped_special=0)), encoding='utf-8')
    assert read(run(tmp_path, root, manifest))['omitted_details'] == 20
    order = run(tmp_path, root, manifest, mode=PREPARE)
    assert len(read(order)['requested']) == 520
    report = run(tmp_path, root, order, mode=RECHECK)
    result = read(report)
    assert result['counts']['missing'] == 520 and result['omitted_details'] == 20
    assert read(receipt(tmp_path, report))['counts']['missing'] == 520


def test_conflicts_and_unknown_scope_never_become_a_clean_delivery(tmp_path):
    source = tmp_path/'发送'
    receiver = tmp_path/'接收'
    source.mkdir()
    receiver.mkdir()
    for name in ['可补', '不区分大小写A', '目录占位']:
        (source/name).touch()
    for name in ['祖先', 'é']:
        (source/name).mkdir()
        (source/name/'内容').touch()
    manifest = run(tmp_path, source, tool='folder.file_hash_manifest')
    data = read(manifest)
    del data['skipped_special']
    manifest.write_text(json.dumps(data), encoding='utf-8')
    (receiver/'不区分大小写a').touch()
    (receiver/'目录占位').mkdir()
    (receiver/'祖先').touch()
    (receiver/'e\u0301').mkdir()
    order = run(tmp_path, receiver, manifest, mode=PREPARE)
    assert [r['path'] for r in read(order)['requested']] == ['可补']
    assert read(order)['original']['manual_review'] == 4
    pending = tmp_path/'补充'
    pending.mkdir()
    (pending/'可补').touch()
    path = run(tmp_path, pending, order, mode=RECHECK)
    report = read(path)
    assert report['verdict'] == 'subset_match' and report['original']['source_skipped_special'] is None
    assert '源端 未知' in report['notice'] and '人工核对' in report['notice']
    original = read(receipt(tmp_path, path))['original_exceptions']
    assert original['source_skipped_special'] is None and original['manual_review'] == 4
    text = receipt(tmp_path, path, fmt='txt').read_text(encoding='utf-8')
    assert '源端 未知' in text and '需人工核对 4' in text and '不代表整批通过' in text


def test_special_file_or_ancestor_is_manual_review_not_a_request(tmp_path):
    source = tmp_path/'发送'
    (source/'子').mkdir(parents=True)
    (source/'子'/'数据').touch()
    (source/'文档').touch()
    receiver = tmp_path/'接收'
    receiver.mkdir()
    try:
        (receiver/'子').symlink_to(source/'子', target_is_directory=True)
        (receiver/'文档').symlink_to(source/'文档')
    except OSError:
        pytest.skip('link permissions required')
    manifest = run(tmp_path, source, tool='folder.file_hash_manifest')
    order = run(tmp_path, receiver, manifest, mode=PREPARE)
    payload = read(order)
    assert not payload['requested'] and payload['summary'] == '需人工核对'
    assert payload['original']['manual_review'] == payload['original']['receiver_skipped_special'] == 2
    with pytest.raises(ValueError, match='没有可复核项'):
        run(tmp_path, receiver, order, mode=RECHECK)


@pytest.mark.parametrize('change', [
    lambda d: d.update(request_count=True), lambda d: d.update(request_bytes=0),
    lambda d: d['requested'][0].update(path='../错'), lambda d: d['requested'][0].update(path='NUL'),
    lambda d: d['requested'][0].update(path=d['requested'][1]['path']),
    lambda d: d['requested'][0].update(reason='extra'), lambda d: d['requested'][0].update(sha256='fake'),
    lambda d: d['original'].update(skipped_special=1), lambda d: d['original'].update(manual_review=True),
    lambda d: d['original']['counts'].update(hash_mismatch=2), lambda d: d.update(files=[]),
])
def test_invalid_orders_publish_nothing(tmp_path, change, monkeypatch):
    root, manifest = sample(tmp_path)
    order = run(tmp_path, root, manifest, mode=PREPARE)
    payload = read(order)
    change(payload)
    order.write_text(json.dumps(payload), encoding='utf-8')
    monkeypatch.setattr(delivery_supplement, 'assemble', lambda *args: pytest.fail('accepted an invalid order'))
    for mode in (RECHECK, ASSEMBLE):
        with pytest.raises(ValueError):
            run(tmp_path/'test', root, order, mode=mode)
    assert not list((tmp_path/'test'/'out').iterdir())


def test_cancellation_scope_and_budget(tmp_path, monkeypatch):
    root, manifest = sample(tmp_path)
    order = run(tmp_path, root, manifest, mode=PREPARE)
    with pytest.raises(ValueError):
        run(tmp_path, root, order)
    with pytest.raises(ValueError, match='补交单'):
        run(tmp_path, root, manifest, mode=RECHECK)
    stop = tmp_path/'stop'
    with pytest.raises(Cancelled):
        run(tmp_path/'cancel', root, manifest, mode=PREPARE, cancel=stop, progress=lambda *a, **k: stop.touch())
    assert not list((tmp_path/'cancel'/'out').iterdir())
    monkeypatch.setattr(delivery_supplement, 'MAX_ORDER', 40)
    for mode, path in [(PREPARE, manifest), (RECHECK, order), (ASSEMBLE, order)]:
        with pytest.raises(ValueError, match='12 MiB'):
            run(tmp_path/'oversize', root, path, mode=mode)
        assert not list((tmp_path/'oversize'/'out').iterdir())


@pytest.fixture
def transfer(tmp_path):
    receiver, manifest = sample(tmp_path)
    return sender(tmp_path), run(tmp_path, receiver, manifest, mode=PREPARE)


def test_sender_reads_only_requested_files_once_and_commits_one_folder(tmp_path, transfer, monkeypatch):
    source, order = transfer
    requests = [r['path'] for r in read(order)['requested']]
    opened = []
    stable = file_snapshot.read_stable_file

    def observe(path, *args, **kwargs):
        local = display_path(Path(path))
        if local.is_relative_to(source):
            opened.append(local.relative_to(source).as_posix())
        return stable(path, *args, **kwargs)

    monkeypatch.setattr(file_snapshot, 'read_stable_file', observe)
    commit_id = 'b' * 32
    result = execute(dict(tool=TOOL, inputs=[str(source), str(order)], output=str(tmp_path/'out'),
                          params={'mode': ASSEMBLE}, output_commit_id=commit_id))
    directory = Path(result['directory'])
    assert opened == requests
    assert result['files'] == [str(directory/'补交副本')]
    assert [(r['path'], r['folder']) for r in read(directory/'.omnora-commit.json')['outputs']] == [('补交副本', True)]
    assert not (directory/'补交副本'/'.omnora-commit.json').exists()
    assert output_format(TOOL, {'mode': ASSEMBLE}) is None
    for mode in ({}, {'mode': PREPARE}, {'mode': RECHECK}):
        assert output_format(TOOL, mode) == 'json'


@pytest.mark.parametrize('problem,reason', [('missing', '同路径'), ('length', '大小不符'),
                                            ('hash', 'SHA-256'), ('link', '同路径')])
def test_sender_refuses_wrong_sources_and_output_inside_source(tmp_path, transfer, problem, reason):
    source, order = transfer
    target = source/'嵌套'/'改动'
    if problem in ('missing', 'link'):
        target.unlink()
        if problem == 'link':
            try:
                target.symlink_to(source/'其他同内容.txt')
            except OSError:
                pytest.skip('link permissions required')
    else:
        target.write_bytes(b'longer' if problem == 'length' else b'bar')
    with pytest.raises(ValueError, match=reason):
        run(tmp_path/'failed', order, source, mode=ASSEMBLE)
    assert not list((tmp_path/'failed'/'out').iterdir())
    with pytest.raises(ValueError, match='输入文件夹内部'):
        run(source, order, source, mode=ASSEMBLE)
    assert not (source/'out').exists()


@pytest.mark.parametrize('problem', ['cancel-copy', 'cancel-verify', 'changed-source', 'changed-copy', 'extra'])
def test_sender_aborts_after_partial_write_without_publishing(tmp_path, transfer, problem):
    source, order = transfer
    stop = tmp_path/'cancel'
    base = tmp_path/'partial'
    requests = read(order)['requested']
    first = requests[0]['path']
    triggered = []

    def interrupt(event, current, total, message):
        if current != (len(requests) if problem == 'cancel-verify' else 1):
            return
        staged, = (base/'out').glob('.formabox-*/补交副本')
        assert (staged/first).is_file()
        triggered.append(True)
        if problem.startswith('cancel'):
            stop.touch()
        elif problem == 'extra':
            (staged/'unexpected').touch()
        else:
            folder = source if problem == 'changed-source' else staged
            (folder/first).write_bytes(b'invalid')

    with pytest.raises(Cancelled if problem.startswith('cancel') else ValueError):
        run(base, source, order, mode=ASSEMBLE, progress=interrupt, cancel=stop)
    assert triggered == [True] and not list((base/'out').iterdir())


@pytest.fixture
def recheck(tmp_path, transfer):
    source, order = transfer
    # Leave three real differences and a redacted extra in the recheck.
    (source/'缺失.txt').unlink()
    (source/'长度.txt').write_bytes(b'')
    (source/'嵌套'/'改动').write_bytes(b'bad')
    return run(tmp_path, source, order, mode=RECHECK)


def test_receipt_reports_only_checked_counts_without_reopening_sources(tmp_path, transfer, recheck):
    source, order = transfer
    source.rename(tmp_path/'移走')
    secret = 'private@example.test /home/private ' + hashlib.sha256(b'secret').hexdigest()
    data = read(recheck)
    data.update(scope=secret, notice=secret, account=secret)
    data['original']['name'] = data['details'][0]['hash'] = secret
    recheck.write_text(json.dumps(data), encoding='utf-8')
    raw = recheck.read_bytes()
    shared = receipt(tmp_path, recheck)
    result = read(shared)
    assert result['kind'] == 'omnora.folder_supplement_receipt'
    assert result['verdict'] == 'subset_differences' and result['whole_delivery_verified'] is False
    assert result['requested_count'] == 3 and result['original_exceptions']['extra'] == 1
    assert result['counts'] == dict(matched=0, missing=1, size_mismatch=1, hash_mismatch=1, unreadable=0, extra=1)
    for path in [shared, receipt(tmp_path, recheck, fmt='txt')]:
        text = path.read_text(encoding='utf-8')
        assert '不代表整批通过' in text and '不认证来源' in text
        assert not any(key in text for key in [str(tmp_path), recheck.name, '嵌套', '长度.txt', '缺失.txt',
                                               *secret.split(), 'details', 'path', 'sha256'])
    assert recheck.read_bytes() == raw
    for files in [(shared,), (order,), (recheck, shared), (recheck, recheck)]:
        with pytest.raises(ValueError):
            receipt(tmp_path/'invalid', *files)
    with pytest.raises(ValueError):
        run(tmp_path/'invalid', shared, tool=COLLECT)
    assert not list((tmp_path/'invalid'/'receipts').iterdir())


def test_specials_in_recheck_do_not_count_as_a_match(tmp_path, transfer):
    source, order = transfer
    copies = run(tmp_path, source, order, mode=ASSEMBLE)
    try:
        (copies/'跳过').symlink_to(source/'长度.txt')
    except OSError:
        pytest.skip('link permissions required')
    path = run(tmp_path, copies, order, mode=RECHECK)
    data = read(receipt(tmp_path, path))
    assert data['verdict'] == 'subset_incomplete' and data['skipped_special'] == 1
    assert data['counts']['matched'] == data['requested_count'] == 3 and not data['whole_delivery_verified']


@pytest.mark.parametrize('edit', [
    lambda d: d.update(verdict='subset_match'), lambda d: d.update(summary='整批通过'),
    lambda d: d.update(skipped_special=False), lambda d: d.update(skipped_special=10_000),
    lambda d: d['original'].pop('source_skipped_special'), lambda d: d['original'].update(skipped_special=1),
    lambda d: d['original'].update(manual_review=1), lambda d: d['counts'].update(missing=True),
    lambda d: d['counts'].update(matched=1), lambda d: d.update(details=[], omitted_details=4),
    lambda d: d['details'][0].update(status='extra'), lambda d: d['details'][0].update(path='../外部'),
    lambda d: d['details'][0].update(path=d['details'][1]['path']),
    lambda d: d['details'][0].update(path=d['details'][1]['path'] + '/内容'),
    lambda d: d.update(source='folder_manifest', verdict='differences'),
])
def test_no_receipt_for_inconsistent_subset(tmp_path, recheck, edit):
    data = read(recheck)
    edit(data)
    recheck.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError):
        receipt(tmp_path, recheck)
    with pytest.raises(ValueError):
        run(tmp_path, recheck, tool=COLLECT)
    assert not list((tmp_path/'receipts').iterdir())


def test_receipt_rejects_empty_and_changed_inputs_and_cancellation(tmp_path, recheck):
    doc = read(recheck)
    doc.update(verdict='subset_match', summary='补交项一致', details=[], omitted_details=0)
    doc['counts'] = doc['original']['counts'] = dict.fromkeys(doc['counts'], 0)
    raw = recheck.read_bytes()
    for bad in [json.dumps(doc).encode(), raw[:-1], b'{"version": 1,' + raw[1:]]:
        recheck.write_bytes(bad)
        with pytest.raises(ValueError):
            receipt(tmp_path, recheck)
    recheck.write_bytes(raw)
    stop = tmp_path/'stop'
    with pytest.raises(Cancelled):
        receipt(tmp_path, recheck, cancel=stop, progress=lambda *a, **k: stop.touch())

    def change(event, current, **_):
        if current == 1:
            recheck.write_bytes(raw + b' ')

    with pytest.raises(ValueError, match='发生变化'):
        receipt(tmp_path, recheck, progress=change)
    assert not list((tmp_path/'receipts').iterdir())
