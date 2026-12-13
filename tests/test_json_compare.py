import json
from pathlib import Path
import subprocess
import sys

import pytest

from formabox.core import Cancelled, execute


def request(root, old, new, **params):
    paths = [root / '旧私有快照.json', root / '新私有快照.json']
    paths[0].write_bytes(old.encode('utf-8-sig'))
    paths[1].write_bytes(new.encode('utf-8') if isinstance(new, str) else new)
    return dict(tool='data.json_compare', inputs=list(map(str, paths)),
                output=str(root / '报告'), params=params)


def run(req):
    [path] = execute(req, lambda *args, **kwargs: None)['files']
    return json.loads(Path(path).read_text(encoding='utf-8'))


def test_real_cli_default_anonymous_and_opt_in_paths(tmp_path):
    req = request(tmp_path,
                  '{"私有/~":{"":[1,true,"secret-before"]},"gone":[1,2],"num":1.0}',
                  '{"num":1e0,"私有/~":{"":[1,1,"secret-after"]},"added":{"child":null}}')
    paths = [Path(p) for p in req['inputs']]
    originals = [p.read_bytes() for p in paths]
    for mode in ({}, {'summary_only': False}):
        proc = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'run', '--request', '-'],
                              input=json.dumps(dict(req, params=mode)), capture_output=True,
                              encoding='utf-8', timeout=30, check=True)
        [path] = json.loads(proc.stdout.splitlines()[-1])['files']
        raw = Path(path).read_text(encoding='utf-8')
        data = json.loads(raw)
        assert data['summary'] == dict(added=1, removed=1, changed=1, type_changed=1)
        assert 'secret-' not in raw + proc.stdout + proc.stderr and '快照.json' not in raw
        if not mode:
            assert data['summary_only'] and '私有' not in raw and 'samples' not in data
        else:
            assert data['samples'] == [
                dict(kind='type_changed', pointer='/私有~1~0//1', old_type='boolean', new_type='number'),
                dict(kind='changed', pointer='/私有~1~0//2'), dict(kind='removed', pointer='/gone'),
                dict(kind='added', pointer='/added')]
            assert '隐私' in data['notice'] and data['omitted'] == 0
    assert [p.read_bytes() for p in paths] == originals


def test_exact_precision_keys_and_position(tmp_path):
    old = '{"x":[9007199254740992,0.100000000000000000001,-0,2,3],"y":"[,} {]"}'
    new = '{"y":"[,} {]","x":[9007199254740993,0.100000000000000000002,0,3,2,4]}'
    data = run(request(tmp_path, old, new, summary_only='false', swap_inputs='true'))
    assert data['summary'] == dict(added=0, removed=1, changed=4, type_changed=0)
    assert [s['pointer'] for s in data['samples']] == ['/x/0', '/x/1', '/x/3', '/x/4', '/x/5']


def test_equivalent_numbers_and_root_type(tmp_path):
    data = run(request(tmp_path, '{"a":1,"b":1e1000}', '{"b":10e999,"a":1.00}'))
    assert sum(data['summary'].values()) == 0
    data = run(request(tmp_path, 'null', '{}', summary_only=False))
    assert data['samples'] == [dict(kind='type_changed', pointer='', old_type='null', new_type='object')]


def test_path_cap_counts_all_and_skips_oversize_after_escaping(tmp_path):
    new = {'/' * 256: 0, **{str(i): [1, 2] for i in range(120)}}
    data = run(request(tmp_path, '{}', json.dumps(new), summary_only=False))
    assert data['summary']['added'] == 121 and data['omitted'] == 21
    assert [s['pointer'] for s in data['samples']] == ['/' + str(i) for i in range(100)]


@pytest.mark.parametrize('bad', [
    r'{"secret":0,"\u0073ecret":1}', 'NaN', 'Infinity', b'"\xff"', r'{"x":"\ud800"}',
    r'{"\udfff":1}', '{"secret":}', '1e99999999999999999999', '1' * 4097,
    '[' * 65 + '0' + ']' * 65, '[' + '0,' * 99999 + '0]', ' ' * (8 * 1024**2) + '1'
], ids=['duplicate', 'nan', 'infinite', 'encoding', 'value', 'key', 'invalid', 'exponent',
        'digits', 'depth', 'nodes', 'bytes'])
def test_reject_unsafe_or_ambiguous_without_output(tmp_path, bad):
    with pytest.raises(ValueError) as exc:
        run(request(tmp_path, '{}', bad))
    assert 'secret' not in str(exc.value)
    assert not list((tmp_path / '报告').iterdir())


def test_no_invalid_privacy_mode(tmp_path):
    with pytest.raises(ValueError):
        run(request(tmp_path, '{}', '{"secret": 1}', summary_only='typo'))
    assert not list((tmp_path / '报告').iterdir())


@pytest.mark.parametrize('cancel', [True, False])
def test_cancel_or_source_change_does_not_publish(tmp_path, cancel):
    req = request(tmp_path, '{}', '[]')
    marker = tmp_path / 'cancel'
    req['cancel'] = str(marker)

    def progress(event, **fields):
        if fields.get('current') == 2:
            (marker if cancel else Path(req['inputs'][0])).write_bytes(b'[1,2,3]')

    with pytest.raises(Cancelled if cancel else ValueError):
        execute(req, progress)
    assert not list((tmp_path / '报告').iterdir())
