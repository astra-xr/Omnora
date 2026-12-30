"""Local file transactions only. FBXENC v1 remains unchanged."""
from hashlib import sha256
from pathlib import Path

import pytest

from formabox.core import Cancelled, Context, execute
from formabox.studio_speech import publish_model, response_temp


@pytest.mark.parametrize('existing', [None, b'new', b'old'])
def test_model_download_never_replaces_concurrent_writer(tmp_path, existing):
    model = tmp_path / 'model.bin'
    with response_temp(tmp_path) as temp:
        temp.write_bytes(b'new')
        if existing:
            model.write_bytes(existing)
            before = model.stat()
        if existing == b'old':
            with pytest.raises(ValueError, match='未覆盖'):
                publish_model(temp, model, sha256(b'new').hexdigest(), Context(tmp_path))
        else:
            publish_model(temp, model, sha256(b'new').hexdigest(), Context(tmp_path))
    assert model.read_bytes() == (existing or b'new')
    if existing:
        assert model.stat().st_ino == before.st_ino
    assert list(tmp_path.iterdir()) == [model]


def test_cancel_model_commit_leaves_no_cache_file(tmp_path):
    marker = tmp_path / 'cancel'
    with pytest.raises(Cancelled), response_temp(tmp_path) as temp:
        temp.write_bytes(b'new')
        marker.touch()
        publish_model(temp, tmp_path / 'model.bin', sha256(b'new').hexdigest(), Context(tmp_path, marker))
    assert list(tmp_path.iterdir()) == [marker]


def _run(job, source, folder):
    return execute(dict(tool='privacy.' + job, inputs=[str(source)], output=str(folder),
                        params={'password': 'local-fixture-only'}), progress=lambda *a, **k: None)


@pytest.mark.parametrize('job', ['encrypt', 'decrypt'])
def test_source_changed_during_private_operation_rolls_back(tmp_path, monkeypatch, job):
    sample = tmp_path / '输入.bin'
    sample.write_bytes(b'local' * 300000)
    if job == 'decrypt':
        sample = Path(_run('encrypt', sample, tmp_path / 'initial')['files'][0])
    output = tmp_path / 'output'
    from formabox import file_snapshot
    original = file_snapshot.os.fstat
    info = sample.stat()
    changed = False

    def change_after_open(fd):
        nonlocal changed
        result = original(fd)
        if not changed and file_snapshot.os.path.samestat(info, result):
            changed = True
            with sample.open('ab') as f:
                f.write(b'pending edit')
        return result

    monkeypatch.setattr(file_snapshot.os, 'fstat', change_after_open)
    with pytest.raises(ValueError):
        _run(job, sample, output)
    assert changed and sample.read_bytes().endswith(b'pending edit')
    assert not list(output.iterdir())


def test_cancelled_decryption_does_not_publish_plaintext(tmp_path, monkeypatch):
    source = tmp_path / 'sample.bin'
    source.write_bytes(b'local' * 300000)
    saved = Path(_run('encrypt', source, tmp_path / 'initial')['files'][0])
    before = saved.read_bytes()
    output = tmp_path / 'output'
    from formabox import privacyops

    def interrupt(ctx, src, dest):
        dest.write(src.read(20))
        raise Cancelled('test interruption')

    monkeypatch.setattr(privacyops, 'copy_content', interrupt)
    with pytest.raises(Cancelled):
        _run('decrypt', saved, output)
    assert saved.read_bytes() == before
    assert not list(output.iterdir())
