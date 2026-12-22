"""A graph's missing dependency is optional only on *proven* empty input."""
import json
from pathlib import Path
import pytest
from formabox import workflow
from formabox.core import execute, register_tools
from formabox.flow_preview import preview_workflow
from formabox.protocol import InvalidRequest


def step(name, tool, *parents):
    return dict(id=name, kind='tool', tool=tool, **{'from': list(parents) or ['input']})


def pick(name, *parents, suffix='wav'):
    return dict(id=name, kind='filter', extensions=[suffix], **{'from': list(parents) or ['input']})


def setup(tmp, *nodes, paths=None):
    register_tools()
    note = tmp / '课堂 笔记.txt'
    note.write_bytes('第一行\r\n第二行'.encode())
    return {'inputs': [str(p) for p in (paths or [note])], 'output': str(tmp / 'out'),
            'workflow': {'version': 1, 'nodes': list(nodes)}}, note


def diagnostic(request):
    # This suite intentionally controls dependency availability; the GUI E2E
    # separately checks a genuinely missing executable using the worker CLI.
    report = preview_workflow(request, {})
    return {row['id']: row for row in report['nodes']}


def idle(row):
    return any(issue['code'] == 'engine_idle' and not issue['blocking'] for issue in row['issues'])


def blocks(row):
    return any(issue['code'] == 'engine' and issue['blocking'] for issue in row['issues'])


def quiet(*args, **kwargs):
    pass


def test_proven_filter_empty_allows_real_notes_branch_preserving_source(tmp_path):
    request, note = setup(tmp_path, pick('sounds'), step('speech', 'audio.transcribe', 'sounds'),
                          step('number', 'text.number_lines'))
    before = note.read_bytes()
    rows = diagnostic(request)
    assert rows['sounds']['matched'] == rows['speech']['incoming'] == 0 and idle(rows['speech'])
    assert not any(i['blocking'] for row in rows.values() for i in row['issues'])
    request['reviewed_idle_nodes'] = ['speech']
    request['output_commit_id'] = 'c8' * 16
    output = execute(request, quiet)
    assert len(output['files']) == 1
    result = Path(output['files'][0])
    assert result.read_bytes() == b'\xef\xbb\xbf' + '1\t第一行\r\n2\t第二行'.encode()
    root = tmp_path / 'out' / ('Omnora-' + 'c8' * 16)
    report = json.loads((root / '工作流报告.json').read_text(encoding='utf8'))
    assert {node['id']: node['state'] for node in report['nodes']} == {'sounds':'done','speech':'skipped','number':'done'}
    assert note.read_bytes() == before
    assert execute(request, quiet)['files'] == output['files']
    with pytest.raises(InvalidRequest, match='已使用|更改'):
        execute(dict(request, reviewed_idle_nodes=[]), quiet)


def test_unknown_output_is_not_a_certificate_even_with_zero_estimated_matches(tmp_path):
    request, _ = setup(tmp_path, step('make', 'file.hash'), pick('sounds', 'make'),
                       step('speech', 'audio.transcribe', 'sounds'))
    rows = diagnostic(request)
    assert rows['speech']['incoming'] == 0 and blocks(rows['speech']) and not idle(rows['speech'])
    request['workflow']['nodes'][0]['tool'] = 'file.copy_tree'  # no known suffix
    assert blocks(diagnostic(request)['speech'])


def test_empty_propagates_through_tools_merges_and_approval_but_not_a_live_parent(tmp_path):
    request, _ = setup(tmp_path, pick('sounds'), pick('one', 'sounds'), step('transform', 'file.hash', 'one'),
                       dict(id='ok', kind='approval', **{'from':['transform']}),
                       step('speech', 'audio.transcribe', 'sounds', 'ok'), step('notes', 'file.hash'))
    assert idle(diagnostic(request)['speech'])
    request['workflow']['nodes'][4]['from'].append('input')
    assert blocks(diagnostic(request)['speech'])


def test_newly_reachable_branch_fails_without_invoking_the_unavailable_tool(tmp_path, monkeypatch):
    source = tmp_path / 'in'
    source.mkdir()
    request, note = setup(source, pick('sounds'), step('speech','audio.transcribe','sounds'),
                          pick('text',suffix='txt'), step('note','file.hash','text'), paths=[source])
    request['output'] = str(tmp_path / 'out')
    assert idle(diagnostic(request)['speech'])
    request['reviewed_idle_nodes'] = ['speech']
    (source/'后来.wav').write_bytes(b'changed membership')
    assert blocks(diagnostic(request)['speech'])
    ran = []
    real = workflow.execute_unit
    def capture(node, *args, **kwargs):
        ran.append(node['id'])
        return real(node,*args,**kwargs)
    monkeypatch.setattr(workflow, 'execute_unit', capture)
    with pytest.raises(workflow.WorkflowFailed, match='未启用此分支'):
        execute(request, quiet)
    assert 'speech' not in ran and note.read_bytes() == '第一行\r\n第二行'.encode()
    assert not list((tmp_path/'out').glob('Omnora-*'))


@pytest.mark.parametrize('bad', [None,'speech',['nope'],['sounds'],['speech','speech'],[[]]])
def test_malformed_guard_rejected_before_creating_output(tmp_path, bad):
    req, _ = setup(tmp_path, pick('sounds'), step('speech','audio.transcribe','sounds'))
    req['reviewed_idle_nodes'] = bad
    with pytest.raises(InvalidRequest, match='空分支'):
        execute(req, quiet)
    assert not Path(req['output']).exists()
