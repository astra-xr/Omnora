from pathlib import Path
import json
import pytest
from pypdf import PdfWriter

from formabox import core, pdf_sandbox, pdf_transform, preflight_media


@pytest.mark.parametrize('tool', sorted(preflight_media.PDF_INPUTS - {'pdf.decrypt'}))
def test_packaged_preflight_only_uses_page_counter(tmp_path, monkeypatch, tool):
    calls = []
    def count(ctx, source):
        calls.append(source)
        raise pdf_sandbox.InvalidPDF('fixture')
    monkeypatch.setattr(pdf_sandbox, 'isolated_count', count)
    path = tmp_path / 'unreadable.pdf'
    with pytest.raises(preflight_media.Rejected, match='fixture'):
        preflight_media.inspect_document(tool, path, {})
    assert calls == [path]


@pytest.mark.parametrize('fault', ['timeout', 'cancel', 'wrong-count', 'empty', 'changed',
                                  'verification', 'different-copy', 'missing', 'ok'])
def test_selection_fails_closed(tmp_path, monkeypatch, fault):
    source = tmp_path / 'private.pdf'
    doc = PdfWriter()
    doc.add_blank_page(100, 120)
    doc.write(source)
    original = source.read_bytes()
    calls = []
    workspaces = []
    def run(ctx, args, *, cwd, timeout, stdout_file):
        workspaces.append(cwd)
        assert args[-2:] == ['reader', '.pdf']
        raw = (cwd / 'request.json').read_bytes()
        assert source.name.encode() not in raw
        req = json.loads(raw)
        calls.append(req['action'])
        assert (cwd / 'document.pdf').read_bytes() == original
        if req['action'] == 'transform':
            if fault == 'timeout':
                raise TimeoutError()
            if fault == 'cancel':
                raise core.Cancelled()
            if fault != 'missing':
                (cwd / 'out/selected.pdf').write_bytes(b'' if fault == 'empty' else original)
            stdout_file.write(b'true' if fault == 'wrong-count' else b'1')
            return
        assert req == dict(action='check-transform', counts=[1])
        if fault == 'changed':
            source.write_bytes(b'new')
        if fault == 'different-copy':
            (ctx.root / 'selected.pdf').write_bytes(b'other')
        stdout_file.write(b'"invalid"' if fault == 'verification' else b'"verified"')
    monkeypatch.setattr(core.Context, 'run', run)
    monkeypatch.setattr(pdf_sandbox, 'copy_runtime', lambda *a, **kw: None)
    monkeypatch.setattr(pdf_sandbox, 'packaged_broker', lambda: tmp_path / 'broker.exe')
    output = tmp_path / 'results'
    req = dict(tool='pdf.select', inputs=[str(source)], output=str(output))
    if fault == 'ok':
        result = core.execute(req)
        assert Path(result['files'][0]).read_bytes() == original
        assert calls == ['transform', 'check-transform']
    else:
        with pytest.raises((core.Cancelled, core.EngineFailed, OSError, ValueError)):
            core.execute(req)
        assert not list(output.iterdir())
    assert calls and len(set(workspaces)) == len(calls)
    assert not any(p.exists() for p in workspaces)


@pytest.mark.parametrize('group', ['1|', '0', '1-2|3-1', '2|' * 10000 + '1', '1-6000|1-6000'])
def test_limit_group_expansion(group):
    with pytest.raises(ValueError):
        pdf_transform.plan('pdf.split_groups', dict(groups=group), 8000)
