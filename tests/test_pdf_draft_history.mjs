import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const block = (first, last) => {
    const start = qml.indexOf('    function ' + first + '(');
    const end = qml.indexOf('    function ' + last + '(', start);
    assert.ok(start >= 0 && end > start);
    return qml.slice(start, end);
};
const orig = Object.freeze({ page: 2, index: 0, text: 'Paper original', kind: 'note' });
const reader = {
    shownDocument: true, jumpEnabled: true, editingLocked: false, dirty: false,
    draftHistoryLimit: 30, draftUndo: [], draftRedo: [],
    annotations: [], bookmarks: [], originalEdits: [],
    savedDraft: { annotations: [], bookmarks: [], originalEdits: [] },
    originalAnnotations: { 2: [orig] }, originalNote: orig,
    originalEdit: { text: 'Paper original' }, originalNoteDialog: { close() {} },
    currentPage: 2, selectedNote: -1, selectedBookmark: -1, lastRemovedItem: null,
    annotationsCurrentOnly: false, bookmarksCurrentOnly: false,
    modes: ['read', 'highlight', 'note'], modeSelector: { currentIndex: 1 },
    inks: ['gold'], colorIds: ['yellow'], markColor: { currentIndex: 0 },
    noteDialog: { editing: false, open() {} }, noteEdit: { text: '' },
    bookmarkName: { text: '' }, bookmarkDialog: { renameIndex: -1, renameRevision: 1 },
    organizerRevision: 1, clearReferenceImages() {}, searchTerm: {}, sideMode: {}, zoom: {},
    searchIsCurrent: true, searchLimited: false, sizes: Array(15), matches: [{ page: 5 }, { page: 5 }],
};
reader.pane = reader;
runInNewContext(block('snapshotDraft', 'formatPageRanges')
    + block('markSearchHit', 'selectReadingNotes')
    + block('resetDocument', 'openDocument'), reader);

reader.mark(2, [20, 20, 70, 70]);
assert.equal(reader.annotations.length, 1);
assert.equal(reader.dirty, true);
assert.equal(reader.undoDraft(), true);
assert.equal(reader.annotations.length, 0);
assert.equal(reader.dirty, false);
assert.equal(reader.redoDraft(), true);
assert.equal(reader.annotations.length, 1);

reader.modeSelector.currentIndex = 2;
reader.mark(2, [80, 80, 200, 200]);
reader.noteEdit.text = 'Draft note';
reader.finishNote();
assert.equal(reader.annotations[1].text, 'Draft note');
reader.noteDialog.editing = true;
reader.pendingNote = reader.annotations[1];
reader.finishNote(); // unchanged text must not consume an undo entry
assert.equal(reader.draftUndo.length, 2);
reader.pendingNote = reader.annotations[1];
reader.noteEdit.text = 'Edited note';
reader.finishNote();
assert.equal(reader.annotations[1].text, 'Edited note');
reader.undoDraft();
assert.equal(reader.annotations[1].text, 'Draft note');
reader.redoDraft();

reader.bookmarkName.text = 'First';
reader.addBookmark();
reader.bookmarkDialog.renameIndex = 0;
reader.bookmarkName.text = 'Renamed';
reader.finishBookmarkEditor();
assert.equal(reader.bookmarks[0].title, 'Renamed');
reader.undoDraft();
assert.equal(reader.bookmarks[0].title, 'First');
reader.redoDraft();
reader.addSearchBookmarks();
assert.deepEqual(Array.from(reader.bookmarks, b => b.page), [2, 5]);
reader.undoDraft();
assert.deepEqual(Array.from(reader.bookmarks, b => b.page), [2]);
reader.redoDraft();

reader.removeItem(true, 0);
assert.equal(reader.lastRemovedItem.item.title, 'Renamed');
reader.restoreLastRemoval(true);
assert.equal(reader.lastRemovedItem, null);
reader.undoDraft(); // undo restoration: exact removal slot becomes usable again
assert.deepEqual(Array.from(reader.bookmarks, b => b.page), [5]);
assert.equal(reader.lastRemovedItem.item.title, 'Renamed');
reader.undoDraft(); // undo original removal: old slot is cleared
assert.deepEqual(Array.from(reader.bookmarks, b => b.page), [2, 5]);
assert.equal(reader.lastRemovedItem, null);

const before = reader.draftUndo.length;
reader.changeOriginal('text'); // unchanged PDF note
assert.equal(reader.draftUndo.length, before);
reader.originalEdit.text = 'Only in the exported copy';
reader.changeOriginal('text');
assert.equal(reader.originalEdits[0].text, 'Only in the exported copy');
assert.equal(reader.originalAnnotations[2][0].text, 'Paper original');
assert.equal(reader.draftRedo.length, 0); // branch invalidated
reader.changeOriginal('remove');
assert.equal(reader.originalEdits[0].operation, 'remove');
reader.undoDraft();
assert.equal(reader.originalEdits[0].operation, 'text');
reader.redoDraft();

reader.editingLocked = true;
assert.equal(reader.undoDraft(), false);
reader.editingLocked = false;
reader.jumpEnabled = false;
assert.equal(reader.undoDraft(), false);
reader.jumpEnabled = true;
reader.saveDraftCheckpoint();
assert.equal(reader.dirty, false);
assert.equal(reader.draftUndo.length, 0);
assert.equal(reader.draftRedo.length, 0);
reader.removeItem(false, 0);
assert.equal(reader.dirty, true);
reader.restoreLastRemoval(false);
assert.equal(reader.dirty, false); // identical saved content, different array instances

reader.installRestoredDraft([], [{page: 2, title: 'Recovered'}], []);
assert.equal(reader.dirty, true);
assert.equal(reader.undoDraft(), false);
assert.equal(reader.lastRemovedItem, null);
for (let i = 0; i < 35; i++) {
    reader.bookmarkName.text = 'Step ' + i;
    reader.addBookmark();
}
assert.equal(reader.draftUndo.length, 30);
reader.resetDocument();
assert.equal(reader.dirty, false);
assert.equal(reader.draftUndo.length, 0);
assert.equal(reader.draftRedo.length, 0);
assert.equal(reader.lastRemovedItem, null);
