import codecs
import json
import subprocess
import sys

import pytest


def invoke(root, content, pointer):
    file = root / '带中文的源.json'
    file.write_bytes(content)
    out = root / '结果'
    cmd = [sys.executable, '-m', 'formabox', 'run', '--request', '-']
    req = dict(tool='data.json_extract_pointer', inputs=[str(file)], output=str(out), params=dict(pointer=pointer))
    res = subprocess.run(cmd, input=json.dumps(req), encoding='utf-8', capture_output=True, timeout=30)
    assert file.read_bytes() == content
    return res, list(out.rglob('*.json'))


def test_actual_worker_json_pointer_escapes_index_and_exact_numbers(tmp_path):
    source = '{"中/文":{"~1":[{"数":1.234567890123456789e+23,"负零":-0,"标志":true,"串":"23"}]}}'
    res, outputs = invoke(tmp_path, codecs.BOM_UTF8 + source.encode(), '/中~1文/~01/0')
    assert res.returncode == 0, res.stdout + res.stderr
    [target] = outputs
    assert target.read_text(encoding='utf-8') == '{"数": 1.234567890123456789e+23,"负零": -0,"标志": true,"串": "23"}\n'


@pytest.mark.parametrize('raw,pointer,answer', [
    (b'{"":null}', '/', 'null'), (b'[true,false]', '', '[true, false]'),
    (b'{"01":12345}', '/01', '12345'), (b'{"a":[1,2]}', '/a/1', '2'),
])
def test_valid_scalars_empty_keys_and_root(tmp_path, raw, pointer, answer):
    res, outputs = invoke(tmp_path, raw, pointer)
    assert res.returncode == 0, res.stdout + res.stderr
    [target] = outputs
    assert target.read_text(encoding='utf-8') == answer + '\n'


@pytest.mark.parametrize('raw,pointer', [
    (b'{"a":1,"a":2}', '/a'), (b'[1,2]', '/01'), (b'{"x":1}', '/x~2'),
    (b'[NaN]', '/0'), (b'{"x":"\\ud800"}', '/x'), (b'{"x":1}', '/y'),
])
def test_ambiguous_or_invalid_input_has_no_publication(tmp_path, raw, pointer):
    res, outputs = invoke(tmp_path, raw, pointer)
    assert res.returncode != 0
    assert not outputs and not list((tmp_path / '结果').iterdir())
