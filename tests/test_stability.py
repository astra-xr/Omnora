import errno
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import core
from formabox.protocol import MAX_REQUEST_BYTES, error_code


@pytest.mark.parametrize('input_mode', ['stdin', 'file'])
def test_cli_rejects_oversized_request(tmp_path, input_mode):
    output = tmp_path / 'output'
    request = json.dumps({'tool': 'image.convert', 'inputs': ['unused'], 'output': str(output)}).encode()
    request = request.ljust(MAX_REQUEST_BYTES + 1, b' ')
    request_file = tmp_path / 'request.json'
    if input_mode == 'file':
        request_file.write_bytes(request)
    run = subprocess.run(
        [sys.executable, '-m', 'formabox', 'run', '--request',
         '-' if input_mode == 'stdin' else str(request_file)],
        input=request if input_mode == 'stdin' else None, capture_output=True, timeout=20,
    )
    assert run.returncode == 1
    assert json.loads(run.stdout)['error_code'] == 'invalid_request'
    assert not output.exists()


def test_failed_write_cleans_partial_output_and_can_retry(tmp_path, monkeypatch):
    source = tmp_path / '文件.txt'
    source.write_text('原文件', encoding='utf-8')
    output = tmp_path / 'results'
    output.mkdir()
    saved = output / '现有结果.txt'
    saved.write_text('保留', encoding='utf-8')

    def write_then_fail(ctx, inputs, params):
        ctx.path('partial.txt').write_text('不完整结果', encoding='utf-8')
        raise OSError(errno.ENOSPC, 'test disk full')

    definition, convert = core.TOOLS['text.clean']
    monkeypatch.setitem(core.TOOLS, 'text.clean', (definition, write_then_fail))
    request = dict(tool='text.clean', inputs=[str(source)], output=str(output))
    with pytest.raises(OSError) as error:
        core.execute(request, lambda *args, **kwargs: None)
    assert error_code(error.value) == 'insufficient_space'
    assert error_code(OSError('unspecified I/O error')) == 'io_error'
    assert list(output.iterdir()) == [saved]
    assert saved.read_text(encoding='utf-8') == '保留'

    monkeypatch.setitem(core.TOOLS, 'text.clean', (definition, convert))
    result = core.execute(request, lambda *args, **kwargs: None)
    assert Path(result['files'][0]).is_file()
    assert source.read_text(encoding='utf-8') == '原文件'


def test_engine_timeout_reaps_real_process(tmp_path, monkeypatch):
    spawn = subprocess.Popen
    children = []

    def record_child(*args, **kwargs):
        process = spawn(*args, **kwargs)
        children.append(process)
        return process

    monkeypatch.setattr(core.subprocess, 'Popen', record_child)
    with pytest.raises(TimeoutError) as error:
        core.Context(tmp_path).run([sys.executable, '-c', 'import time; time.sleep(20)'], timeout=0.3)
    assert error_code(error.value) == 'timeout'
    assert len(children) == 1 and children[0].poll() is not None


@pytest.mark.skipif(os.name != 'nt', reason='Windows extended-length paths')
def test_workflow_on_windows_long_unicode_paths(tmp_path):
    root = tmp_path
    for index in range(6):
        root /= f'{index}-' + '很长的目录名称' * 6
    source_directory = core.extended_path(root / '输入')
    source_directory.mkdir(parents=True)
    source = source_directory / '课程 字幕.srt'
    source.write_text('1\n00:00:00,000 --> 00:00:01,000\n测试文字\n', encoding='utf-8')
    assert len(str(core.display_path(source))) > 260

    reply = core.execute({
        'inputs': [str(source)],
        'output': str(core.display_path(root / '结果')),
        'steps': [{'tool': 'subtitle.convert', 'params': {'format': 'vtt'}},
                  {'tool': 'subtitle.transcript', 'params': {}}],
    }, lambda *args, **kwargs: None)
    result, = map(Path, reply['files'])
    assert result.read_text(encoding='utf-8') == '测试文字\n'
    assert source.is_file()
