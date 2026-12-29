import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const source = path => readFileSync(new URL('../desktop/' + path, import.meta.url), 'utf8')
const rank = new Function(source('qml/ToolSearch.js').replace(/^\.pragma library\s*/, '') + '\nreturn rank')()
const rows = [...source('workspaces.cpp').matchAll(
    /\{"(\w+)", "\w+", QT_TRANSLATE_NOOP\("Workspaces", "([^"]+)"\), "([^"]+)", "\w+",\s*"([^"]+)"\}/g
)].map(([, id, title, brand, keywords]) => ({id, label: title + ' · ' + brand, keywords}))

for (const [id, terms] of Object.entries({
    feidu: ['Feidu','飞渡','手机传文件','共享文件夹','续传'],
    lueying: ['Lueying','掠影','标注','拼长图','截帧','隐私遮挡'],
    zhaixing: ['Zhaixing','摘星','正文提取','表格','离线保存','数据整理']
})) test('work window command ' + id, () => {
    assert.equal(rows.length, 3)
    for (const term of terms) assert.equal(rank(rows, term)[0]?.id, id, term)
})
