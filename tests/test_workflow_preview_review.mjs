import assert from 'node:assert/strict'
import fs from 'node:fs'
import { test } from 'node:test'

const source = fs.readFileSync(new URL('../desktop/qml/FlowPreviewReview.js', import.meta.url), 'utf8')
const Review = new Function(source.replace(/^\.pragma library\s*/, '') +
    '\nreturn {flags, project, filter, stateCounts, anonymousText}')()

const node = (id, kind, incoming, matched, issues = []) => ({id, kind, incoming, matched, issues})
const affair = blocking => ({blocking, code: 'filter secret', message: 'path/private.xyz', action: 'sensitive'})
const counts = {routed: 1, no_tool_route: 1, uncertain: 2}

test('filter uses only the displayed node wording and true independent state counts', () => {
    const rows = [
        node('ALPHA', 'tool', 2, 0, [affair(true), affair(false)]),
        node('beta', 'approval', 1, 1, [affair(false)]),
        node('excluded', 'filter', 2, 0, [affair(false)]),
        node('downstream', 'tool', 0, 0)
    ]
    rows[0].input_files = ['/private/file^name.xyz']
    const plan = {nodes: [
        {id: 'ALPHA', kind: 'tool', tool: 'file.hash', params: {marker: 'private parameter'}},
        {id: 'excluded', kind: 'filter', match: 'exclude'}
    ]}
    const indexed = Review.project(rows, plan, [{id: 'file.hash', label: '校验 [摘要]'}])
    const ids = (query, state) => Review.filter(indexed, query, state).map(row => row.row.id)
    assert.deepEqual(ids('alpha [摘要]', 'all'), ['ALPHA'])
    assert.deepEqual(ids('人工确认', 'all'), ['beta'])
    assert.deepEqual(ids('排除筛选', 'empty'), ['excluded'])
    assert.deepEqual(ids('.*|private', 'all'), [])
    for (const hidden of ['file.hash', 'private', 'sensitive', 'file^name', '详情'])
        assert.deepEqual(ids(hidden, 'all'), [])
    assert.deepEqual(ids('', 'blocked'), ['ALPHA'])
    assert.deepEqual(ids('', 'warning'), ['beta', 'excluded'])
    assert.deepEqual(ids('', 'empty'), ['excluded', 'downstream'])
    assert.deepEqual(Review.stateCounts(indexed), {all: 4, blocked: 1, warning: 2, empty: 2})
    assert.equal(rows[0].id, 'ALPHA')
})

test('anonymous summary never reads metadata that could carry private strings', () => {
    const issue = {blocking: true}
    const row = node('custom-private-node', 'tool', 1, 1, [issue])
    const readSecret = () => assert.fail('private field was read')
    for (const key of ['id', 'name', 'input_files', 'files', 'messages', 'params', 'version', 'snapshot'])
        Object.defineProperty(row, key, {get: readSecret, enumerable: true})
    for (const key of ['code', 'message', 'action', 'path'])
        Object.defineProperty(issue, key, {get: readSecret, enumerable: true})
    Object.defineProperty(counts, 'query', {get: readSecret, enumerable: true})
    const report = Review.anonymousText(counts, [row], 4)
    assert.ok(report.includes('不是任务结果'))
    assert.ok(report.includes('已检查 4 个源文件'))
    assert.ok(report.includes('未进入工具节点：1 个') && report.includes('路径待确认：2 个'))
    assert.ok(report.includes('需修正：1 个') && report.includes('仅提示：0 个'))
    assert.doesNotMatch(report, /private|custom|\\|\/|[A-Fa-f0-9]{64}/)
})

test('beyond actual worker limits or inconsistent facts do not yield copyable reports', () => {
    const good = node('unit', 'tool', 1, 1)
    assert.equal(Review.anonymousText(counts, [good], 3), '')
    assert.equal(Review.anonymousText({routed:'1', uncertain:2, no_tool_route:1}, [good], 4), '')
    assert.equal(Review.anonymousText(counts, Array(33).fill(good), 4), '')
    assert.equal(Review.anonymousText(counts, [node('x', 'unknown', 1, 1)], 4), '')
    assert.equal(Review.anonymousText(counts, [node('x', 'tool', 100, 500)], 4), '')
    assert.equal(Review.anonymousText(counts, [node('x', 'tool', 1, 1, [{blocking:'false'}])], 4), '')
    assert.equal(Review.anonymousText(counts, [node('x', 'tool', 1, 1, Array(65).fill(affair(true)))], 4), '')
    assert.deepEqual(Review.project({length:1e100}, {nodes:{length:1e100}}, {length:1e100}), [])
})
