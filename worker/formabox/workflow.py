"""Branching workflows with atomic, independently reusable unit outputs."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import mkdtemp
from threading import Lock
import errno
import hashlib
import json
import os
import re
import shutil
import time
import uuid

from . import __version__
from .core import (Cancelled, Context, TOOLS, checked_path, digest, invoke, output_path,
                   path_is_link, regular_files, safe_name, truth)
from .protocol import InvalidRequest, error_code
from .task_feedback import safe_failure
from .workflow_issues import NodeIssues
from .independent_batch import row_name
from .flow_preview import matches, normalize_conditions


FLOW_VERSION = 1
MAX_NODES = 32
MAX_INPUTS = 1000
MAX_OUTPUTS = 4096
JSON_LIMIT = 16 * 1024 * 1024
NODE_ID = re.compile(r'[a-z][a-z0-9_-]{0,31}', re.ASCII)
TASK_ID = re.compile(r'[a-f0-9]{32}', re.ASCII)
EXTENSION = re.compile(r'[a-z0-9][a-z0-9_+-]{0,14}', re.ASCII)
UNSUPPORTED_TOOLS = {'folder.batch'}


class WorkflowFailed(RuntimeError):
    pass


class ApprovalRequired(RuntimeError):
    pass


def normalize_workflow(graph):
    if (not isinstance(graph, dict) or set(graph) != {'version', 'nodes'}
            or type(graph['version']) is not int or graph['version'] != FLOW_VERSION
            or not isinstance(graph['nodes'], list) or not 1 <= len(graph['nodes']) <= MAX_NODES):
        raise InvalidRequest('工作流图需要版本 1 和 1–32 个节点')
    nodes = {}
    for raw in graph['nodes']:
        if not isinstance(raw, dict):
            raise InvalidRequest('节点必须是对象')
        node_id, parents = raw.get('id'), raw.get('from')
        if (not isinstance(node_id, str) or not NODE_ID.fullmatch(node_id)
                or node_id == 'input' or node_id in nodes):
            raise InvalidRequest('节点 ID 无效、重复或与 input 冲突')
        safe_name(node_id)
        if (not isinstance(parents, list) or not 1 <= len(parents) <= MAX_NODES
                or not all(isinstance(item, str) and NODE_ID.fullmatch(item) for item in parents)
                or len(set(parents)) != len(parents)):
            raise InvalidRequest(f'{node_id}：需要有效且不重复的上游节点')
        node = {'id': node_id, 'from': parents, 'kind': raw.get('kind')}
        allowed_layout = {'position', 'group'}
        if node['kind'] == 'approval':
            prompt = raw.get('prompt', '')
            if (set(raw) - {'id', 'from', 'kind', 'prompt'} - allowed_layout
                    or not isinstance(prompt, str) or len(prompt) > 240 or '\0' in prompt):
                raise InvalidRequest(f'{node_id}：确认说明最多 240 字')
            node['prompt'] = prompt.strip()
        elif node['kind'] == 'filter':
            extensions = raw.get('extensions', [])
            try:
                conditions = normalize_conditions(raw.get('conditions', []))
            except InvalidRequest as error:
                raise InvalidRequest(f'{node_id}：{error}') from error
            match = raw.get('match', 'include')
            if (set(raw) - {'id', 'from', 'kind', 'extensions', 'match', 'conditions'} - allowed_layout
                    or match not in ('include', 'exclude')
                    or not isinstance(extensions, list) or len(extensions) > 32 or not (extensions or conditions)
                    or not all(isinstance(ext, str) and EXTENSION.fullmatch(ext.lower()) for ext in extensions)):
                raise InvalidRequest(f'{node_id}：需要有效的文件后缀或其他条件')
            node.update(extensions=sorted({ext.lower() for ext in extensions}), match=match)
            if conditions:
                node['conditions'] = conditions
        elif node['kind'] == 'tool':
            tool_id, params, mode = raw.get('tool'), raw.get('params', {}), raw.get('mode', 'each')
            spec = TOOLS.get(tool_id) if isinstance(tool_id, str) else None
            if (set(raw) - {'id', 'from', 'kind', 'mode', 'tool', 'params'} - allowed_layout or not spec
                    or tool_id in UNSUPPORTED_TOOLS or mode not in ('each', 'batch') or not isinstance(params, dict)):
                raise InvalidRequest(f'{node_id}：需要支持自动化的工具、参数和执行方式')
            parameters = spec[0]['params']
            if any(p['kind'] == 'password' for p in parameters) or 'password' in params:
                raise InvalidRequest(f'{node_id}：密码工具不能加入可恢复工作流')
            if params.get('terms'):
                raise InvalidRequest(f'{node_id}：自定义遮盖词不能加入可恢复工作流，请在单项工具中使用')
            if set(params) - {p['key'] for p in parameters if p['kind'] != 'internal'}:
                raise InvalidRequest(f'{node_id}：存在未知或内部参数')
            if any(type(value) not in (str, int, float, bool) for value in params.values()):
                raise InvalidRequest(f'{node_id}：参数只接受文本、数字和开关值')
            if truth(params.get('download_model')):
                raise InvalidRequest(f'{node_id}：自动化转写需要已下载的本地模型')
            if mode == 'each' and spec[0]['minimum'] > 1:
                raise InvalidRequest(f'{node_id}：该工具需要多个输入，请选择整批处理')
            node.update(tool=tool_id, params=params, mode=mode)
        else:
            raise InvalidRequest(f'{node_id}：节点类型需要是 filter、tool 或 approval')
        nodes[node_id] = node

    for node in nodes.values():
        if set(node['from']) - nodes.keys() - {'input'}:
            raise InvalidRequest(f"{node['id']}：引用了不存在的上游节点")
    ordered, seen = [], {'input'}
    pending = list(nodes.values())
    while pending:
        ready = [node for node in pending if set(node['from']) <= seen]
        if not ready:
            raise InvalidRequest('工作流存在循环连接')
        ordered.extend(ready)
        seen.update(node['id'] for node in ready)
        pending = [node for node in pending if node['id'] not in seen]
    consumers = {parent for node in ordered for parent in node['from']}
    leaves = [node['id'] for node in ordered if node['id'] not in consumers]
    artifacts = set()
    for node in ordered:
        if node['kind'] == 'tool' or set(node['from']) <= artifacts:
            artifacts.add(node['id'])
        elif node['kind'] == 'approval':
            raise InvalidRequest(f"{node['id']}：人工确认只接受上游工具产物")
    if any(nodes[node_id]['kind'] == 'filter' for node_id in leaves):
        raise InvalidRequest('每条分支应以工具或人工确认节点结束')
    return ordered, leaves


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def normalize_idle_nodes(raw, graph):
    # Fail-closed guards, not optional work to omit. The worker still computes
    # real routing and must fail the node if any guarded input turns up.
    tools = {node['id'] for node in graph[0] if node['kind'] == 'tool'}
    if (not isinstance(raw, list) or len(raw) > MAX_NODES
            or any(not isinstance(name, str) or name not in tools for name in raw)
            or len(set(raw)) != len(raw)):
        raise InvalidRequest('预演的空分支记录无效，请重新预演')
    return frozenset(raw)


def normalize_approval(approval, graph, task_id):
    if approval is None:
        return None
    if (not task_id or not isinstance(approval, dict) or set(approval) != {'node', 'token'}
            or not isinstance(approval['token'], str) or not TASK_ID.fullmatch(approval['token'])
            or not any(node['kind'] == 'approval' and node['id'] == approval['node'] for node in graph[0])):
        raise InvalidRequest('人工确认需要先提交任务，并提供待确认节点和当前确认凭据')
    return approval


def read_json(path):
    path = checked_path(str(path))
    if not path.is_file():
        raise InvalidRequest('工作流记录不是普通文件')
    with path.open('rb') as source:
        data = source.read(JSON_LIMIT + 1)
    if len(data) > JSON_LIMIT:
        raise InvalidRequest('工作流记录过大')
    return json.loads(data)


def write_json(path, data):
    encoded = encode(data)
    if len(encoded) > JSON_LIMIT:
        raise InvalidRequest('工作流记录超过 16 MiB')
    temporary = path.with_name(f'.write-{uuid.uuid4().hex}')
    try:
        with temporary.open('xb') as destination:
            destination.write(encoded)
            destination.flush()
            os.fsync(destination.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def workspace_lock(path):
    path = checked_path(str(path), allow_missing=True)
    with path.open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise InvalidRequest('这个工作流已在另一个进程运行') from None
                raise
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise InvalidRequest('这个工作流已在另一个进程运行') from None
        yield


def identify(path, context):
    def file_hash(file):
        before = file.stat()
        hashed = digest(file, ctx=context)
        after = file.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise InvalidRequest(f'计算文件校验值时内容已变化：{file.name}')
        return hashed, after.st_size

    if path.is_file():
        value, size = file_hash(path)
        return {'folder': False, 'bytes': size, 'sha256': value}
    manifest = []
    for folder, directories, files in os.walk(path, onerror=_raise):
        for name in sorted(directories + files):
            context.check()
            item = Path(folder) / name
            if path_is_link(item) or not (item.is_dir() or item.is_file()):
                raise InvalidRequest('工作流产物含链接或特殊文件')
            manifest.append((item.relative_to(path).as_posix(), None if item.is_dir() else file_hash(item)))
            if len(manifest) > MAX_OUTPUTS:
                raise InvalidRequest('工作流输出目录的成员数量超出限制')
    return {'folder': True, 'bytes': -1, 'sha256': hashlib.sha256(encode(sorted(manifest))).hexdigest()}


def _raise(error):
    raise error


def file_record(path, directory, context, details=None):
    return dict(path=path.relative_to(directory).as_posix(), details=details or {}, **identify(path, context))


def verify_outputs(root, records, context):
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_OUTPUTS:
        raise InvalidRequest('工作流续跑记录缺少产物')
    paths = []
    seen = set()
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get('path'), str):
            raise InvalidRequest('工作流产物记录无效')
        relative = PurePosixPath(record['path'])
        if not relative.parts or relative.as_posix() != record['path'] or relative.is_absolute():
            raise InvalidRequest('无效的工作流产物路径')
        for part in relative.parts:
            safe_name(part)
        file = checked_path(str(root / relative))
        if file in seen or not file.is_relative_to(root) or not (file.is_file() or file.is_dir()):
            raise InvalidRequest('工作流产物路径无效或重复')
        actual = identify(file, context)
        if any(actual[key] != record.get(key) for key in actual):
            raise InvalidRequest(f'已保存的产物被更改：{file.name}')
        paths.append(file)
        seen.add(file)
    return paths


def execute_unit(node, paths, slot, context, progress):
    marker = '.flow-unit.json'
    # Slot numbering can change when an upstream node adds or removes a result.
    # Include source identity so that equal bytes in different files do not share a checkpoint.
    signature = hashlib.sha256(encode([
        [output_path(path), item['sha256']] for path, item in paths.items()
    ])).hexdigest()
    if slot.exists() or slot.is_symlink():
        slot = checked_path(str(slot))
        try:
            info = read_json(slot / marker)
            if isinstance(info, dict):
                current = info.get('signature') == signature
                legacy = (info.get('signature_version') is None and node['from'] == ['input'] and
                          info.get('signature') ==
                          hashlib.sha256(encode([item['sha256'] for item in paths.values()])).hexdigest())
                if current or legacy:
                    return verify_outputs(slot / 'files', info.get('outputs'), context), info['outputs'], True
        except (InvalidRequest, ValueError, FileNotFoundError):
            pass
        # Retain a damaged checkpoint while allowing a retry to repair the node.
        slot.rename(slot.with_name(f'.invalid-{slot.name}-{uuid.uuid4().hex}'))

    staging = Path(mkdtemp(prefix='.incomplete-', dir=slot.parent))
    try:
        contents = staging / 'files'
        contents.mkdir()
        ctx = Context(contents, context.cancel, progress)
        results = invoke(node['tool'], list(paths), node['params'], ctx)
        if node['tool'] == 'pdf.scan_library':
            failures = [failure['reason'] for result in results
                        for failure in ctx.result_details.get(result, {}).get('scan_failures', [])]
            if failures:
                raise ValueError('；'.join(failures))
        if len(results) > MAX_OUTPUTS:
            raise InvalidRequest('工作流单次处理的输出过多')
        records = [file_record(result, contents, context, ctx.result_details.get(result)) for result in results]
        for source, saved in paths.items():
            if identify(source, context) != saved:
                raise InvalidRequest(f'处理期间输入文件已变化：{source.name}')
        write_json(staging / marker, dict(signature_version=2, signature=signature, outputs=records,
                   tool=node['tool'], tool_version=__version__, inputs=[
                       dict(path=output_path(source) if not source.is_relative_to(slot.parent.parent)
                            else source.relative_to(slot.parent.parent).as_posix(), **stamp)
                       for source, stamp in paths.items()]))
        context.check()
        staging.rename(slot)
        return [slot / 'files' / record['path'] for record in records], records, False
    finally:
        # Only this invocation's mkdtemp directory is removed.
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def response(root, records):
    result = dict(directory=output_path(root), files=[output_path(root / record['path']) for record in records],
                  details=[record['details'] for record in records])
    report = root / '工作流报告.json'
    if report.is_file() and not path_is_link(report):
        result['report'] = output_path(report)
    return result


def workflow_status(output, task_id):
    if not TASK_ID.fullmatch(task_id):
        raise InvalidRequest('任务编号须为 32 位小写十六进制字符')
    final = output / f'Omnora-{task_id}'
    partial = output / f'.omnora-flow-{task_id}'
    lock = output / f'.omnora-flow-{task_id}.lock'
    if final.is_dir() and not path_is_link(final) and (final / '.flow-final.json').is_file():
        return dict(task_id=task_id, state='done', **response(final, read_json(final / '.flow-final.json')))
    if not partial.is_dir() or path_is_link(partial):
        return dict(task_id=task_id, state='unknown')
    state = 'interrupted'
    try:
        with workspace_lock(lock):
            pass
    except InvalidRequest:
        state = 'running'
    try:
        snapshot = read_json(partial / '.flow-nodes.json')
    except (FileNotFoundError, InvalidRequest):
        if final.is_dir() and not path_is_link(final) and (final / '.flow-final.json').is_file():
            return dict(task_id=task_id, state='done', **response(final, read_json(final / '.flow-final.json')))
        snapshot = {}
    nodes = snapshot.get('nodes', [])
    if state == 'interrupted':
        if any(row.get('state') == 'cancelled' for row in nodes):
            state = 'cancelled'
        elif any(row.get('state') == 'failed' for row in nodes) and not any(
                row.get('state') in ('waiting', 'running') for row in nodes):
            state = 'failed'
        elif any(row.get('state') == 'approval_required' for row in nodes):
            state = 'approval_required'
    return dict(task_id=task_id, state=state, nodes=nodes)


def branch_capacity():
    if (os.cpu_count() or 1) < 4:
        return 1
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD),
                        ('total', ctypes.c_uint64), ('available', ctypes.c_uint64),
                        ('other', ctypes.c_uint64 * 5)]

        memory = MemoryStatus()
        memory.length = ctypes.sizeof(memory)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) or memory.available < 3 * 1024**3:
            return 1
    elif hasattr(os, 'getloadavg') and os.getloadavg()[0] >= (os.cpu_count() or 1):
        return 1
    return 2


def resource_group(node):
    if node['kind'] == 'approval':
        return 'files'
    if node['kind'] == 'filter':
        return 'pdf' if any(item['field'] in ('pages', 'pdf_text') for item in node.get('conditions', [])) else 'files'
    spec = TOOLS[node['tool']][0]
    engines = spec['engines']
    if 'pypdfium2' in engines or 'pypdf' in engines or node['tool'].startswith('pdf.'):
        return 'pdf'
    if 'LibreOffice' in engines:
        return 'office'
    if 'ffmpeg' in engines or 'whisper-cli' in engines:
        return 'media'
    if 'Pillow' in engines or 'OpenCV' in engines:
        return 'image'
    return 'files'


def run_workflow(graph, inputs, output, cancel, progress, run_id, approval=None, idle_nodes=frozenset()):
    ordered, leaves = graph
    root = output / f'.omnora-flow-{run_id}'
    final = output / f'Omnora-{run_id}'
    marker = '.flow-plan.json'
    lock_file = output / f'.omnora-flow-{run_id}.lock'
    context = Context(root, cancel, progress)
    progress('progress', current=0, total=len(ordered), message=f'工作流 {run_id}：检查输入')
    fingerprints = {}
    for path in regular_files(inputs, context):
        fingerprints[path] = identify(path, context)
        if len(fingerprints) > MAX_INPUTS:
            raise InvalidRequest('工作流最多接收 1000 个输入文件')
    if not fingerprints:
        raise InvalidRequest('工作流没有可读的输入文件')
    plan = dict(version=FLOW_VERSION, nodes=ordered,
                inputs=[dict(path=output_path(path), **stamp) for path, stamp in fingerprints.items()])
    if idle_nodes:  # Absent on ordinary graphs and older recoverable jobs.
        plan['reviewed_idle_nodes'] = sorted(idle_nodes)
    parameters = {node['id']: {field['key']: node['params'].get(field['key'], field['default'])
                              for field in TOOLS[node['tool']][0]['params']}
                  for node in ordered if node['kind'] == 'tool'}
    snapshot = dict(plan, worker_version=__version__, effective_parameters=parameters)

    with workspace_lock(lock_file):
        if final.exists() or final.is_symlink():
            saved = read_json(final / marker)
            saved.pop('worker_version', None)
            saved.pop('effective_parameters', None)
            if saved != plan:
                raise InvalidRequest('工作流编号已使用，或输入和流程已更改')
            records = read_json(final / '.flow-final.json')
            verify_outputs(checked_path(str(final)), records, context)
            return response(final, records)
        if root.exists() or root.is_symlink():
            root = checked_path(str(root))
            saved = read_json(root / marker)
            saved.pop('worker_version', None)
            previous_parameters = saved.pop('effective_parameters', parameters)
            if saved != plan:
                raise InvalidRequest('输入文件或工作流定义已改变，请作为新任务运行')
            if previous_parameters != parameters:
                raise InvalidRequest('工具实际参数已更改，请作为新任务运行')
        else:
            if approval:
                raise InvalidRequest('请先运行工作流并查看待确认节点')
            # Publish the plan and its directory in one rename so a crash cannot leave an empty checkpoint.
            staging = Path(mkdtemp(prefix='.flow-plan-', dir=output))
            try:
                write_json(staging / marker, snapshot)
                staging.rename(root)
            finally:
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
        return run_nodes(context, root, final, ordered, leaves, fingerprints, run_id, approval, idle_nodes)


def confirm_outputs(ctx, root, node, sources, decision, row):
    relative = [path.relative_to(root).as_posix() for path in sources]
    identity = hashlib.sha256(encode(list(zip(relative, sources.values())))).hexdigest()
    receipt = root / f'.flow-review-{node["id"]}.json'
    try:
        record = read_json(receipt)
    except FileNotFoundError:
        record = {}
    if record.get('identity') != identity:
        record = dict(identity=identity, token=uuid.uuid4().hex, approved=False)
        write_json(receipt, record)
    if decision and decision['node'] == node['id'] and decision['token'] == record['token']:
        if not all(identify(path, ctx) == saved for path, saved in sources.items()):
            raise InvalidRequest('待确认产物已变化，请重新检查')
        if not record['approved']:
            record.update(approved=True, approved_at_ms=int(time.time() * 1000))
            write_json(receipt, record)
    if record['approved']:
        row.update(completed=len(sources), approved_at_ms=record['approved_at_ms'])
    else:
        row.update(state='approval_required', review_token=record['token'],
                   review_prompt=node['prompt'], files=relative[:32])


def run_nodes(context, root, final, ordered, leaves, known, run_id, approval=None, idle_nodes=frozenset()):
    produced = {'input': list(known)}
    failures, details = {}, {}
    updates = Lock()
    fractions = [0.] * len(ordered)
    report = [dict(id=node['id'], label=TOOLS[node['tool']][0]['label'] if node['kind'] == 'tool' else
                   {'filter': '文件条件', 'approval': '人工确认'}[node['kind']],
                   state='waiting') for node in ordered]

    def save():
        write_json(root / '.flow-nodes.json', dict(version=1, nodes=report))

    def run_node(index, node, sources):
        row = dict(report[index], state='running', total=len(sources), completed=0, reused=0, errors=[], files=[])
        paths, outputs = list(sources), {}
        issues = NodeIssues(root, node['id'], row, write_json)
        started = time.monotonic()

        def snapshot():
            with updates:
                report[index] = dict(row, errors=list(row['errors']), files=list(row['files']))
                save()

        snapshot()
        try:
            if paths and node['id'] in idle_nodes:
                raise InvalidRequest('本次预演未启用此分支，但执行时出现了输入；未运行此工具，请重新预演')
            if node['kind'] == 'approval':
                if paths:
                    confirm_outputs(context, root, node, sources, approval, row)
                chosen = paths if row['state'] == 'running' else []
            elif node['kind'] == 'filter':
                cache, chosen = {}, []
                for path in paths:
                    context.check()
                    checked_path(str(path))
                    if matches(node, path.suffix.lower()[1:], path, cache):
                        chosen.append(path)
                row['completed'] = len(chosen)
            else:
                chosen = []
                destination = root / node['id']
                destination.mkdir(exist_ok=True)
                destination = checked_path(str(destination))
                units = [[path] for path in paths] if node['mode'] == 'each' else [paths] if paths else []
                row['total'] = len(units)
                for unit, group in enumerate(units, 1):
                    def tick(event, current, total, message):
                        fraction = max(0, min(1, current / total)) if total > 0 else 0
                        with updates:
                            fractions[index] = max(fractions[index], (unit - 1 + fraction) / len(units))
                            context.tick(sum(fractions), len(ordered), f"{row['label']} {unit}/{len(units)}"
                                         + (f' · {message}' if message else ''))

                    tick('progress', 0, 1, '')
                    try:
                        saved, records, reused = execute_unit(node, {path: sources[path] for path in group},
                                                              destination / f'{unit:04d}', context, tick)
                    except Cancelled:
                        raise
                    except Exception as error:
                        issue = safe_failure(error, {'params': node.get('params', {}), 'inputs': list(map(str, group))})
                        # Only the local per-node view contains basenames. Shared
                        # diagnostics use the reason/ordinal, never an absolute path or filename.
                        summary = f"第 {unit} 项（{issue['code']}）：{issue['reason']}"
                        row.setdefault('first_error', summary[:320])
                        filename = row_name(group[0].name) if len(group) == 1 else ''
                        if issues.append((f'{filename} · ' if filename else '') + summary):
                            snapshot()
                        continue
                    row['completed'] += 1
                    row['reused'] += int(reused)
                    chosen.extend(saved)
                    outputs.update(zip(saved, records))
                    row['files'].extend(path.relative_to(root).as_posix()[:1000] for path in saved[:32-len(row['files'])])
                    if unit % 16 == 0:
                        snapshot()
                    if len(chosen) > MAX_OUTPUTS:
                        raise InvalidRequest('累计产物数量超出限制')
            if row['state'] != 'approval_required':
                row['state'] = 'failed' if row['errors'] else 'done' if paths else 'skipped'
            return chosen, outputs
        except Cancelled:
            row['state'] = 'cancelled'
            raise
        except Exception as error:
            row['state'] = 'failed'
            reason = safe_failure(error, node)['reason']
            row.setdefault('first_error', reason[:320])
            issues.append(reason)
            return [], {}
        finally:
            issues.flush()
            row['elapsed_ms'] = round(1000 * (time.monotonic() - started))
            snapshot()
            with updates:
                fractions[index] = 1.
                if row['state'] != 'cancelled':
                    context.tick(sum(fractions), len(ordered), row['label'])

    pending = list(enumerate(ordered))
    finished = {'input'}
    needs_approval = set()
    active = {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='omnora-flow') as pool:
        while pending or active:
            context.check()
            limit = branch_capacity()
            groups = {group for _, _, group in active.values()}
            for index, node in pending[:]:
                if len(active) >= limit:
                    break
                name = node['id']
                group = resource_group(node)
                if not set(node['from']) <= finished or group in groups:
                    continue
                pending.remove((index, node))
                if any(step in failures for step in node['from']):
                    reason = '等待上游节点成功'
                    failures[name] = reason
                    finished.add(name)
                    with updates:
                        fractions[index] = 1.
                        report[index].update(state='blocked', errors=[reason], elapsed_ms=0)
                        save()
                    continue
                if any(step in needs_approval for step in node['from']):
                    needs_approval.add(name)
                    finished.add(name)
                    with updates:
                        report[index].update(state='blocked', errors=['等待上游人工确认'], elapsed_ms=0)
                        save()
                    continue
                sources = {path: known[path] for step in node['from'] for path in produced[step]
                           if not details.get(path, {}).get('details', {}).get('image_privacy') and
                           details.get(path, {}).get('details', {}).get('image_privacy_status') != 'partial'}
                active[pool.submit(run_node, index, node, sources)] = (index, name, group)
                groups.add(group)
            if not active:
                continue
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                index, name, _ = active.pop(future)
                paths, outputs = future.result()
                finished.add(name)
                if report[index]['state'] == 'failed':
                    failures[name] = report[index].get('first_error') or report[index]['errors'][0]
                elif report[index]['state'] == 'approval_required':
                    needs_approval.add(name)
                produced[name] = paths
                known.update({path: {key: record[key] for key in ('folder', 'bytes', 'sha256')}
                              for path, record in outputs.items()})
                details.update(outputs)
    if failures:
        failed_nodes = [r for r in report if r['state'] == 'failed']
        good_units = sum(r.get('completed', 0) for r, node in zip(report, ordered) if node['kind'] == 'tool')
        retained = '已保留成功步骤' if good_units else '没有成功的工具产物'
        message = '\n'.join(f"{r['id']} · {failures[r['id']]}" for r in failed_nodes)
        raise WorkflowFailed(f'工作流有 {len(failed_nodes)} 个节点失败，{retained}；未发布最终结果。\n{message}'[:8000])
    if needs_approval:
        raise ApprovalRequired('请检查待确认节点的产物，再批准继续')
    final_paths = dict.fromkeys(path for step in leaves for path in produced[step])
    final_paths.update(dict.fromkeys(path for path, record in details.items() if record.get('details', {}).get('image_privacy')))
    records = [dict(details[path], path=path.relative_to(root).as_posix()) for path in final_paths]
    if not 1 <= len(records) <= MAX_OUTPUTS:
        raise InvalidRequest('没有匹配流程的输出，或最终输出数量超出限制')
    verify_outputs(root, records, context)
    write_json(root / '.flow-final.json', records)
    write_json(root / '工作流报告.json', dict(version=1, task_id=run_id, worker_version=__version__,
               nodes=report, artifacts=[dict(id=hashlib.sha256(encode([run_id, record['path']])).hexdigest(),
                                             node=record['path'].split('/')[0],
                                             checkpoint=record['path'].split('/files/')[0] + '/.flow-unit.json',
                                             **record) for record in records]))
    if len(run_id) == 32:
        receipt = [record if record['folder'] else
                   dict(record, modified_ms=path.stat().st_mtime_ns // 1_000_000)
                   for path, record in zip(final_paths, records)]
        write_json(root / '.omnora-commit.json', dict(version=1, task_id=run_id, outputs=receipt))
    context.check()
    root.rename(final)
    return response(final, records)
