import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

const navigation = readFileSync(new URL('../desktop/qml/PdfReaderNavigation.js', import.meta.url), 'utf8');
const reader = {};
runInNewContext(navigation.replace(/^\.pragma library\r?\n/, ''), reader);
const labels = ['i', 'ii', '1', '2', '1', '2', '附录😀-Z', '附录😀-AA'];
const packet = {signature: 'edition', page_count: 8, labels};
const validate = override => reader.checkedLabels({...packet, ...override}, 'edition', 8);
const hits = (text, physical = false) => Array.from(reader.pageCandidates(labels, 8, text, physical));

assert.deepEqual(Array.from(validate({})), labels);
assert.deepEqual(Array.from(validate({labels: []})), []);
for (const bad of [{signature: 'other'}, {page_count: 7}, {labels: '12345678'}, {labels: null},
    {labels: labels.slice(1)}, ...[null, 42, 'a\u202E', 'b\n', 'x'.repeat(513)].map(value =>
        ({labels: [...labels.slice(1), value]}))])
    assert.equal(validate(bad), null);
assert.deepEqual(hits('ii'), [1]);
assert.deepEqual(hits('II'), []);
assert.deepEqual(hits(' 1 '), [2, 4]);
assert.deepEqual(hits('2'), [3, 5]);
assert.deepEqual(hits('附录😀-AA'), [7]);
assert.deepEqual(hits('8'), []); // do not fall back to physical order in catalog mode
assert.deepEqual(hits('1', true), [0]);
assert.deepEqual(hits('008', true), [7]);
for (const invalid of ['0', '9', '1.0', '1e0', 'ii', '-1', '', '0x2'])
    assert.deepEqual(hits(invalid, true), []);
const repeated = Array(1500).fill('附录');
const all = reader.pageCandidates(repeated, 1500, '附录', false);
assert.equal(all.length, 1500);
assert.equal(all[1499], 1499);
