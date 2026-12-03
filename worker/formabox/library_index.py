"""Per-library disposable SQLite FTS5 cache for desktop text search."""
from contextlib import closing, contextmanager
import sqlite3

from .project_index import ProjectIndex, open_index


APPLICATION_ID = 0x4F4D4C42
TABLES = (
    'CREATE TABLE documents (path TEXT PRIMARY KEY, digest BLOB NOT NULL) WITHOUT ROWID',
    'CREATE TABLE sections (id INTEGER PRIMARY KEY, path TEXT NOT NULL REFERENCES documents(path) ON DELETE CASCADE, '
    'page INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(path,page))',
    "CREATE VIRTUAL TABLE search USING fts5(folded, tokenize='trigram')",
)


class LibraryIndex(ProjectIndex):
    def candidates(self, query):
        # FTS5 trigrams cannot match one or two codepoints. Those searches use the literal scan.
        if len(query) < 3:
            return None
        phrase = '"' + query.replace('"', '""') + '"'
        hits = {}
        for path, page in self.database.execute(
                'SELECT sections.path, sections.page FROM search JOIN sections ON sections.id=search.rowid '
                'WHERE search MATCH ?', (phrase,)):
            hits.setdefault(path, set()).add(page or None)
        return hits

    def discard_text(self, key):
        self.database.execute('DELETE FROM search WHERE rowid IN (SELECT id FROM sections WHERE path=?)', (key,))

    def keep(self, key, digest, passages, reused):
        if not reused:
            self.discard_text(key)
            self.database.execute('DELETE FROM documents WHERE path=?', (key,))
            self.database.execute('INSERT INTO documents VALUES (?,?)', (key, digest))
            for page, body in passages:
                added = self.database.execute('INSERT INTO sections(path,page,body) VALUES (?,?,?)',
                                              (key, page or 0, body))
                self.database.execute('INSERT INTO search(rowid,folded) VALUES (?,?)', (added.lastrowid, body.casefold()))
        self.obsolete.discard(key)

    def prune(self):
        for key in self.obsolete:
            self.discard_text(key)
        super().prune()


@contextmanager
def open_library_index(path):
    try:
        with closing(sqlite3.connect(':memory:')) as scratch:
            for table in TABLES:
                scratch.execute(table)
            schema = tuple(row[0] for row in scratch.execute('SELECT sql FROM sqlite_schema ORDER BY name'))
    except sqlite3.Error as error:
        raise ValueError('当前 Python 的 SQLite 不支持 FTS5 三元组索引') from error
    with open_index(path, APPLICATION_ID, TABLES, schema) as db:
        cache = LibraryIndex(db)
        yield cache
        cache.prune()
