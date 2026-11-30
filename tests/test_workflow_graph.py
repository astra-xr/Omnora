import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, DecodedStreamObject, NameObject

from formabox.core import Cancelled, execute, find_executable
from formabox.protocol import InvalidRequest
from formabox import workflow
from formabox.workflow import WorkflowFailed, workspace_lock


def graph_request(inputs, output, *nodes):
    return {
        'inputs': [str(item) for item in inputs],
        'output': str(output),
        'output_commit_id': '874ca4e10dfe48b19196351c71c9523f',
        'workflow': {'version': 1, 'nodes': list(nodes)},
    }


def filter_node(name, *extensions, source='input'):
    return {'id': name, 'kind': 'filter', 'from': [source], 'extensions': list(extensions)}


def tool_node(name, tool, source, **parameters):
    return {'id': name, 'kind': 'tool', 'from': [source], 'tool': tool, 'params': parameters}


def test_cancel_resume_with_pdf_and_image(tmp_path):
    pdf = tmp_path / '扫描.pdf'
    image = tmp_path / '原图.png'
    writer = PdfWriter()
    writer.add_blank_page(width=120, height=100)
    writer.write(pdf)
    with Image.new('RGB', (80, 80), (156, 179, 220)) as source:
        source.save(image)
    untouched = tmp_path / '笔记.txt'
    untouched.write_text('keep', encoding='utf-8')
    output = tmp_path / '结果'
    request = graph_request([pdf, image, untouched], output,
                            filter_node('pdf', 'pdf'), tool_node('pages', 'pdf.render', 'pdf'),
                            filter_node('photos', 'png'), tool_node('compressed', 'image.compress', 'photos'))
    partial = output / ('.omnora-flow-' + request['output_commit_id'])
    cancel = tmp_path / 'cancel'
    request['cancel'] = str(cancel)

    def interrupt(event, **values):
        if (partial / 'pages' / '0001').is_dir():
            cancel.touch()

    with pytest.raises(Cancelled):
        execute(request, interrupt)
    first = next((partial / 'pages' / '0001' / 'files').iterdir())
    timestamp = first.stat().st_mtime_ns
    cancel.unlink()
    result = execute(request, lambda *a, **kwargs: None)
    assert len(result['files']) == 2
    assert Path(result['files'][0]).stat().st_mtime_ns == timestamp
    assert [Path(path).suffix for path in result['files']] == ['.png', '.jpg']
    assert untouched.read_text(encoding='utf-8') == 'keep'
    assert execute(request, lambda *a, **kwargs: None) == result


def test_reject_changed_input_and_verify_checkpoint_lock(tmp_path):
    image = tmp_path / 'a.png'
    with Image.new('RGB', (20, 20), 'blue') as source:
        source.save(image)
    text = tmp_path / 'b.txt'
    text.write_text('not an image', encoding='utf-8')
    output = tmp_path / 'out'
    request = graph_request([image, text], output, tool_node('resize', 'image.resize', 'input', width='10'),
                            tool_node('hashes', 'file.hash', 'input'))
    with pytest.raises(WorkflowFailed, match='已保留成功步骤'):
        execute(request, lambda *a, **kwargs: None)
    partial = output / ('.omnora-flow-' + request['output_commit_id'])
    assert (partial / 'resize' / '0001' / '.flow-unit.json').is_file()
    assert (partial / 'hashes' / '0002' / '.flow-unit.json').is_file()
    with workspace_lock(output / ('.omnora-flow-' + request['output_commit_id'] + '.lock')):
        with pytest.raises(InvalidRequest, match='另一个进程'):
            execute(request, lambda *a, **kwargs: None)
    text.write_text('changed', encoding='utf-8')
    with pytest.raises(InvalidRequest, match='已改变'):
        execute(request, lambda *a, **kwargs: None)


def test_mixed_ocr_recovers_after_process_exits(tmp_path):
    if not find_executable('tesseract'):
        pytest.skip('requires Tesseract')
    scan, photo = tmp_path / '纸质扫描.pdf', tmp_path / '照片.png'
    with Image.new('RGB', (1024, 240), 'white') as image:
        ImageDraw.Draw(image).text((70, 70), 'HELLO OMNORA 123', font=ImageFont.load_default(50), fill='black')
        image.save(scan, 'PDF', resolution=150)
        image.save(photo)
    output = tmp_path / 'processed'
    request = graph_request([scan, photo], output, filter_node('pdf', 'pdf'),
                            tool_node('ocr', 'pdf.ocr', 'pdf', language='eng'),
                            filter_node('photos', 'png'),
                            tool_node('compress', 'image.compress', 'photos', format='webp'))
    request_path = tmp_path / 'request.json'
    request_path.write_text(json.dumps(request), encoding='utf-8')
    partial = output / ('.omnora-flow-' + request['output_commit_id'])
    first_stage = partial / 'ocr' / '0001'
    driver = '''
import json, os, sys
from pathlib import Path
from formabox.core import execute
request, result = map(Path, sys.argv[1:])
def on_progress(*args, **kwargs):
    if result.is_dir():
        os._exit(78)
execute(json.loads(request.read_text(encoding='utf-8')), on_progress)
'''
    interrupted = subprocess.run([sys.executable, '-B', '-c', driver, str(request_path), str(first_stage)],
                                 capture_output=True, timeout=30)
    assert interrupted.returncode == 78, interrupted.stderr.decode(errors='replace')
    saved_pdf = next((first_stage / 'files').glob('*.pdf'))
    stamp = saved_pdf.stat().st_mtime_ns
    resumed = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'run', '--request', str(request_path)],
                             capture_output=True, timeout=30)
    assert resumed.returncode == 0, resumed.stdout.decode(errors='replace')
    result = json.loads(resumed.stdout.decode('utf-8').splitlines()[-1])
    new_pdf, new_image = map(Path, result['files'])
    assert new_pdf.stat().st_mtime_ns == stamp
    assert 'OMNORA' in PdfReader(new_pdf).pages[0].extract_text().upper()
    with Image.open(new_image) as file:
        assert file.format == 'WEBP'
    assert scan.is_file() and photo.is_file()


@pytest.mark.parametrize('nodes', [
    [tool_node('a', 'file.hash', 'b'), tool_node('b', 'file.hash', 'a')],
    [tool_node('a', 'file.hash', 'missing')],
    [tool_node('a', 'privacy.encrypt', 'input', password='temporary-example')],
    [filter_node('a', '../png')],
])
def test_invalid_workflow_fails_before_creating_output(tmp_path, nodes):
    file = tmp_path / 'test.txt'
    file.touch()
    output = tmp_path / 'out'
    with pytest.raises(InvalidRequest):
        execute(graph_request([file], output, *nodes), lambda *a, **kwargs: None)
    assert not output.exists()


def test_preview_routes_real_pdf_without_creating_outputs(tmp_path):
    scan = tmp_path / 'SCAN-1.pdf'
    digital = tmp_path / 'SCAN-2.pdf'
    writer = PdfWriter()
    page = writer.add_blank_page(width=120, height=120)
    writer.write(scan)
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/Font'): DictionaryObject({
            NameObject('/F1'): DictionaryObject({
                NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'),
                NameObject('/BaseFont'): NameObject('/Helvetica'),
            }),
        }),
    })
    text = DecodedStreamObject()
    text.set_data(b'BT /F1 12 Tf 15 55 Td (Omnora) Tj ET')
    page.replace_contents(text)
    writer.add_blank_page(width=120, height=120)
    writer.write(digital)
    assert PdfReader(digital).pages[0].extract_text() == 'Omnora'
    photo = tmp_path / 'photo.png'
    Image.new('RGB', (10, 10), 'blue').save(photo)
    filtered = filter_node('scan', 'pdf')
    filtered['conditions'] = [
        {'field': 'name', 'op': 'glob', 'value': 'scan-?.pdf'},
        {'field': 'bytes', 'op': 'gte', 'value': 100},
        {'field': 'pages', 'op': 'lte', 'value': 1},
        {'field': 'pdf_text', 'op': 'eq', 'value': False},
    ]
    request = graph_request([scan, digital, photo], tmp_path / 'out', filtered,
                            tool_node('hash', 'file.hash', 'scan'),
                            filter_node('photo', 'png'),
                            tool_node('mismatch', 'pdf.render', 'photo'))
    result = subprocess.run([sys.executable, '-B', '-m', 'formabox', 'preview-workflow'],
                            input=json.dumps(request).encode('utf-8'), capture_output=True, timeout=20,
                            env={**os.environ, 'PYTHONPATH': str(Path(workflow.__file__).parent.parent)})
    assert result.returncode == 0, (result.stdout + result.stderr).decode('utf-8', errors='replace')
    preview = json.loads(result.stdout.decode('utf-8').splitlines()[-1])['result']
    nodes = {node['id']: node for node in preview['nodes']}
    assert nodes['scan']['files'] == [str(scan)]
    assert nodes['hash']['pending'] == 1
    assert any('不匹配' in message for message in nodes['mismatch']['messages'])
    assert not Path(request['output']).exists()
    request['workflow']['nodes'] = request['workflow']['nodes'][:2]
    output = execute(request, lambda *args, **kwargs: None)
    hashes = json.loads(Path(output['files'][0]).read_text(encoding='utf-8'))
    assert str(scan.name) in json.dumps(hashes)


def test_retry_repairs_failed_unit_and_preserves_other_branch(tmp_path, monkeypatch):
    first, second = tmp_path / 'first.png', tmp_path / 'second.png'
    for source in (first, second):
        Image.new('RGB', (30, 30), 'blue').save(source)
    output = tmp_path / 'out'
    request = graph_request([first, second], output, tool_node('convert', 'image.convert', 'input'),
                            tool_node('downstream', 'file.hash', 'convert'),
                            tool_node('independent', 'file.hash', 'input'))
    partial = output / ('.omnora-flow-' + request['output_commit_id'])
    original_invoke = workflow.invoke
    fail = True
    calls = []

    def injected(tool, paths, params, context):
        node = context.root.parent.parent.name
        calls.append((node, paths[0].name))
        if fail and node == 'convert' and paths[0].name == second.name:
            raise ValueError('temporary error')
        return original_invoke(tool, paths, params, context)

    monkeypatch.setattr(workflow, 'invoke', injected)
    with pytest.raises(WorkflowFailed, match='temporary error'):
        execute(request, lambda *args, **kwargs: None)
    steps = {row['id']: row for row in json.loads((partial / '.flow-nodes.json').read_text(encoding='utf-8'))['nodes']}
    assert steps['convert']['state'] == 'failed' and steps['convert']['completed'] == 1
    assert steps['downstream']['state'] == 'blocked'
    assert steps['independent']['state'] == 'done' and steps['independent']['completed'] == 2
    saved = next((partial / 'independent' / '0001' / 'files').glob('*.json'))
    saved.write_text('externally modified', encoding='utf-8')
    fail = False
    calls.clear()
    result = execute(request, lambda *args, **kwargs: None)
    final = Path(result['directory'])
    steps = {row['id']: row for row in json.loads((final / '.flow-nodes.json').read_text(encoding='utf-8'))['nodes']}
    assert steps['convert']['reused'] == 1
    assert steps['independent']['reused'] == 1 and steps['independent']['completed'] == 2
    assert len(result['files']) == 4
    assert not any(node == 'convert' and name == first.name for node, name in calls)
    assert not any(node == 'independent' and name == second.name for node, name in calls)
    assert next((final / 'independent').glob('.invalid-0001-*/files/*.json')).read_text() == 'externally modified'


def test_cached_unit_keeps_input_identity_when_content_matches(tmp_path):
    first, second = tmp_path / 'first.txt', tmp_path / 'second.txt'
    first.write_text('same bytes', encoding='utf-8')
    second.write_bytes(first.read_bytes())
    root = tmp_path / 'work'
    root.mkdir()
    context = workflow.Context(root, None, lambda *args, **kwargs: None)
    node = tool_node('hash', 'file.hash', 'input')
    progress = lambda *args, **kwargs: None
    for file in (first, second):
        paths = {file: workflow.identify(file, context)}
        results, _, reused = workflow.execute_unit(node, paths, root / '0001', context, progress)
        assert not reused
        assert file.name in results[0].read_text(encoding='utf-8')
    assert len(list(root.glob('.invalid-0001-*'))) == 1
