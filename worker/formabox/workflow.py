"""Branching workflows with atomic, independently reusable unit outputs."""
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import mkdtemp
import errno
import hashlib
import json
import os
import re
import shutil
import time
import uuid

from .core import (Cancelled, Context, TOOLS, checked_path, digest, invoke, output_path,
                   path_is_link, regular_files, safe_name, truth)
from .protocol import InvalidRequest, error_code
from .flow_preview import matches, normalize_conditions


FLOW_VERSION = 1
MAX_NODES = 32
MAX_INPUTS = 1000
MAX_OUTPUTS = 4096
JSON_LIMIT = 16 * 1024 * 1024
NODE_ID = re.compile(r'[a-z][a-z0-9_-]{0,31}', re.ASCII)
EXTENSION = re.compile(r'[a-z0-9][a-z0-9_+-]{0,14}', re.ASCII)
UNSUPPORTED_TOOLS = {'folder.batch'}


class WorkflowFailed(RuntimeError):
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
        if node['kind'] == 'filter':
            extensions = raw.get('extensions', [])
            conditions = normalize_conditions(raw.get('conditions', []))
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
            raise InvalidRequest(f'{node_id}：节点类型需要是 filter 或 tool')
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
    if any(nodes[node_id]['kind'] != 'tool' for node_id in leaves):
        raise InvalidRequest('每条分支应以工具节点结束')
    return ordered, leaves


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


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
        if len(results) > MAX_OUTPUTS:
            raise InvalidRequest('工作流单次处理的输出过多')
        records = [file_record(result, contents, context, ctx.result_details.get(result)) for result in results]
        for source, saved in paths.items():
            if identify(source, context) != saved:
                raise InvalidRequest(f'处理期间输入文件已变化：{source.name}')
        write_json(staging / marker, dict(signature_version=2, signature=signature, outputs=records))
        context.check()
        staging.rename(slot)
        return [slot / 'files' / record['path'] for record in records], records, False
    finally:
        # Only this invocation's mkdtemp directory is removed.
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def response(root, records):
    return dict(directory=output_path(root), files=[output_path(root / record['path']) for record in records],
                details=[record['details'] for record in records])


def run_workflow(graph, inputs, output, cancel, progress, run_id):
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

    with workspace_lock(lock_file):
        if final.exists() or final.is_symlink():
            if read_json(final / marker) != plan:
                raise InvalidRequest('工作流编号已使用，或输入和流程已更改')
            records = read_json(final / '.flow-final.json')
            verify_outputs(checked_path(str(final)), records, context)
            return response(final, records)
        if root.exists() or root.is_symlink():
            root = checked_path(str(root))
            if read_json(root / marker) != plan:
                raise InvalidRequest('输入文件或工作流定义已改变，请作为新任务运行')
        else:
            # Publish the plan and its directory in one rename so a crash cannot leave an empty checkpoint.
            staging = Path(mkdtemp(prefix='.flow-plan-', dir=output))
            try:
                write_json(staging / marker, plan)
                staging.rename(root)
            finally:
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
        return run_nodes(context, root, final, ordered, leaves, fingerprints, run_id)


def run_nodes(context, root, final, ordered, leaves, known, run_id):
    produced = {'input': list(known)}
    failures, details, pdf_cache = {}, {}, {}
    report = [dict(id=node['id'], label=TOOLS[node['tool']][0]['label'] if node['kind'] == 'tool' else '文件条件',
                   state='waiting') for node in ordered]

    def save():
        write_json(root / '.flow-nodes.json', dict(version=1, nodes=report))

    def run_tool(node, paths, row, index):
        name = node['id']
        destination = root / name
        destination.mkdir(exist_ok=True)
        destination = checked_path(str(destination))
        units = [[path] for path in paths] if node['mode'] == 'each' else [paths] if paths else []
        results = []
        row.update(total=len(units), completed=0, reused=0, errors=[], files=[])
        for unit, group in enumerate(units, 1):
            label = row['label']

            def tick(event, current, total, message):
                fraction = max(0, min(1, current / total)) if total > 0 else 0
                context.tick(index + (unit - 1 + fraction) / len(units), len(ordered),
                             f'{label} {unit}/{len(units)}' + (f' · {message}' if message else ''))

            tick('progress', 0, 1, '')
            try:
                saved, records, reused = execute_unit(node, {path: known[path] for path in group},
                                                       destination / f'{unit:04d}', context, tick)
            except Cancelled:
                raise
            except Exception as error:
                failure = f'第 {unit} 项（{group[0].name}，{error_code(error)}）：{error}'[:280]
                failures.setdefault(name, failure)
                if len(row['errors']) < 20:
                    row['errors'].append(failure)
                    save()
                continue
            row['completed'] += 1
            row['reused'] += int(reused)
            for path, record in zip(saved, records):
                known[path] = {key: record[key] for key in ('folder', 'bytes', 'sha256')}
                details[path] = record
            results.extend(saved)
            row['files'].extend(path.relative_to(root).as_posix()[:1000] for path in saved[:max(0, 32-len(row['files']))])
            if unit % 16 == 0:
                save()
            if len(results) > MAX_OUTPUTS:
                raise InvalidRequest(f'{name}：累计产物数量超出限制')
        return results

    for index, node in enumerate(ordered):
        context.check()
        name = node['id']
        row = report[index]
        started = time.monotonic()
        row['state'] = 'running'
        save()
        try:
            if any(step in failures for step in node['from']):
                failures[name] = '等待上游节点成功'
                row.update(state='blocked', errors=[failures[name]])
                continue
            paths = list(dict.fromkeys(path for step in node['from'] for path in produced[step]))
            if node['kind'] == 'filter':
                chosen = []
                for path in paths:
                    context.check()
                    checked_path(str(path))
                    if matches(node, path.suffix.lower()[1:], path, pdf_cache):
                        chosen.append(path)
                produced[name] = chosen
                row.update(total=len(paths), completed=len(chosen))
            else:
                produced[name] = run_tool(node, paths, row, index)
            row['state'] = 'failed' if name in failures else 'done' if paths else 'skipped'
        except Cancelled:
            row['state'] = 'cancelled'
            raise
        except Exception as error:
            failures[name] = str(error)[:280]
            row.update(state='failed', errors=[failures[name]])
        finally:
            row['elapsed_ms'] = round(1000 * (time.monotonic() - started))
            save()
    if failures:
        message = '\n'.join(f'{name} · {reason}' for name, reason in failures.items())
        raise WorkflowFailed(f'工作流 {run_id} 尚有未完成节点，已保留成功步骤。\n{message}'[:8000])
    records = [dict(details[path], path=path.relative_to(root).as_posix()) for step in leaves for path in produced[step]]
    if not 1 <= len(records) <= MAX_OUTPUTS:
        raise InvalidRequest('没有匹配流程的输出，或最终输出数量超出限制')
    verify_outputs(root, records, context)
    write_json(root / '.flow-final.json', records)
    if len(run_id) == 32:
        write_json(root / '.omnora-commit.json', dict(version=1, task_id=run_id, outputs=records))
    context.check()
    root.rename(final)
    return response(final, records)
