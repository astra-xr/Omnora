"""Portable local file indexes that can be created and queried without changing inputs."""
from contextlib import closing, contextmanager
from datetime import date, datetime
from io import TextIOWrapper
import os
from pathlib import Path
import re
import sqlite3
import stat

from .core import Cancelled, Context, checked_path, display_path, integer, param, regular_files, report, safe_name, tool, truth


APPLICATION_ID = 0x4F4D4E52
MAX_FILES = 20_000
SCHEMA = 'CREATE TABLE files (path TEXT PRIMARY KEY, name TEXT, folded TEXT, suffix TEXT, bytes INTEGER, modified_ns INTEGER)'
TEXT_SCHEMA = 'CREATE TABLE passages (path TEXT, page INTEGER, text TEXT, folded TEXT)'
MAX_TEXT = 12_000_000
PLAIN_TEXT_SUFFIXES = frozenset(('txt', 'md', 'csv', 'log', 'json', 'srt', 'vtt'))
TEXT_SUFFIXES = PLAIN_TEXT_SUFFIXES | {'pdf', 'docx'}
HAN = r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]'
HAN_WORD = re.compile(HAN + '+')
HAN_SPACES = re.compile(rf'(?<={HAN})\s+(?={HAN})')


def scan_text(text):
    return text if text.isascii() else HAN_SPACES.sub('', text)


@contextmanager
def new_index(path, *, version=2):
    with closing(sqlite3.connect(path)) as database, database:
        database.execute(f'PRAGMA application_id = {APPLICATION_ID}')
        database.execute(f'PRAGMA user_version = {version}')
        database.execute(SCHEMA)
        database.execute(TEXT_SCHEMA)
        yield database
        database.execute('CREATE INDEX by_suffix ON files(suffix)')
        database.execute('CREATE INDEX by_file ON passages(path)')


def register_index_file(database, key, file, info):
    database.execute('INSERT INTO files VALUES (?, ?, ?, ?, ?, ?)',
                     (key, file.name, file.name.casefold(), file.suffix[1:].casefold(),
                      info.st_size, info.st_mtime_ns))


def pdf_passages(ctx, file, *, full_text=False):
    import pypdfium2 as pdfium

    result = []
    total = 0
    with closing(pdfium.PdfDocument(str(file))) as pdf:
        if not 1 <= len(pdf) <= 300:
            raise ValueError('每份 PDF 需要 1–300 页')
        for number in range(len(pdf)):
            ctx.check()
            with closing(pdf[number]) as page, closing(page.get_textpage()) as text:
                passage = text.get_text_bounded()
                if full_text:
                    total += len(passage)
                    if total > MAX_TEXT:
                        raise ValueError('PDF 正文超过 1200 万字符')
                else:
                    passage = passage[:60_000]
                if passage.strip():
                    result.append((number + 1, passage))
        return len(pdf), result


def read_passages(ctx, file, suffix, language, engine, *, full_text=False):
    if file.stat().st_size > 64 * 1024**2:
        raise ValueError('文件超过全文读取上限 64 MiB')
    if suffix in PLAIN_TEXT_SUFFIXES:
        with file.open('rb') as stream:
            if not full_text:
                return [(None, stream.read(240_000).decode('utf-8-sig', errors='replace'))]
            encoding = 'utf-16' if stream.read(2) in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig'
            stream.seek(0)
            with TextIOWrapper(stream, encoding=encoding, errors='replace') as decoded:
                text = decoded.read(MAX_TEXT + 1)
        if len(text) > MAX_TEXT:
            raise ValueError('文件正文超过 1200 万字符')
        return [(None, text)]
    if suffix == 'docx':
        from .advanced_documents import body_paragraphs

        text = '\n'.join(body_paragraphs(file))
        return [(None, text if full_text else text[:60_000])]
    if suffix == 'pdf':
        return pdf_passages(ctx, file, full_text=full_text)[1]
    if language and suffix in ('jpg', 'jpeg', 'png', 'webp', 'tif', 'tiff', 'bmp'):
        from tempfile import TemporaryDirectory
        from .imageops import load, recognize_png

        with TemporaryDirectory(dir=ctx.root) as scratch, load(file) as source:
            source.thumbnail((2800, 2800))
            png = Path(scratch) / 'ocr.png'
            text = Path(scratch) / 'ocr.txt'
            source.convert('RGB').save(png)
            recognize_png(ctx, engine, png, text, language)
            with text.open(encoding='utf8', errors='replace') as stream:
                return [(None, stream.read(60_000))]
    return []


def project_files(paths, ctx, on_error):
    seen = set()
    for raw in paths:
        try:
            root = checked_path(raw)
            if not (root.is_file() or root.is_dir()):
                raise ValueError('项目引用不是普通文件或目录')
            for file in regular_files([root], ctx):
                key = os.path.normcase(str(display_path(file)))
                if key not in seen:
                    seen.add(key)
                    yield file
        except (OSError, ValueError) as error:
            on_error(raw, error)


def project_excerpt(text, query):
    # A Han-only query cannot be produced or removed by Unicode case
    # folding. Search the original string to avoid folding each page and
    # mapping offsets back across expansions such as ß→ss. In particular,
    # FTS5 trigrams cannot prefilter one- or two-character study terms.
    folded = text if not query.isascii() and HAN_WORD.fullmatch(query) else text.casefold()
    offset = folded.find(query)
    if offset < 0:
        return None
    if len(folded) != len(text):
        # Full Unicode folding can expand a character (ß -> ss), never
        # delete one. Locate the source block first; only the block holding
        # the match needs per-character mapping, even near the end of a book.
        chunk = 4096
        remaining = offset
        for start in range(0, len(text), chunk):
            block = text[start:start + chunk]
            width = len(block.casefold())
            if remaining >= width:
                remaining -= width
                continue
            if width == len(block):
                offset = start + remaining
            else:
                for index, char in enumerate(block, start):
                    remaining -= len(char.casefold())
                    if remaining < 0:
                        offset = index
                        break
            break
    start = max(0, offset - 45)
    return text[start:start + 180]


def search_paths(request, *, allow_empty=False):
    paths = request.get('paths')
    if (not isinstance(paths, list) or (not paths and not allow_empty) or len(paths) > 1200 or
            any(not isinstance(path, str) or not Path(path).is_absolute() for path in paths)):
        raise ValueError('搜索需要 1–1200 个绝对路径引用')
    return paths


def search_library_files(request):
    paths = search_paths(request)
    name, location, extension = (request.get(key, '') for key in ('name', 'pathFragment', 'extension'))
    no_extension = request.get('noExtension', False)
    if (not all(isinstance(value, str) for value in (name, location, extension)) or
            len(name) > 255 or len(location) > 1024 or len(extension) > 40 or not isinstance(no_extension, bool)):
        raise ValueError('无效的文件检索条件')
    name = name.strip().casefold()
    location = location.strip().replace('\\', '/').casefold()
    extension = extension.strip().casefold()
    if extension:
        extension = extension.removeprefix('.')
        if no_extension or not extension or any(char in extension for char in ('.', '/', '\\')):
            raise ValueError('请输入单个扩展名，或选择无扩展名')
    def size_bound(key):
        raw = request.get(key, '')
        if raw == '':
            return None
        if not isinstance(raw, str) or not re.fullmatch(r'[0-9]{1,19}', raw) or int(raw) > (2**63 - 1):
            raise ValueError('文件大小请输入非负的整数字节数')
        return int(raw)

    def date_bound(key):
        raw = request.get(key, '')
        if raw == '':
            return None
        try:
            if not isinstance(raw, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', raw):
                raise ValueError
            return date.fromisoformat(raw)
        except ValueError:
            raise ValueError('修改日期请输入有效的 YYYY-MM-DD') from None

    min_bytes, max_bytes = size_bound('minBytes'), size_bound('maxBytes')
    start_date, end_date = date_bound('startDate'), date_bound('endDate')
    if min_bytes is not None and max_bytes is not None and min_bytes > max_bytes:
        raise ValueError('最小文件大小不能大于最大文件大小')
    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValueError('起始修改日期不能晚于结束修改日期')
    if not (name or location or extension or no_extension or
            any(bound is not None for bound in (min_bytes, max_bytes, start_date, end_date))):
        raise ValueError('请至少填写一项文件检索条件')

    matches, issues = [], []
    skipped = scanned = 0
    limited = False

    def on_error(path, error):
        nonlocal skipped
        skipped += 1
        if len(issues) < 8:
            issues.append({'path': str(path), 'reason': str(error)[:240]})

    for file in project_files(paths, Context(Path.cwd()), on_error):
        if scanned == MAX_FILES:
            limited = True
            break
        scanned += 1
        path = display_path(file)
        suffix = path.suffix[1:].casefold()
        if (name not in path.name.casefold() or location not in path.as_posix().casefold() or
                (extension and suffix != extension) or (no_extension and suffix)):
            continue
        try:
            info = checked_path(str(path)).stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('引用已不再指向普通文件')
            if ((min_bytes is not None and info.st_size < min_bytes) or
                    (max_bytes is not None and info.st_size > max_bytes)):
                continue
            # Compare calendar dates in the host timezone, including both ends.
            # Integer seconds avoid rounding subsecond timestamps over midnight.
            if start_date is not None or end_date is not None:
                modified_date = datetime.fromtimestamp(info.st_mtime_ns // 1_000_000_000).date()
                if ((start_date is not None and modified_date < start_date) or
                        (end_date is not None and modified_date > end_date)):
                    continue
        except (OSError, ValueError, OverflowError) as error:
            on_error(path, error)
            continue
        if len(matches) == 100:
            limited = True
            break
        matches.append({'path': str(path), 'name': path.name, 'suffix': suffix, 'size_text': str(info.st_size),
                        'bytes': info.st_size, 'modified_ms': info.st_mtime_ns // 1_000_000})
    return {'matches': matches, 'issues': issues, 'scanned': scanned, 'skipped': skipped, 'limited': limited}


def search_project(request, *, index_path=None, library_index_path=None):
    from .project_index import open_project_index

    paths = search_paths(request, allow_empty=bool(index_path or library_index_path))
    query = request.get('query')
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 255:
        raise ValueError('请输入 1–255 字的搜索内容')
    query = scan_text(query.strip()).casefold()
    timed_paths = request.get('timedPaths', [])
    if not isinstance(timed_paths, list) or len(timed_paths) > 200 or any(path not in paths for path in timed_paths):
        raise ValueError('转写字幕必须位于已选的搜索范围')
    timed = {os.path.normcase(str(Path(path))) for path in timed_paths}
    if library_index_path:
        from .library_index import open_library_index

        with open_library_index(library_index_path) as cache:
            return search_project_files(paths, query, cache, cache.candidates(query), timed)
    with open_project_index(index_path) as cache:
        return search_project_files(paths, query, cache, timed_paths=timed)


def matching_passage_hits(ctx, path, text, query, timed):
    if timed:
        from .subtitles import Cue, parse_subtitle_text

        try:
            subtitles = parse_subtitle_text(ctx, text, 'srt', path.name)
        except ValueError:
            pass  # Keep ordinary text search available for malformed subtitles.
        else:
            for cue in subtitles.blocks:
                if isinstance(cue, Cue):
                    excerpt = project_excerpt(cue.text, query)
                    if excerpt is not None:
                        yield {'excerpt': excerpt, 'start_ms': cue.start, 'end_ms': cue.end}
            return
    excerpt = project_excerpt(text, query)
    if excerpt is not None:
        yield {'excerpt': excerpt}


def search_project_files(paths, query, cache, candidates=None, timed_paths=frozenset()):
    from .project_index import document_digest

    ctx = Context(Path.cwd())
    matches, issues = [], []
    scanned = text_size = skipped = reused = 0
    limited = False
    overflow_hit = False

    def on_error(path, error):
        nonlocal skipped
        skipped += 1
        if len(issues) < 8:
            issues.append({'path': str(path), 'reason': str(error)[:240]})

    for visited, path in enumerate(project_files(paths, ctx, on_error), 1):
        if visited > MAX_FILES:
            limited = True
            break
        suffix = path.suffix[1:].casefold()
        if suffix not in TEXT_SUFFIXES:
            continue
        try:
            source = checked_path(str(path))
            before = source.stat()
            key = os.path.normcase(str(display_path(source)))
            digest = document_digest(source, before.st_size) if cache else None
            # A verified noncandidate (or any file after a confirmed 101st hit)
            # still counts towards the exact Unicode character budget. Do not
            # transfer its cached body into Python just to measure it.
            skip_body = cache and (overflow_hit or (candidates is not None and key not in candidates))
            cached_chars = cache.text_length(key, digest) if skip_body else None
            passages = cache.read(key, digest) if cache and not skip_body else None
            from_cache = cached_chars is not None or passages is not None
            if not from_cache:
                raw = read_passages(ctx, source, suffix, '', None, full_text=True)
                passages = [(page, scan_text(text.replace('\0', ''))) for page, text in raw]
            after = source.stat()
            if (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
                raise ValueError('文件在读取期间发生变化')
        except (Cancelled, sqlite3.Error):
            raise
        except Exception as error:
            on_error(display_path(path), error)
            continue
        scanned += 1
        reused += int(from_cache)
        if cached_chars is not None:
            if cached_chars > MAX_TEXT - text_size:
                limited = True
                break
            text_size += cached_chars
            cache.keep(key, digest, (), True)
            continue
        fits = sum(len(text) for _, text in passages) <= MAX_TEXT - text_size
        if cache and fits:
            cache.keep(key, digest, passages, from_cache)
        for page, text in passages:
            remaining = MAX_TEXT - text_size
            if len(text) > remaining:
                limited = True
                text = text[:remaining]
            text_size += len(text)
            if not overflow_hit and (not from_cache or candidates is None or page in candidates.get(key, ())):
                for hit in matching_passage_hits(ctx, source, text, query, suffix == 'srt' and key in timed_paths):
                    if len(matches) == 100:
                        limited = True
                        overflow_hit = True
                        break
                    matches.append({'path': str(display_path(source)), 'name': source.name, 'suffix': suffix,
                                    'page': page, 'bytes': before.st_size,
                                    'modified_ms': before.st_mtime_ns // 1_000_000, **hit})
            if not fits and text_size == MAX_TEXT:
                limited = True
                break
        if not fits or (limited and not cache):
            break
    return {'matches': matches, 'issues': issues, 'scanned': scanned, 'skipped': skipped, 'limited': limited,
            'indexed': bool(cache), 'reused': reused}


@tool('file.index', '文件', '建立本地资料索引', [
    param('content', '索引 PDF、DOCX 和文本正文', 'true', 'bool'),
    param('image_ocr', '识别图片文字', 'false', 'bool'),
    param('language', '图片 OCR 语言', 'chi_sim+eng'),
], maximum=24,
      description='生成可重复搜索的 SQLite 快照，记录文件名、正文片段与 PDF 页码。')
def build_index(ctx, inputs, params):
    from .imageops import ocr_engine

    output = ctx.path('文件索引.sqlite')
    count = 0
    total = 0
    errors = []
    language = str(params['language']) if truth(params['image_ocr']) else ''
    engine = ocr_engine(ctx, language) if language else None
    with new_index(output) as database:
        for count, file in enumerate(regular_files(inputs, ctx), 1):
            if count > MAX_FILES:
                raise ValueError('索引最多记录 20000 份文件，请按目录分批')
            if count == 1 or count % 100 == 0:
                ctx.tick(count, 0, f'已扫描 {count} 份文件')
            info = file.stat()
            key = str(display_path(file))
            register_index_file(database, key, file, info)
            if not truth(params['content']) and not language:
                continue
            suffix = file.suffix[1:].casefold()
            if not truth(params['content']) and suffix in TEXT_SUFFIXES:
                continue
            try:
                passages = read_passages(ctx, file, suffix, language, engine)
                if file.stat().st_mtime_ns != info.st_mtime_ns or file.stat().st_size != info.st_size:
                    raise ValueError('文件在读取期间发生变化')
            except Cancelled:
                raise
            except Exception as error:
                errors.append({'file': file.name, 'reason': str(error)[:240]})
                continue
            for page, text in passages:
                ctx.check()
                text = text.replace('\0', '')[:60_000]
                total += len(text)
                if total > MAX_TEXT:
                    raise ValueError('正文达到 1200 万字符上限，请分目录索引')
                if text.strip():
                    database.execute('INSERT INTO passages VALUES (?, ?, ?, ?)',
                                     (key, page, text, text.casefold()))
        if not count:
            raise ValueError('没有可建立索引的普通文件')
    return [output, *report(ctx, '索引读取记录.json', {'files': count, '正文字符': total, '读取失败': errors})]


@tool('file.index_search', '文件', '搜索本地文件索引', [
    param('query', '文件名或正文中的关键词', ''),
    param('suffix', '扩展名（如 pdf，留空不限）', ''),
    param('limit', '最多结果数', '100', 'number'),
    param('scope', '搜索范围', 'filename', 'choice', ['filename', 'content']),
], maximum=1, description='搜索万象生成的资料索引，按文件名、正文或扩展名筛选，支持定位原文件和 PDF 页码。')
def search_index(ctx, inputs, params):
    return report(ctx, '索引搜索结果.json', find_matches(ctx, inputs[0], params))


def find_matches(ctx, path, params):
    from .core import choice

    if path.suffix.lower() != '.sqlite' or path.stat().st_size > 64 * 1024**2:
        raise ValueError('请选择万象生成的不超过 64 MiB 的索引')
    queried, suffix = params['query'], params['suffix']
    if not isinstance(queried, str) or not isinstance(suffix, str) or len(queried) > 255 or len(suffix) > 40:
        raise ValueError('搜索文字最多 255 字，扩展名最多 40 字')
    query = queried.strip().casefold()
    suffix = suffix.strip().casefold().removeprefix('.')
    limit = integer(params, 'limit', 1, 500)
    scope = choice(params, 'scope', ('filename', 'content'))
    uri = display_path(path).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as database:
        database.execute('PRAGMA trusted_schema = OFF')
        application = database.execute('PRAGMA application_id').fetchone()[0]
        version = database.execute('PRAGMA user_version').fetchone()[0]
        schema = database.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name='files'").fetchone()
        if application != APPLICATION_ID or version not in (1, 2, 3) or schema != (SCHEMA,):
            raise ValueError('索引结构无效，请重新建立索引')
        if scope == 'content':
            schema = database.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name='passages'").fetchone()
            if version not in (2, 3) or schema != (TEXT_SCHEMA,):
                raise ValueError('索引没有正文，请重新建立资料索引')
            if version == 3:
                query = scan_text(query)
            if not query:
                raise ValueError('请输入要查找的正文')
            statement = ('SELECT files.path, name, suffix, bytes, modified_ns, page, '
                         'substr(text, max(1,instr(passages.folded,?)-45), 160) AS excerpt '
                         'FROM passages JOIN files USING(path) WHERE instr(passages.folded, ?) > 0')
            arguments = [query, query]
        else:
            statement = 'SELECT path, name, suffix, bytes, modified_ns FROM files WHERE instr(folded, ?) > 0'
            arguments = [query]
        if suffix:
            statement += ' AND suffix = ?'
            arguments.append(suffix)
        statement += ' ORDER BY name, path' + (', page' if scope == 'content' else '') + ' LIMIT ?'
        database.row_factory = sqlite3.Row
        rows = []
        for row in database.execute(statement, (*arguments, limit + 1)):
            ctx.check()
            item = dict(row)
            item['openPath'] = ''
            try:
                if version == 3:
                    relative = safe_name(item['path'])
                    if not relative.lower().endswith('.pdf'):
                        continue
                    item['path'] = str(display_path(path.parent / relative))
                target = checked_path(item['path'])
                info = target.stat()
                if target.is_file() and info.st_size == item['bytes'] and info.st_mtime_ns == item['modified_ns']:
                    item['openPath'] = str(display_path(target))
            except (ValueError, OSError):
                pass
            rows.append(item)
    return {'limited': len(rows) > limit, 'matches': rows[:limit]}
