import assert from 'node:assert/strict'
import fs from 'node:fs'
import {test} from 'node:test'

function load(name, exports) {
    const source = fs.readFileSync(new URL('../desktop/qml/' + name + '.js', import.meta.url), 'utf8')
    return new Function(source.replace(/^\.pragma library\s*/, '') + '\nreturn {' + exports.join(',') + '}')()
}

const State = load('AllToolsState', ['inputProfile', 'compatibility'])
const Filter = load('WorkspaceInputFilter', ['prepare', 'filter', 'position', 'hiddenConflicts', 'duplicated'])
const file = (suffix, name) => ({file: true, suffix, name, bytes: 12})
const folder = {directory: true, suffix: 'PDF', bytes: -1}
const ordinals = rows => rows.matches.map(row => row.source)
const sample = () => {
    const paths = ['C:\\private-alpha\\报告[1].PDF', '/private-beta/报告[1].pdf', '/local/folder.pdf/',
                   '/local/README', '/missing/不可确认.PDF', '/local/metadata-incomplete',
                   '/local/Cafe\u0301.É', '/local/稿件.pdf.zip']
    const items = [file('.PDF'), file('pdf'), folder, file(''), {}, file(undefined), file('É'), file('ZIP')]
    let reads = 0
    const profile = State.inputProfile(paths, path => {
        ++reads
        return items[paths.indexOf(path)]
    })
    return {paths, profile, index: Filter.prepare(profile.displayRows), reads: () => reads}
}

test('matches literal, case-independent basenames without path search or metadata probes', () => {
    const {paths, profile, index, reads} = sample()
    const data = JSON.stringify(profile)
    assert.ok(!data.includes('private-alpha') && !data.includes('private-beta') && !data.includes('/missing/'))
    assert.equal(profile.displayRows[0].name, '报告[1].PDF')
    assert.equal(profile.displayRows[2].name, 'folder.pdf')
    assert.ok(Filter.duplicated(index, 0) && Filter.duplicated(index, 1) && !Filter.duplicated(index, 2))
    const original = paths.slice()
    assert.deepEqual(ordinals(Filter.filter(index, ' 报告[1].PdF ', 'all', '')), [0, 1])
    assert.deepEqual(ordinals(Filter.filter(index, '[1]', 'all', '')), [0, 1])
    assert.deepEqual(ordinals(Filter.filter(index, '.*', 'all', '')), [])
    assert.deepEqual(ordinals(Filter.filter(index, 'private', 'all', '')), [])
    assert.deepEqual(ordinals(Filter.filter(index, 'CAFÉ', 'all', '')), [6])
    assert.deepEqual(paths, original)
    assert.equal(reads(), paths.length)
})

test('filters exact extension and verified folder/no-suffix separately from unknown rows', () => {
    const {index} = sample()
    const select = (kind, suffix = '', query = '') => ordinals(Filter.filter(index, query, kind, suffix))
    assert.deepEqual(select('suffix', ' .pDf '), [0, 1])
    assert.deepEqual(select('suffix', '.E\u0301'), [6])
    assert.deepEqual(select('suffix', 'pdf', '稿件'), [])
    assert.deepEqual(select('suffix'), [0, 1, 6, 7])
    assert.deepEqual(select('suffix', '*.pdf'), [])
    assert.deepEqual(select('folder'), [2])
    assert.deepEqual(select('noSuffix'), [3])
    assert.deepEqual(select('unknown'), [4, 5])
    assert.deepEqual(select('unknown', '', '不可确认'), [4])
})

test('positions map only by original order; conflict counts survive filtering without affecting admission', () => {
    const {index, profile} = sample()
    const all = Filter.filter(index, '', 'all', '')
    const chosen = Filter.filter(index, '报告', 'all', '')
    const conflicts = [2, 7]
    assert.equal(Filter.hiddenConflicts(chosen.matches, conflicts), 2)
    assert.equal(Filter.hiddenConflicts(all.matches, conflicts), 0)
    assert.deepEqual(chosen.matches, [all.matches[0], all.matches[1]])
    assert.equal(Filter.position(chosen.matches, 1), 1)
    assert.equal(Filter.position(chosen.matches, 2), -1)
    assert.equal(Filter.position(chosen.matches, null), -1)
    assert.equal(Filter.position(chosen.matches, -1), -1)
    const tool = {id: 'demo', minimum: 1, maximum: 0, engines: [], missing_engines: [],
                  input_contract: {kind: 'file', suffixes: ['pdf'], strict: true}}
    assert.deepEqual(State.compatibility(tool, profile).indices, [2])
    const reordered = State.inputProfile([file('pdf', '其他文件'), folder, {}])
    assert.deepEqual(State.compatibility(tool, reordered).indices, [1])
    assert.deepEqual(ordinals(Filter.filter(Filter.prepare(reordered.displayRows), '报告', 'all', '')), [])
})

test('thousands of mixed items keep stable row identities with a single metadata pass', () => {
    const count = 12_000
    const paths = Array.from({length: count}, (_, i) => '/local-only/' + (i % 14 === 0 ? '校对' : '未筛') + i + '.pdf')
    let reads = 0
    const profile = State.inputProfile(paths, () => (++reads % 2 === 0 ? file('PDF') : folder))
    const index = Filter.prepare(profile.displayRows)
    for (const needle of ['校', '校对', '校对1', '校对12', '校对[', '不存在', '未筛']) {
        const result = Filter.filter(index, needle, 'all', '')
        assert.deepEqual(ordinals(result), profile.displayRows.filter(row => row.name.includes(needle)).map(row => row.source))
        for (let i = 0; i < result.matches.length; i += 101)
            assert.equal(Filter.position(result.matches, result.matches[i].source), i)
    }
    assert.equal(reads, count)
    assert.equal(Filter.filter(index, '  ', 'all', '').matches.length, count)
})
