"""Reviewed copy-only directory deltas, never writing to either input tree."""
import hashlib
import json
import os
from pathlib import Path
import stat

from .core import checked_path, display_path, param, path_is_link, report, safe_name, tool, truth

MAX_ENTRIES = 5000
MAX_PLAN_BYTES = 8 * 1024 * 1024


def _checked_roots(paths):
    if len(paths) != 2 or not all(Path(p).is_absolute() for p in paths):
        raise ValueError('需要两个明确的本地目录')
    if os.name == 'nt' and any(str(display_path(Path(p))).startswith(('\\\\', '//')) for p in paths):
        raise ValueError('同步计划仅支持本机目录')
    source, destination = [checked_path(str(path)) for path in paths]
    source_name, destination_name = map(display_path, (source, destination))
    if (not source.is_dir() or not destination.is_dir() or source_name.is_relative_to(destination_name)
            or destination_name.is_relative_to(source_name)):
        raise ValueError('请选择互不包含的两个目录')
    return source, destination


def _read(ctx, path, output=None):
    path = checked_path(str(path))
    if not path.is_file():
        raise ValueError('计划中的文件已不可用')
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    with os.fdopen(os.open(path, flags), 'rb') as original:
        before = os.fstat(original.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('不支持特殊文件')
        while block := original.read(1024**2):
            ctx.check()
            digest.update(block)
            if output is not None:
                output.write(block)
        after = os.fstat(original.fileno())
    # Read every snapshot from a descriptor so Windows cannot mix timestamp precisions.
    with os.fdopen(os.open(checked_path(str(path)), flags), 'rb') as reopened:
        current = os.fstat(reopened.fileno())
    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if not stat.S_ISREG(current.st_mode) or stamp(before) != stamp(after) or stamp(before) != stamp(current):
        raise ValueError('扫描或复制过程中有文件变化，请重新生成计划')
    return {'size': after.st_size, 'sha256': digest.hexdigest()}


def _inventory(ctx, root):
    def fail(error):
        raise error
    entries = {}
    aliases = set()
    for folder, dirs, files in os.walk(root, onerror=fail):
        ctx.check()
        for name in sorted(dirs + files):
            path = Path(folder)/name
            relative = path.relative_to(root).as_posix()
            for part in path.relative_to(root).parts:
                if safe_name(part) != part:
                    raise ValueError('目录中包含不可安全复制的名称')
            alias = os.path.normcase(relative)
            if alias in aliases or len(entries) >= MAX_ENTRIES or len(relative) > 1024:
                raise ValueError('目录条目过多、路径过长或名称冲突')
            aliases.add(alias)
            if path_is_link(path):
                raise ValueError('目录包含链接或重解析点，不能建立安全的计划')
            entries[relative] = None if path.is_dir() else _read(ctx, path)
    return entries


def _plan(ctx, roots):
    source, destination = _checked_roots(roots)
    left, right = (_inventory(ctx, root) for root in (source, destination))
    right_by_key = {os.path.normcase(name): name for name in right}
    missing, updates, existing, conflicts = [], [], [], []
    for name, metadata in sorted(left.items()):
        if metadata is None:
            continue
        parts = Path(name).parts
        ancestors = [Path(*parts[:i]).as_posix() for i in range(1, len(parts))]
        if any((key := right_by_key.get(os.path.normcase(parent))) is not None and
               (right[key] is not None or key != parent) for parent in ancestors):
            conflicts.append(name)
            continue
        match = right_by_key.get(os.path.normcase(name))
        if match is None:
            missing.append(name)
        elif match == name and right[match] is not None:
            (existing if right[match] == metadata else updates).append(name)
        else:
            conflicts.append(name)
    return {'version': 1, 'mode': 'copy-missing-only', 'roots': [str(display_path(p)) for p in (source, destination)],
            'source': left, 'destination': right, 'copy': missing, 'updates': updates, 'same': existing, 'conflicts': conflicts,
            'destination_only': sorted(right.keys() - left.keys())}


@tool('folder.sync_plan', '文件', '目录差异 → 生成安全复制计划', minimum=2, maximum=2,
      description='先选择来源、再选择目标。列出缺失、相同及冲突文件，不修改两个目录。')
def sync_plan(ctx, inputs, params):
    plan = _plan(ctx, inputs)
    if len(json.dumps(plan, ensure_ascii=False, indent=2).encode('utf-8')) > MAX_PLAN_BYTES:
        raise ValueError('计划超过 8 MiB，请缩小目录范围')
    return report(ctx, '同步复制计划.json', plan)


def read_sync_plan(path):
    with path.open('rb') as file:
        raw = file.read(MAX_PLAN_BYTES + 1)
    if len(raw) > MAX_PLAN_BYTES:
        raise ValueError('计划超过 8 MiB')
    plan = json.loads(raw)
    if not isinstance(plan, dict) or not isinstance(plan.get('roots'), list):
        raise ValueError('请选择有效的同步复制计划 JSON')
    return plan


def validate_sync_output(output, plan):
    roots = _checked_roots(plan['roots'])
    output_name = display_path(output.resolve())
    if any(output_name.is_relative_to(display_path(root)) for root in roots):
        raise ValueError('复制包输出目录必须在两个受比较目录之外')
    return roots


@tool('folder.sync_apply', '文件', '按计划导出复制包', minimum=1, maximum=1,
      params=[param('include_updates', '在独立复制包中也包含内容有变化的文件', False, kind='bool')],
      description='选择已审阅的同步计划 JSON。只向独立输出包复制；不就地写入、不覆盖、不删除。')
def sync_apply(ctx, inputs, params):
    plan = read_sync_plan(inputs[0])
    source, _ = validate_sync_output(ctx.root, plan)
    current = _plan(ctx, plan['roots'])
    if current != plan:
        raise ValueError('来源或目标已变化，或计划已修改；请重新生成计划')
    package = ctx.path('待复制文件')
    package.mkdir()
    updates = current['updates'] if truth(params.get('include_updates', False)) else []
    files = current['copy'] + updates
    for index, name in enumerate(files):
        ctx.tick(index, len(files), name)
        target = package/Path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as sink:
            if _read(ctx, source/Path(name), sink) != current['source'][name]:
                raise ValueError('来源文件已变化，请重新生成计划')
    if _plan(ctx, plan['roots']) != current:
        raise ValueError('复制期间来源或目标已变化，请重新生成计划')
    return [package, *report(ctx, '复制结果.json', {'copied': current['copy'], 'staged_updates': updates,
                                                  'unselected_updates': [] if updates else current['updates'],
                                                  'conflicts_not_copied': current['conflicts'],
                                                  'original_target_modified': False})]
