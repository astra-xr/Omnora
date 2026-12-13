import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const navigation = readFileSync(new URL('../desktop/qml/PdfReaderNavigation.js', import.meta.url), 'utf8');
const ReaderNavigation = {};
runInNewContext(navigation.replace(/^\.pragma library\r?\n/, ''), ReaderNavigation);
const start = qml.indexOf('    function rememberReadingPosition(');
const end = qml.indexOf('    function beginDocument(', start);
assert.ok(start >= 0 && end > start);
const reader = {
    sourcePath: '', signature: '', currentPage: 0, sizes: Array(30),
    readingPositions: [], ReaderNavigation
};
runInNewContext(qml.slice(start, end), reader);
function use(path, signature, page) {
    reader.sourcePath = path;
    reader.signature = signature;
    reader.currentPage = page;
}
reader.rememberReadingPosition();
assert.equal(reader.readingPositions.length, 0);
for (let i = 0; i < 25; i++) {
    use('/pdf/' + i, 'revision 1', i);
    reader.rememberReadingPosition();
}
assert.equal(reader.readingPositions.length, 20);
use('/pdf/4', 'revision 1', 0);
assert.equal(reader.readingStartPage(-1), 0);
use('/pdf/5', 'revision 1', 7);
assert.equal(reader.readingStartPage(-1), 5);
assert.equal(reader.readingStartPage(0), 0);
assert.equal(reader.readingStartPage(99), 29);
reader.rememberReadingPosition();
use('/pdf/25', 'revision 1', 1);
reader.rememberReadingPosition();
assert.equal(reader.readingPositions.length, 20);
use('/pdf/5', 'revision 1', 0);
assert.equal(reader.readingStartPage(-1), 7);
use('/PDF/5', 'revision 1', 0);
assert.equal(reader.readingStartPage(-1), 0); // use the verified source path exactly
use('/pdf/5', 'revision 2', 0);
assert.equal(reader.readingStartPage(-1), 0);
assert.equal(reader.readingPositions.some(entry => entry.path === '/pdf/5'), false);
const existing = Object.freeze([{ path: '/invalid-too-short', signature: 'v1', page: 4 }]);
const short = ReaderNavigation.startPosition(existing, '/invalid-too-short', 'v1', -1, 2);
assert.equal(short.positions, existing);
assert.equal(short.page, 0);
assert.equal(ReaderNavigation.rememberPosition(existing, '/invalid-too-short', 'v1', 5, 2), existing);
console.log('PASS PDF session resume: LRU cap, key isolation, explicit precedence and stale revision invalidation');
