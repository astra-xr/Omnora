import assert from 'node:assert/strict'
import fs from 'node:fs'
import {test} from 'node:test'

function load(name, symbols) {
    const source = fs.readFileSync(new URL('../desktop/qml/' + name + '.js', import.meta.url), 'utf8')
    return new Function(source.replace(/^\.pragma library\s*/, '') + '\nreturn {' + symbols.join(',') + '}')()
}

const Batches = load('WorkspaceIntakeBatch', ['canActivate', 'MAX_ORIGINAL_INPUTS', 'prepareActivation',
    'matchesActivation', 'prepareExit', 'matchesExit'])
const State = load('AllToolsState', ['inputProfile'])
const metadata = () => ({file: true, suffix: 'PDF'})
const rows = paths => State.inputProfile(paths, metadata).displayRows
const paths = [
    'C:\\hidden-a\\报告[1].PDF', '/hidden-b/报告[1].PDF', 'C:\\hidden-a\\报告[1].PDF',
    'C:\\hidden-a\\报告[1].pdf', '/secret/tail.txt'
]

test('review keeps exact order, duplicate identity and casing; preview exposes only basenames', () => {
    const source = paths.slice()
    const selected = [0, 2, 3]
    const draft = Batches.prepareActivation(source, rows(source), selected)
    assert.deepEqual(draft.paths, [paths[0], paths[2], paths[3]])
    assert.deepEqual(draft.summary.included, [
        {name:'报告[1].PDF', ordinal:1}, {name:'报告[1].PDF', ordinal:3}, {name:'报告[1].pdf', ordinal:4}
    ])
    assert.deepEqual(draft.summary.excluded, [{name:'报告[1].PDF', ordinal:2}, {name:'tail.txt', ordinal:5}])
    assert.equal(draft.summary.includedCount, 3)
    assert.equal(draft.summary.excludedCount, 2)
    assert.ok(!JSON.stringify(draft.summary).includes('hidden-') && !JSON.stringify(draft.summary).includes('/secret/'))
    assert.deepEqual(source, paths)
    assert.deepEqual(selected, [0, 2, 3])
    assert.ok(Batches.matchesActivation(draft, source, selected))
    source[1] = source[1].toUpperCase()
    assert.ok(!Batches.matchesActivation(draft, source, selected), 'unselected source must remain exact')
    assert.deepEqual(draft.original, paths)
})

test('review fails closed for empty/all/stale/wrong row indices and invalid file lists', () => {
    const list = rows(paths)
    for (const key of [[], [0,1,2,3,4], [2,2], [1,0], [-1], [5], ['1'], [undefined], [Infinity], false])
        assert.equal(Batches.prepareActivation(paths, list, key), null)
    assert.equal(Batches.prepareActivation(paths, rows(paths.slice(1)), [0,1]), null)
    assert.equal(Batches.prepareActivation(paths, list.map((x, i) => i === 1 ? {...x, snapshot:x.snapshot+1} : x), [0]), null)
    assert.equal(Batches.prepareActivation(paths, list.map((x, i) => i === 2 ? {...x, source:7} : x), [0]), null)
    assert.equal(Batches.prepareActivation(['a\0b', '/local/c'], rows(paths.slice(0,2)), [0]), null)
    const sparse = [paths[0], , paths[2]]
    assert.equal(Batches.prepareActivation(sparse, rows(sparse), [0]), null)
    assert.equal(Batches.prepareActivation([], [], [0]), null)
    const draft = Batches.prepareActivation(paths, list, [1])
    assert.ok(!Batches.matchesActivation(draft, paths, [0]), 'filter changed')
    assert.ok(!Batches.matchesActivation(draft, paths.slice().reverse(), [1]), 'queue reordered')
    assert.ok(!Batches.matchesActivation({...draft, paths:[paths[2]]}, paths, [1]), 'altered proposal')
})

test('bounded summary never truncates the actual batch selection', () => {
    const n = Batches.MAX_ORIGINAL_INPUTS
    const many = Array.from({length:n}, (_, i) => '/local/batch-' + i + '.pdf')
    const chosen = many.filter((_, i) => i % 2)
    const indices = many.map((_, i) => i).filter(i => i % 2)
    const draft = Batches.prepareActivation(many, rows(many), indices)
    assert.deepEqual(draft.paths, chosen)
    assert.equal(draft.summary.originalCount, n)
    assert.equal(draft.summary.includedCount, chosen.length)
    assert.equal(draft.summary.excludedCount, n - chosen.length)
    assert.equal(draft.summary.included.length, 16)
    assert.equal(draft.summary.excluded.length, 16)
    assert.equal(draft.summary.included[15].ordinal, 32)
    const over = many.concat('/local/end.pdf')
    assert.ok(!Batches.canActivate(over.length, 1))
    assert.equal(Batches.prepareActivation(over, rows(over), [0]), null)
    const grown = Array.from({length:n + 17}, (_, i) => '/new/extra-' + i + '.txt')
    const recover = Batches.prepareExit('restore', many, grown)
    assert.deepEqual(recover.paths, many.concat(grown))
    assert.equal(recover.summary.addedCount, grown.length)
    assert.equal(recover.summary.added[0].ordinal, n + 1)
})

test('restore preserves original exactly and appends only current novel exact paths', () => {
    const original = paths.slice()
    const current = ['/new/B.PDF', paths[3], '/New/b.pdf', '/new/B.PDF', paths[0], '/new/end.txt']
    const expected = original.concat(['/new/B.PDF', '/New/b.pdf', '/new/end.txt'])
    const draft = Batches.prepareExit('restore', original, current)
    assert.deepEqual(draft.paths, expected)
    assert.equal(draft.summary.originalCount, original.length)
    assert.equal(draft.summary.addedCount, 3)
    assert.equal(draft.summary.includedCount, expected.length)
    assert.ok(Batches.matchesExit(draft, original, current))
    assert.ok(!Batches.matchesExit(draft, original.slice().reverse(), current))
    assert.ok(!Batches.matchesExit(draft, original, current.slice().reverse()))
    assert.ok(!Batches.matchesExit(draft, original, current.concat('/changed.file')))
    assert.deepEqual(Batches.prepareExit('restore', original, []).paths, original)
    assert.deepEqual(original, paths)
})

test('keep requires its own review and never returns parked originals', () => {
    const current = ['/extra/新.PNG', paths[3], paths[2], paths[2]]
    const draft = Batches.prepareExit('keep', paths, current)
    assert.deepEqual(draft.paths, current)
    assert.equal(draft.summary.includedCount, current.length)
    assert.equal(draft.summary.addedCount, 0)
    assert.ok(Batches.matchesExit(draft, paths, current))
    assert.ok(!Batches.matchesExit(draft, paths, current.slice(1)))
    assert.deepEqual(Batches.prepareExit('keep', paths, []).paths, [])
    assert.equal(Batches.prepareExit('restore', [], current), null)
    assert.equal(Batches.prepareExit('future', paths, current), null)
})
