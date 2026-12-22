"""Private, disposable text cache for one desktop project."""
from contextlib import closing, contextmanager
import hashlib
import os
import sqlite3

from .core import checked_path


APPLICATION_ID = 0x4F4D5052
SCHEMA = (
    'CREATE TABLE documents (path TEXT PRIMARY KEY, digest BLOB NOT NULL) WITHOUT ROWID',
    'CREATE TABLE sections (path TEXT NOT NULL REFERENCES documents(path) ON DELETE CASCADE, '
    'page INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(path,page)) WITHOUT ROWID',
)
MAX_BYTES = 128 * 1024**2


class ProjectIndex:
    def __init__(self, database):
        self.database = database
        self.obsolete = {row[0] for row in database.execute('SELECT path FROM documents')}

    def read(self, key, digest):
        row = self.database.execute('SELECT digest FROM documents WHERE path=?', (key,)).fetchone()
        if row != (digest,):
            return None
        return [(page or None, body) for page, body in self.database.execute(
            'SELECT page,body FROM sections WHERE path=? ORDER BY page', (key,))]

    def text_length(self, key, digest):
        # Section text is normalized and NUL-free when written. SQLite
        # length(TEXT) counts Unicode code points, exactly like len(str).
        # Distinguish a verified empty document (0) from a cache miss (None).
        row = self.database.execute(
            'SELECT (SELECT coalesce(sum(length(body)),0) FROM sections WHERE path=documents.path) '
            'FROM documents WHERE path=? AND digest=?', (key, digest)).fetchone()
        return row[0] if row is not None else None

    def keep(self, key, digest, passages, reused):
        if not reused:
            self.database.execute('DELETE FROM documents WHERE path=?', (key,))
            self.database.execute('INSERT INTO documents VALUES (?,?)', (key, digest))
            self.database.executemany('INSERT INTO sections VALUES (?,?,?)',
                                      ((key, page or 0, text) for page, text in passages))
        self.obsolete.discard(key)

    def prune(self):
        self.database.executemany('DELETE FROM documents WHERE path=?', ((key,) for key in self.obsolete))


@contextmanager
def open_project_index(path):
    if not path:
        yield None
        return
    with open_index(path, APPLICATION_ID, SCHEMA, SCHEMA) as db:
        cache = ProjectIndex(db)
        yield cache
        cache.prune()


@contextmanager
def open_index(path, application_id, tables, schema):
    database_file = checked_path(os.fspath(path), allow_missing=True)
    for suffix in ('', '-journal', '-wal', '-shm'):
        file = checked_path(os.fspath(path) + suffix, allow_missing=True) if suffix else database_file
        if file.exists():
            info = file.stat()
            if not database_file.exists() or not file.is_file() or info.st_nlink != 1 or info.st_size > MAX_BYTES:
                raise ValueError('本地正文索引文件无效，请关闭并清除索引后重试')
    try:
        with closing(sqlite3.connect(database_file, timeout=1)) as db, db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA secure_delete=ON')
            page_size, = db.execute('PRAGMA page_size').fetchone()
            db.execute(f'PRAGMA max_page_count={MAX_BYTES // page_size}')
            db.execute('BEGIN IMMEDIATE')
            app, = db.execute('PRAGMA application_id').fetchone()
            version, = db.execute('PRAGMA user_version').fetchone()
            actual = tuple(row[0] for row in db.execute('SELECT sql FROM sqlite_schema ORDER BY name'))
            if (app, version, actual) == (0, 0, ()):
                db.execute(f'PRAGMA application_id={application_id}')
                db.execute('PRAGMA user_version=1')
                for statement in tables:
                    db.execute(statement)
            elif (app, version, actual) != (application_id, 1, schema):
                raise ValueError('无法识别本地正文索引，请关闭并清除索引后重试')
            yield db
    except sqlite3.Error as error:
        raise ValueError(f'无法更新本地正文索引，请检查磁盘或关闭并清除索引后重试：{error}') from error


def document_digest(file, size):
    if size > 64 * 1024**2:
        raise ValueError('文件超过全文读取上限 64 MiB')
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').digest()
