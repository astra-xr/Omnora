// Execute the real QML callbacks without starting a Qt Quick window.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const method = (file, name) => {
    const qml = fs.readFileSync(new URL('../desktop/qml/' + file + '.qml', import.meta.url), 'utf8');
    return qml.match(new RegExp('^    (function ' + name + '\\([^\\n]*\\) \\{[\\s\\S]*?^    \\})', 'm'))[1];
};
const calls = [];
const ctx = vm.createContext({
    controller: {jobs: [
        {toolId: 'image.compress', presetUsageKey: 'one', state: '完成', completedMs: 100},
        {toolId: 'image.compress', presetUsageKey: 'two', state: '完成'},
        {toolId: 'image.compress', presetUsageKey: 'one', state: '失败', completedMs: 200},
        {toolId: 'image.compress', presetUsageKey: 'one', state: '运行', completedMs: 300},
    ]},
    Qt: {formatDateTime: date => String(date.getTime())},
    applicable: true,
    presetIdentity: 'one', inputs: ['first'], options: {}, planId: 'plan', destination: 'dir',
    close: () => calls.push('close'), taskSubmitted: id => calls.push(id),
});
vm.runInContext(method('Favorites', 'usageLabel'), ctx);
assert.match(ctx.usageLabel('toolId', 'image.compress'), /2 条.*100$/);
assert.match(ctx.usageLabel('presetUsageKey', 'one'), /1 条.*100$/);
assert.match(ctx.usageLabel('presetUsageKey', 'two'), /旧记录没有完成日期/);
assert.equal(ctx.usageLabel('presetUsageKey', 'unknown'), '无完成记录');

const identityCtx = vm.createContext({});
vm.runInContext(method('Main', 'presetIdentity'), identityCtx);
const preset = {name: 'testing', tool: 'image.compress', params: {quality: '65', format: 'jpg'}};
assert.equal(identityCtx.presetIdentity(preset), identityCtx.presetIdentity({
    ...preset, params: {format: 'jpg', quality: '65'},
}));
assert.notEqual(identityCtx.presetIdentity(preset), identityCtx.presetIdentity({...preset, builtIn: true}));
assert.notEqual(identityCtx.presetIdentity(preset), identityCtx.presetIdentity({
    ...preset, params: {quality: '90', format: 'jpg'},
}));

ctx.controller.submitPreset = (...args) => { calls.push(JSON.stringify(args)); ctx.controller.jobs.push({taskId:'queued'}); return true; };
vm.runInContext(method('RenamePreview', 'submitPreview'), ctx);
ctx.applicable = false;
ctx.submitPreview();
assert.deepEqual(calls, []);
ctx.applicable = true;
ctx.submitPreview();
assert.deepEqual(JSON.parse(calls[0]), ['one', 'file.rename', [], ['first'], {expected_plan: 'plan'}, 'dir']);
assert.equal(calls[1], 'queued');
assert.equal(calls[2], 'close');
console.log('PASS: saved completion evidence and confirmed preset usage');
