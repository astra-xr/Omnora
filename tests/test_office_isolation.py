import errno
from pathlib import Path
from types import SimpleNamespace

import pytest

from formabox import office_kit, office_sandbox as sandbox, textops
from formabox.core import Cancelled, Context, EngineFailed, MissingDependency


def test_kit_requires_staged_container(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert office_kit.convert('.docx', 'pdf') == 2
    assert office_kit.convert('.docx', '../file') == 2


def test_missing_broker_does_not_fall_back(tmp_path, monkeypatch):
    packaged = tmp_path / 'engines/soffice.com'
    monkeypatch.setattr(sandbox, 'bundled_engine', lambda _: str(packaged))
    monkeypatch.setattr(sandbox, '__file__', str(tmp_path / 'worker/formabox/office_sandbox.py'))
    assert sandbox.broker_for(tmp_path / 'external.exe') is None
    with pytest.raises(MissingDependency, match='隔离'):
        sandbox.broker_for(packaged)


def test_stage_limits(tmp_path, monkeypatch):
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'file').write_bytes(b'123')
    ctx = Context(tmp_path)
    monkeypatch.setattr(sandbox.shutil, 'disk_usage', lambda _: SimpleNamespace(free=2))
    with pytest.raises(OSError) as err:
        sandbox.copy_runtime(ctx, src, tmp_path / 'a', lambda *_: True)
    assert err.value.errno == errno.ENOSPC and not list((tmp_path / 'a').iterdir())
    ctx.cancel = src
    with pytest.raises(Cancelled):
        sandbox.copy_runtime(ctx, src, tmp_path / 'b', lambda *_: True)
    ctx.cancel = None
    monkeypatch.setattr(sandbox, 'stat_is_link', lambda _: True)
    with pytest.raises(EngineFailed, match='链接'):
        sandbox.copy_runtime(ctx, src, tmp_path / 'c', lambda *_: True)


@pytest.mark.parametrize('reply', ['OMNORA_OFFICE_REJECT', 'junk OMNORA_OFFICE_OK', '', None])
def test_parser_fails_closed(tmp_path, monkeypatch, reply):
    ctx = Context(tmp_path)
    source = tmp_path / '敏感.xlsx'
    source.write_bytes(b'private')
    work = []
    def run(args, cwd, stdout_file, **kwargs):
        work.append(cwd)
        assert (cwd / 'document.xlsx').read_bytes() == b'private'
        assert args[1] == '--parser' and '敏感' not in str(args)
        if reply is None:
            raise EngineFailed('敏感')
        stdout_file.write(reply.encode())
        return 'runtime warning on stderr'
    monkeypatch.setattr(ctx, 'run', run)
    monkeypatch.setattr(sandbox, 'copy_runtime', lambda *_: None)
    with pytest.raises(EngineFailed) as err:
        sandbox.run_parser(ctx, tmp_path / 'broker.exe', source, 'inspect')
    assert work and not work[0].exists() and '敏感' not in str(err.value)


def test_parser_stdout_is_separate_from_diagnostics(tmp_path, monkeypatch):
    ctx = Context(tmp_path)
    source = tmp_path / 'document.docx'
    source.write_bytes(b'fixture')
    monkeypatch.setattr(sandbox, 'copy_runtime', lambda *_: None)
    def run(args, cwd, stdout_file, **kwargs):
        stdout_file.write(b'OMNORA_OFFICE_OK\r\n')
        return 'Failed to find real location of python.exe'
    monkeypatch.setattr(ctx, 'run', run)
    sandbox.run_parser(ctx, tmp_path / 'broker.exe', source, 'inspect')


@pytest.mark.parametrize('exc', [EngineFailed('private'), Cancelled('cancel')])
def test_kit_failure_removes_workspace(tmp_path, monkeypatch, exc):
    source = tmp_path / 'private.rtf'
    source.write_bytes(b'original')
    broker = tmp_path / 'broker.exe'
    ctx = Context(tmp_path, progress=lambda *a, **kw: None)
    work = []
    def fail(args, cwd, **kwargs):
        assert args[:2] == [broker, '--office']
        work.append(cwd)
        (cwd / 'out/document.pdf').write_bytes(b'partial')
        raise exc
    monkeypatch.setattr(sandbox, 'broker_for', lambda _: broker)
    monkeypatch.setattr(sandbox, 'stage_office', lambda *_: None)
    monkeypatch.setattr(ctx, 'run', fail)
    with pytest.raises(type(exc)) as err:
        textops.office_export(ctx, [source], 'pdf', executable='soffice')
    assert 'private' not in str(err.value) and work and not work[0].exists()
    assert list(tmp_path.iterdir()) == [source] and source.read_bytes() == b'original'
