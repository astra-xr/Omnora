import assert from 'node:assert/strict'
import fs from 'node:fs'
import {test} from 'node:test'

function load(name, symbols) {
    const source = fs.readFileSync(new URL('../desktop/qml/' + name + '.js', import.meta.url), 'utf8')
    return new Function(source.replace(/^\.pragma library\s*/, '') + '\nreturn {' + symbols.join(',') + '}')()
}

const {capture, plan, permute, sequence, MAX_INPUTS} = load('WorkspaceInputOrder', ['capture', 'plan', 'permute', 'sequence', 'MAX_INPUTS'])
const {inputProfile} = load('AllToolsState', ['inputProfile'])
const rows = paths => inputProfile(paths, () => ({})).displayRows
const files = paths => capture(paths, inputProfile(paths, () => ({file:true})).displayRows)

test('gaps are internal ranges, duplicates are distinct numbers per group; never reorder or leak names', () => {
    const paths = ['/private/section-003.md', '/private/section-001.md', '/private/SECTION-03.MD',
        '/private/section-03.md', '/private/section-010.md', 'C:\\private\\第4讲.mp4',
        'C:\\private\\第7讲.mp4', '/other/section-002.md', '/private/index.md']
    const source = files(paths)
    const before = structuredClone(source)
    const report = sequence(source)
    assert.deepEqual(report, {groups:2, matched:7, gaps:3, duplicates:1, issues:[
        {kind:'gap', from:'2', to:'2', members:[1,0]},
        {kind:'duplicate', number:'3', members:[0,2,3]},
        {kind:'gap', from:'4', to:'9', members:[3,4]},
        {kind:'gap', from:'5', to:'6', members:[5,6]}
    ]})
    assert.deepEqual(source, before)
    assert.ok(!JSON.stringify(report).includes('private'))
    for (const mode of ['asc','desc','reverse']) {
        const next = permute(paths, source.paths, plan(source, mode).indices)
        assert.deepEqual(permute(next.paths, next.paths, next.inverse).paths, paths)
        assert.deepEqual(sequence(source), report)
    }
})

test('group exact directories, normalized pattern and final stem run, excluding unknown and directory rows', () => {
    const paths = ['/A/卷01-页1左.pdf', '/a/卷01-页3左.pdf', '/A/卷1-页4左.pdf', '/A/卷01-页3右.pdf',
        '/A/卷01-页3左.doc', '/A/卷01-页３左.pdf', '/A/卷01-页3左.pdf', '/A/卷01-页7左.pdf',
        '/A/book.mp3', '/A/book.mp4', '/A/零', '/A/五', '/A/第９讲', '/A/第１讲']
    const source = capture(paths, inputProfile(paths, p => p === paths[6] ? {directory:true} :
        p === paths[7] ? {} : {file:true}).displayRows)
    assert.deepEqual(sequence(source), {groups:0, matched:0, gaps:0, duplicates:0, issues:[]})
    assert.deepEqual(sequence(files(['/A/café000', '/A/CAFE\u03011', '/A/café2'])),
        {groups:1, matched:3, gaps:0, duplicates:0, issues:[]})
    assert.equal(sequence(null), null)
})

test('decimal run boundaries never round or expand and reports stay bounded on a full queue', () => {
    const huge = '9'.repeat(180)
    const next = '1' + '0'.repeat(180)
    const last = '1' + '0'.repeat(179) + '2'
    const paths = ['0', '00', '01', '9', '11', '100', '9007199254740992', '9007199254740993', huge, next, last]
    const report = sequence(files(paths.map(n => '/a/p' + n + '.png')))
    assert.equal(report.duplicates, 1)
    assert.equal(report.issues[0].number, '0')
    assert.deepEqual(report.issues.slice(1).map(i => [i.from, i.to]), [
        ['2','8'], ['10','10'], ['12','99'], ['101','9007199254740991'],
        ['9007199254740994','9'.repeat(179)+'8'], ['1'+'0'.repeat(179)+'1','1'+'0'.repeat(179)+'1']
    ])
    const many = Array.from({length:MAX_INPUTS}, (_, i) => '/a/' + i * 3 + '.txt')
    const gaps = sequence(files(many))
    assert.equal(gaps.gaps, MAX_INPUTS - 1)
    assert.equal(gaps.issues.length, gaps.gaps)
    const same = sequence(files(many.map(() => '/a/003.txt')))
    assert.equal(same.duplicates, 1)
    assert.equal(same.issues[0].members.length, MAX_INPUTS)
})

test('compare numeric runs without rounding, keep NFC/case/leading-zero ties stable in both directions', () => {
    const paths = ['C:\\private\\Café10-2.pdf', '/other/Cafe\u030110-01.pdf', '/secret/CAFÉ010-1.PDF',
        '/a/café2-10.pdf', '/b/café2-9007199254740993.pdf', '/b/café2-9007199254740992.pdf',
        '/copy/café0-10.pdf', '/copy/café00-010.pdf', '/a/café2-10.pdf']
    const source = capture(paths, rows(paths))
    assert.ok(source.names.every(name => !/[\\/]/.test(name)))
    for (const [mode, order] of [
        ['asc', [6,7,3,8,5,4,1,2,0]],
        ['desc', [0,1,2,4,5,3,8,6,7]],
        ['reverse', [8,7,6,5,4,3,2,1,0]]
    ]) {
        const preview = plan(source, mode)
        assert.deepEqual(preview.indices, order)
        assert.ok(preview.changed)
        const applied = permute(paths, source.paths, preview.indices)
        assert.deepEqual(applied.paths, order.map(index => paths[index]))
        assert.deepEqual(permute(applied.paths.slice(), applied.paths, applied.inverse).paths, paths)
    }
    assert.deepEqual(source.paths, paths)
    const dup = ['a', 'a']
    assert.ok(!plan(capture(dup, rows(dup)), 'reverse').changed)
})

test('reject mismatched snapshots, changed inputs and malformed or partial permutations', () => {
    const paths = ['/one/name.pdf', '/two/name.pdf', '/two/name.pdf']
    const list = rows(paths)
    const source = capture(paths, list)
    assert.equal(capture(paths, list.slice(1)), null)
    assert.equal(capture(paths, list.slice().reverse()), null)
    assert.equal(capture(paths, [list[0], ...rows(paths).slice(1)]), null)
    assert.equal(capture(paths, [{...list[0], name:paths[0]}, ...list.slice(1)]), null)
    assert.equal(capture(['bad\0name', ...paths.slice(1)], list), null)
    assert.equal(capture([paths[0]], list.slice(0,1)), null)
    assert.equal(plan(source, 'unknown'), null)
    for (const invalid of [[1,0], [0,0,2], [0,2,3], [0,-1,2], [0,1.1,2], [0,,'x'], ['0',1,2], null])
        assert.equal(permute(paths, source.paths, invalid), null)
    const order = plan(source, 'reverse').indices
    assert.equal(permute(paths.slice().reverse(), source.paths, order), null)
    assert.equal(permute(['/another/name.pdf', ...paths.slice(1)], source.paths, order), null)
    assert.equal(permute([...paths, 'new'], source.paths, order), null)
})

test('full queue limit never truncates a plan, an application or its inverse', () => {
    const paths = Array.from({length:MAX_INPUTS}, (_, i) => '/private/图' + (MAX_INPUTS - i) + '.png')
    const source = capture(paths, rows(paths))
    const applied = permute(paths, source.paths, plan(source,'asc').indices)
    assert.deepEqual(applied.paths, paths.slice().reverse())
    assert.deepEqual(permute(applied.paths.slice(), applied.paths, applied.inverse).paths, paths)
    const over = [...paths, 'tail.png']
    assert.equal(capture(over, rows(over)), null)
})
