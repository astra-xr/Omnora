"""Export a bounded, relative-path-only inventory of one local folder."""

import os
import stat
import unicodedata

from .core import choice, extended_path, integer, param, tool

MAX_ENTRIES = 20_000
MAX_REPORT_BYTES = 8 * 1024**2


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def escape_name(name):
    pieces = []
    for char in name:
        if char == '\\':
            pieces.append('\\\\')
        elif unicodedata.category(char) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'}:
            cp = ord(char)
            pieces.append(f'\\u{cp:04x}' if cp <= 0xffff else f'\\U{cp:08x}')
        else:
            pieces.append(char)
    return ''.join(pieces)


def tree_rows(ctx, root, max_depth):
    rows = []
    scanned = skipped = boundary = byte_count = 0

    def check_dir(path, expected):
        info = path.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode) or not os.path.samestat(info, expected):
            raise ValueError('扫描时目录发生变化，未生成清单')

    def visit(path, relative, level, expected):
        nonlocal scanned, skipped, boundary, byte_count
        ctx.check()
        check_dir(path, expected)
        entries = []
        with os.scandir(path) as items:
            for item in items:
                scanned += 1
                if scanned > MAX_ENTRIES:
                    raise ValueError(f'目录超过 {MAX_ENTRIES:,} 个条目，请降低深度')
                if scanned % 64 == 0:
                    ctx.check()
                info = item.stat(follow_symlinks=False)
                if os.name == 'nt' and stat.S_ISDIR(info.st_mode) and not is_link(info):
                    info = os.stat(item.path, follow_symlinks=False)
                is_dir = stat.S_ISDIR(info.st_mode)
                if is_link(info) or not (is_dir or stat.S_ISREG(info.st_mode)):
                    skipped += 1
                else:
                    entries.append((is_dir, item.name, info))
        check_dir(path, expected)
        for is_dir, name, info in sorted(entries, key=lambda x: (not x[0], x[1].casefold(), x[1])):
            text = relative + escape_name(name) + ('/' if is_dir else '')
            byte_count += len(text.encode('utf-8')) + 7  # "./" prefix, indentation and newline.
            if byte_count > MAX_REPORT_BYTES:
                raise ValueError('目录列表超过 8 MiB，请降低深度')
            rows.append('./' + text)
            if is_dir and level < max_depth:
                visit(path / name, text, level + 1, info)
            elif is_dir:
                boundary += 1

    try:
        info = root.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError('请选择一个普通目录，不支持链接或重解析点')
        visit(root, '', 1, info)
    except OSError:
        raise ValueError('目录无法读取或扫描期间发生变化，未生成清单') from None
    return rows, skipped, boundary


@tool('folder.tree_inventory', '文件', '目录树清单', [
    param('depth', '列出深度（1 为直属条目）', '5', 'number'),
    param('format', '清单格式', 'txt', 'choice', ['txt', 'md']),
], maximum=1, description='导出 TXT / Markdown 相对路径清单。不读取文件内容，跳过链接和重解析点。')
def tree_inventory(ctx, inputs, params):
    root = extended_path(inputs[0])
    depth = integer(params, 'depth', 1, 32)
    kind = choice(params, 'format', ('txt', 'md'))
    rows, skipped, boundary = tree_rows(ctx, root, depth)
    ctx.check()
    output = ctx.path('directory-tree.' + kind)
    with output.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(('# 目录树清单\n\n' if kind == 'md' else '目录树清单\n\n') +
                     f'相对条目：{len(rows)}；跳过特殊条目：{skipped}；未展开的边界目录：{boundary}。\n\n')
        prefix = '    ' if kind == 'md' else ''
        for index, row in enumerate(rows):
            if index % 128 == 0:
                ctx.check()
            stream.write(prefix + row + '\n')
    return [output]
