"""Paged, local-only per-node reasons. The small live snapshot retains its first twenty."""
from uuid import uuid4

INLINE = 20
PAGE = 40


class NodeIssues:
    def __init__(self, path, node_id, row, write):
        self.path, self.node_id, self.row, self.write = path, node_id, row, write
        self.generation = uuid4().hex
        self.buffer = []

    def append(self, text):
        text = text[:400]
        self.row['error_count'] = self.row.get('error_count', 0) + 1
        if len(self.row['errors']) < INLINE:
            self.row['errors'].append(text)
            return True
        self.buffer.append(text)
        if len(self.buffer) == PAGE:
            self.flush()
            return True
        return False

    def flush(self):
        if not self.buffer: return
        page = self.row.get('error_pages', 0)
        # Stable filenames bound disk consumption on reruns; a fresh generation
        # prevents a previous snapshot from reading a new execution's reasons.
        target = self.path / f'.flow-issues-{self.node_id}-{page}.json'
        self.write(target, dict(version=1, group=self.generation, page=page, items=self.buffer))
        self.buffer = []
        self.row.update(error_group=self.generation, error_pages=page+1)
