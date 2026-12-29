import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'

const source = file => readFileSync(new URL('../desktop/qml/' + file, import.meta.url), 'utf8')
const library = (file, names) => new Function(source(file).replace(/^\.pragma library\s*/, '') +
    '\nreturn {' + names + '}')()
const state = library('AllToolsState.js', 'compatibility,sequenceCompatibility,conflictMessage,inputKind,inputProfile')
const navigation = library('ToolNavigation.js', 'recommendations')
function method(file, name, scope) {
    const body = source(file).match(new RegExp('^    (function ' + name + '\\([^\\n]*\\) \\{[\\s\\S]*?^    \\})', 'm'))[1]
    return new Function(...Object.keys(scope), body + '\nreturn ' + name)(...Object.values(scope))
}
const file = suffix => ({file:true, directory:false, suffix})
const dir = {file:false, directory:true, suffix:'JSON'}
const tool = (id, minimum=1, maximum=0, extra={}) => ({id, minimum, maximum, missing_engines:[], ...extra})
const rule = (kind, suffixes, strict=true) => ({input_contract:{kind, suffixes, strict}})
const json = tool('data.json_compare', 2, 2, rule('file', ['json']))
const pdf = tool('pdf.split', 1, 1, rule('file', ['pdf'], false))
const folders = tool('folder.sync_plan', 2, 2, rule('folder', []))
const missing = tool('doc.pdf', 1, 0, {missing_engines:['LibreOffice']})
const template = tool('doc.template', 0, 1, rule('none', []))

test('count, kind, engine and format across direct selection, preset and first linear step', () => {
    const matrix = [
        [json, [file('JSON'), file('.json')], 'confirmed', 'ready'],
        [json, [file('json')], 'conflict', 'count'],
        [json, [file('json'), file('json'), file('json')], 'conflict', 'count'],
        [json, [file('TXT'), {}], 'conflict', 'suffix'],
        [json, [file('json'), dir], 'conflict', 'kind'],
        [folders, [dir, dir], 'confirmed', 'ready'],
        [folders, [dir, file('')], 'conflict', 'kind'],
        [missing, [file('docx')], 'conflict', 'missing-engines'],
        [pdf, [file('dat')], 'unknown', 'rules-unknown'],
        [pdf, [{}], 'unknown', 'input-unknown'],
        [tool('future.tool'), [file('custom')], 'unknown', 'rules-unknown'],
        [tool('future.tool', 1, 0, rule('future', ['x'])), [file('custom')], 'unknown', 'rules-unknown'],
        [tool('pdf.split', 1, 1, {missing_engines:null, engines:['pypdf']}), [file('pdf')], 'unknown', 'engines-unknown']
    ]
    for (const [spec, rows, expected, reason] of matrix) {
        const before = JSON.stringify(rows)
        for (const result of [state.compatibility(spec, rows), state.sequenceCompatibility([spec], rows),
                              state.sequenceCompatibility([spec], rows, {tool:spec.id})]) {
            assert.equal(result.state, expected, spec.id)
            assert.equal(result.reason, reason, spec.id)
            assert.equal(Boolean(state.conflictMessage(result)), expected === 'conflict')
        }
        const fits = method('Main.qml', 'presetFits', {AllToolsState: state, workspaceSelection: rows})
        assert.equal(fits({tool:spec.id}, [spec]), expected !== 'conflict', spec.id)
        assert.equal(JSON.stringify(rows), before)
    }
})

test('all dependencies but only first input set; unknown tools and source-free presets', () => {
    const rows = [file('PDF')]
    const check = (steps, preset=null) => state.sequenceCompatibility(steps, rows, preset)
    assert.equal(check([pdf, json]).state, 'confirmed')
    assert.equal(check([pdf, undefined]).reason, 'tool-unavailable')
    assert.deepEqual(check([pdf, missing, missing]).missingEngines, ['LibreOffice'])
    assert.equal(check([pdf, missing], {steps:[{}, {}]}).reason, 'missing-engines')
    assert.equal(check([pdf], {suffixes:['txt']}).reason, 'preset-format')
    assert.equal(check([pdf], {suffixes:['pdf']}).state, 'confirmed')
    assert.equal(state.sequenceCompatibility([template], [], {tool:template.id}).state, 'confirmed')
    assert.equal(state.sequenceCompatibility([template], [], {steps:[{}]}).reason, 'count')
    assert.equal(state.sequenceCompatibility([template], rows, {tool:template.id}).reason, 'count')
    assert.equal(state.sequenceCompatibility([tool('doc.markdown',0,1)], [], {tool:'doc.markdown'}).reason, 'count')
})

test('real recommendation callback never promotes directories for suffixless files or TSV to JSON converter', () => {
    const tools = [tool('folder.batch',1,1,rule('folder',[])), tool('folder.tree_inventory'),
        tool('data.convert',1,16,rule('file',['json','csv'])), tool('data.csv_split_rows')]
    const recommend = method('Main.qml','recommendationsFor',
        {backend:{tools, inputMetadata:value => value}, AllToolsState:state, ToolNavigation:navigation})
    assert.deepEqual(recommend([file('')]), [])
    assert.deepEqual(recommend([{}]), [])
    assert.deepEqual(recommend([dir]).map(spec => spec.id), ['folder.batch','folder.tree_inventory'])
    assert.deepEqual(recommend([file('TsV')]).map(spec => spec.id), ['data.csv_split_rows'])
    assert.deepEqual(recommend([file('CSV')]).map(spec => spec.id), ['data.convert','data.csv_split_rows'])
})

test('blocked Ctrl+K pane and preset callbacks leave selections and task queue untouched', () => {
    const paths = ['a.json', 'b.txt']
    const rows = [file('json'), file('txt')]
    let submissions = 0
    const submit = () => ++submissions
    const manager = {visible:true, notice:''}
    const scope = {AllToolsState:state, workspaceSelection:rows, presetManager:manager,
                   presetTools:() => [json], inputs:paths, inspectSubmission:submit, backend:{submitPreset:submit}}
    scope.presetFits = method('Main.qml', 'presetFits', scope)
    scope.presetFailure = method('Main.qml', 'presetFailure', scope)
    method('Main.qml', 'runPreset', scope)({tool:json.id, suffixes:[]})
    assert.match(manager.notice, /第 2 项格式不兼容/)
    const panel = {paths, selected:json, controller:{inspecting:false}, parameters:{}, operationRequested:submit}
    method('ToolWorkspace.qml','runOperation', {...panel, admissible:false})()
    assert.equal(submissions, 0)
    method('ToolWorkspace.qml','runOperation', {...panel, admissible:true})()
    assert.equal(submissions, 1)
    assert.deepEqual(paths, ['a.json','b.txt'])
})

test('a shared selection refresh reads each item once, even with mixed errors and reordered input', () => {
    const rows = [file('pdf'), {}, file('CSV'), dir, file('pdf'), file('__proto__'), {file:true}]
    let reads = 0
    const profile = state.inputProfile(rows, row => { ++reads; return row })
    assert.equal(reads, rows.length)
    assert.equal(state.inputProfile(profile), profile)
    const strict = tool('test.strict', 1, 0, rule('either', ['pdf']))
    const soft = tool('test.soft', 1, 0, rule('either', ['pdf'], false))
    const first = state.compatibility(strict, profile)
    assert.equal(first.reason, 'suffix')
    assert.deepEqual(state.compatibility(soft, profile).indices, [1, 6])
    assert.deepEqual(state.compatibility(tool('pdf.compose'), profile).indices, [3])
    assert.deepEqual(state.sequenceCompatibility([strict], profile, {suffixes:['pdf']}).indices, [2, 5])
    const reverse = state.inputProfile(rows.slice().reverse())
    assert.deepEqual(state.compatibility(strict, reverse).indices, [1, 4])
    assert.deepEqual(first.indices, [2, 5])
    assert.equal(reads, rows.length)
    assert.deepEqual(profile.formats, ['pdf', 'csv', '__proto__'])
})

test('the real batch picker ignores nonlocal URLs and repeated paths without folding case or moving existing inputs', () => {
    const sourceText = source('Main.qml')
    const add = sourceText.match(/^    (function addUrls\([^\n]*\) \{[\s\S]*?^    \})/m)[1]
    const plain = sourceText.match(/^    (function addPlainUrls\([^\n]*\) \{[\s\S]*?^    \})/m)[1]
    const pick = new Function('inputs', 'backend', 'urls', 'mediaHandoff', plain + '\n' + add + '\nreturn {accepted: addUrls(urls), inputs}')
    const backend = {localPath: url => url.local || ''}
    const inputs = ['D:/资料/1.pdf', '__proto__']
    const urls = ['D:/资料/1.pdf', 'D:/资料/2.pdf', 'D:/资料/2.pdf', '__proto__', '', 'D:/资料/2.PDF', 'constructor']
    const result = pick(inputs, backend, urls.map(local => ({local})))
    assert.equal(result.accepted, true)
    assert.deepEqual(result.inputs, [...inputs, 'D:/资料/2.pdf', 'D:/资料/2.PDF', 'constructor'])
    assert.deepEqual(pick(inputs, backend, [{}]), {inputs, accepted:false})
    assert.equal(pick(inputs, backend, [{local:inputs[0]}]).inputs, inputs)
    const mixed = [{local: 'D:/normal.json'}, {local: 'D:/拾光.OMNORA.JSON'}]
    let pending
    const staged = pick(inputs, backend, mixed, {begin(path, batch) {pending = {path, batch}}})
    assert.equal(staged.inputs, inputs)
    assert.deepEqual(pending, {path: mixed[1].local, batch: mixed})
    assert.deepEqual(pick(inputs, backend, mixed.slice(0,1)).inputs, [...inputs, 'D:/normal.json'])
})
