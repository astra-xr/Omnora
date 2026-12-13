import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const text = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const block = (a, b) => {
    const start = text.indexOf(a);
    const end = text.indexOf(b, start + a.length);
    assert.ok(start >= 0 && end > start);
    return text.slice(start, end);
};
const reader = {
    draftHistoryLimit: 30, draftUndo: [], draftRedo: [],
    savedDraft: { annotations: [], bookmarks: [], originalEdits: [] },
    organizerRevision: 0, selectedNote: -1, selectedBookmark: -1,
    currentPage: 2, action: '', visible: true,
    annotationsCurrentOnly: true, bookmarksCurrentOnly: true,
    lastRemovedItem: null, dirty: false, pageFetch: { restart() {} },
    clearReferenceImages() {}, searchTerm: {}, modeSelector: {}, sideMode: {}, zoom: {},
    controller: { saveWorkbench: () => '' },
    get jumpEnabled() { return this.action === '' || this.action === 'pages'; },
    get editingLocked() { return this.action === 'export' || this.action === 'preflight'; },
    jumpToPage(page) { reader.currentPage = page; },
};
for (const field of ['annotations', 'bookmarks', 'outline']) {
    let items = [];
    Object.defineProperty(reader, field, {
        get: () => items,
        set: next => { items = next; reader.organizerRevision++; },
    });
}
reader.pane = reader;
runInNewContext(block('    function snapshotDraft(', '    function mark(')
    + block('    function organizerRows(', '    function originalChange(')
    + block('    function resetDocument(', '    function openDocument(')
    + block('        function onPdfReaderReady(', '\n    }\n    '), reader);

const note1 = { page: 0, kind: 'note', text: 'First' };
const highlight = { page: 2, kind: 'highlight', text: '' };
const note2 = { page: 2, kind: 'note', text: 'Second' };
const bookmark1 = { page: 0, title: 'First page' };
const bookmark2 = { page: 2, title: 'Third page' };
const outline = { page: 5, title: 'Original section', level: 0 };
const originalNotes = { 2: [{ index: 0, text: 'Original text' }] };
const originalEdits = [{ page: 7, index: 0, operation: 'text', text: 'Pending edit' }];
reader.annotations = [note1, highlight, note2];
reader.bookmarks = [bookmark1, bookmark2];
reader.outline = [outline];
reader.originalAnnotations = originalNotes;
reader.originalEdits = originalEdits;
const rows = (isBookmark = false) => reader.organizerRows(
    isBookmark ? reader.bookmarks : reader.annotations,
    isBookmark ? reader.bookmarksCurrentOnly : reader.annotationsCurrentOnly,
    reader.currentPage, reader.organizerRevision,
);

assert.deepEqual(Array.from(rows(), row => row.sourceIndex), [1, 2]);
assert.deepEqual(Array.from(rows(true), row => row.sourceIndex), [1]);
assert.equal(reader.annotationKindLabel('underline'), '下划线');
assert.equal(reader.userItemAt(false, 0), null);
assert.equal(reader.userItemAt(false, 1.5), null);
reader.removeItem(false, 0); // hidden is not actionable
assert.equal(reader.lastRemovedItem, null);
assert.equal(reader.dirty, false);

const staleHighlight = rows()[0];
reader.selectUserRow(false, staleHighlight);
assert.equal(reader.selectedNote, 1);
reader.removeItem(false, reader.selectedNote);
assert.deepEqual(Array.from(reader.annotations), [note1, note2]); // source 1, not filtered row 0
assert.equal(reader.dirty, true);
assert.equal(reader.selectedNote, -1);
reader.selectUserRow(false, staleHighlight);
assert.equal(reader.selectedNote, -1); // old projection cannot target a shifted row
reader.restoreLastRemoval(true);
assert.equal(reader.annotations.length, 2);
reader.action = 'export';
reader.restoreLastRemoval(false);
assert.equal(reader.annotations.length, 2);
reader.action = '';
reader.restoreLastRemoval(false);
assert.deepEqual(Array.from(reader.annotations), [note1, highlight, note2]);
assert.equal(reader.selectedNote, 1);
assert.equal(reader.lastRemovedItem, null);

reader.selectUserRow(true, { sourceIndex: -1, item: outline, revision: reader.organizerRevision });
assert.equal(reader.currentPage, 5);
assert.equal(reader.selectedBookmark, -1);
reader.removeItem(true, -1);
assert.equal(reader.outline[0], outline);

reader.currentPage = 2;
reader.selectUserRow(true, rows(true)[0]);
reader.removeItem(true, reader.selectedBookmark);
assert.deepEqual(Array.from(reader.bookmarks), [bookmark1]);
reader.restoreLastRemoval(true);
assert.deepEqual(Array.from(reader.bookmarks), [bookmark1, bookmark2]);
reader.removeItem(true, 1);
reader.removeItem(false, 1); // supersedes earlier removal
assert.equal(reader.canRestoreItem(true), false);
assert.equal(reader.canRestoreItem(false), true);
reader.annotations = Array(400).fill(note2);
assert.equal(reader.canRestoreItem(false), false); // worker cap
assert.equal(reader.originalAnnotations, originalNotes);
assert.equal(reader.originalEdits, originalEdits);

let clearedRecovery = 0;
reader.takeReaderReply = () => ({pages: []});
reader.clearRecoverySnapshot = matchingOnly => { assert.equal(matchingOnly, true); clearedRecovery++; };
reader.onPdfReaderReady('export', {}, 'worker failed');
assert.notEqual(reader.lastRemovedItem, null);
reader.controller.saveWorkbench = () => 'save failed';
reader.onPdfReaderReady('export', {}, '');
assert.notEqual(reader.lastRemovedItem, null);
reader.controller.saveWorkbench = () => '';
reader.onPdfReaderReady('export', {}, '');
assert.equal(clearedRecovery, 1);
assert.equal(reader.lastRemovedItem, null);
assert.equal(reader.dirty, false);
reader.removeItem(false, 0);
assert.notEqual(reader.lastRemovedItem, null);
reader.resetDocument();
assert.equal(reader.lastRemovedItem, null);
assert.equal(reader.annotationsCurrentOnly, false);
assert.equal(reader.bookmarksCurrentOnly, false);
assert.equal(reader.annotations.length, 0);
assert.equal(reader.bookmarks.length, 0);
