"""Portable local file indexes that can be created and queried without changing inputs."""
from contextlib import closing, contextmanager
import re
import sqlite3

from .core import Cancelled, checked_path, display_path, integer, param, regular_files, report, safe_name, tool, truth


APPLICATION_ID = 0x4F4D4E52
MAX_FILES = 20_000
SCHEMA = 'CREATE TABLE files (path TEXT PRIMARY KEY, name TEXT, folded TEXT, suffix TEXT, bytes INTEGER, modified_ns INTEGER)'
TEXT_SCHEMA = 'CREATE TABLE passages (path TEXT, page INTEGER, text TEXT, folded TEXT)'
MAX_TEXT = 12_000_000
HAN = r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]'
HAN_SPACES = re.compile(rf'(?<={HAN})\s+(?={HAN})')


def scan_text(text):
    return HAN_SPACES.sub('', text)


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


def pdf_passages(ctx, file):
    import pypdfium2 as pdfium

    result = []
    with closing(pdfium.PdfDocument(str(file))) as pdf:
        if not 1 <= len(pdf) <= 300:
            raise ValueError('每份 PDF 需要 1–300 页')
        for number in range(len(pdf)):
            ctx.check()
            with closing(pdf[number]) as page, closing(page.get_textpage()) as text:
                passage = text.get_text_bounded()[:60_000]
                if passage.strip():
                    result.append((number + 1, passage))
        return len(pdf), result


def read_passages(ctx, file, suffix, language, engine):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from .advanced_documents import body_paragraphs
    from .imageops import load, recognize_png

    if file.stat().st_size > 64 * 1024**2:
        raise ValueError('文件超过全文读取上限 64 MiB')
    if suffix in ('txt', 'md', 'csv', 'log', 'json', 'srt', 'vtt'):
        with file.open('rb') as stream:
            return [(None, stream.read(240_000).decode('utf-8-sig', errors='replace'))]
    if suffix == 'docx':
        return [(None, '\n'.join(body_paragraphs(file))[:60_000])]
    if suffix == 'pdf':
        return pdf_passages(ctx, file)[1]
    if language and suffix in ('jpg', 'jpeg', 'png', 'webp', 'tif', 'tiff', 'bmp'):
        with TemporaryDirectory(dir=ctx.root) as scratch, load(file) as source:
            source.thumbnail((2800, 2800))
            png = Path(scratch) / 'ocr.png'
            text = Path(scratch) / 'ocr.txt'
            source.convert('RGB').save(png)
            recognize_png(ctx, engine, png, text, language)
            with text.open(encoding='utf8', errors='replace') as stream:
                return [(None, stream.read(60_000))]
    return []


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
            if not truth(params['content']) and suffix in ('pdf', 'docx', 'txt', 'md', 'csv', 'log', 'json', 'srt', 'vtt'):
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
