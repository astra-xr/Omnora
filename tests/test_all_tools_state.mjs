import assert from 'node:assert/strict'
import fs from 'node:fs'
import {test} from 'node:test'

function load(name, exports) {
    const source = fs.readFileSync(new URL('../desktop/qml/' + name + '.js', import.meta.url), 'utf8')
    return new Function(source.replace(/^\.pragma library\s*/, '') + '\nreturn {' + exports.join(',') + '}')()
}
const {compatibility, presentation, defaultParams, saveDraft, restoreDraft} = load('AllToolsState',
    ['compatibility', 'presentation', 'defaultParams', 'saveDraft', 'restoreDraft'])
const {toolEntry} = load('ToolNavigation', ['toolEntry'])
const tool = (id, options = {}) => ({id, minimum: 1, maximum: 0, missing_engines: [], ...options})
const file = suffix => ({file: true, directory: false, suffix})
const folder = (suffix = '') => ({file: false, directory: true, suffix})
const state = (id, inputs, options) => compatibility(tool(id, options), inputs).state

test('explicit format aliases and physical path kinds, not dotted paths or empty suffix heuristics', () => {
    assert.equal(state('pdf.compose', [file('PDF'), file('.TiF'), file('TIFF'), file('JPEG'), file('JPG')]), 'confirmed')
    assert.equal(state('pdf.compose', [file('PDF'), folder('jpeg')]), 'conflict')
    assert.equal(state('folder.tree_inventory', [folder('pdf')]), 'confirmed')
    assert.equal(state('folder.tree_inventory', [file('')]), 'conflict')
    assert.equal(state('pdf.compose', [file('')]), 'conflict')
    assert.equal(state('file.hash', [file(''), folder('pdf')]), 'confirmed')
    assert.equal(state('pdf.merge', [file('PDF'), file('RENAMED')], {minimum: 2}), 'unknown')
    assert.equal(state('subtitle.join_segments', [file('SRT'), file('VTT')]), 'conflict')
    assert.equal(state('subtitle.clip_range', [file('srt'), file('vtt')]), 'confirmed')
    assert.equal(state('data.csv_append_rows', [file('CSV'), file('TSV')]), 'confirmed')
    assert.equal(state('data.csv_compare', [file('CSV'), file('TSV')]), 'confirmed')
})

test('check selection size, unknown formats and engine availability without hiding conflicts', () => {
    const contents = [file('pdf'), folder('pdf'), {}, file('docx')]
    const outcome = compatibility(tool('pdf.compose'), contents)
    assert.deepEqual(outcome, {state: 'conflict', reason: 'kind', indices: [1], missingEngines: []})
    assert.equal(contents.length, 4)
    assert.equal(compatibility(tool('pdf.duplex_interleave', {minimum: 2, maximum: 2}), contents).reason, 'count')
    assert.equal(compatibility(tool('pdf.compose', {missing_engines: ['Pillow']}), [file('pdf')]).reason, 'missing-engines')
    assert.equal(compatibility(tool('pdf.compose', {missing_engines: null, engines: ['Pillow']}), [file('pdf')]).reason, 'engines-unknown')
    assert.equal(state('pdf.compose', [file('pdf')], {missing_engines: null, engines: []}), 'confirmed')
    assert.equal(compatibility(tool('new.worker_tool'), [file('json')]).reason, 'rules-unknown')
    assert.equal(compatibility(tool('pdf.compose'), [{}]).reason, 'input-unknown')
    assert.equal(compatibility(tool('pdf.compose', {maximum: -1}), [file('pdf')]).state, 'unknown')
    assert.equal(compatibility(null, [file('txt')]).state, 'unknown')
})

test('dedicated routes match navigation; non-file tools do not repurpose text file tools', () => {
    for (const spec of [tool('image.privacy_clean'), tool('pdf.compose'),
                        tool('pdf.compose', {missing_engines: ['pypdfium2']})]) {
        const view = presentation(spec, 1)
        assert.equal(view.mode, 'dedicated')
        assert.equal(view.route, toolEntry(spec))
    }
    assert.equal(presentation(tool('doc.template'), 1).mode, 'non-file')
    assert.equal(state('doc.template', [file('txt')], {minimum: 0, maximum: 1}), 'conflict')
    assert.equal(state('doc.template', [], {minimum: 0, maximum: 1}), 'confirmed')
    assert.equal(presentation(tool('doc.markdown'), 0).mode, 'non-file')
    assert.equal(presentation(tool('doc.markdown'), 1).mode, 'standard')
    assert.equal(state('doc.markdown', [file('txt')]), 'confirmed')
    assert.equal(state('doc.markdown', [file('markdown')]), 'confirmed')
    assert.equal(presentation(tool('text.clean'), 0).mode, 'standard')
    assert.equal(presentation(tool('text.number_lines'), 0).mode, 'standard')
})

test('drafts restore only current public controls and never keep secrets or hidden values', () => {
    const a = tool('pdf.encrypt', {params: [
        {key: 'password', kind: 'password', default: ''},
        {key: 'quality', kind: 'number', default: '80'},
        {key: 'ticket', kind: 'internal', default: ''},
        {key: 'format', kind: 'choice', default: 'pdf', choices: ['pdf', 'png']},
    ]})
    const b = tool('pdf.compress', {params: [{key: 'quality', kind: 'number', default: '10'}]})
    const previous = {other: {title: '留着'}}
    const drafts = saveDraft(previous, a, {quality: 0, password: 'secret', ticket: 'private', format: 'png', extra: 'never'})
    assert.deepEqual(previous, {other: {title: '留着'}})
    assert.deepEqual(defaultParams(a), {password: '', quality: '80', ticket: '', format: 'pdf'})
    assert.deepEqual(drafts[a.id], {quality: 0, format: 'png'})
    assert.deepEqual(restoreDraft(drafts, a), {password: '', quality: 0, ticket: '', format: 'png'})
    assert.deepEqual(restoreDraft(drafts, b), {quality: '10'})
    assert.deepEqual(restoreDraft(saveDraft(drafts, a, {format: 'obsolete'}), a), defaultParams(a))
})
