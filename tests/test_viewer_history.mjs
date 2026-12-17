import assert from 'node:assert/strict';
import fs from 'node:fs';
import {test} from 'node:test';

const source = fs.readFileSync(new URL('../desktop/qml/ViewerHistory.js', import.meta.url), 'utf8');
const {empty, limit, top, record, move, forget, resume, readOptions} = new Function(
    source.replace(/^\.pragma library\s*/, '') +
    'return {empty, limit, top, record, move, forget, resume, readOptions};')();

function place(i, key = '/A/同名.md') {
    return {key, identity: 'view1', part: i, outlineOffset: -1, location: {page: 0, y: 35}};
}

test('reading trail: cap, duplicate, reverse, forward and branch', () => {
    let trail = empty();
    for (let i = 0; i < 80; ++i) trail = record(trail, place(i), place(i + 1));
    assert.equal(trail.back.length, 48);
    assert.equal(trail.back[0].part, 80 - limit);
    assert.equal(top(trail, -1).part, 79);
    assert.equal(top(trail, 0), undefined);
    assert.equal(move(trail, 1, place(80)), trail);
    const before = trail;
    trail = move(trail, -1, place(80));
    assert.equal(top(trail, 1).part, 80);
    assert.equal(record(trail, place(79), place(79)), trail);
    assert.deepEqual(move(trail, 1, place(79)), before);
    const selected = {...place(79), location: {page: 0, y: 35, begin: 4, end: 6}};
    trail = record(trail, place(79), selected);
    assert.equal(top(trail, -1).part, 79);
    assert.equal(top(trail, 1), undefined);
});

test('reading trail: failed visit only discards bad entry, closed files disappear on both sides', () => {
    const a = place(0), b = place(0, '/B/同名.md');
    const trail = {back: [a, b, a], forward: [b, a]};
    assert.deepEqual(move(trail, -1, null), {back: [a, b], forward: [b, a]});
    assert.deepEqual(forget(trail, a.key), {back: [b], forward: [b]});
    const closed = forget(trail, b.key);
    assert.deepEqual(closed, {back: [a], forward: [a]});
    assert.deepEqual(resume(closed, a), empty());
    assert.equal(trail.back.length, 3);
});

test('reading trail: only a stream hit replays its byte cursor, never mutates the saved slice', () => {
    const params = {mode: 'text', revision: 'r1', offset: 65536, encoding: 'auto'};
    const entry = {params, query: '词', streamByteMatch: 131071};
    assert.deepEqual(readOptions(entry), {...params, offset: 131071, query: '词', direction: 1});
    assert.equal(params.offset, 65536);
    assert.equal(readOptions({...entry, streamByteMatch: -1}), params);
    assert.equal(readOptions({params: null}), null);
});
