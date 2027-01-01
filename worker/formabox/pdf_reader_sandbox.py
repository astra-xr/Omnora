"""Validate the packaged reader's replies before updating the Qt page cache."""
from contextlib import ExitStack
import errno
import json
import os
from pathlib import Path
import tempfile
from unicodedata import category

from . import pdfreader as reader
from .core import Context, EngineFailed, checked_path, extended_path
from .file_snapshot import file_stamp, read_stable_file, transfer_stable_file
from .pdf_sandbox import _workspace

REJECT = '隔离阅读结果无效，请重新打开 PDF'
CHANGED = '源 PDF 已变化，请重新打开'
MAX_REPLY = 10 * 1024**2


def require(ok):
    if not ok:
        raise EngineFailed(REJECT)


def fields(row, *keys):
    require(isinstance(row, dict) and row.keys() == set(keys))


def integer(value, low, high):
    require(type(value) is int and low <= value <= high)


def text(value, limit):
    require(isinstance(value, str) and len(value) <= limit and '\0' not in value
            and not any(0xd800 <= ord(c) <= 0xdfff for c in value))


def rows(value, limit):
    require(isinstance(value, list) and len(value) <= limit)
    return value


def validate_open(result, count, request):
    require(isinstance(result, dict))
    if 'pages' in result:
        require('initial_page' in request)
        fields(result, 'sizes', 'outline', 'pages')
        index = min(count - 1, request['initial_page'])
        validate_pages({'pages': result['pages']}, {'pages': [index]}, count)
    else:
        fields(result, 'sizes', 'outline')
    require(len(rows(result['sizes'], count)) == count)
    for size in result['sizes']:
        require(len(rows(size, 2)) == 2)
        require(all(type(v) in (int, float) and 0.1 <= v <= 100000 for v in size))
    for entry in rows(result['outline'], 2000):
        fields(entry, 'title', 'level', 'page')
        text(entry['title'], 256)
        integer(entry['level'], 0, 12)
        integer(entry['page'], 0, count - 1)


def validate_pages(result, request, count):
    fields(result, 'pages')
    expected = reader.requested_pages(request, count)
    pages = rows(result['pages'], 4)
    require(len(pages) == len(expected))
    for item, index in zip(pages, expected):
        fields(item, 'page', 'width', 'height', 'annotations')
        integer(item['page'], index, index)
        for key in ('width', 'height'):
            integer(item[key], 1, 1801)
        last = -1
        for mark in rows(item['annotations'], 80):
            fields(mark, 'kind', 'text', 'index', 'editable')
            integer(mark['index'], last + 1, 79)
            last = mark['index']
            require(mark['kind'] in reader.MARK_TYPES.values())
            require(mark['editable'] is (mark['kind'] == '便签'))
            text(mark['text'], 4095)


def validate_search(result, request, count):
    fields(result, 'matches', 'limited', 'start_page', 'end_page')
    _, _, _, start, end = reader.search_options(request, count)
    integer(result['start_page'], start, start)
    integer(result['end_page'], end, end)
    matches = rows(result['matches'], reader.MAX_HITS)
    require(type(result['limited']) is bool and (not result['limited'] or len(matches) == reader.MAX_HITS))
    for hit in matches:
        fields(hit, 'page', 'boxes', 'snippet')
        integer(hit['page'], start, end)
        start = hit['page']
        text(hit['snippet'], reader.SEARCH_SNIPPET_LIMIT)
        require(not any(c in reader.BIDI_CONTROLS or category(c) == 'Cc' for c in hit['snippet']))
        require(rows(hit['boxes'], 25))
        for box in hit['boxes']:
            require(len(rows(box, 4)) == 4)
            for value in box:
                integer(value, 0, reader.GRID)
            require(box[0] < box[2] and box[1] < box[3])


def validate_reply(reply, request):
    action = request['action']
    if reply == 'encrypted':
        raise ValueError('请先使用解密工具解密 PDF')
    if reply == 'count':
        raise ValueError('阅读器支持 1–1500 页的 PDF')
    if reply == 'space':
        raise OSError(errno.ENOSPC, '阅读预览临时空间不足')
    if reply == 'invalid':
        if action == 'page-labels':
            raise ValueError('PDF 页码标签无效，请使用实际页码')
        if action == 'preflight':
            raise ValueError('批注或书签无法应用，请重新打开并检查批注')
        raise ValueError('PDF 格式异常、内容不完整或暂时无法读取，请检查原文件。')
    require(len(rows(reply, 2)) == 2)
    count, result = reply
    integer(count, 1, reader.MAX_PAGES)
    if action == 'open':
        validate_open(result, count, request)
    elif action == 'page-labels':
        fields(result, 'page_count', 'labels')
        integer(result['page_count'], count, count)
        labels = rows(result['labels'], count)
        require(len(labels) in (0, count))
        for label in labels:
            text(label, 256)
            require(not any(c in reader.BIDI_CONTROLS or category(c) in ('Cc', 'Zl', 'Zp') for c in label))
    elif action == 'pages':
        validate_pages(result, request, count)
    elif action == 'search':
        validate_search(result, request, count)
    elif action == 'text':
        fields(result, 'page', 'text', 'truncated')
        index = reader.page_index(request.get('page'), count)
        integer(result['page'], index, index)
        text(result['text'], reader.MAX_PAGE_TEXT)
        require(type(result['truncated']) is bool)
    elif action == 'preflight':
        edits = request.get('existing_edits', [])
        for item in (*request['annotations'], *request['bookmarks'], *edits):
            integer(item['page'], 0, count - 1)
        removed = sum(change['operation'] == 'remove' for change in edits)
        counts = dict(annotations_added=len(request['annotations']), bookmarks_added=len(request['bookmarks']),
                      existing_removed=removed, existing_edited=len(edits) - removed)
        fields(result, *counts)
        for key, value in counts.items():
            integer(result[key], value, value)
    else:
        require(action == 'export-notes' and result == {})
    return count, result


def parser_request(request):
    action = request['action']
    data = {key: request[key] for key in reader.READ_FIELDS[action] if key in request}
    if action == 'open' and 'initial_page' in data:
        if type(data['initial_page']) is not int or not 0 <= data['initial_page'] < reader.MAX_PAGES:
            raise ValueError('页码超出范围')
    elif action == 'pages':
        reader.requested_pages(data, reader.MAX_PAGES)
    elif action == 'search':
        data['query'] = reader.search_options(data, reader.MAX_PAGES)[0]
        data['match_case'] = data.get('match_case') is True
    elif action == 'text':
        reader.page_index(data.get('page'), reader.MAX_PAGES)
    elif action == 'preflight':
        for key, limit, names in (
            ('annotations', reader.MAX_NEW_ANNOTATIONS, ('page', 'kind', 'rect', 'text', 'color')),
            ('bookmarks', reader.MAX_BOOKMARKS, ('page', 'title')),
            ('existing_edits', 400, ('page', 'index', 'operation', 'text')),
        ):
            items = data.get(key, [] if key == 'existing_edits' else None)
            if not isinstance(items, list) or len(items) > limit or not all(isinstance(i, dict) for i in items):
                raise ValueError('批注或书签数据无效')
            data[key] = [{k: item[k] for k in names if k in item} for item in items]
        for mark in data['annotations']:
            reader.page_index(mark.get('page'), reader.MAX_PAGES)
            reader.annotation_fields(mark)
            if not isinstance(mark.get('color'), str) or mark['color'] not in reader.COLORS:
                mark.pop('color', None)
        for bookmark in data['bookmarks']:
            bookmark['title'], _ = reader.bookmark_fields(bookmark, reader.MAX_PAGES)
        visited = set()
        for edit in data['existing_edits']:
            reader.page_index(edit.get('page'), reader.MAX_PAGES)
            if (type(edit.get('index')) is not int or not 0 <= edit['index'] < 80
                    or edit.get('operation') not in ('remove', 'text')
                    or (edit['page'], edit['index']) in visited):
                raise ValueError('原有批注改动无效')
            visited.add((edit['page'], edit['index']))
            if edit['operation'] == 'remove':
                edit.pop('text', None)
            elif not reader.valid_export_text(edit.get('text'), 1000):
                raise ValueError('便签最多 1000 个有效字符')
    return dict(data, action=action)


def discard(path, info):
    try:
        if os.path.samestat(info, path.lstat()):
            path.unlink()
    except FileNotFoundError:
        pass


def publish_pages(ctx, raw, result, check_source, rollback):
    from PIL import Image
    pages = result['pages']
    total = sum(item['width'] * item['height'] * 3 for item in pages)
    with tempfile.TemporaryDirectory(dir=ctx.root, prefix='.reader-') as temp:
        with read_stable_file(raw, REJECT) as (stream, length):
            require(length == total)
            for item in pages:
                ctx.check()
                width, height = item.pop('width'), item.pop('height')
                data = stream.read(width * height * 3)
                require(len(data) == width * height * 3)
                item['image'] = f"page-{item['page']}.png"
                with Image.frombytes('RGB', (width, height), data) as image:
                    image.save(Path(temp) / item['image'], format='PNG')
        check_source()
        for item in pages:
            ctx.check()
            src, dst = Path(temp) / item['image'], ctx.root / item['image']
            info = src.lstat()
            try:
                if os.name == 'nt':
                    src.rename(dst)  # Windows refuses an existing destination.
                else:
                    os.link(src, dst)
            except FileExistsError:
                # A repeat request may refer to an already cached page.
                with read_stable_file(dst, REJECT) as (old, size):
                    require(size == info.st_size and old.read() == src.read_bytes())
            else:
                rollback.callback(discard, dst, info)


def run_reader(ctx, broker, root, data):
    action = data['action']
    (root / 'request.json').write_bytes(json.dumps(data, ensure_ascii=False).encode('utf-8'))
    args = [broker, '--parser', '-I', '-B', '-X', 'utf8', '-m', 'formabox.office_guard', 'reader', '.pdf']
    with tempfile.TemporaryFile() as stream:
        try:
            ctx.run(args, cwd=root, timeout=50 if action == 'pages' else 165, stdout_file=stream)
        except EngineFailed:
            raise EngineFailed('无法完成隔离阅读，请检查文档、安装和临时空间') from None
        ctx.check()
        stream.seek(0)
        payload = stream.read(MAX_REPLY + 1)
    require(len(payload) <= MAX_REPLY)
    try:
        reply = json.loads(payload.decode('utf-8'))
    except (ValueError, RecursionError):
        raise EngineFailed(REJECT) from None
    return reply


def copy_reply(reply, data, expected_count=None):
    if isinstance(reply, str):
        validate_reply(reply, data)
    require(len(rows(reply, 2)) == 2)
    count, result = reply
    integer(count, 1, reader.MAX_PAGES)
    if expected_count is not None:
        require(count == expected_count)
    fields(result, 'layout', 'report')
    if data['action'] == 'export':
        validate_reply([count, result['report']], dict(data, action='preflight'))
    else:
        require(result['report'] == {})
    target = len(reader.checked_match_pages(data['pages'], count)) if 'pages' in data else count
    layout = rows(result['layout'], target)
    require(len(layout) == target)
    for item in layout:
        require(len(rows(item, 3)) == 3)
        require(all(type(v) in (float, int) and 0.1 <= v <= 100000 for v in item[:2]))
        require(type(item[2]) is int and item[2] in (0, 90, 180, 270))
    return count, layout


def isolated_export(broker, path, signature, request):
    action = request['action']
    bundle = action == 'export-review-bundle'
    selected = action != 'export'
    if selected:
        pages = reader.checked_match_pages(request.get('pages'), reader.MAX_PAGES)
        data = dict(action='extract-pages', pages=pages)
        name = 'matched-pages.pdf'
    else:
        data = parser_request(dict(request, action='preflight'))
        data['action'] = 'export'
        name = 'annotated.pdf'
    ctx = Context(extended_path(checked_path(request.get('output'))))
    target = ctx.root / ('reading-review.zip' if bundle else name)
    if os.path.lexists(target):
        raise FileExistsError('导出缓存已有同名文件，请重新打开文档')
    expected = path.lstat()

    def check_source():
        ctx.check()
        if (expected.st_size > reader.MAX_BYTES or file_stamp(path.lstat()) != file_stamp(expected)
                or reader.revision(path) != signature):
            raise ValueError(CHANGED)

    check_source()
    with tempfile.TemporaryDirectory(prefix='.pdf-export-', dir=ctx.root) as scratch:
        folder = Path(scratch)
        candidate = folder / name
        with _workspace(ctx, broker, path, reader_action=data['action'], expected=expected) as root:
            count, layout = copy_reply(run_reader(ctx, broker, root, data), data)
            check_source()
            raw = root / 'out' / name
            info = raw.lstat()
            require(info.st_nlink == 1 and 0 < info.st_size <= reader.MAX_BYTES)
            with candidate.open('xb') as stream:
                size, digest = transfer_stable_file(ctx, raw, REJECT, expected=info, sink=stream, hash_bytes=True)
                stream.flush()
                os.fsync(stream.fileno())

        # The second process gets only the copy. Never expose the original, notes
        # or the first process's output directory to the verifier.
        check_source()
        original = candidate.lstat()
        verify = dict(action='verify-copy', selected=selected)
        with _workspace(ctx, broker, candidate, reader_action='verify-copy', expected=original) as root:
            require(transfer_stable_file(ctx, root / 'document.pdf', REJECT, hash_bytes=True) == (size, digest))
            _, actual = copy_reply(run_reader(ctx, broker, root, verify), verify, len(layout))
            require(actual == layout)
        require(transfer_stable_file(ctx, candidate, REJECT, expected=original, hash_bytes=True) == (size, digest))
        if bundle:
            reader.export_review_bundle(range(count), path, signature, request, folder, verified=candidate)
            candidate = folder / target.name
            original = candidate.lstat()
            with candidate.open('r+b') as stream:
                os.fsync(stream.fileno())
        check_source()
        require(original.st_nlink == 1 and file_stamp(candidate.lstat()) == file_stamp(original))
        with ExitStack() as rollback:
            if os.name == 'nt':
                candidate.rename(target)
            else:
                os.link(candidate, target)
            rollback.callback(discard, target, original)
            check_source()
            require(os.path.samestat(original, target.lstat()))
            rollback.pop_all()
        result = dict(export=target.name, size=original.st_size)
        if selected:
            result.update(pages=pages, page_count=len(pages))
        return result


def isolated_view(broker, path, signature, request):
    data = parser_request(request)
    action = data['action']
    want_pixels = action == 'pages' or 'initial_page' in data
    output = extended_path(checked_path(request.get('output'))) if want_pixels else path.parent
    ctx = Context(output)
    expected = path.lstat()

    def check_source():
        if (expected.st_size > reader.MAX_BYTES or file_stamp(path.lstat()) != file_stamp(expected)
                or reader.revision(path) != signature):
            raise ValueError(CHANGED)

    check_source()
    with ExitStack() as rollback:
        with _workspace(ctx, broker, path, reader_action=action, expected=expected) as root:
            reply = run_reader(ctx, broker, root, data)
            count, result = validate_reply(reply, data)
            if want_pixels and 'pages' in result:
                publish_pages(ctx, root / 'out/pages.rgb', result, check_source, rollback)
        check_source()
        rollback.pop_all()
    return count, result
