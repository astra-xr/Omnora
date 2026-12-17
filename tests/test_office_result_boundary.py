import os
import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from formabox import textops
from formabox.core import Context, EngineFailed, execute


def run_export(tmp_path, monkeypatch, produce):
    source = tmp_path / '中文 样本.rtf'
    source.write_bytes(br'{\rtf1\ansi Original}')

    def make_result(self, command, **kwargs):
        document = Path(command[-1])
        assert document.read_bytes() == source.read_bytes()
        folder = Path(command[command.index('--outdir') + 1])
        produce(folder / 'document.pdf')

    monkeypatch.setattr(textops, 'office_engine', lambda: 'test-only-office-fixture')
    monkeypatch.setattr(Context, 'run', make_result)
    return execute({'tool': 'doc.pdf', 'inputs': [str(source)], 'output': str(tmp_path / 'out')})


def test_accepts_real_pdf_payload(tmp_path, monkeypatch):
    def produce(result):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=250)
        writer.write(result)

    reply = run_export(tmp_path, monkeypatch, produce)
    assert len(PdfReader(reply['files'][0]).pages) == 1


@pytest.mark.parametrize('fixture', ['empty', 'not_pdf', 'truncated_pdf', 'directory', 'symlink', 'hardlink', 'moved_during_copy'])
def test_refuses_unverified_output_and_does_not_commit(tmp_path, monkeypatch, fixture):
    outside = tmp_path / 'protected.pdf'
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(outside)
    before = outside.read_bytes()

    def produce(result):
        if fixture == 'directory':
            result.mkdir()
        elif fixture in ('symlink', 'hardlink'):
            try:
                if fixture == 'symlink':
                    result.symlink_to(outside)
                else:
                    os.link(outside, result)
            except OSError:
                pytest.skip(f'{fixture} unsupported in this environment')
        elif fixture == 'moved_during_copy':
            shutil.copyfile(outside, result)
            original_copy = textops.copy_content

            def copy_and_change(ctx, opened, destination):
                original_copy(ctx, opened, destination)
                with result.open('ab') as stream:
                    stream.write(b'changed')

            monkeypatch.setattr(textops, 'copy_content', copy_and_change)
        elif fixture == 'truncated_pdf':
            result.write_bytes(b'%PDF-1.7\npartial')
        else:
            result.write_bytes(b'' if fixture == 'empty' else b'not a PDF')

    with pytest.raises(EngineFailed, match='LibreOffice'):
        run_export(tmp_path, monkeypatch, produce)
    assert not any((tmp_path / 'out').iterdir())
    assert outside.read_bytes() == before
    assert (tmp_path / '中文 样本.rtf').read_bytes() == br'{\rtf1\ansi Original}'


@pytest.mark.parametrize('kind', ['markers_only', 'no_pages', 'zero_width'])
def test_marker_complete_pdf_requires_a_readable_page_tree(tmp_path, monkeypatch, kind):
    def produce(result):
        if kind == 'markers_only':
            result.write_bytes(b'%PDF-1.7\ntruncated result\n%%EOF\n')
        else:
            writer = PdfWriter()
            if kind == 'zero_width':
                writer.add_blank_page(width=0, height=120)
            writer.write(result)

    with pytest.raises(EngineFailed, match='PDF'):
        run_export(tmp_path, monkeypatch, produce)
    assert not any((tmp_path / 'out').iterdir())
