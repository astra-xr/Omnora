import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const navigation = readFileSync(new URL('../desktop/qml/PdfReaderNavigation.js', import.meta.url), 'utf8');
const ReaderNavigation = {};
runInNewContext(navigation.replace(/^\.pragma library\r?\n/, ''), ReaderNavigation);
function block(first, next) {
    const start = qml.indexOf('    function ' + first + '(');
    const end = qml.indexOf('    function ' + next + '(', start);
    assert.ok(start >= 0 && end > start);
    return qml.slice(start, end);
}

// Run the reader's own JS, including the real reset, goToPage and moveHit.
const positions = [];
const reader = {
    ReaderNavigation,
    clearReferenceImages() {}, jumpEnabled: true, searchTerm: {}, modeSelector: {}, sideMode: {}, zoom: {},
    ListView: { Beginning: 0 }, pageFetch: { restart() {} },
    pages: { positionViewAtIndex: index => positions.push(index) },
    Qt: { callLater() {} },
};
reader.pane = reader;
runInNewContext(block('resetDocument', 'openDocument') + block('validPage', 'updatePage')
    + block('moveHit', 'searchDocument'), reader);
function check(page, past, future) {
    assert.equal(reader.currentPage, page);
    assert.deepEqual(Array.from(reader.jumpPast), past);
    assert.deepEqual(Array.from(reader.jumpFuture), future);
}
reader.resetDocument();
reader.jumpToPage(2);
check(0, [], []);
reader.sizes = Array(120);
reader.goToPage(3); // initial position is not a jump
reader.matches = [{ page: 11 }, { page: 11 }, { page: 56 }];
reader.moveHit(0);
reader.moveHit(1);
check(11, [3], []);
reader.moveHit(2);
reader.visitJump(true);
check(11, [3], [56]);
const before = positions.length;
for (const invalid of [-1, 120, 0.5, NaN, undefined, null, '4'])
    reader.jumpToPage(invalid);
reader.jumpEnabled = false;
reader.visitJump(false);
reader.visitJump(true);
assert.equal(positions.length, before);
reader.jumpEnabled = true;
reader.jumpToPage(11); // same-page hit keeps the forward branch
check(11, [3], [56]);
reader.goToPage(12); // ordinary next page
reader.goToPage(12); // zoom
check(12, [3], [56]);
reader.visitJump(false);
check(56, [3, 12], []);
reader.visitJump(true);
reader.jumpToPage(0); // deliberate new jump discards the forward branch
check(0, [3, 12], []);

reader.currentPage = 12; // scroll back onto the newest entry
assert.equal(reader.jumpIndex(reader.jumpPast), 0);
reader.visitJump(true);
check(3, [], [12]);
reader.visitJump(false);
reader.currentPage = 3;
assert.equal(reader.jumpIndex(reader.jumpPast), -1);
reader.visitJump(true);
reader.jumpToPage(2);
check(2, [3], []); // do not duplicate a consecutive origin
reader.jumpFuture = [0, 120, -1, 2];
reader.visitJump(false);
check(0, [3, 2], []);

reader.resetDocument();
check(0, [], []);
reader.sizes = Array(120);
for (let i = 1; i <= 80; ++i)
    reader.jumpToPage(i);
check(80, Array.from({ length: 50 }, (_, i) => 30 + i), []);
for (let i = 0; i < 51; ++i)
    reader.visitJump(true);
check(30, [], Array.from({ length: 50 }, (_, i) => 80 - i));
reader.visitJump(false);
check(31, [30], Array.from({ length: 49 }, (_, i) => 80 - i));
reader.resetDocument();
check(0, [], []);
assert.equal(reader.jumpIndex(reader.jumpFuture), -1);

// Pure helpers treat old state as read-only and preserve same-page history.
const past = Object.freeze([0, 1]);
const future = Object.freeze([9]);
const same = ReaderNavigation.recordJump(past, future, 2, 2, 10);
assert.equal(same.past, past);
assert.equal(same.future, future);
assert.equal(ReaderNavigation.recordJump(past, future, 2, -1, 10), null);
const newJump = ReaderNavigation.recordJump(past, future, 2, 4, 10);
assert.deepEqual(Array.from(newJump.past), [0, 1, 2]);
assert.deepEqual(past, [0, 1]);
assert.deepEqual(future, [9]);
