"""Reviewed copy-only directory deltas, never writing to either input tree."""
import json
import os
from pathlib import Path
import stat
import unicodedata

from .core import checked_path, display_path, param, report, safe_name, stat_is_link, tool, truth

from .file_snapshot import file_stamp, transfer_stable_file

MAX_ENTRIES = 5000
MAX_DEPTH = 64
CHANGED = '扫描或复制过程中有文件变化，请重新生成计划'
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
    size, digest = transfer_stable_file(
        ctx, path, CHANGED,
        sink=output, hash_bytes=True, validate=checked_path,
    )
    return {'size': size, 'sha256': digest}


def _alias(relative):
    return unicodedata.normalize('NFC', relative).casefold()


def _verify_inventory(ctx, snapshots):
    for path, (mode, stamp) in snapshots.items():
        ctx.check()
        try:
            info = path.lstat()
        except OSError:
            raise ValueError(CHANGED) from None
        if stat_is_link(info) or (info.st_mode, file_stamp(info)) != (mode, stamp):
            raise ValueError(CHANGED)


def _inventory(ctx, root):
    entries, snapshots, aliases = {}, {}, set()

    def visit(path, parts):
        ctx.check()
        checked_path(str(display_path(path)))
        info = path.lstat()
        if stat_is_link(info) or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ValueError('目录包含链接、重解析点或特殊文件，不能建立安全的计划')
        snapshots[path] = (info.st_mode, file_stamp(info))
        directory = stat.S_ISDIR(info.st_mode)
        if parts:
            relative = '/'.join(parts)
            alias = _alias(relative)
            if (len(parts) > MAX_DEPTH or len(relative) > 1024 or alias in aliases
                    or len(entries) >= MAX_ENTRIES):
                raise ValueError('目录条目过多、层级或路径过长，或名称冲突')
            aliases.add(alias)
            entries[relative] = None if directory else _read(ctx, path)
        if directory:
            children = []
            with os.scandir(path) as listing:
                for item in listing:
                    ctx.check()
                    if len(children) >= MAX_ENTRIES:
                        raise ValueError('目录条目过多')
                    if item.name.casefold() == '.omnora-commit.json':
                        continue
                    safe_name(item.name)
                    if any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for c in item.name):
                        raise ValueError('目录中包含不可安全复制的名称')
                    if len(item.name.encode('utf-8')) > 255:
                        raise ValueError('目录中包含不可安全复制的名称')
                    children.append(item.name)
            for name in sorted(children):
                visit(path / name, (*parts, name))

    visit(root, ())
    return entries, snapshots


def _plan(ctx, roots):
    source, destination = _checked_roots(roots)
    (left, source_snapshot), (right, target_snapshot) = [
        _inventory(ctx, root) for root in (source, destination)
    ]
    right_by_key = {_alias(name): name for name in right}
    missing, updates, existing, conflicts = [], [], [], []
    for name, metadata in sorted(left.items()):
        if metadata is None:
            continue
        parts = Path(name).parts
        ancestors = [Path(*parts[:i]).as_posix() for i in range(1, len(parts))]
        if any((key := right_by_key.get(_alias(parent))) is not None and
               (right[key] is not None or key != parent) for parent in ancestors):
            conflicts.append(name)
            continue
        match = right_by_key.get(_alias(name))
        if match is None:
            missing.append(name)
        elif match == name and right[match] is not None:
            (existing if right[match] == metadata else updates).append(name)
        else:
            conflicts.append(name)
    _verify_inventory(ctx, source_snapshot)
    _verify_inventory(ctx, target_snapshot)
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
