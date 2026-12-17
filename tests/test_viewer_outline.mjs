import assert from 'node:assert/strict';
import fs from 'node:fs';

const code = fs.readFileSync(new URL('../desktop/qml/ViewerTools.js', import.meta.url), 'utf8');
const {outline, indexOutline, filterOutline} = new Function(code.replace(/^\.pragma library\s*/, '') +
    'return {outline, indexOutline, filterOutline}')();

const raw = outline([
    {title:'第一章', text:'🙂\r\n例子\n来源\n小节', outline:[
        {title:'核心', offset:0, level:1},
        {title:'例子 ＴＣＰ・连接', offset:3, level:2},
        {title:'<b>来源</b> [.*]', offset:6, level:4},
        {title:'例子 Tcp・连接', offset:9, level:1},
        {title:'无效', offset:12, level:1}]},
    {title:'第二章', text:'新节', outline:[{title:'例子 TCP・连接', offset:0, level:3}]},
    {title:'第３章', rows:[['只有正文有的词']]}
]);
raw.forEach(Object.freeze);
const all = indexOutline(Object.freeze(raw));
assert.equal(all.length, 8);
assert.equal(filterOutline(all, ' \t　'), all);
const hits = filterOutline(all, '　连接   tＣp　例子 ');
assert.deepEqual(hits.map(r => [r.number,r.part,r.offset,r.path]), [
    [3,0,3,'第一章 › 核心'], [5,0,9,'第一章'], [7,1,0,'第二章']]);
assert.equal(hits[0].title, '例子 ＴＣＰ・连接');
assert.deepEqual(filterOutline(all,'[.*] <b>').map(r => r.path), ['第一章 › 核心 › 例子 ＴＣＰ・连接']);
assert.deepEqual(filterOutline(all,'3章').map(r => [r.part,r.offset]), [[2,-1]]);
assert.deepEqual(filterOutline(all,'核心 tcp'), []); // not across ancestors or other headings
assert.deepEqual(filterOutline(all,'无效'), []);
assert.deepEqual(filterOutline(all,'只有正文有的词'), []);
assert.deepEqual(filterOutline(indexOutline([]),'a'), []);
console.log('Viewer outline: normalized literal AND, hierarchy, UTF-16 offsets and original order verified.');
