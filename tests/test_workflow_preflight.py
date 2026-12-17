"""Read-only routing diagnostics and contribution of every file to confirmation."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from formabox import flow_preview
from formabox.core import register_tools
from formabox.protocol import InvalidRequest


def tool(name, identifier, source='input', mode='each'):
    return {'id': name, 'kind': 'tool', 'from': [source], 'tool': identifier, 'mode': mode}


def plan(paths, *nodes):
    return dict(inputs=list(map(str, paths)), workflow=dict(version=1, nodes=list(nodes)))


def cli(request):
    response = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'preview-workflow'],
                              cwd=Path(__file__).resolve().parents[1] / 'worker',
                              input=json.dumps(request).encode(), capture_output=True, timeout=30)
    assert not response.returncode, response.stdout + response.stderr
    return json.loads(response.stdout.decode('utf-8'))['result']


def test_real_cli_snapshot_covers_unsampled_files_directory_and_graph(tmp_path):
    files = [tmp_path / f'编号 {i:02d}.txt' for i in range(14)]
    for path in files:
        path.write_bytes(b'0001')
    request = plan([tmp_path], tool('check', 'file.hash'))
    before = cli(request)
    assert before['inputs'] == before['hashed'] == 14
    assert len(before['nodes'][0]['input_files']) == 12
    assert before['snapshot'] == cli(request)['snapshot']
    original = files[-1].stat()
    files[-1].write_bytes(b'0002')
    os.utime(files[-1], ns=(original.st_atime_ns, original.st_mtime_ns))
    after = cli(request)
    assert before['nodes'] == after['nodes'] and before['snapshot'] != after['snapshot']
    (tmp_path / '新文件.txt').write_bytes(b'new')
    added = cli(request)
    assert added['inputs'] == 15 and after['snapshot'] != added['snapshot']
    request['workflow']['nodes'][0]['mode'] = 'batch'
    assert added['snapshot'] != cli(request)['snapshot']
    assert len(list(tmp_path.iterdir())) == 15


def test_explicit_errors_vs_uncertain_outputs_and_renamed_files(tmp_path):
    register_tools()
    item = tmp_path / 'lesson.bin'
    item.write_bytes(b'data')
    request = plan([item], tool('strict', 'data.json_extract_pointer'),
                   tool('soft', 'pdf.split'), tool('merge', 'pdf.merge', mode='batch'),
                   tool('source', 'file.hash'), tool('estimate', 'text.number_lines', 'source'),
                   {'id': 'approval', 'kind': 'approval', 'from': ['source']},
                   {'id': 'branch', 'kind': 'filter', 'from': ['input'], 'extensions': ['csv']},
                   tool('branch_hash', 'file.hash', 'branch'))
    result = flow_preview.preview_workflow(request, {'pypdf': True})
    issues = {row['id']: {issue['code']: issue for issue in row['issues']} for row in result['nodes']}
    assert issues['strict']['suffix']['blocking'] and 'json' in issues['strict']['suffix']['action']
    assert issues['merge']['count']['blocking'] and '2' in issues['merge']['count']['action']
    assert not issues['soft']['decoder']['blocking']
    assert not issues['estimate']['edge']['blocking'] and not issues['estimate']['suffix']['blocking']
    assert not issues['approval']['approval']['blocking'] and not issues['branch']['empty_filter']['blocking']
    assert not issues['branch_hash']
    no_engines = flow_preview.preview_workflow(request, {})
    assert any(issue['code'] == 'engine' and issue['blocking'] for row in no_engines['nodes'] for issue in row['issues'])
    assert result['snapshot'] != no_engines['snapshot']


def test_metadata_for_large_files_and_order(tmp_path):
    register_tools()
    small, large = tmp_path / 'a', tmp_path / 'b'
    small.write_bytes(b'one')
    with large.open('wb') as file:
        file.truncate(16 * 1024**2 + 1)
    def signatures(paths):
        result = flow_preview.preview_workflow(plan(paths, tool('check', 'file.hash')), {})
        assert result['hashed'] == 1
        return result['snapshot']
    original = signatures([small, large])
    assert original != signatures([large, small])
    with large.open('ab') as file:
        file.write(b'!')
    assert original != signatures([small, large])


def test_change_during_inspection_and_invalid_condition(tmp_path, monkeypatch):
    register_tools()
    path = tmp_path / 'example.txt'
    path.write_text('before', encoding='utf-8')
    condition = {'id': 'scan', 'kind': 'filter', 'from': ['input'], 'conditions': [{'op': 'gte'}]}
    request = plan([path], condition, tool('check', 'file.hash', 'scan'))
    with pytest.raises(InvalidRequest, match='^scan：'):
        flow_preview.preview_workflow(request, {})
    condition['conditions'] = [{'field': 'bytes', 'op': 'gte', 'value': 1}]
    original = flow_preview.matches
    def editing(*args):
        path.write_text('after', encoding='utf-8')
        return original(*args)
    monkeypatch.setattr(flow_preview, 'matches', editing)
    with pytest.raises(ValueError, match='已变化'):
        flow_preview.preview_workflow(request, {})


def test_original_manifest_can_join_directory_from_another_node(tmp_path):
    from formabox.core import execute
    source = tmp_path / 'source'
    source.mkdir()
    note = source / 'chapter.txt'
    note.write_bytes(b'original')
    manifest, = execute(dict(tool='folder.file_hash_manifest', inputs=[str(source)],
                             output=str(tmp_path / 'manifests')), lambda *a, **kw: None)['files']
    verify = tool('check', 'folder.verify_hash_manifest', mode='batch')
    verify['from'] = ['manifest', 'tree']
    request = plan([note, manifest],
                   {'id': 'docs', 'from': ['input'], 'kind': 'filter', 'extensions': ['txt']},
                   {'id': 'manifest', 'from': ['input'], 'kind': 'filter', 'extensions': ['json']},
                   tool('tree', 'file.copy_tree', 'docs'), verify)
    row = flow_preview.preview_workflow(request, {})['nodes'][-1]
    assert row['matched'] == 2 and not any(issue['blocking'] for issue in row['issues'])
    report, = execute(dict(request, output=str(tmp_path / 'results')), lambda *a, **kw: None)['files']
    assert json.loads(Path(report).read_text(encoding='utf-8'))['verdict'] == 'match'
    direct = plan([source, manifest], tool('direct', 'folder.verify_hash_manifest', mode='batch'))
    row = flow_preview.preview_workflow(direct, {})['nodes'][0]
    assert any(issue['blocking'] and issue['code'] == 'folder' for issue in row['issues'])
