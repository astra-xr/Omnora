"""Preview and reversible organization of copies."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from .core import checked_path, choice, copy_file, digest, display_path, output_path, param, regular_files, report, safe_name, tool, truth, walk_tree


MANIFEST = '整理记录.json'
ACTIVE = '已整理'
UNDONE = '已撤销'


def organize_plan(ctx, inputs, params):
    mode = choice(params, 'mode', ('suffix', 'year'))
    records, sources = [], []
    for index, path in enumerate(regular_files(inputs, ctx), 1):
        if index > 3000:
            raise ValueError('每批最多整理 3000 份文件')
        info = path.stat()
        if mode == 'year':
            from datetime import datetime
            folder = str(datetime.fromtimestamp(info.st_mtime).year)
        else:
            folder = path.suffix[1:].casefold() or '无扩展名'
        try:
            target = f'{safe_name(folder)}/{safe_name(path.name)}'
        except ValueError:
            target = f'其他/{safe_name(path.name)}'
        records.append({'name': path.name, 'source': output_path(path), 'target': target,
                        'bytes': info.st_size, 'mtime': str(info.st_mtime_ns), 'error': ''})
        sources.append(path)
    if not sources:
        raise ValueError('没有可以整理的普通文件')
    counts = Counter(row['target'].casefold() for row in records)
    for row in records:
        if counts[row['target'].casefold()] > 1:
            row['error'] = '目标重名，请调整输入'
    signature = hashlib.sha256(json.dumps(records, ensure_ascii=False).encode()).hexdigest()
    return records, sources, signature


@tool('file.organize', '文件', '批量整理预演与导出', [
    param('mode', '分组方式', 'suffix', 'choice', ['suffix', 'year']),
    param('plan', '预演校验值', '', 'internal'),
], maximum=24, description='先预演并检查目标重名，再按扩展名或修改年份整理文件副本。')
def organize(ctx, inputs, params):
    rows, sources, signature = organize_plan(ctx, inputs, params)
    if any(row['error'] for row in rows):
        raise ValueError('目标文件重名，请先调整输入')
    if params['plan'] and params['plan'] != signature:
        raise ValueError('输入已变化，请重新预演')
    directory = ctx.path(ACTIVE)
    directory.mkdir()
    copies = {}
    for index, (row, source) in enumerate(zip(rows, sources)):
        ctx.tick(index, len(rows), source.name)
        target = directory.joinpath(*row['target'].split('/'))
        target.parent.mkdir(exist_ok=True)
        copy_file(ctx, source, target)
        info = source.stat()
        if info.st_size != row['bytes'] or str(info.st_mtime_ns) != row['mtime']:
            raise ValueError('输入在复制期间发生变化')
        copies[row['target']] = digest(target, ctx=ctx)
    return [directory, *report(ctx, MANIFEST, {'version': 1, 'copies': copies})]


@tool('file.organize_undo', '文件', '撤销或恢复整理副本', [
    param('action', '操作', 'undo', 'choice', ['undo', 'restore']),
    param('confirm', '确认切换这一批整理副本的目录', 'false', 'bool'),
], maximum=1, description='选择万象生成的整理记录。验证副本哈希后，在原任务目录内切换已整理、已撤销状态。')
def undo_organization(ctx, inputs, params):
    if not truth(params['confirm']):
        raise ValueError('请确认要切换这批整理副本的目录')
    manifest = inputs[0]
    if manifest.name != MANIFEST or not manifest.parent.name.startswith('Omnora-') or manifest.stat().st_size > 4 * 1024**2:
        raise ValueError('请选择万象生成的整理记录')
    data = json.loads(manifest.read_text(encoding='utf-8'))
    files = data.get('copies') if isinstance(data, dict) and data.get('version') == 1 else None
    if not isinstance(files, dict) or not 1 <= len(files) <= 3000:
        raise ValueError('整理记录格式无效')
    current, target = (ACTIVE, UNDONE) if choice(params, 'action', ('undo', 'restore')) == 'undo' else (UNDONE, ACTIVE)
    source = checked_path(str(manifest.parent / current), allow_missing=True)
    destination = checked_path(str(manifest.parent / target), allow_missing=True)
    if source.exists() and destination.exists():
        raise FileExistsError('两种状态的目录同时存在，请先处理目标冲突')
    inspect = source if source.exists() else destination
    if not inspect.is_dir():
        raise ValueError('整理副本目录不存在')
    actual = set()
    for directory, names, _ in walk_tree(inspect, ctx):
        for name in names:
            path = checked_path(str(directory / name))
            relative = display_path(path).relative_to(display_path(inspect)).as_posix()
            actual.add(relative)
            if files.get(relative) != digest(path, ctx=ctx):
                raise ValueError('整理副本含新增或已修改的文件，未切换目录')
    if actual != set(files):
        raise ValueError('整理副本缺少文件，未切换目录')
    result = report(ctx, '整理状态.json', {'state': target, 'directory': output_path(destination)})
    ctx.check()
    if inspect == source:
        if destination.exists():
            raise FileExistsError(str(destination))
        source.rename(destination)
    return result
