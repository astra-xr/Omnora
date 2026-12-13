import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const start = qml.indexOf('    function fittedPageWidth(');
const end = qml.indexOf('    function goToPage(', start);
assert.ok(start >= 0 && end > start);

const layout = [];
const keyActions = [];
const Qt = { NoModifier: 0, ShiftModifier: 0x02000000,
    Key_Home: 0x01000010, Key_End: 0x01000011, Key_PageUp: 0x01000016, Key_PageDown: 0x01000017,
    Key_Left: 0x01000012 };
const reader = {
    Qt, ListView: { Beginning: 0 }, sizes: Array(7), currentPage: 3,
    pageZoomIndex: 0, fitPageZoomIndex: 7, shownDocument: true, resetting: false,
    jumpEnabled: true, pinnedPage: 2, referenceZoom: 1.5, jumpPast: [1],
    pageFetch: { restart() { layout.push(['fetch', reader.resetting]); } },
    pages: {
        contentX: 18,
        cancelFlick() { layout.push(['cancel', reader.resetting]); },
        forceLayout() { layout.push(['layout', reader.resetting]); },
        positionViewAtIndex(page) { layout.push(['position', page, reader.resetting]); },
    },
    validPage(page) { return Number.isInteger(page) && page >= 0 && page < reader.sizes.length; },
    jumpToPage(page) { keyActions.push(['jump', page]); reader.currentPage = page; },
    goToPage(page) { keyActions.push(['step', page]); reader.currentPage = page; },
};
runInNewContext(qml.slice(start, end), reader);

const fit = (width, height, viewWidth, viewHeight) => {
    const aspect = width / height;
    const fittedWidth = reader.fittedPageWidth(aspect, viewWidth, viewHeight);
    return [fittedWidth, fittedWidth / aspect];
};
assert.deepEqual(fit(620, 1240, 420, 580), [277, 554]); // tall page, height is limiting
assert.deepEqual(fit(1200, 300, 420, 580), [402, 100.5]); // wide page, width is limiting
assert.deepEqual(fit(550, 550, 420, 350), [324, 324]);
assert.equal(reader.fittedPageWidth(NaN, 420, 580), 0);
assert.equal(reader.fittedPageWidth(-1, 420, 580), 0);

reader.setPageZoom(7);
assert.equal(reader.pageZoomIndex, 7);
assert.equal(reader.currentPage, 3);
assert.equal(reader.pages.contentX, 0);
assert.equal(reader.pinnedPage, 2);
assert.equal(reader.referenceZoom, 1.5);
assert.deepEqual(reader.jumpPast, [1]);
assert.deepEqual(layout, [['cancel', true], ['layout', true], ['position', 3, true], ['fetch', false]]);
reader.setPageZoom(7);
reader.setPageZoom(8);
reader.setPageZoom(1.5);
assert.equal(layout.length, 4);
reader.setPageZoom(0);
assert.equal(reader.pageZoomIndex, 0);
assert.equal(reader.currentPage, 3);

const press = (key, modifiers = Qt.NoModifier, ownsFocus = true) => reader.handleReadingKey(key, modifiers, ownsFocus);
assert.equal(press(Qt.Key_Home, Qt.NoModifier, false), false);
assert.equal(press(Qt.Key_End, Qt.ShiftModifier), false);
assert.equal(press(Qt.Key_Left), false);
reader.jumpEnabled = false;
assert.equal(press(Qt.Key_End), false);
reader.jumpEnabled = true;
assert.equal(press(Qt.Key_End), true);
assert.equal(press(Qt.Key_PageDown), true); // clamp to last page
assert.equal(press(Qt.Key_PageUp), true);
assert.equal(press(Qt.Key_Home), true);
assert.equal(press(Qt.Key_PageUp), true); // clamp to first page
assert.equal(press(Qt.Key_PageDown), true);
assert.deepEqual(keyActions, [['jump', 6], ['step', 6], ['step', 5], ['jump', 0], ['step', 0], ['step', 1]]);
