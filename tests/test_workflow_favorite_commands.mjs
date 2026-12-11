// Run with: node tests/test_workflow_favorite_commands.mjs
// The pure search script and QML navigation callback run against in-memory data.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = name => fs.readFileSync(new URL('../desktop/qml/' + name, import.meta.url), 'utf8');
const js = source('ToolSearch.js').replace(/^\.pragma library/, '');
const scan = 'C:/Users/example/scan.json';
const twins = 'C:/archive/scan.json';
const second = '/moved/other.json';
const libraries = [
    {id: 'a', name: '学习', savedWorkflows: [scan, scan, twins], workflowLabels: {[scan]: 'ＯＣＲ 归档'}},
    {id: 'b', name: '工作', savedWorkflows: [scan, second]},
];
const ctx = vm.createContext({libraries});
vm.runInContext(js + '\nthis.commands = workflowFavoriteCommands(libraries)', ctx);
const asHost = value => JSON.parse(JSON.stringify(value));
const search = query => asHost(vm.runInContext('rank(commands, ' + JSON.stringify(query) + ')', ctx));
assert.equal(ctx.commands.length, 4);
assert.equal(new Set(Array.from(ctx.commands, command => command.id)).size, 4);
assert.deepEqual(search(' ocr  归档 ').map(e => e.path), [scan]);
assert.deepEqual(search('SCAN.JSON').map(e => [e.libraryId, e.path]), [['a', twins], ['b', scan], ['a', scan]]);
assert.equal(search('ocr scan')[0].category, '工作流收藏 · 学习 · scan.json');
assert.equal(search('other.json')[0].label, 'other.json');
assert.equal(search('C:/Users/example').length, 0, 'full paths must not be search keywords');
assert.equal(search('学习').length, 0, 'only aliases and filenames are searchable');
assert.equal(vm.runInContext('workflowFavoriteCommands(undefined).length', ctx), 0);
assert.equal(vm.runInContext(`rank(
    [{id:'pdf.merge', kind:'tool', label:'合并 PDF', category:'PDF'}].concat(commands),
    'pdf.merge')[0].id`, ctx), 'pdf.merge');

const qml = source('LibraryWorkbench.qml');
const handler = qml.match(/^    (function showFavoriteCommand\([^\n]*\) \{[\s\S]*?^    \})/m)[1];
const positioned = [], pending = [];
const lib = {
    libraries, message: '', selectedId: '',
    show(...args) { assert.deepEqual(args, ['', '', '']); lib.message = ''; },
    get savedWorkflows() { return libraries.find(row => row.id === lib.selectedId)?.savedWorkflows || []; },
    favoriteList: {open() { this.visible = true; }, visible: false, highlightedPath: ''},
    Qt: {callLater(fn) { pending.push(fn); }},
    workflowList: {positionViewAtIndex(...args) { positioned.push(args); }},
    ListView: {Contain: 'contain'},
};
vm.createContext(lib);
vm.runInContext(handler, lib);
assert.equal(lib.showFavoriteCommand('b', second), true);
assert.equal(lib.selectedId, 'b');
assert.equal(lib.favoriteList.highlightedPath, second);
assert.equal(lib.favoriteList.visible, true);
pending.shift()();
assert.deepEqual(positioned, [[1, 'contain']]);
assert.equal(lib.showFavoriteCommand('a', second), false);
assert.equal(lib.selectedId, 'a');
assert.equal(lib.favoriteList.highlightedPath, '');
assert.match(lib.message, /已不存在/);
pending.shift()();
assert.equal(positioned.length, 1);
assert.equal(lib.showFavoriteCommand('deleted', scan), false);
assert.match(lib.message, /资料库已不存在/);
assert.equal(pending.length, 0);
console.log('PASS: workflow favorites palette matching and guarded QML navigation');
