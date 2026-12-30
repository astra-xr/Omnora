"""Boundaries shared by packaged engine jobs and offline diagnostics."""
from hashlib import sha256
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from formabox import media_sandbox as sandbox, textops
from formabox.__main__ import engine_availability
from formabox.core import Context, EngineFailed, MissingDependency, TOOLS, register_tools
from formabox.officefiles import inspect_office_input


def test_redaction_terms_not_repeated_in_diagnostics_or_serialized_flows():
    from formabox.__main__ import command_request
    from formabox.task_feedback import safe_text
    from formabox.workflow import normalize_workflow
    from formabox.protocol import InvalidRequest
    register_tools()
    params = {'terms': 'first-token | second-token'}
    request = {'tool': 'privacy.docx_text', 'params': params}
    assert 'token' not in safe_text('first-token and second-token', request)
    with pytest.raises(InvalidRequest, match='params-stdin'):
        command_request(SimpleNamespace(input=[], output='', cancel=None, command='apply',
                                        tool=request['tool'], params_stdin=False, param=['terms=private']))
    node = dict(request, id='mask', kind='tool', **{'from': ['input']})
    with pytest.raises(InvalidRequest, match='遮盖词'):
        normalize_workflow({'version': 1, 'nodes': [node]})
    node['params'] = {'terms': ''}
    normalize_workflow({'version': 1, 'nodes': [node]})


def test_voice_dependencies_are_declared_before_submission(monkeypatch):
    import importlib.util
    original = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, 'find_spec',
                        lambda module: None if module == 'onnxruntime' else original(module))
    register_tools()
    engines = TOOLS['audio.vocal_onnx'][0]['engines']
    assert set(engines) == {'ffmpeg', 'onnx', 'onnxruntime', 'numpy'}
    assert not engine_availability()['onnxruntime']


@pytest.mark.parametrize('names', [
    [], ['0002.png'], ['0001.png', '0003.png'], ['0001.png', '0002.png', '0003.png'],
    ['0001.png', 'other.png'], ['0001.wav'], ['0001.PNG'],
])
def test_isolated_sequences_reject_gaps_extra_files_and_overruns(tmp_path, names):
    folder = tmp_path / 'out'
    folder.mkdir()
    for name in names:
        (folder / name).write_bytes(b'data')
    with pytest.raises(EngineFailed):
        sandbox.accept_sequence(Context(tmp_path), folder, '片段-', '.png', 2)
    assert list(tmp_path.iterdir()) == [folder]


def test_isolated_sequence_returns_only_numbered_results(tmp_path, monkeypatch):
    source = tmp_path / '原片 100%.mp4'
    source.write_bytes(b'source')
    engine = tmp_path / 'ffmpeg.exe'
    engine.write_bytes(b'engine')
    ctx = Context(tmp_path)
    monkeypatch.setattr(sandbox, 'broker_for', lambda *args: 'broker')

    def run(command, cwd):
        assert command == ['broker', '--ffmpeg', '-i', 'input.bin', 'out/%04d.png']
        assert (cwd / 'input.bin').read_bytes() == b'source'
        for index in (2, 1):
            (cwd / f'out/{index:04d}.png').write_bytes(bytes([index]))

    monkeypatch.setattr(ctx, 'run', run)
    sandbox.run_ffmpeg(ctx, [engine, '-i', source, 'original%04d.png'], source=source,
                       sequence=('原片 100%-', '.png', 2), cwd=tmp_path)
    assert [(tmp_path / f'原片 100%-{n:04d}.png').read_bytes() for n in (1, 2)] == [b'\x01', b'\x02']
    assert source.read_bytes() == b'source'


@pytest.mark.parametrize('names', [[], ['../segment-000.mp4'], ['segment-002.mp4'], ['x.mp4']])
def test_invalid_timeline_playlist_never_starts(tmp_path, monkeypatch, names):
    ctx = Context(tmp_path)
    monkeypatch.setattr(ctx, 'run', lambda *a, **k: pytest.fail('unexpected launch'))
    with pytest.raises(ValueError, match='片段'):
        sandbox.join_segments(ctx, 'ffmpeg', tmp_path, names, tmp_path / 'video.mp4')


@pytest.mark.parametrize('suffix', ['', '.temp'])
def test_first_pass_imports_verified_logs_into_read_only_area(tmp_path, suffix):
    folder = tmp_path / 'out'
    folder.mkdir()
    names = ['encode-0.log', 'encode-0.log.mbtree']
    for name in names:
        (folder / (name + suffix)).write_bytes(name.encode())
    sandbox.prepare_pass_logs(Context(tmp_path), tmp_path)
    assert not list(folder.iterdir())
    for name in names:
        assert (tmp_path / name).read_bytes() == name.encode()


@pytest.mark.parametrize('extra', [None, 'encode-0.log.temp', 'unrelated.bin', 'encode-0.log.mbtree'])
def test_incomplete_or_ambiguous_pass_logs_block_render(tmp_path, extra):
    folder = tmp_path / 'out'
    folder.mkdir()
    (folder / 'encode-0.log').write_bytes(b'log')
    if extra:
        (folder / extra).write_bytes(b'')
    with pytest.raises(EngineFailed):
        sandbox.prepare_pass_logs(Context(tmp_path), tmp_path)


def test_missing_broker_never_runs_bundled_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, '__file__', str(tmp_path / 'worker/formabox/media_sandbox.py'))
    monkeypatch.setattr(sandbox, 'bundled_engine', lambda _: 'ffmpeg.exe')
    ctx = Context(tmp_path)
    monkeypatch.setattr(ctx, 'run', lambda *a, **k: pytest.fail('unsafe fallback'))
    with pytest.raises(MissingDependency, match='隔离'):
        sandbox.run_ffmpeg(ctx, ['ffmpeg.exe', '-version'])


@pytest.mark.parametrize('case', ['complete', 'fail', 'empty', 'changed', 'existing'])
def test_media_only_admits_verified_output(tmp_path, monkeypatch, case):
    engine = tmp_path / 'ffmpeg.exe'
    engine.write_bytes(b'engine')
    sample = tmp_path / '中文 a.wav'
    sample.write_bytes(b'original')
    target = tmp_path / 'sample.wav'
    if case == 'existing':
        target.write_bytes(b'keep')
    ctx = Context(tmp_path)
    monkeypatch.setattr(sandbox, 'broker_for', lambda *args: 'broker')
    called = []

    def run(command, cwd):
        called.append(cwd)
        assert command == ['broker', '--ffmpeg', '-i', 'input.bin', 'out/result.wav']
        assert (cwd / 'input.bin').read_bytes() == b'original'
        assert (cwd / 'input.bin').stat().st_nlink == 1
        if case == 'fail':
            raise EngineFailed('isolation failed')
        (cwd / command[-1]).write_bytes(b'' if case == 'empty' else b'result')

    monkeypatch.setattr(ctx, 'run', run)
    command = [str(engine), '-i', 'bad' if case == 'changed' else str(sample), str(target)]
    if case == 'complete':
        sandbox.run_ffmpeg(ctx, command, source=sample, target=target)
        assert target.read_bytes() == b'result'
    else:
        with pytest.raises((EngineFailed, ValueError, FileExistsError)):
            sandbox.run_ffmpeg(ctx, command, source=sample, target=target)
        assert (target.read_bytes() if target.exists() else None) == (b'keep' if case == 'existing' else None)
    assert len(called) == (0 if case == 'changed' else 1)
    assert all(not path.exists() for path in called)
    assert sample.read_bytes() == b'original'


def test_media_output_rejects_hardlink_and_oversize(tmp_path):
    source = tmp_path / 'output.txt'
    source.write_bytes(b'12345')
    target = tmp_path / 'admitted.txt'
    with pytest.raises(EngineFailed):
        sandbox.accept_output(Context(tmp_path), source, target, max_size=4)
    try:
        (tmp_path / 'link.txt').hardlink_to(source)
    except OSError:
        pytest.skip('hardlinks unavailable')
    with pytest.raises(EngineFailed):
        sandbox.accept_output(Context(tmp_path), source, target)
    assert not target.exists()


def test_whisper_rechecks_copied_weights_before_launch(tmp_path, monkeypatch):
    from formabox import studio_speech
    ctx = Context(tmp_path)
    model = tmp_path / 'model'
    model.write_bytes(b'changed')
    monkeypatch.setattr(studio_speech, 'MODEL_SHA', sha256(b'original').hexdigest())
    monkeypatch.setattr(ctx, 'run', lambda *a, **k: pytest.fail('model changed'))
    with pytest.raises(EngineFailed, match='模型校验'):
        sandbox.run_whisper(ctx, 'test-engine', model, tmp_path / 'audio.wav', tmp_path, 'en', 2)


@pytest.mark.parametrize('name,content', [
    ('word/vbaProject.bin', b'macro'),
    ('word/activeX/item.xml', b'<control/>'),
    ('word/_rels/document.xml.rels', b'<Relationships><Relationship TargetMode="External" Target="https://private.invalid/img" Type="image"/></Relationships>'),
    ('word/_rels/document.xml.rels', b'<Relationship Target="file:///private" Type="image"/>'),
    ('word/_rels/document.xml.rels', b'<!DOCTYPE r><r/>'),
    ('../escape', b'bad'),
])
def test_office_rejects_unsafe_staged_package_before_engine(tmp_path, monkeypatch, name, content):
    source = tmp_path / 'private.docx'
    with ZipFile(source, 'w') as doc:
        doc.writestr('word/document.xml', '<document/>')
        doc.writestr(name, content)
    ctx = Context(tmp_path, progress=lambda *a, **k: None)
    monkeypatch.setattr(ctx, 'run', lambda *a, **k: pytest.fail('unsafe Office input reached engine'))
    with pytest.raises(EngineFailed, match='文档安全检查') as exc:
        textops.office_export(ctx, [source], 'pdf', executable='test')
    assert 'private' not in str(exc.value)
    assert list(tmp_path.iterdir()) == [source]


def test_office_allows_embedded_resource_and_passive_hyperlink(tmp_path):
    source = tmp_path / 'sample.docx'
    with ZipFile(source, 'w') as doc:
        doc.writestr('word/document.xml', '<document/>')
        doc.writestr('word/_rels/document.xml.rels', '<Relationships>'
                     '<Relationship Target="media/embedded.png" Type="image"/>'
                     '<Relationship TargetMode="External" Target="https://example.org" Type="x/hyperlink"/>'
                     '</Relationships>')
    inspect_office_input(Context(tmp_path), source)


def test_odf_remote_image_rejected(tmp_path):
    source = tmp_path / 'sample.odt'
    with ZipFile(source, 'w') as doc:
        doc.writestr('content.xml', '<image xmlns:xlink="urn:xlink" xlink:href="https://example.org/img"/>')
    with pytest.raises(EngineFailed, match='外部资源'):
        inspect_office_input(Context(tmp_path), source)
