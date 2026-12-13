import assert from 'node:assert/strict';
import fs from 'node:fs';

const qml = fs.readFileSync(new URL('../desktop/qml/Main.qml', import.meta.url), 'utf8');
const between = (start, end) => {
    const from = qml.indexOf('    function ' + start + '(');
    const to = qml.indexOf('    function ' + end + '(', from);
    assert.ok(from >= 0 && to > from);
    return qml.slice(from, to);
};
const test = new Function(`
    const actions = [];
    let denial = '';
    let workflowNotice = '', jobPreflightFingerprint = '', jobPreflightResult = null, params = {};
    let selectedReady = true, inputCountValid = true, incompatibleSelection = false;
    let inlineMarkdown = false, workspaceMarkdownDraft = '', workspaceJobId = '';
    let selected = {id: 'image.convert', params: []}, hasStudioPreview = false;
    const inputs = ['/input.png'], output = {text: '/result'}, jobPreflightKey = 'snapshot';
    const presetManager = {visible: true, notice: '', close() { this.visible = false; }};
    const toolsById = { 'image.convert': {id: 'image.convert', params: [{key: 'format', default: 'jpg'}]},
        'image.resize': {id: 'image.resize', params: []}, 'file.rename': {id: 'file.rename', params: []} };
    const tools = preset => preset.steps ? preset.steps.map(step => toolsById[step.tool]) : [toolsById[preset.tool]];
    const presetTools = tools, presetFits = () => true, presetIdentity = () => 'test identity';
    const useSuggestion = () => {};
    const openRenamePreview = (...args) => actions.push(['rename', ...args]);
    const openStudioPreview = () => actions.push(['studio']);
    const showTasks = () => actions.push(['tasks']);
    const backend = {
        inputSuffixes: () => ['png'],
        jobPreflight(ids, paths, destination) {
            actions.push(['inspect', ids, paths, destination]);
            return denial ? {error: denial} : {};
        },
        submit(...args) { actions.push(['submit', ...args]); return 'job-identity'; },
        submitPreset(...args) { actions.push(['preset', ...args]); return true; }
    };
    ${between('inspectSubmission', 'jobPreflightText')}
    ${between('submitSelected', 'actionLabel')}
    ${between('presetFailure', 'chooseTool')}
    return {actions, runPreset, submitSelected, presetManager,
        setDenial(value) { denial = value; },
        select(tool, preview) { selected = tool; hasStudioPreview = preview; },
        setConflict(value) { incompatibleSelection = value; },
        jobId() { return workspaceJobId; },
        current() { return [workflowNotice, jobPreflightResult, jobPreflightFingerprint]; }};
`)();
const custom = {tool: 'image.convert', params: {format: 'png'}};
const linear = {steps: [{tool: 'image.resize'}, {tool: 'image.convert'}]};
test.setDenial('same preflight failure');
test.runPreset(linear);
assert.deepEqual(test.actions.splice(0), [['inspect', ['image.resize', 'image.convert'], ['/input.png'], '/result']]);
assert.equal(test.presetManager.visible, true);
assert.equal(test.presetManager.notice, 'same preflight failure');
test.presetManager.visible = false;
test.runPreset(custom);
assert.equal(test.current()[0], 'same preflight failure');
assert.equal(test.actions.splice(0).length, 1);
test.submitSelected();
assert.deepEqual(test.actions.splice(0), [['inspect', ['image.convert'], ['/input.png'], '/result']]);
assert.deepEqual(test.current().slice(1), [{error: 'same preflight failure'}, 'snapshot']);
test.setDenial('');
test.runPreset(custom);
assert.deepEqual(test.actions.splice(0)[1], ['preset', 'test identity', 'image.convert', [], ['/input.png'], {format: 'png'}, '/result']);
test.runPreset({tool: 'file.rename'});
assert.deepEqual(test.actions.splice(0)[1], ['rename', 'test identity']);
test.select({id: 'pdf.compress', params: []}, true);
test.submitSelected();
assert.deepEqual(test.actions.splice(0), [['studio']]);

test.select({id: 'image.convert', params: []}, false);
test.setConflict(true);
test.submitSelected();
assert.deepEqual(test.actions.splice(0), []);
test.setConflict(false);
test.submitSelected();
assert.deepEqual(test.actions.splice(0).map(call=>call[0]), ['inspect','submit']);
assert.equal(test.jobId(), 'job-identity');
