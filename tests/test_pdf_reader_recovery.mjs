import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const start = qml.indexOf('    function retryPage(');
const end = qml.indexOf('    function moveHit(', start);
assert.ok(start >= 0 && end > start);

const requests = [];
const scheduled = [];
const reader = {
    visible: true, shownDocument: true, controller: { inspecting: false },
    fileDialog: { visible: false },
    discardDialog: { visible: false },
    exportReview: { visible: true },
    readingNotesDialog: { visible: false },
    searchScopeDialog: { visible: false },
    matchExportDialog: { visible: false },
    pageSubsetDialog: { visible: false },
    pageJump: { visible: false },
    ocrPrompt: { visible: false },
    draftSettings: { visible: false },
    currentPage: 10, sizes: Array(30), images: { 0: 'first.png' },
    currentPageOnly: false, renderError: '',
    pages: { contentX: 0, contentY: 0, width: 400, height: 600, indexAt: () => 10 },
    Qt: { callLater: callback => scheduled.push(callback) },
    request(action, params) {
        assert.equal(action, 'pages');
        requests.push(Array.from(params.pages));
    },
};
reader.pane = reader;
runInNewContext(qml.slice(start, end), reader);

reader.fetchVisible();
assert.equal(requests.length, 0);
reader.exportReview.visible = false;
reader.readingNotesDialog.visible = true;
reader.fetchVisible();
assert.equal(requests.length, 0);
reader.readingNotesDialog.visible = false;
for (const dialog of [reader.fileDialog, reader.discardDialog, reader.pageJump]) {
    dialog.visible = true;
    reader.fetchVisible();
    assert.equal(requests.length, 0);
    dialog.visible = false;
}
reader.handleRenderFailure([3], 'stale');
assert.equal(reader.renderError, '');
scheduled.shift()();
assert.equal(requests[0][0], 10);
assert.ok(requests[0].length > 1 && requests[0].length <= 4);

reader.handleRenderFailure(requests[0], 'batch');
scheduled.shift()();
assert.deepEqual(requests[1], [10]);
reader.handleRenderFailure([10], 'unavailable');
for (let tick = 0; tick < 10; ++tick) reader.fetchVisible();
assert.equal(reader.renderError, 'unavailable');
assert.equal(requests.length, 2);
assert.equal(scheduled.length, 0);

reader.controller.inspecting = true;
reader.retryPage();
assert.equal(requests.length, 2);
reader.controller.inspecting = false;
reader.retryPage();
assert.equal(reader.renderError, '');
assert.deepEqual(requests[2], [10]);
reader.images[10] = 'recovered.png';
reader.fetchVisible();
assert.equal(requests.length, 3);
