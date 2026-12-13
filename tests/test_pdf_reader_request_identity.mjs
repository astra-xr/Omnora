import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const from = qml.indexOf('    function request(operation, params)');
const to = qml.indexOf('    function resetDocument()', from);
assert.ok(from >= 0 && to > from);
assert.match(qml.slice(to), /function resetDocument\(\) \{\s+resetting = true\s+pendingRequest = null/);
const sent = [];
const reader = {
    visible: true,
    pendingRequest: null,
    readerRequestSequence: 0,
    sourcePath: 'first.pdf',
    signature: 'first-signature',
    controller: { inspecting: false, previewPdfReader: request => sent.push(request) },
};
runInNewContext(qml.slice(from, to), reader);

const batch = [2, 3];
reader.request('pages', {pages: batch});
batch[0] = 8;
const obsolete = sent[0].requestId;
reader.request('search', {query: 'later'});
assert.equal(sent.length, 1);
assert.equal(reader.takeReaderReply('search', obsolete), null);
assert.deepEqual(Array.from(reader.pendingRequest.pages), [2, 3]);

// Close/reset, then reopen. A stale failure and an otherwise identical
// action with the previous request ID must not complete the new request.
reader.pendingRequest = null;
reader.sourcePath = 'second.pdf';
reader.signature = 'second-signature';
reader.request('pages', {pages: [5]});
const current = sent[1].requestId;
assert.notEqual(current, obsolete);
assert.equal(sent[1].path, 'second.pdf');
assert.equal(sent[1].signature, 'second-signature');
assert.equal(reader.takeReaderReply('pages', obsolete), null);
assert.equal(reader.pendingRequest.id, current);
assert.deepEqual(Array.from(reader.takeReaderReply('pages', current).pages), [5]);
assert.equal(reader.takeReaderReply('pages', current), null);

reader.request('search', {query: 'find'});
const search = sent[2].requestId;
reader.visible = false;
assert.equal(reader.takeReaderReply('search', search), null);
reader.visible = true;
assert.equal(reader.takeReaderReply('search', search).operation, 'search');
assert.equal(reader.pendingRequest, null);
