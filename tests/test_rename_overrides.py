import json
from pathlib import Path

import pytest

from formabox.core import execute, register_tools
from formabox.fileops import preview_rename

register_tools()


def request(tmp_path, inputs, params):
    return dict(tool='file.rename', inputs=[str(item) for item in inputs], params=params, output=str(tmp_path / 'out'))


def execute_request(spec):
    return execute(spec, lambda *args, **kwargs: None)


@pytest.fixture
def inputs(tmp_path):
    first, second = tmp_path / '甲.txt', tmp_path / '乙.txt'
    first.write_bytes(b'original first')
    second.write_bytes(b'original second')
    return first, second


def test_override_is_rechecked_and_execution_matches_preview(tmp_path, inputs):
    base = request(tmp_path, inputs, {})
    generated = preview_rename(base)
    first, second = generated['rows']
    base['params']['manual_names'] = {first['source']: second['name'].upper()}
    duplicate = preview_rename(base)
    assert [row['custom'] for row in duplicate['rows']] == [True, False]
    assert all('重复' in row['error'] for row in duplicate['rows'])
    base['params']['expected_plan'] = duplicate['plan']
    with pytest.raises(ValueError, match='重复'):
        execute_request(base)
    assert not list((tmp_path / 'out').glob('*'))

    base['params']['manual_names'][first['source']] = '自定义归档.txt'
    current = preview_rename(base)
    assert current['plan'] != duplicate['plan']
    assert not any(row['error'] for row in current['rows'])
    with pytest.raises(ValueError, match='重新预览'):
        execute_request(base)
    base['params']['expected_plan'] = current['plan']
    spec = json.loads(json.dumps(base, ensure_ascii=False))
    paths = [Path(path) for path in execute_request(spec)['files']]
    assert [path.name for path in paths] == ['自定义归档.txt', second['name']]
    assert [path.read_bytes() for path in paths] == [b'original first', b'original second']
    assert [path.read_bytes() for path in inputs] == [b'original first', b'original second']

    del base['params']['manual_names'][first['source']]
    assert preview_rename(base) == generated


@pytest.mark.parametrize('invalid', ['../outside.txt', 'C:stream.txt', 'NUL.txt', 'trailing.', 'bad\nname.txt'])
def test_unsafe_custom_names_cannot_write(tmp_path, inputs, invalid):
    spec = request(tmp_path, inputs, {})
    source = preview_rename(spec)['rows'][0]['source']
    spec['params']['manual_names'] = {source: invalid}
    preview = preview_rename(spec)
    assert preview['rows'][0]['error']
    assert preview['rows'][0]['custom']
    spec['params']['expected_plan'] = preview['plan']
    with pytest.raises(ValueError, match='不安全的文件名'):
        execute_request(spec)
    assert not list((tmp_path / 'out').glob('*'))


def test_custom_source_must_remain_present_and_requires_approved_plan(tmp_path, inputs):
    spec = request(tmp_path, inputs, {})
    source = preview_rename(spec)['rows'][0]['source']
    spec['params']['manual_names'] = {source: '自定义.txt'}
    proof = preview_rename(spec)['plan']
    with pytest.raises(ValueError, match='先预览'):
        execute_request(spec)

    spec['params']['expected_plan'] = proof
    spec['inputs'] = spec['inputs'][1:]
    with pytest.raises(ValueError, match='已不在输入'):
        preview_rename(spec)
    with pytest.raises(ValueError, match='已不在输入'):
        execute_request(spec)
    assert not list((tmp_path / 'out').glob('*'))
