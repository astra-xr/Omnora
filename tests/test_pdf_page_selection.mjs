import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const selection = {};
const source = readFileSync(new URL('../desktop/qml/PdfPageSelection.js', import.meta.url), 'utf8');
runInNewContext(source.replace(/^\.pragma library\r?\n/, ''), selection);
const {parse, format} = selection;
const parsed = parse(' 9、3－5， 1,5, 4 – 6 ', 25);
assert.equal(parsed.error, '');
assert.deepEqual(Array.from(parsed.pages), [0, 2, 3, 4, 5, 8]);
assert.equal(format(parsed.pages), '1,3-6,9');
for (const text of ['', '  ', '2-1', '0,3', '26', '1.4', '1,,2', '1+2', '1-2-3', '8e9']) {
    const failed = parse(text, 25);
    assert.ok(failed.error && !failed.pages.length, text);
}
assert.equal(parse('1-250', 251).pages.length, 250);
assert.ok(parse('1-251', 251).error);
assert.ok(parse('1-249,251,253', 253).error);
assert.ok(parse('1,5', 25, 1).error);
assert.equal(format([2, 0, 2]), '1,3');
assert.equal(format([-1, 2]), '');
console.log('PASS PDF page selectors: Chinese punctuation, dedup, limits, malformed ranges and round trip');
