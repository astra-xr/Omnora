import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const qml = readFileSync(new URL('../desktop/qml/PdfReader.qml', import.meta.url), 'utf8');
const start = qml.indexOf('    function moveHit(');
const end = qml.indexOf('    function mark(', start);
assert.ok(start >= 0 && end > start);

const Qt = {
    Key_Return: 0x01000004, Key_Enter: 0x01000005, Key_Left: 0x01000012,
    NoModifier: 0, ShiftModifier: 0x02000000, ControlModifier: 0x04000000, KeypadModifier: 0x20000000,
};
const requests = [];
const jumps = [];
const reader = {
    Qt, jumpEnabled: true, action: '', controller: { inspecting: false },
    searchTerm: { text: '  notes  ' }, matchCase: { checked: false }, sideMode: { currentIndex: 0 },
    submittedSearch: '', submittedMatchCase: false, searchComplete: false,
    searchScopeStart: -1, searchScopeEnd: -1, searchWholeWord: false,
    submittedScopeStart: -1, submittedScopeEnd: -1, submittedWholeWord: false,
    get effectiveScopeStart() { return this.searchScopeStart < 0 ? 0 : this.searchScopeStart; },
    get effectiveScopeEnd() { return this.searchScopeEnd < 0 ? 31 : this.searchScopeEnd; },
    matches: [], hit: -1, searchLimited: false,
    get normalizedSearch() { return this.searchTerm.text.trim(); },
    get searchIsCurrent() {
        return this.searchComplete && this.normalizedSearch === this.submittedSearch
            && this.matchCase.checked === this.submittedMatchCase
            && this.searchWholeWord === this.submittedWholeWord
            && this.effectiveScopeStart === this.submittedScopeStart && this.effectiveScopeEnd === this.submittedScopeEnd;
    },
    get canSearch() { return this.jumpEnabled && !this.controller.inspecting && !!this.normalizedSearch; },
    get canStepSearch() { return this.jumpEnabled && this.searchIsCurrent && this.matches.length > 0; },
    get currentMatch() {
        return this.searchIsCurrent && this.hit >= 0 && this.hit < this.matches.length ? this.matches[this.hit] : null;
    },
    request(action, { query, match_case, start_page, end_page, whole_word }) {
        requests.push([action, query, match_case, start_page, end_page, whole_word]);
        reader.action = action;
        reader.controller.inspecting = true;
    },
    jumpToPage(page) { jumps.push(page); },
};
runInNewContext(qml.slice(start, end), reader);
const key = (modifiers = Qt.NoModifier, composing = false, code = Qt.Key_Return) =>
    reader.handleSearchKey(code, modifiers, composing);
const reply = (pages, limited = false) => {
    reader.action = '';
    reader.controller.inspecting = false;
    reader.finishSearch({ matches: pages.map(page => ({ page, boxes: [] })), limited });
};

assert.equal(key(Qt.ShiftModifier, false, Qt.Key_Left), false); // preserve select text
assert.equal(key(Qt.ControlModifier), false);
assert.equal(key(Qt.NoModifier, true), false); // leave composing IME alone
assert.equal(requests.length, 0);
assert.equal(key(), true);
assert.deepEqual(requests, [['search', 'notes', false, 0, 31, false]]);
assert.equal(reader.searchStatusText(false), '正在搜索 PDF');
key();
assert.equal(requests.length, 1); // don't issue a duplicate while worker busy

reply([0, 5, 9], true);
assert.equal(reader.sideMode.currentIndex, 2);
assert.equal(reader.searchStatusText(false), '1/3+ · 第 1 页');
key(Qt.ShiftModifier);
assert.equal(reader.searchStatusText(true), '当前匹配第 3 项，在第 10 页；只列出前 3 项');
key(Qt.KeypadModifier, false, Qt.Key_Enter);
key(Qt.NoModifier);
assert.deepEqual(jumps, [0, 9, 0, 5]);
assert.equal(requests.length, 1); // wrap among existing results; no worker request

reader.jumpEnabled = false;
key();
assert.deepEqual(jumps, [0, 9, 0, 5]);
reader.jumpEnabled = true;
reader.matchCase.checked = true;
assert.equal(reader.currentMatch, null);
assert.equal(reader.searchStatusText(false), '按 Enter 更新搜索结果');
key();
assert.deepEqual(requests.at(-1), ['search', 'notes', true, 0, 31, false]);
reader.searchTerm.text = 'appendix';
reply([10]);
assert.deepEqual(jumps, [0, 9, 0, 5]); // results for prior conditions do not jump
assert.equal(reader.searchIsCurrent, false);
assert.equal(reader.currentMatch, null);

key(Qt.ShiftModifier);
assert.deepEqual(requests.at(-1), ['search', 'appendix', true, 0, 31, false]);
reply([2, 7]);
assert.equal(reader.hit, 0); // changed terms search from first match
assert.equal(reader.searchStatusText(false), '1/2 · 第 3 页');
reader.searchTerm.text = 'unmatched';
key();
reply([]);
assert.match(reader.searchStatusText(true), /没有找到匹配/);
key();
assert.deepEqual(jumps, [0, 9, 0, 5, 2]);
assert.equal(requests.length, 4);
reader.searchScopeStart = 4;
reader.searchScopeEnd = 7;
reader.searchWholeWord = true;
assert.equal(reader.searchIsCurrent, false);
key();
assert.deepEqual(requests.at(-1), ['search', 'unmatched', true, 4, 7, true]);
assert.match(reader.scopeLabel(), /5.*8/);
reader.searchScopeEnd = 8; // an older scope cannot move the reader
reply([5]);
assert.deepEqual(jumps, [0, 9, 0, 5, 2]);
assert.equal(reader.canStepSearch, false);
