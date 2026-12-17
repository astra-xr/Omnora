import assert from 'node:assert/strict';
import fs from 'node:fs';

const source = fs.readFileSync(new URL('../desktop/qml/ViewerSession.js', import.meta.url), 'utf8');
const session = new Function(source.replace(/^\.pragma library\s*/, '') +
    'return {capacity, key, add, labels, basename, nextIndex, viewParams};')();

const {capacity, key, add, labels, basename, nextIndex, viewParams} = session;

assert.equal(key('/a/./b.txt', false), '/a/b.txt');
assert.equal(key('/a/../b.txt', false), '/b.txt');
assert.equal(key('/A.txt', false), '/A.txt');
assert.equal(key('relative.txt', false), '');
assert.equal(key('//host/a.txt', false), '');
assert.equal(key('/bad\n.txt', false), '');
assert.equal(key('/home/a\\b.txt', false), '/home/a\\b.txt');
assert.equal(basename('/home/a\\b.txt', false), 'a\\b.txt');
assert.equal(basename('C:\\home\\b.txt', true), 'b.txt');
assert.equal(key('c:\\Mixed\\b.txt', true), 'C:/Mixed/b.txt');
assert.equal(key('C:/Mixed/b.txt', true), 'C:/Mixed/b.txt');
assert.notEqual(key('C:/Mixed/B.txt', true), key('C:/Mixed/b.txt', true));
for (const path of ['C:relative.txt', '\\\\host\\a.txt', 'file:///a.md', '\\\\?\\C:\\a.md', '\\\\.\\NUL'])
    assert.equal(key(path, true), '');

const initial = add([], ['/study/A.md', '/work/A.md'], false).files;
initial[0].state = {part: 1};
const more = add(initial, ['/work/A.md', '/study/../study/A.md', 4, '/new/A.md'], false);
assert.equal(more.added, 1);
assert.deepEqual(more.files.map(f => f.path), ['/study/A.md', '/work/A.md', '/new/A.md']);
assert.equal(more.files[0].state.part, 1);
assert.equal(initial.length, 2);
assert.ok(more.invalid);
assert.deepEqual(labels(more.files, false), ['1. /study/A.md', '2. /work/A.md', '3. /new/A.md']);
const large = add(initial, Array.from({length: 80}, (_, i) => `/${i}.txt`), false);
assert.equal(capacity, large.files.length);
assert.ok(large.capped);
assert.deepEqual([nextIndex(-1, 3, 1), nextIndex(-1, 3, -1), nextIndex(2, 3, 1),
                   nextIndex(0, 3, -1), nextIndex(0, 0, 1)], [0, 2, 0, 2, -1]);

assert.equal(viewParams({}, 'auto'), null);
assert.deepEqual(viewParams({}, 'big5'), {mode: 'auto', encoding: 'big5', offset: 0, revision: ''});
assert.deepEqual(viewParams({stream:{mode:'text', revision:'sha', offset:65536, hit:4}}, 'utf-8'),
                 {mode:'text', encoding:'utf-8', revision:'sha', offset:65536});
assert.deepEqual(viewParams({stream:{mode:'hex', revision:'sha', offset:2048}}, 'utf-8'),
                 {mode:'hex', encoding:'auto', revision:'sha', offset:2048});
console.log('Viewer session: cap, ordered append, exact path identity, labels and saved view parameters verified.');
