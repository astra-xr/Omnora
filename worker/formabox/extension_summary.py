"""Summarize directory metadata without reading files or exporting their names."""

import os
import re
import stat

from .core import extended_path, integer, param, report, tool
from .tree_inventory import is_link

MAX_ENTRIES = 100_000
MAX_DEPTH = 64
MAX_GROUPS = 4096
SUFFIX = re.compile(r'[A-Za-z0-9][A-Za-z0-9_+-]{0,11}')


def extension_label(name):
    stem, _, suffix = name.rpartition('.')
    if not stem.lstrip('.') or not suffix:
        return '无扩展名'
    if not SUFFIX.fullmatch(suffix):
        return '其他扩展名'
    return '.' + suffix.lower()


def scan(ctx, root):
    groups = {}
    scanned = skipped = 0

    def visit(path, depth):
        nonlocal scanned, skipped
        ctx.check()
        if depth > MAX_DEPTH:
            raise ValueError(f'子目录超过 {MAX_DEPTH} 层，请分目录统计')
        # DirEntry.stat may report zero file IDs on Windows. Compare two
        # independent lstat snapshots of the same directory instead.
        before = path.lstat()
        if is_link(before) or not stat.S_ISDIR(before.st_mode):
            raise ValueError('需要普通目录，不支持链接、重解析点或扫描中被替换的目录')
        with os.scandir(path) as entries:
            for entry in entries:
                scanned += 1
                if scanned > MAX_ENTRIES:
                    raise ValueError(f'超过 {MAX_ENTRIES:,} 个条目，请分目录统计')
                if scanned % 128 == 0:
                    ctx.tick(scanned, 0, f'已检查 {scanned} 个条目')
                info = entry.stat(follow_symlinks=False)
                if is_link(info):
                    skipped += 1
                elif stat.S_ISDIR(info.st_mode):
                    visit(path / entry.name, depth + 1)
                elif stat.S_ISREG(info.st_mode):
                    label = extension_label(entry.name)
                    group = groups.setdefault(label, dict(extension=label, files=0, logical_bytes=0))
                    if len(groups) > MAX_GROUPS:
                        raise ValueError(f'扩展名分组超过 {MAX_GROUPS} 个，请分目录统计')
                    group['files'] += 1
                    group['logical_bytes'] += info.st_size
                else:
                    skipped += 1
        after = path.lstat()
        if (is_link(after) or not os.path.samestat(before, after)
                or before.st_mtime_ns != after.st_mtime_ns):
            raise ValueError('扫描期间目录发生变化，未生成报告')

    try:
        visit(root, 0)
    except OSError:
        raise ValueError('无法读取目录或条目元数据，未生成不完整的报告') from None
    return sorted(groups.values(), key=lambda g: (-g['logical_bytes'], g['extension'])), skipped


def totals(groups):
    return dict(group_count=len(groups), files=sum(g['files'] for g in groups),
                logical_bytes=sum(g['logical_bytes'] for g in groups))


@tool('folder.extension_summary', '文件', '按扩展名统计空间', [
    param('top_n', '按逻辑字节数列出前几组（0 为全部）', '20', 'number'),
], maximum=1, description='递归统计普通文件的数量和逻辑大小，硬链接按条目计。跳过链接和重解析点，JSON 不列文件名或路径。')
def extension_summary(ctx, inputs, params):
    limit = integer(params, 'top_n', 0, 1000)
    rows, skipped = scan(ctx, extended_path(inputs[0]))
    ctx.check()
    cut = limit or len(rows)
    return report(ctx, 'extension-summary.json', {
        'version': 1, 'totals': totals(rows), 'skipped_special': skipped,
        'groups': rows[:cut], 'omitted': totals(rows[cut:]),
    })
