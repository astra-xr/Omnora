import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const history = {};
const source = readFileSync(new URL('../desktop/qml/StudyArchiveHistory.js', import.meta.url), 'utf8');
runInNewContext(source.replace(/^\.pragma library\r?\n/, ''), history);
const key = path => path.replaceAll('\\', '/').toLowerCase();
const scan = 'pdf.scan_library';
const output = { path: 'C:/study/A.pdf', modifiedMs: 123, bytes: 200 };
const second = { ...output, path: 'C:/study/B.pdf' };
const report = { path: 'C:/study/batch.omnora-scan.json', scanSucceeded: 2, scanFailures: [] };
const job = { taskId: 'task', state: '完成', toolId: '', diagnosticTools: [scan], outputs: [output, second, report] };
const member = { ...output, path: 'c:\\study\\a.PDF', taskId: 'task', kind: 'artifact', assetId: 'confirmed' };
const rows = (jobs, members = [], session = []) =>
    history.batches(jobs, history.references(members, key), session, key);
const one = (row, link = member) => rows([row], [link]);

// Only the artifact explicitly joined to this library can enter the recovered scope.
const recovered = one(job);
assert.equal(recovered.length, 1);
assert.equal(recovered[0].joined, 1);
assert.equal(recovered[0].copies.length, 2);
assert.deepEqual({ ...recovered[0].selection }, { confirmed: member.path });
assert.equal(rows([job]).length, 0);
for (const change of [{ kind: 'file' }, { taskId: 'other' }, { assetId: '' },
                      { path: 'c:/study/other.pdf' }, { modifiedMs: 124 }, { bytes: 201 }])
    assert.equal(one(job, { ...member, ...change }).length, 0);
for (const change of [
    { toolId: 'pdf.merge' }, { diagnosticTools: [] }, { diagnosticTools: [scan, 'pdf.merge'] },
    { graph: true }, { automated: true }, { state: '已取消' }, { state: '等待' },
    { outputs: [output, second] }, { outputs: [output, report] }, { outputs: [output, output, report] },
    { outputs: [output, second, report, report] },
    { outputs: [output, second, { ...report, scanFailures: Array(11).fill({}) }] },
]) assert.equal(one({ ...job, ...change }).length, 0);

// Session-only attempts are available for checking even before intake, not search.
const waiting = { taskId: 'live', state: '等待', toolId: scan };
assert.equal(rows([waiting], [], ['live'])[0].joined, 0);
assert.equal(rows([waiting]).length, 0);
assert.equal(rows([job], [], ['task'])[0].joined, 0);
assert.equal(rows([{ ...job, outputs: [output, report] }], [member], ['task'])[0].report, null);
const jobs = Array.from({ length: 12 }, (_, i) => ({ ...job, taskId: String(i) }));
const members = jobs.map(({ taskId }) => ({ ...member, taskId }));
const ids = jobs.reduce((session, row) => history.remember(session, row.taskId), []);
assert.deepEqual(Array.from(ids), ['11', '10', '9', '8', '7', '6', '5', '4']);
assert.deepEqual(Array.from(history.remember(ids, '9')), ['9', '11', '10', '8', '7', '6', '5', '4']);
assert.deepEqual(Array.from(rows(jobs, members, ids), row => row.id), Array.from(ids));
assert.deepEqual(Array.from(rows(jobs, members), row => row.id), Array.from(ids));
assert.equal(rows(jobs, members)[0].index, 11);

// An explicitly verified earlier batch is separate from the automatic recent list.
const manual = { ...jobs[0], outputs: [output, second, { ...report, scanReportSha256: 'sha' }] };
const ticket = { task: '0', index: 0, digest: 'sha' };
const open = (first, picked = ticket) => history.resumed([first, ...jobs.slice(1)], new Map(), picked, key);
assert.equal(open(manual).resumed, true);
assert.equal(open(manual).joined, 0);
assert.equal(open(manual).index, 0);
assert.equal(open(manual).id, '0');
assert.equal(open(jobs[0]), null);
assert.equal(open(manual, { ...ticket, digest: 'other' }), null);
assert.equal(open(manual, { ...ticket, index: 4 }), null);
assert.equal(open({ ...manual, taskId: '1' }), null);
assert.equal(open({ ...manual, state: '等待' }), null);
assert.equal(open({ ...manual, automated: true }), null);
assert.equal(open({ ...manual, outputs: manual.outputs.slice(1) }), null);
