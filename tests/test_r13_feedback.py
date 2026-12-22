"""Real exception projection and user-facing worker protocol, not a string-presence scan."""
import errno
import json
import subprocess
import sys

import pytest
from formabox.protocol import EngineFailed
from formabox.task_feedback import safe_failure


@pytest.mark.parametrize(('error','code','text'), [
 (json.JSONDecodeError('message', 'private\n!', 8), 'invalid_argument', '第 2 行'),
 (UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid'), 'invalid_encoding', '第 1 个字节'),
 (OSError(errno.ENOSPC, 'private'), 'insufficient_space', '空间'),
 (PermissionError(errno.EACCES,'private','private.txt'), 'permission_denied', '权限'),
 (FileNotFoundError(errno.ENOENT,'private','private.txt'), 'file_not_found', '找不到'),
 (FileExistsError(errno.EEXIST,'private','private.txt'), 'file_conflict', '未覆盖'),
 (NotADirectoryError(errno.ENOTDIR,'private','private.txt'), 'invalid_path','类型不符'),
 (OSError(errno.EBUSY, 'private'), 'file_busy','占用'),
 (EngineFailed('外部工具失败 (7): private Invalid data found'), 'engine_failed','输入媒体数据'),
 (EngineFailed('外部工具失败 (8): private unknown encoder video'), 'engine_failed','编码器'),
])
def test_structured_failure_has_reason_and_no_source_data(error, code, text):
    info = safe_failure(error)
    assert info['code'] == code and text in info['reason'] and 'private' not in str(info)


def test_nested_secrets_locations_and_preserved_constraint():
    private='PRIVATE PASSWORD'
    req = {'workflow':{'nodes':[{'params':{'password':private}}]}, 'inputs':['/folder with spaces/private.txt']}
    error = ValueError(f'页码超出范围：1–2 {private} /folder with spaces/private.txt token=privateToken')
    message=safe_failure(error,req)['reason']
    assert '1–2' in message and '页码超出范围' in message
    assert all(s not in message for s in (private, 'folder with spaces', 'privateToken'))


def test_real_json_worker_reports_line_and_column(tmp_path):
    inp=tmp_path/'secret-source.json'; inp.write_text('{\n"v": ]}',encoding='utf-8')
    proc=subprocess.run([sys.executable,'-B','-m','formabox','run','--request','-'],
        input=json.dumps(dict(tool='data.json',inputs=[str(inp)],params={},output=str(tmp_path/'out'))),
        capture_output=True, text=True, encoding='utf-8',timeout=30)
    assert proc.returncode==1
    report=json.loads(proc.stdout.splitlines()[-1])
    assert report['event']=='error' and '第 2 行' in report['message'] and '第 6 列' in report['message']
    assert str(tmp_path) not in report['message'] and inp.name not in report['message']


def test_workflow_keeps_all_local_item_reasons_after_twenty_without_listing_them_in_shared_error(tmp_path):
    from formabox.core import execute
    from formabox.workflow import WorkflowFailed
    docs=[]
    for i in range(65):
        p=tmp_path/f'private-note-{i:02}.json'; p.write_text('{\n]',encoding='utf-8'); docs.append(str(p))
    output=tmp_path/'out'; task='1'*32
    req=dict(inputs=docs,output=str(output),output_commit_id=task,workflow={'version':1,'nodes':[
        {'id':'json','kind':'tool','tool':'data.json','from':['input'],'mode':'each','params':{}}]})
    with pytest.raises(WorkflowFailed) as e:
        execute(req,lambda *a,**kw:None)
    assert '没有成功的工具产物' in str(e.value) and 'JSON 语法错误' in str(e.value) and 'private-note' not in str(e.value)
    stash=output/('.omnora-flow-'+task); node=json.loads((stash/'.flow-nodes.json').read_bytes())['nodes'][0]
    assert node['error_count']==65 and len(node['errors'])==20 and node['error_pages']==2
    all_lines=node['errors'][:]
    for index in range(2):
        page=json.loads((stash/f'.flow-issues-json-{index}.json').read_bytes())
        assert page['group']==node['error_group'] and page['page']==index
        all_lines.extend(page['items'])
    assert len(all_lines)==65 and len({str(i) for i in all_lines})==65
    assert all('语法错误' in line and str(tmp_path) not in line for line in all_lines)
    assert not (output/('Omnora-'+task)).exists()
