"""Catalog, worker preflight and actual input acceptance: no desktop required."""
import json
from pathlib import Path
import subprocess
import sys

from pypdf import PdfWriter
import pytest

from formabox.core import TOOLS, execute, register_tools
from formabox.flow_preview import accepted_formats, preview_workflow
from formabox.input_contract import contracts


def catalog():
    result = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'list', '--check-engines'],
                            cwd=Path(__file__).resolve().parents[1] / 'worker',
                            check=True, stdout=subprocess.PIPE)
    return {spec['id']: spec for spec in json.loads(result.stdout)}


def test_contracts_are_additive_and_match_live_catalog():
    register_tools()
    specs = catalog()
    assert set(contracts()) <= set(specs) == set(TOOLS)
    for tool, spec in specs.items():
        original = TOOLS[tool][0]
        assert all(spec[key] == original[key] for key in ('minimum', 'maximum', 'engines', 'params'))
        assert set(spec['missing_engines']) <= set(spec['engines'])
        assert spec['input_contract'] == contracts().get(tool)
        if spec['input_contract']:
            rule = spec['input_contract']
            assert rule['kind'] in ('none', 'file', 'folder', 'either')
            assert type(rule['strict']) is bool
            assert rule['suffixes'] == spec['flow_accepts'] == sorted(set(rule['suffixes']))
            assert not rule['suffixes'] or rule['kind'] in ('file', 'either')
            assert all(ext == ext.lower() and '.' not in ext for ext in rule['suffixes'])
    assert 'gif' not in accepted_formats('pdf.compose')
    assert 'ico' not in accepted_formats('image.privacy_clean')
    assert 'onnx' in accepted_formats('audio.vocal_onnx')
    assert 'mkv' in accepted_formats('subtitle.pgs_ocr')
    assert accepted_formats('data.csv_append_rows') == {'csv', 'tsv'}


def preview(tool, paths, engines=None):
    register_tools()
    request = {'inputs': [str(p) for p in paths],
               'workflow': {'version': 1, 'nodes': [
                   {'id': 'step', 'kind': 'tool', 'tool': tool, 'from': ['input'], 'mode': 'batch'}]}}
    return preview_workflow(request, engines or {})['nodes'][0]


def test_strict_formats_counts_and_absent_dependency(tmp_path):
    tsv = tmp_path / '成绩.TSV'
    tsv.write_text('科目\t成绩\n英语\t88\n', encoding='utf-8')
    result = preview('data.convert', [tsv])
    assert result['matched'] == 0
    assert '缺少引擎：PyYAML' in result['messages']
    assert '输入格式不匹配：tsv' in result['messages']
    with pytest.raises(ValueError, match='请选择 JSON'):
        execute(dict(tool='data.convert', inputs=[str(tsv)], output=str(tmp_path / 'out')), lambda *_a, **_k: None)
    assert not list((tmp_path / 'out').glob('Omnora-*'))
    assert preview('data.csv_append_rows', [tsv])['messages'] == ['预计输入数量不符合整批工具要求']
    other = tmp_path / '第二份.CSV'
    other.write_text('科目,成绩\n数学,97\n', encoding='utf-8')
    assert preview('data.csv_append_rows', [tsv, other])['messages'] == []


def test_graph_expands_directories_before_first_step(tmp_path):
    folder = tmp_path / '对照.pdf'
    folder.mkdir()
    (folder / '没有后缀').write_bytes(b'abc')
    result = preview('folder.tree_inventory', [folder])
    assert result['matched'] == 0 and '展开为文件' in result['messages'][0]
    assert preview('file.hash', [folder])['matched'] == 1


def test_renamed_pdf_stays_routable_and_really_splits(tmp_path):
    source = tmp_path / '改名的原件.dat'
    pdf = PdfWriter()
    pdf.add_blank_page(width=100, height=100)
    pdf.write(source)
    result = preview('pdf.split', [source])
    assert result['matched'] == 1 and '处理引擎确认' in result['messages'][0]
    output = execute(dict(tool='pdf.split', inputs=[str(source)], output=str(tmp_path / 'out')),
                     lambda *_a, **_k: None)
    assert Path(output['files'][0]).read_bytes().startswith(b'%PDF')
