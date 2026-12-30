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


def test_cancel_resume_with_pdf_and_image(tmp_path, monkeypatch):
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
    monkeypatch.setattr(workflow, '__version__', '2.2.99')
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
                            env={**os.environ, 'PYTHONPATH': os.pathsep.join(filter(None, (
                                str(Path(workflow.__file__).parent.parent), os.environ.get('PYTHONPATH'))))})
    assert result.returncode == 0, (result.stdout + result.stderr).decode('utf-8', errors='replace')
    preview = json.loads(result.stdout.decode('utf-8').splitlines()[-1])['result']
    assert preview['summary'] == {'routed': 2, 'no_tool_route': 1, 'uncertain': 0}
    nodes = {node['id']: node for node in preview['nodes']}
    assert nodes['scan']['files'] == [str(scan)]
    assert nodes['hash']['pending'] == 1
    assert any('不匹配' in message for message in nodes['mismatch']['messages'])
    assert not Path(request['output']).exists()
    request['workflow']['nodes'] = request['workflow']['nodes'][:2]
    output = execute(request, lambda *args, **kwargs: None)
    hashes = json.loads(Path(output['files'][0]).read_text(encoding='utf-8'))
    assert str(scan.name) in json.dumps(hashes)


def test_preview_summary_counts_all_sources_once_and_keeps_approval_uncertain(tmp_path):
    from formabox.flow_preview import preview_workflow
    files = [tmp_path / f"item-{index}.txt" for index in range(16)]
    gated, excluded = tmp_path / 'gate.md', tmp_path / 'excluded.bin'
    for path in [*files, gated, excluded]:
        path.write_text('fixture', encoding='utf-8')
    request = graph_request([*files, gated, excluded], tmp_path / 'out',
                            filter_node('docs', 'txt'),
                            tool_node('hash', 'file.hash', 'docs'),
                            tool_node('repeat', 'file.hash', 'docs'),
                            filter_node('gate', 'md'),
                            tool_node('gate-hash', 'file.hash', 'gate'),
                            {'id': 'review', 'kind': 'approval', 'from': ['gate-hash']},
                            tool_node('after', 'file.hash', 'review'))
    result = preview_workflow(request, {})
    assert result['inputs'] == 18
    assert result['summary'] == {'routed': 16, 'no_tool_route': 1, 'uncertain': 1}
    assert len(result['nodes'][0]['files']) == 12
    assert not Path(request['output']).exists()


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


def test_independent_nodes_overlap_and_record_lineage(tmp_path, monkeypatch):
    from threading import Barrier

    source = tmp_path / 'photo.png'
    Image.new('RGB', (20, 20), 'blue').save(source)
    barrier = Barrier(2, timeout=5)
    original = workflow.invoke

    def start_together(tool, inputs, params, context):
        barrier.wait()
        return original(tool, inputs, params, context)

    monkeypatch.setattr(workflow, 'branch_capacity', lambda: 2)
    monkeypatch.setattr(workflow, 'invoke', start_together)
    request = graph_request([source], tmp_path / 'out',
                            tool_node('photos', 'image.compress', 'input', format='webp'),
                            tool_node('hashes', 'file.hash', 'input'))
    result = execute(request, lambda *a, **fields: None)
    report = json.loads(Path(result['report']).read_text(encoding='utf-8'))
    assert {record['node'] for record in report['artifacts']} == {'photos', 'hashes'}
    assert len({record['id'] for record in report['artifacts']}) == 2
    checkpoint = Path(result['directory']) / 'photos' / '0001' / '.flow-unit.json'
    unit = json.loads(checkpoint.read_text(encoding='utf-8'))
    assert unit['tool'] == 'image.compress' and unit['tool_version'] == report['worker_version']
    assert Path(unit['inputs'][0]['path']) == source and len(unit['inputs'][0]['sha256']) == 64
    assert workflow.workflow_status(Path(request['output']), request['output_commit_id'])['state'] == 'done'


def test_study_template_handles_invalid_scan_without_committing_it(tmp_path):
    from formabox.textops import office_engine

    if not find_executable('tesseract') or not office_engine():
        pytest.skip('requires native Tesseract and LibreOffice')
    source = tmp_path / '扫描.pdf'
    photo = tmp_path / '照片.png'
    office = tmp_path / '提纲.rtf'
    broken = tmp_path / '破损.pdf'
    with Image.new('RGB', (1100, 320), 'white') as sample:
        ImageDraw.Draw(sample).text((45, 85), 'OMNORA STUDY GUIDE', fill='black',
                                   font=ImageFont.load_default(68))
        sample.save(source, 'PDF', resolution=150)
        sample.save(photo)
    office.write_text(r'{\rtf1 Local Office Study Guide}', encoding='ascii')
    broken.write_bytes(b'%PDF-1.7 intentionally damaged')
    template = json.loads(Path(workflow.__file__).with_name('flow_templates.json').read_text(encoding='utf-8'))['study']
    assert len(template['nodes']) == 6
    next(node for node in template['nodes'] if node['id'] == 'scans')['params']['language'] = 'eng'
    request = graph_request([source, office, photo, broken], tmp_path / 'out')
    request['workflow'] = template
    original = {file: file.read_bytes() for file in (source, office, photo, broken)}
    with pytest.raises(WorkflowFailed, match='scans'):
        execute(request, lambda *a, **fields: None)
    status = workflow.workflow_status(Path(request['output']), request['output_commit_id'])
    assert status['state'] == 'failed'
    assert {node['id']: node['state'] for node in status['nodes']} == {
        'pdf': 'done', 'office-files': 'done', 'images': 'done',
        'scans': 'failed', 'office-pdf': 'done', 'photos': 'done',
    }
    partial = Path(request['output']) / ('.omnora-flow-' + request['output_commit_id'])
    assert not (partial / 'scans' / '0002').exists()
    library = partial / 'scans' / '0001' / 'files'
    scanned = next(library.glob('*.pdf'))
    assert 'OMNORA' in PdfReader(scanned).pages[0].extract_text().upper()
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(next(library.glob('*.sqlite')))) as index:
        assert index.execute("SELECT page FROM passages WHERE folded LIKE '%omnora%'").fetchone() == (1,)
    converted = next((partial / 'office-pdf' / '0001' / 'files').glob('*.pdf'))
    assert 'Local Office Study Guide' in PdfReader(converted).pages[0].extract_text()
    compressed = next((partial / 'photos' / '0001' / 'files').glob('*.webp'))
    with Image.open(compressed) as result:
        assert result.format == 'WEBP' and result.size == (1100, 320)
    assert all(file.read_bytes() == value for file, value in original.items())


def test_pdf_word_generates_editable_table_when_enabled(tmp_path):
    from zipfile import ZipFile
    from xml.etree import ElementTree as XML

    source = tmp_path / 'table.pdf'
    writer = PdfWriter()
    page = writer.add_blank_page(width=500, height=400)
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/Font'): DictionaryObject({
            NameObject('/F1'): DictionaryObject({
                NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'),
                NameObject('/BaseFont'): NameObject('/Helvetica'),
            }),
        }),
    })
    stream = DecodedStreamObject()
    stream.set_data(b'\n'.join(
        f'BT /F1 12 Tf 1 0 0 1 {x} {y} Tm ({content}) Tj ET'.encode('ascii')
        for y, row in [(340, ('Item', 'Score')), (320, ('Math', '95')), (300, ('Computer', '99'))]
        for x, content in zip((40, 200), row)
    ))
    page.replace_contents(stream)
    writer.write(source)
    result = execute(dict(tool='pdf.docx', inputs=[str(source)], output=str(tmp_path / 'word'),
                          params={'tables': True}), lambda *a, **fields: None)
    with ZipFile(result['files'][0]) as package:
        document = XML.fromstring(package.read('word/document.xml'))
    tag = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    rows = [[cell.find('.//' + tag + 't').text for cell in row] for row in document.findall('.//' + tag + 'tr')]
    assert rows == [['Item', 'Score'], ['Math', '95'], ['Computer', '99']]


def test_video_auto_falls_back_after_hardware_runtime_error(tmp_path, monkeypatch):
    from formabox import studio_media
    from formabox.core import EngineFailed

    ffmpeg = find_executable('ffmpeg')
    if not ffmpeg:
        pytest.skip('requires FFmpeg')
    clip = tmp_path / 'clip.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=96x64:r=30',
                    '-t', '0.6', '-c:v', 'libx264', str(clip)], check=True, timeout=30)
    original = studio_media.encode_timeline
    attempted = []

    def fail_hardware(ctx, segments, filters, output, encoder):
        attempted.append(encoder)
        if encoder == 'h264_nvenc':
            raise EngineFailed('test hardware runtime failure')
        return original(ctx, segments, filters, output, encoder)

    monkeypatch.setattr(studio_media, 'supported_encoders', lambda ctx: ['libx264', 'h264_nvenc'])
    monkeypatch.setattr(studio_media, 'encode_timeline', fail_hardware)
    result = execute(dict(tool='video.timeline', inputs=[str(clip)], output=str(tmp_path / 'out'),
                          params={'encoder': 'auto', 'size': '640x360'}), lambda *a, **fields: None)
    assert attempted == ['h264_nvenc', 'libx264']
    assert result['details'] == [{'encoder': 'libx264'}]
    subprocess.run([ffmpeg, '-v', 'error', '-i', result['files'][0], '-f', 'null', '-'], check=True, timeout=30)


def test_custom_redaction_is_manual_and_never_written_to_review_checkpoint(tmp_path):
    from formabox.advanced_documents import body_paragraphs
    from formabox.pdfconversion import write_word
    from formabox.core import Context

    path = tmp_path / 'review.docx'
    write_word(Context(tmp_path), path, ['张三 13812345678\n公开说明'])
    original = path.read_bytes()
    request = graph_request([path], tmp_path / 'output')
    request['workflow'] = json.loads(
        Path(workflow.__file__).with_name('flow_templates.json').read_text(encoding='utf-8'))['redaction']
    request['workflow']['nodes'][1]['params'] = {'terms': '张三'}
    with pytest.raises(InvalidRequest, match='遮盖词'):
        execute(request)
    assert not list(Path(request['output']).rglob('*'))
    result = execute(dict(tool='privacy.docx_text', inputs=[str(path)], output=str(tmp_path / 'manual'),
                          params={'terms': '张三'}))
    assert body_paragraphs(Path(result['files'][0])) == ['████ ████', '公开说明']
    assert path.read_bytes() == original


def test_review_pauses_and_reuses_real_redacted_docx(tmp_path):
    from formabox.advanced_documents import body_paragraphs
    from formabox.pdfconversion import write_word
    from formabox.core import Context
    from formabox.workflow import ApprovalRequired, workflow_status

    path = tmp_path / 'review.docx'
    write_word(Context(tmp_path), path, ['13912345678 13812345678\n公开说明'])
    original = path.read_bytes()
    request = graph_request([path], tmp_path / 'output')
    request['workflow'] = json.loads(
        Path(workflow.__file__).with_name('flow_templates.json').read_text(encoding='utf-8'))['redaction']
    out, task = Path(request['output']), request['output_commit_id']
    with pytest.raises(ApprovalRequired):
        execute(request)
    status = workflow_status(out, task)
    assert status['state'] == 'approval_required' and not (out / f'Omnora-{task}').exists()
    review = status['nodes'][-1]
    staged = out / f'.omnora-flow-{task}' / review['files'][0]
    assert body_paragraphs(staged) == ['████ ████', '公开说明']
    with pytest.raises(ApprovalRequired):
        execute(dict(request, workflow_approval={'node':'review','token':'0' * 32}))
    assert workflow_status(out, task)['nodes'][-1]['review_token'] == review['review_token']
    result = execute(dict(request, workflow_approval={'node':'review','token':review['review_token']}))
    assert path.read_bytes() == original
    assert body_paragraphs(Path(result['files'][0])) == ['████ ████', '公开说明']
    report = json.loads(Path(result['report']).read_text(encoding='utf-8'))
    assert report['nodes'][1]['reused'] == 1
    assert report['nodes'][2]['approved_at_ms'] > 0
    assert 'review_token' not in report['nodes'][2]


def test_review_invalidates_stale_approval_after_artifact_changes(tmp_path, monkeypatch):
    from formabox.workflow import ApprovalRequired, workflow_status

    source = tmp_path / 'input.txt'
    source.write_text('fixed source', encoding='utf-8')
    approval = {'id': 'review', 'kind': 'approval', 'from': ['hash']}
    request = graph_request([source], tmp_path / 'output', tool_node('hash', 'file.hash', 'input'), approval)
    output, task = Path(request['output']), request['output_commit_id']
    generate = 'first report'

    def pretend_tool(tool, paths, params, ctx):
        result = ctx.path('report.txt')
        result.write_text(generate, encoding='utf-8')
        return [result]

    monkeypatch.setattr(workflow, 'invoke', pretend_tool)
    with pytest.raises(ApprovalRequired):
        execute(request)
    node = workflow_status(output, task)['nodes'][-1]
    draft = output / f'.omnora-flow-{task}' / node['files'][0]
    draft.write_text('damaged checkpoint', encoding='utf-8')
    generate = 'new report'
    with pytest.raises(ApprovalRequired):
        execute(dict(request, workflow_approval={'node':'review','token':node['review_token']}))
    updated = workflow_status(output, task)['nodes'][-1]
    assert updated['review_token'] != node['review_token']
    assert draft.read_text(encoding='utf-8') == generate
