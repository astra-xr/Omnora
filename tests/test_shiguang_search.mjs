import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'

const source = name => readFileSync(new URL('../desktop/qml/' + name, import.meta.url), 'utf8')
const rank = new Function(source('ToolSearch.js').replace(/^\.pragma library\s*/, '') + '\nreturn rank')()
test('single Shiguang command and platform aliases', () => {
    const entries = [...source('Main.qml').matchAll(/\{id: "network", label: qsTr\("([^"]+)"\), keywords: qsTr\("([^"]+)"\)/g)]
    assert.equal(entries.length, 1)
    const [,label,keywords] = entries[0]
    for (const term of ['拾光','B站','哔哩哔哩','抖音','BV','批量下载','分 P','字幕','断点续传','BiliGlow','Shiguang','网络媒体']) {
        assert.equal(rank([{id:'network',label,keywords}],term)[0]?.id,'network',term)
    }
})
