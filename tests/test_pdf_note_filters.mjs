import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const block = (a, b) => {
    const start = qml.indexOf(a);
    const end = qml.indexOf(b, start + a.length);
    assert.ok(start >= 0 && end > start);
    return qml.slice(start, end);
};
const reader = {
    organizerRevision: 0, selectedNote: -1, selectedBookmark: -1,
    jumpEnabled: true, dirty: false, currentPage: 2, lastRemovedItem: null,
    clearReferenceImages() {}, searchTerm: {}, modeSelector: {}, sideMode: {}, zoom: {},
    jumpToPage(page) { reader.currentPage = page; },
};
for (const [name, initial] of Object.entries({
    annotations: [], bookmarks: [], outline: [],
    annotationsCurrentOnly: false, bookmarksCurrentOnly: false,
    annotationQuery: '', bookmarkQuery: '',
})) {
    let value = initial;
    const handler = qml.match(new RegExp('on' + name[0].toUpperCase() + name.slice(1) + 'Changed: ([^\r\n]+)'))?.[1];
    assert.equal(handler, 'organizerRevision += 1');
    Object.defineProperty(reader, name, {
        get() { return value; },
        set(next) {
            if (next === value)
                return;
            value = next;
            runInNewContext(handler, reader);
        },
    });
}
for (const name of ['annotationRows', 'bookmarkRows']) {
    const head = 'readonly property var ' + name + ': ';
    const binding = block(head, '    readonly property var ').slice(head.length).trim();
    Object.defineProperty(reader, name, { get: () => runInNewContext(binding, reader) });
}
reader.pane = reader;
runInNewContext(block('    function organizerRows(', '    function originalChange(')
    + block('    function resetDocument(', '    function openDocument('), reader);

const annotations = [
    { page: 0, kind: 'note', text: '卷积 CONVOLUTION' },
    { page: 2, kind: 'underline', text: '' },
    { page: 2, kind: 'note', text: '卷积例题' },
];
const bookmarks = [
    { page: 0, title: 'Exam overview' },
    { page: 2, title: 'EXAM preparation' },
    { page: 2, title: '今日复习' },
];
const originalOutline = { page: 7, title: 'Original chapter', level: 0 };
reader.annotations = annotations;
reader.bookmarks = bookmarks;
reader.outline = [originalOutline];

const indices = list => Array.from(list, row => row.sourceIndex);
reader.annotationQuery = '  CONVOLution ';
assert.deepEqual(indices(reader.annotationRows), [0]);
assert.deepEqual(indices(reader.bookmarkRows), [-1, 0, 1, 2]); // independent fields
assert.equal(reader.organizerCountText(false), '本次批注 1 / 3');
assert.equal(reader.dirty, false);

reader.annotationQuery = '卷积';
const staleRows = reader.annotationRows;
assert.deepEqual(indices(staleRows), [0, 2]);
reader.annotationsCurrentOnly = true;
assert.deepEqual(indices(reader.annotationRows), [2]); // page and query must both match
reader.selectUserRow(false, staleRows[1]);
assert.equal(reader.selectedNote, -1); // no old row action, even when still visible
reader.selectUserRow(false, reader.annotationRows[0]);
assert.equal(reader.selectedNote, 2);
reader.annotationQuery = '下划线';
assert.deepEqual(indices(reader.annotationRows), [1]); // displayed type is searchable
assert.equal(reader.userItemAt(false, reader.selectedNote), null);
reader.removeItem(false, reader.selectedNote);
assert.equal(reader.annotations.length, 3); // hidden selection cannot edit/delete
assert.equal(reader.dirty, false);

reader.bookmarkQuery = 'exam';
assert.deepEqual(indices(reader.bookmarkRows), [-1, 0, 1]);
reader.bookmarksCurrentOnly = true;
assert.deepEqual(indices(reader.bookmarkRows), [-1, 1]);
assert.equal(reader.bookmarkRows[0].item.title, originalOutline.title);
assert.equal(reader.organizerCountText(true), '本次书签 1 / 3');
reader.selectUserRow(true, reader.bookmarkRows[1]);
assert.equal(reader.selectedBookmark, 1);
reader.bookmarkQuery = 'no match';
assert.deepEqual(indices(reader.bookmarkRows), [-1]);
assert.equal(reader.organizerCountText(true), '未匹配本次书签（共 3 条）');
reader.removeItem(true, reader.selectedBookmark);
assert.equal(reader.bookmarks.length, 3);
assert.equal(reader.dirty, false);

reader.resetDocument();
assert.equal(reader.bookmarkQuery, '');
assert.equal(reader.annotationQuery, '');
assert.equal(reader.annotationsCurrentOnly, false);
assert.equal(reader.bookmarksCurrentOnly, false);
