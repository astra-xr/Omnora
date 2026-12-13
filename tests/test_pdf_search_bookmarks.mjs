import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const start = qml.indexOf('    function planSearchBookmarks(');
const end = qml.indexOf('    function markSearchHit(', start);
assert.ok(start >= 0 && end > start);

const existing = { page: 3, title: 'Original personal title' };
const outline = Object.freeze([{ page: 4, title: 'Read-only PDF outline' }]);
const stored = Object.freeze([existing]);
const reader = {
    draftHistoryLimit: 30, draftUndo: [], draftRedo: [],
    savedDraft: { annotations: [], bookmarks: [], originalEdits: [] },
    jumpEnabled: true, editingLocked: false, searchIsCurrent: true,
    searchLimited: true, sizes: Array(450), bookmarks: stored, outline, annotations: [], originalEdits: [],
    matches: [{ page: 4 }, { page: 4 }, { page: -1 }, { page: 450 },
              { page: '24' }, null, { page: 3 }, { page: 0 }, { page: 3 }],
    dirty: false, message: '', currentPage: 7, selectedBookmark: 0, jumpPast: [1, 2],
    lastRemovedItem: { isBookmark: false, index: 1 },
};
const draftStart = qml.indexOf('    function snapshotDraft(');
const draftEnd = qml.indexOf('    function mark(', draftStart);
assert.ok(draftStart >= 0 && draftEnd > draftStart);
runInNewContext(qml.slice(draftStart, draftEnd) + qml.slice(start, end), reader);

const plan = () => reader.planSearchBookmarks(reader.matches, reader.bookmarks, reader.sizes.length, reader.searchLimited);
const preview = plan();
assert.deepEqual(Array.from(preview.pages), [0, 4]);
assert.equal(preview.skipped, 1);
assert.equal(preview.remaining, 199);
assert.equal(preview.overflow, false);
assert.equal(preview.limited, true);
assert.match(reader.searchBookmarkStatusText(preview), /已列出的搜索结果/);
assert.equal(reader.addSearchBookmarks(), true);
assert.deepEqual(Array.from(reader.bookmarks, bookmark => bookmark.page), [3, 0, 4]);
assert.equal(reader.bookmarks[0], existing);
assert.equal(reader.bookmarks[1].title, '搜索命中 · 第 1 页');
assert.equal(reader.outline, outline);
assert.deepEqual(stored, [existing]);
assert.equal(reader.currentPage, 7);
assert.equal(reader.selectedBookmark, 0);
assert.deepEqual(reader.jumpPast, [1, 2]);
assert.equal(reader.lastRemovedItem.index, 1);
assert.equal(reader.dirty, true);
assert.match(reader.message, /仅使用已列出的搜索结果/);
assert.equal(reader.addSearchBookmarks(), false);
assert.equal(reader.bookmarks.length, 3);

reader.bookmarks = Array.from({ length: 199 }, (_, i) => ({ page: i + 100, title: String(i) }));
reader.matches = [{ page: 100 }, { page: 1 }, { page: 4 }, { page: 4 }];
reader.dirty = false;
reader.searchLimited = false;
const full = reader.bookmarks;
assert.equal(plan().overflow, true);
assert.equal(reader.addSearchBookmarks(), false);
assert.equal(reader.bookmarks, full); // never add just one of the requested pages
assert.equal(reader.dirty, false);
assert.match(reader.message, /剩余 1 个书签名额/);

reader.matches = [{ page: 100 }, { page: 4 }, { page: 4 }];
reader.searchIsCurrent = false; // query/case/scope changed
assert.equal(reader.addSearchBookmarks(), false);
reader.searchIsCurrent = true;
reader.editingLocked = true;
assert.equal(reader.addSearchBookmarks(), false);
reader.editingLocked = false;
reader.jumpEnabled = false;
assert.equal(reader.addSearchBookmarks(), false);
assert.equal(reader.bookmarks, full);
reader.jumpEnabled = true;
assert.equal(reader.addSearchBookmarks(), true); // exactly reaching the cap is allowed
assert.equal(reader.bookmarks.length, 200);
assert.equal(reader.bookmarks.at(-1).page, 4);
assert.equal(reader.dirty, true);
