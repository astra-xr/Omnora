import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const begin = qml.indexOf('    function formatPageRanges(');
const end = qml.indexOf('    function markSearchHit(', begin);
assert.ok(begin >= 0 && end > begin);

const selection = {};
const selectionModule = readFileSync(new URL('../desktop/qml/PdfPageSelection.js', import.meta.url), 'utf8').replace(/^\.pragma library\r?\n/, '');
runInNewContext(selectionModule, selection);
const submitted = [];
const clipboard = [];
const reader = {
    PageSelection: selection,
    matchedSearchPages: [0, 2, 3, 4, 8], matchedPageRanges: '1,3-5,9',
    searchIsCurrent: true, canCollectMatchPages: true, searchLimited: true,
    controller: { inspecting: false, copyText: text => clipboard.push(text) },
    matchExportDialog: { open() {} }, busy: false, signature: 'revision1',
    outputDirectory: 'test destination', request(action, data) { submitted.push([action, Array.from(data.pages)]); }
};
runInNewContext(qml.slice(begin, end), reader);
assert.equal(reader.formatPageRanges([]), '');
assert.equal(reader.formatPageRanges([0, 2, 3, 4, 8]), '1,3-5,9');
reader.copyMatchPageRanges();
assert.deepEqual(clipboard, ['1,3-5,9']);
assert.match(reader.message, /截断/);
reader.reviewMatchPageExport();
assert.equal(reader.matchExportLimited, true);
assert.equal(submitted.length, 0);
reader.searchIsCurrent = false;
reader.exportMatchedPages();
assert.equal(submitted.length, 0);
reader.searchIsCurrent = true;
reader.signature = 'new revision';
reader.exportMatchedPages();
assert.equal(submitted.length, 0);
reader.signature = 'revision1';
reader.matchedSearchPages = [1, 2, 3, 4, 8];
reader.exportMatchedPages();
assert.equal(submitted.length, 0);
reader.matchedSearchPages = [0, 2, 3, 4, 8];
reader.exportMatchedPages();
assert.deepEqual(submitted, [['export-match-pages', [0, 2, 3, 4, 8]]]);
console.log('PASS match-pages compact ranges, confirmation and stale search protection');
