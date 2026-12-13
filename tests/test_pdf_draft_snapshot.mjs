import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const draft = {};
const file = readFileSync(new URL('../desktop/qml/PdfDraftSnapshot.js', import.meta.url), 'utf8');
runInNewContext(file.replace(/^\.pragma library\r?\n/, ''), draft);
const state = {annotations: [{page: 0, kind: 'note', color: 'yellow', rect: [1, 2, 9, 13], text: '复习', extra: 'ignored'}],
    bookmarks: [{page: 1, title: '页码'}], originalEdits: [{page: 0, index: 0, operation: 'remove', text: 'not stored'}],
    search: 'not stored', path: 'not stored'};
const encoded = draft.write('id', 'revision', state, 3);
assert.ok(encoded);
assert.ok(!encoded.includes('not stored') && !encoded.includes('ignored'));
assert.equal(draft.read(encoded, 'wrong id', 'revision', 3), null);
assert.equal(draft.read(encoded, 'id', 'old revision', 3), null);
assert.equal(draft.read(encoded, 'id', 'revision', 1), null);
const decoded = draft.read(encoded, 'id', 'revision', 3);
assert.equal(decoded.annotations[0].ink, '#ffc857');
assert.equal(decoded.originalEdits[0].text, '');
assert.equal(draft.read('{broken', 'id', 'revision', 3), null);
assert.equal(draft.write('id', 'revision', {...state, bookmarks: [{page: -1, title: 'invalid'}]}, 3), '');
assert.equal(draft.write('id', 'revision', {...state, originalEdits: [state.originalEdits[0], state.originalEdits[0]]}, 3), '');
assert.equal(draft.read('x'.repeat(524289), 'id', 'revision', 3), null);
console.log('PASS PDF snapshot schema, scopes and opt-in data minimization');
