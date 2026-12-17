import QtQuick
import QtQuick.Controls
import QtTest
import "ViewerFixture.js" as Fixture
import "../../desktop/qml" as C

Item {
    id: windowContent
    width: 684
    height: 510
    QtObject {
        id: backend
        property bool inspecting: false
        property var clipboard: []
        function copyText(text) { clipboard = clipboard.concat(text); return "" }
        function localPath(url) { return Fixture.localPath(url) }
    }
    QtObject {
        id: service
        property bool busy: false
        property bool searchBusy: false
        property string opened: ""
        property var extensions: [".txt", ".tsv", ".pdf"]
        property var result: null
        property int generation: 0
        property int requested: 0
        property int canceled: 0
        property var exports: []
        property string rejectSave: ""
        signal ready(var document, string error, string requestPath)
        signal searchReady(var result, string error, real requestId)
        function open(path) { busy = true; opened = path }
        function openView(path, options) { open(path) }
        function clear() { busy = false }
        function searchCollection(paths, needle, id) {
            searchBusy = true
            generation = 0
            result = null
            requested = id
        }
        function cancelCollectionSearch() {
            searchBusy = false
            generation = 0
            result = null
            canceled += 1
        }
        function fulfill(query, rows, ticket = requested) {
            searchBusy = false
            result = {query, files:rows,
                matchCount:rows.filter(row => row.status === "match").length,
                skipCount:rows.filter(row => row.status === "skipped").length, limited:true}
            generation = ticket
            searchReady(result, "", ticket)
        }
        // Fixture, not the production TXT format; the GUI must display and
        // export precisely the returned bytes, with the intended inputs.
        function searchReport(requestId, fileIndices, names, snippets) {
            if (!requestId || requestId !== generation || !result || !fileIndices.length) return ""
            return ["查找摘要", ...fileIndices.map(index => {
                const row = result.files[index]
                if (!row?.hit) return "错误：非匹配项"
                return "文档 " + (index + 1) +
                    (names ? " " + row.name : "") + (snippets ? " " + row.hit.snippet : "")
            })].join("\n") + "\n"
        }
        function saveSearchReport(id, indices, names, snippets, preview, destination) {
            if (rejectSave) return rejectSave
            if (searchReport(id, indices, names, snippets) !== preview) return "查找摘要已变更"
            exports = exports.concat([{id, indices, names, snippets, preview, destination:String(destination)}])
            return ""
        }
    }
    C.DocumentViewer {
        id: viewer
        controller: backend
        service: service
    }
    TestCase {
        name: "ViewerCollectionSummary"
        when: windowShown
        function child(parent, name) {
            const item = findChild(parent, name)
            verify(!!item, name)
            return item
        }
        function click(parent, name) {
            const item = child(parent, name)
            verify(item.visible && item.enabled, name)
            mouseClick(item)
        }
        function searchDialog() {
            click(viewer, "viewerCollectionSearchButton")
            const panel = child(viewer, "viewerCollectionSearch")
            tryCompare(panel, "opened", true)
            return panel
        }
        function summaryDialog(panel) {
            click(panel, "viewerCollectionSummaryButton")
            const summary = child(panel, "viewerCollectionSummary")
            tryCompare(summary, "opened", true)
            verify(summary.valid && panel.visible)
            return summary
        }
        function match(index, name, kind = "text") {
            return {index, name, status:"match",scope:"preview",limited:false,
                hit:{kind,part:0,start:0,matchToken:"c".repeat(64),title:"保密小节",
                    row:2,column:1,snippet:"<img src='/private/path'>关键词 + 私密内容"}}
        }
        function skipped(index) {
            return {index, name:"扫描件.pdf",status:"skipped",scope:"none",limited:true,reason:"pdf"}
        }
        function start(panel, rows = [match(0, "私密.md"), match(1,"清单.tsv","table"), skipped(2)]) {
            panel.query = "关键词"
            verify(panel.startSearch())
            service.fulfill(panel.query, rows)
        }
        function init() {
            windowContent.Window.window.width = 684
            windowContent.Window.window.height = 510
            C.Theme.dark = true
            C.Theme.reduceMotion = true
            backend.clipboard = []
            service.exports = []
            service.rejectSave = ""
            service.canceled = 0
            viewer.show([Fixture.path("/private/私密.md"), Fixture.path("/private/清单.tsv"), Fixture.path("/private/扫描件.pdf")])
            viewer.activate(0)
            service.busy = false
            service.ready({kind:"text", name:"私密.md",path:service.opened,
                           sections:[{title:"标题",text:"不触碰打开的文件或工作区"}]}, "", service.opened)
            tryCompare(viewer, "opened", true)
            verify(viewer.ready)
        }
        function cleanup() {
            viewer.close()
            tryCompare(viewer, "visible", false)
            compare(viewer.files.length, 0)
            compare(service.generation, 0)
            compare(service.searchBusy, false)
        }
        function test_exactAnonymousPreviewAndExplicitOptIns() {
            C.Theme.dark = false
            const panel = searchDialog()
            start(panel)
            const summary = summaryDialog(panel)
            const text = child(summary, "viewerCollectionSummaryPreview")
            const names = child(summary, "viewerCollectionSummaryNames")
            const snippets = child(summary, "viewerCollectionSummarySnippets")
            compare(summary.chosenIndices, [0,1])
            compare(names.checked, false)
            compare(snippets.checked, false)
            compare(text.textFormat, TextEdit.PlainText)
            compare(text.text, "查找摘要\n文档 1\n文档 2\n")
            compare(text.text, summary.previewText)
            verify(!text.text.includes("关键词") && !text.text.includes("/private/"))
            compare(backend.clipboard.length, 0)
            compare(service.exports.length, 0)
            click(summary, "viewerCollectionSummaryNames")
            verify(names.checked && text.text.includes("清单.tsv"))
            verify(!snippets.checked && !text.text.includes("私密内容") && !text.text.includes("/private/"))
            click(summary, "viewerCollectionSummaryNames")
            click(summary, "viewerCollectionSummarySnippets")
            verify(!names.checked && snippets.checked)
            verify(text.text.includes("<img src='/private/path'>") && !text.text.includes("清单.tsv"))
            click(summary, "viewerCollectionSummaryCopy")
            compare(backend.clipboard, [text.text])
            const popup = child(summary, "viewerCollectionSummarySave")
            verify(popup.enabled)
            verify(summary.saveReport(Fixture.url("/tmp/summary-ui-selected.txt")))
            compare(service.exports.length, 1)
            compare(service.exports[0].preview, text.text)
            compare(service.exports[0].indices, [0,1])
            compare(service.exports[0].names, false)
            compare(service.exports[0].snippets, true)
            service.rejectSave = "目标已存在"
            verify(!summary.saveReport(Fixture.url("/tmp/summary-ui-selected.txt")))
            compare(summary.noticeError, true)
            compare(service.exports.length, 1)
            verify(summary.notice.includes("目标已存在"))
            compare(viewer.currentFile, 0)
            compare(service.opened, Fixture.path("/private/私密.md"))
        }
        function test_selectionAndKeyboardOnNarrowDark() {
            windowContent.Window.window.width = 504
            windowContent.Window.window.height = 446
            const panel = searchDialog()
            start(panel)
            const summary = summaryDialog(panel)
            tryCompare(summary, "sideBySide", false)
            compare(summary.activeFocus, true)
            const list = child(summary, "viewerCollectionSummaryRows")
            const copy = child(summary, "viewerCollectionSummaryCopy")
            const save = child(summary, "viewerCollectionSummarySave")
            const close = child(summary, "viewerCollectionSummaryClose")
            verify(list.height >= 36 && copy.visible && save.visible && close.visible)
            list.forceActiveFocus()
            keyClick(Qt.Key_Space)
            compare(summary.chosenIndices, [1])
            compare(summary.previewText, "查找摘要\n文档 2\n")
            verify(!summary.setSelected(2,true))
            click(summary, "viewerCollectionSummaryNone")
            compare(summary.chosenIndices, [])
            compare(summary.previewText, "")
            verify(!copy.enabled && !save.enabled && !summary.copyReport())
            click(summary, "viewerCollectionSummaryAll")
            compare(summary.chosenIndices, [0,1])
            click(summary, "viewerCollectionSummaryNames")
            keyClick(Qt.Key_Escape)
            tryCompare(panel, "visible", true)
            verify(!!panel.report)
            const next = summaryDialog(panel)
            compare(next.includeNames, false)
            compare(next.includeSnippets, false)
            compare(next.chosenIndices, [0,1])
        }
        function test_scopeRevocationAndRevalidation() {
            const panel = searchDialog()
            start(panel)
            const summary = summaryDialog(panel)
            click(summary, "viewerCollectionSummaryNames")
            verify(summary.previewText.includes("清单.tsv"))
            // Independent backend revocation cannot permit stale clipboard or disk writes.
            service.generation = 0
            verify(!summary.copyReport())
            compare(summary.previewText, "")
            verify(summary.noticeError)
            verify(!summary.saveReport(Fixture.url("/tmp/summary-ui-stale.txt")))
            compare(backend.clipboard.length, 0)
            compare(service.exports.length, 0)
            // Real file-list changes close the summary and clear the search/opt-ins.
            viewer.addFiles([Fixture.path("/第四个.txt")])
            compare(panel.summaryRequestId, 0)
            compare(panel.report, null)
            verify(!summary.visible && !summary.previewText)
            compare(summary.includeNames, false)
            verify(!summary.copyReport())
            verify(!panel.openSummary())
            compare(service.canceled, 1)
        }
        function test_zeroMatchesAndCrossSearchReset() {
            const panel = searchDialog()
            const miss = index => ({index, status:"miss", scope:"preview", limited:false})
            start(panel, [miss(0), miss(1), skipped(2)])
            verify(!child(panel, "viewerCollectionSummaryButton").enabled)
            verify(!panel.openSummary())
            start(panel)
            const summary = summaryDialog(panel)
            click(summary, "viewerCollectionSummarySnippets")
            verify(summary.includeSnippets)
            panel.query = "改变查找内容"
            compare(panel.summaryRequestId, 0)
            compare(service.generation, 0)
            verify(!summary.visible && !summary.previewText && !summary.includeSnippets)
            start(panel)
            const fresh = summaryDialog(panel)
            verify(fresh.previewText && !fresh.previewText.includes("关键词"))
            panel.close()
            tryCompare(panel, "visible", false)
            verify(!fresh.visible && !fresh.previewText)
            compare(service.generation, 0)
        }
        function test_allThirtyTwoAndLastRow() {
            viewer.addFiles(Array.from({length:29}, (_, i) => Fixture.path("/附录") + (i + 1) + ".txt"))
            const panel = searchDialog()
            const rows = Array.from({length:32}, (_, i) => match(i, "样例" + i + ".txt"))
            start(panel, rows)
            const summary = summaryDialog(panel)
            compare(summary.chosenIndices.length, 32)
            click(summary, "viewerCollectionSummaryNone")
            verify(summary.setSelected(31, true))
            compare(summary.chosenIndices, [31])
            compare(summary.previewText, "查找摘要\n文档 32\n")
            const list = child(summary, "viewerCollectionSummaryRows")
            list.positionViewAtIndex(31, ListView.Contain)
            tryVerify(() => list.contentY > 0)
            click(summary, "viewerCollectionSummaryCopy")
            compare(backend.clipboard[0], summary.previewText)
        }
    }
}
