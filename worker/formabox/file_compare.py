"""Side-by-side comparisons of two document versions or directories."""
from difflib import SequenceMatcher
from zipfile import ZipFile

from .core import digest, display_path, output_path, param, regular_files, report, tool


def sheet_rows(path, sheet, key):
    from openpyxl import load_workbook

    with ZipFile(path) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > 64 * 1024**2:
            raise ValueError('工作簿展开后超过 64 MiB')
    workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        if sheet and sheet not in workbook.sheetnames:
            raise ValueError(f'找不到工作表：{sheet}')
        page = workbook[sheet] if sheet else workbook.active
        if page.max_row and page.max_row > 5001 or page.max_column and page.max_column > 80:
            raise ValueError('工作表最多 5000 条数据、80 列')
        values = page.iter_rows(max_row=min(page.max_row or 5002, 5002),
                                max_col=min(page.max_column or 81, 81), values_only=True)
        headers = [str(value).strip() if value is not None else '' for value in next(values, ())]
        while headers and not headers[-1]:
            headers.pop()
        if not headers or len(headers) > 80 or '' in headers or len(headers) != len(set(headers)):
            raise ValueError('工作表第一行须填写不重复的列名')
        if key and key not in headers:
            raise ValueError(f'找不到键列：{key}')
        rows = {}
        for index, row in enumerate(values, 2):
            if not any(value is not None for value in row):
                continue
            if index > 5001 or any(value is not None for value in row[len(headers):]):
                raise ValueError('工作表有未命名的列或数据行超出上限')
            record = dict(zip(headers, (value if isinstance(value, (int, float, bool)) else str(value)[:2000]
                                        if value is not None else None for value in row)))
            raw = record[key] if key else index
            if raw is None or not str(raw).strip() or str(raw) in rows:
                raise ValueError('键列不能有空值或重复值')
            rows[str(raw)] = record
        return rows
    finally:
        workbook.close()


def table_changes(ctx, paths, params):
    old, new = [sheet_rows(path, str(params['sheet']).strip(), str(params['key']).strip()) for path in paths]
    for key in dict.fromkeys([*old, *new]):
        ctx.check()
        left, right = old.get(key), new.get(key)
        if left is None or right is None:
            yield {'name': key, 'status': '新增' if left is None else '删除',
                   'before': repr(left) if left is not None else '', 'after': repr(right) if right is not None else ''}
        else:
            for col in dict.fromkeys([*left, *right]):
                before, after = left.get(col), right.get(col)
                if type(before) is not type(after) or before != after:
                    yield {'name': f'{key} · {col}', 'status': '修改',
                           'before': '' if before is None else str(before), 'after': '' if after is None else str(after)}


def read_rows(ctx, path):
    if path.suffix.lower() == '.docx':
        from .advanced_documents import body_paragraphs
        yield from enumerate(body_paragraphs(path), 1)
    else:
        from .pdfconversion import labeled_pdf_lines
        yield from labeled_pdf_lines(ctx, path)


def document_changes(ctx, paths):
    versions = []
    for path in paths:
        rows = []
        for location, text in read_rows(ctx, path):
            ctx.check()
            if text.strip():
                rows.append((location, text[:4000]))
                if len(rows) > 8000:
                    raise ValueError('正文对比最多 8000 行，请分段')
        versions.append(rows)
    old, new = versions
    matcher = SequenceMatcher(None, [item[1] for item in old], [item[1] for item in new])
    unit = '页' if paths[0].suffix.lower() == '.pdf' else '段'
    for kind, a, b, c, d in matcher.get_opcodes():
        ctx.check()
        if kind != 'equal':
            for offset in range(max(b-a, d-c)):
                left = old[a+offset] if a+offset < b else None
                right = new[c+offset] if c+offset < d else None
                yield {'name': ' / '.join(f'{side}第{row[0]}{unit}' for side, row in
                                          [('旧', left), ('新', right)] if row),
                       'status': {'replace': '修改', 'insert': '新增', 'delete': '删除'}[kind],
                       'before': left[1] if left else '', 'after': right[1] if right else ''}


def directory_changes(ctx, paths):
    versions = []
    for directory in paths:
        files = {}
        for count, path in enumerate(regular_files([directory], ctx), 1):
            if count > 3000:
                raise ValueError('目录对比每边最多 3000 份文件')
            relative = display_path(path).relative_to(display_path(directory)).as_posix()
            files[relative] = path
        versions.append(files)
    old, new = versions
    for name in sorted(old.keys() | new.keys()):
        ctx.check()
        left, right = old.get(name), new.get(name)
        if not (left and right) or left.stat().st_size != right.stat().st_size or digest(left, ctx=ctx) != digest(right, ctx=ctx):
            yield {'name': name, 'status': '新增' if left is None else '删除' if right is None else '修改',
                   'before': output_path(left) if left else '', 'after': output_path(right) if right else ''}


def compare_versions(ctx, paths, params, limit):
    kinds = [('directory' if path.is_dir() else path.suffix.lower()) for path in paths]
    if kinds[0] != kinds[1] or kinds[0] not in ('directory', '.pdf', '.docx', '.xlsx'):
        raise ValueError('请选择两份同类 PDF、DOCX、XLSX 或两个文件夹')
    if any(path.is_file() and path.stat().st_size > 64 * 1024**2 for path in paths):
        raise ValueError('比较的文件须小于 64 MiB')
    if kinds[0] == '.xlsx':
        changes = table_changes(ctx, paths, params)
    elif kinds[0] == 'directory':
        changes = directory_changes(ctx, paths)
    else:
        changes = document_changes(ctx, paths)
    from itertools import islice
    rows = list(islice(changes, limit + 1))
    return {'rows': rows[:limit], 'limited': len(rows) > limit}


@tool('file.compare_versions', '文件', '文件版本对比工作台', [
    param('sheet', 'Excel 工作表（空为活动表）'),
    param('key', 'Excel 对齐键列（空为行号）'),
], minimum=2, maximum=2, description='选择新旧两个同类 PDF、DOCX、XLSX 或文件夹，对照查看内容差异。')
def version_report(ctx, inputs, params):
    return report(ctx, '版本差异.json', compare_versions(ctx, inputs, params, 3000))
