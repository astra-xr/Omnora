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
    controller: { inspecting: false, copyText(text) { clipboard.push(text); return ""; } },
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

// Exercise the production QML methods, including the failure returned by a
// clipboard provider. Do not read or change the host clipboard in this unit test.
const quote = qml.indexOf('    function copyPageQuote(');
const next = qml.indexOf('    function snapshotDraft(', quote);
assert.ok(quote >= 0 && next > quote);
runInNewContext(qml.slice(quote, next), reader);
Object.assign(reader, {
    shownPageText: true, pageText: '完整内容', pageTextView: {selectedText: ''},
    sourcePath: 'D:\\secret\\阅读 样本.pdf', textPage: 13, textTruncated: false,
    currentMatch: {snippet: '上下文', page: 3}, jumpEnabled: true, validPage: page => page === 3,
});
reader.copyPageQuote();
assert.equal(clipboard.at(-1), '完整内容\n\n来源：阅读 样本.pdf，第 14 页');
reader.pageTextView.selectedText = '内容';
reader.copyPageQuote();
assert.equal(clipboard.at(-1), '内容\n\n来源：阅读 样本.pdf，第 14 页');
reader.copyMatchSnippet();
assert.equal(clipboard.at(-1), '上下文\n\n第 4 页');
const issue = '剪贴板写入未确认';
reader.controller.copyText = () => issue;
for (const action of ['copyPageQuote', 'copyMatchSnippet', 'copyMatchPageRanges']) {
    reader.message = '已复制';
    reader[action]();
    assert.equal(reader.message, issue);
}
console.log('PASS PDF quote, selected text and context; no stale success after clipboard write failure');
