import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

const source = fs.readFileSync(new URL('../desktop/qml/InputAssistRules.js', import.meta.url), 'utf8');
const rules = new Function(source.replace(/^\.pragma library\s*/, '') + '\nreturn {definition, plan};')();
const tool = id => ({id});

test('join assigns the true input, dialect, and field constraint for each side', () => {
    const files = ['/fixtures/甲.CSV', '/fixtures/乙.TSV'];
    const params = {
        left_keys: '["编号","周次"]', right_keys: '',
        left_encoding: 'GB18030', left_delimiter: '分号', right_encoding: 'UTF-8', right_delimiter: '制表符'
    };
    const left = rules.plan(tool('data.csv_join'), 'left_keys', files, params, true);
    const right = rules.plan(tool('data.csv_join'), 'right_keys', files, params, true);
    assert.equal(left.path, files[0]);
    assert.equal(left.encoding, 'GB18030');
    assert.equal(left.delimiter, '分号');
    assert.equal(left.value, '["编号","周次"]');
    assert.equal(left.spec.max, 16);
    assert.equal(right.path, files[1]);
    assert.equal(right.value, '');
    assert.equal(right.spec.min, 2);
    assert.equal(right.spec.max, 2);
    assert.equal(right.spec.emptyValue, '');
    assert.equal(right.delimiter, '制表符');
    const invalidLeft = rules.plan(tool('data.csv_join'), 'right_keys', files, {left_keys: '["A","A"]'}, true);
    assert.equal(invalidLeft.spec.min, 1);
    assert.equal(invalidLeft.spec.max, 16);
    assert.equal(rules.plan(tool('data.csv_join'), 'left_keys', files.slice(0,1), params, true), null);
    assert.equal(rules.plan(tool('data.csv_join'), 'right_keys', [files[0], '/fixtures/wrong.pdf'], params, true), null);
});

test('unpivot keeps optional fixed columns and required ordered values distinct', () => {
    const inputs = ['/fixtures/周报.tsv'];
    const params = {id_columns:'[]', value_columns:'["四月","三月"]', encoding:'GB18030'};
    const fixed = rules.plan(tool('data.csv_unpivot'), 'id_columns', inputs, params, true);
    const moved = rules.plan(tool('data.csv_unpivot'), 'value_columns', inputs, params, true);
    assert.equal(fixed.value, '[]');
    assert.equal(fixed.spec.min, 0);
    assert.ok(!Object.hasOwn(fixed.spec, 'emptyValue'));
    assert.equal(moved.spec.min, 1);
    assert.equal(moved.spec.max, 512);
    assert.equal(moved.spec.maxValueChars, 131072);
    assert.equal(moved.value, params.value_columns);
    assert.equal(moved.encoding, 'GB18030');
    assert.equal(moved.delimiter, '按扩展名');
});

test('only the real, admissible current parameter can start an assist', () => {
    const group = tool('data.csv_group');
    const sum = rules.definition(group, 'sum_column', {});
    assert.deepEqual([sum.spec.mode, sum.spec.min, sum.spec.max], ['single', 0, 1]);
    assert.equal(rules.plan(group, 'sum_column', ['/fixtures/1.csv'], {}, false), null);
    assert.equal(rules.definition(group, 'encoding', {}), null);
    assert.equal(rules.definition(tool('data.csv_compare'), 'key_columns', {}), null);
    const pdf = tool('pdf.split_spread');
    assert.equal(rules.definition(pdf, 'order', {}), null);
    assert.equal(rules.plan(pdf, 'cut_percent', ['/fixtures/1.png'], {}, true), null);
    const preview = rules.plan(pdf, 'cut_percent', ['/fixtures/试卷.PDF'], {
        cut_percent: '43.125', order: 'right_first', non_landscape: 'keep'
    }, true);
    assert.deepEqual(preview, {kind:'pdf', path:'/fixtures/试卷.PDF', cut:'43.125',
                              order:'right_first', nonLandscape:'keep'});
});
