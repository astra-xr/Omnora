import assert from 'node:assert/strict';
import fs from 'node:fs';

const code = fs.readFileSync(new URL('../desktop/qml/ViewerMarks.js', import.meta.url), 'utf8');
const marks = new Function(code.replace(/^\.pragma library\s*/, '') +
    'return {limit, labelLimit, label, describe, display};')();

assert.equal(marks.limit, 48);
assert.equal(marks.labelLimit, 64);
assert.equal(marks.label('\t \u202e', '当前位置'), '当前位置');
assert.equal(marks.label('A'.repeat(63) + '😀', '位置'), 'A'.repeat(63));
assert.equal(marks.label('<img src="file:///else">', '位置'), '<img src="file:///else">');
assert.equal(marks.describe(0, 'semantic', {block:3}), '第 1 节 · 第 4 段');
assert.equal(marks.describe(1, 'text', {page:3}), '第 2 节 · 第 4 屏');
assert.equal(marks.describe(2, 'table', {}, 0, 'B3'), '表 3 · B3');
assert.equal(marks.describe(0, 'hex', {}, 2048), '十六进制 · 字节 2048');

const a = {key: '/first/deep/private/same.md'}, b = {key: '/second/deep/private/same.md'};
const record = {id:1, fileKey:a.key, title:'Example', basename:'same.md', where:'第 1 节 · 第 2 屏',
                identity:'v', params:null, location:{page:1,y:30}, stale:true};
const opened = marks.display([record, {...record,id:2,fileKey:b.key}], [a,b]);
assert.equal(opened[0].subtitle, '文件 1 · same.md · 第 1 节 · 第 2 屏');
assert.equal(opened[1].subtitle, '文件 2 · same.md · 第 1 节 · 第 2 屏');
const closed = marks.display([record], [b])[0];
assert.equal(closed.open, false);
assert.equal(closed.stale, true);
assert.equal(closed.subtitle, '文件已关闭 · same.md · 第 1 节 · 第 2 屏');
assert.ok(!JSON.stringify(opened).includes('private'));
assert.deepEqual(Object.keys(closed).sort(), ['id','open','stale','subtitle','title']);
console.log('Viewer marks: limits, Unicode labels, semantic positions and path-free rows verified.');
