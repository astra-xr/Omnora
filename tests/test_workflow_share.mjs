import assert from 'node:assert/strict';
import fs from 'node:fs';

const qml = fs.readFileSync(new URL('../desktop/qml/FlowEditor.qml', import.meta.url), 'utf8');
const portableSource = qml.slice(qml.indexOf('    function portableCopy('), qml.indexOf('    function previewPortableCopy('));
const portableCopy = new Function(`${portableSource}\nreturn portableCopy;`)();
const graph = {version: 1, nodes: [{id: 'hash', kind: 'tool', from: ['input'], tool: 'file.hash',
    mode: 'each', params: {win: 'put C:\\Users\\alex\\sensitive here', posix: '/tmp/secret',
        share: '\\\\host\\share', fileUri: 'file:///tmp/file', control: 'secret\0x',
        safe: 'sha256', quality: 42}}]};
const copy = portableCopy(graph);
assert.equal(copy.removed.length, 5);
const document = JSON.parse(copy.json);
assert.equal(document.portable_workflow, 1);
assert.deepEqual(document.workflow.nodes[0].params, {safe: 'sha256', quality: 42});
assert.doesNotMatch(copy.json, /sensitive|secret|host|tmp|Users/);
assert.equal(graph.nodes[0].params.posix, '/tmp/secret');
assert.equal(portableCopy({version: 1, nodes: [{conditions: [{value: '/tmp/*'}]}]}), null);
assert.equal(portableCopy({version: 1, nodes: [{label: 'local: /tmp/*'}]}), null);

const loadSource = qml.slice(qml.indexOf('    function load('), qml.indexOf('    function nodeLabel('));
const checkImport = new Function('payload', `
let nodes = [], chosenId = "", notice = "", files = ["/private/local"], outputDirectory = "/private/dest";
const tools = [{id:"file.hash"}], arrange = nodes => ({input: true, [nodes[0].id]: true});
${loadSource}
const ok = load(payload);
return {ok, files, outputDirectory, notice, nodes};
`);
const imported = checkImport(copy.json);
assert.equal(imported.ok, true);
assert.deepEqual(imported.files, []);
assert.equal(imported.outputDirectory, "");
assert.match(imported.notice, /重新选择/);
assert.deepEqual(checkImport(JSON.stringify(document.workflow)).files, ['/private/local']);
console.log('PASS workflow share/import QML callback assertions');
