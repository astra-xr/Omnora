import QtQuick
import QtQuick.Controls
import QtTest
import "ViewerFixture.js" as Fixture
import "../../desktop/qml" as C

Item {
    width: 684
    height: 510
    QtObject {
        id: backend
        property bool inspecting: false
        function localPath(url) { return Fixture.localPath(url) }
    }
    QtObject {
        id: engine
        property bool busy: false
        property bool searchBusy: false
        property string path: ""
        property var options: ({})
        property var extensions: [".md", ".tsv", ".pdf", ".log"]
        property var searches: []
        property int cancels: 0
        signal ready(var document, string error, string requestPath)
        signal searchReady(var result, string error, real requestId)
        function open(next) { busy = true; path = next; options = ({}) }
        function openView(next, params) { open(next); options = params }
        function clear() { busy = false }
        function searchCollection(paths, needle, id) {
            searchBusy = true
            searches = searches.concat([{paths, needle, id}])
        }
        function cancelCollectionSearch() { searchBusy = false; cancels += 1 }
        function resolve(kind, sections, error = "", fields = {}) {
            busy = false
            ready(Object.assign({kind, name: path.split("/").pop(), path, sections}, fields), error, path)
        }
        function send(id, report, error = "") {
            searchBusy = false
            searchReady(report, error, id)
        }
    }
    C.DocumentViewer {
        id: view
        controller: backend
        service: engine
        property int pdfJumps: 0
        onPdfRequested: pdfJumps += 1
    }
    TestCase {
        name: "ViewerCollectionSearch"
        when: windowShown
        function part(base, name) {
            const item = findChild(base, name)
            verify(!!item, name)
            return item
        }
        function click(base, name) {
            const item = part(base, name)
            verify(item.visible && item.enabled, name)
            mouseClick(item)
        }
        function setupCollection() {
            click(view, "viewerCollectionSearchButton")
            const ui = part(view, "viewerCollectionSearch")
            tryCompare(ui, "opened", true)
            return ui
        }
        function start(ui, needle) {
            part(ui, "viewerCollectionQuery").text = needle
            click(ui, "viewerCollectionStart")
            const request = engine.searches[engine.searches.length - 1]
            verify(ui.searching && request.needle === needle)
            return request.id
        }
        function result(query, files) {
            return {query, files, matchCount:files.filter(x => x.status === "match").length,
                    skipCount:files.filter(x => x.status === "skipped").length, limited:files.some(x => x.limited)}
        }
        function match(index, kind, options = {}) {
            return Object.assign({index, name:"ignored.pdf", path:Fixture.path("/never-open/from-worker.md"),
                         status:"match", scope:"preview", limited:false,
                         hit:{kind,part:0,start:0,matchToken:"a".repeat(64),title:"当前章节",snippet:"已完成"}}, options)
        }
        function miss(index) { return {index,status:"miss",scope:"preview",limited:false} }
        function missedPdf(index) { return {index,status:"skipped",scope:"none",limited:false,reason:"pdf",
                                            message:"PDF 请在阅读器内查找"} }
        function init() {
            C.Theme.dark = true
            engine.searches = []
            engine.cancels = 0
            view.pdfJumps = 0
            view.show([Fixture.path("/序.md"), Fixture.path("/看进度.tsv"), Fixture.path("/扫描.pdf")])
            view.activate(0)
            engine.resolve("text", [{title:"序",text:"不要改当前预览"}])
            tryCompare(view, "opened", true)
            verify(view.ready && view.currentFile === 0)
        }
        function cleanup() {
            view.close()
            tryCompare(view, "visible", false)
            compare(view.files.length, 0)
            verify(!engine.searchBusy)
            C.Theme.dark = true
        }
        function test_tableJumpRechecksAndPreservesCurrentFind() {
            C.Theme.dark = false
            const ui = setupCollection()
            const ticket = start(ui, "已完成")
            compare(engine.searches[0].paths, [Fixture.path("/序.md"), Fixture.path("/看进度.tsv"), Fixture.path("/扫描.pdf")])
            const table = match(1, "table", {hit:{kind:"table",part:0,start:3,matchToken:"b".repeat(64),
                                row:2,column:1,title:"第一张表",snippet:"<img src='not-a-resource'>已完成"}})
            engine.send(ticket, result("已完成", [miss(0),table,missedPdf(2)]))
            compare(ui.hits.length, 1)
            compare(ui.hits[0].name, "看进度.tsv")
            compare(ui.report.skipCount, 1)
            compare(view.currentFile, 0)
            click(ui, "viewerCollectionChoose")
            tryCompare(ui, "visible", false)
            compare(engine.path, Fixture.path("/看进度.tsv"))
            compare(engine.options, {match_token:"b".repeat(64)})
            compare(view.currentFile, 0)  // Reread first, no optimistic tab switch.
            engine.resolve("table", [{title:"第一张表",rows:[["科目","状态"],["高数","在做"],["线代","🎁\r\n已完成"]]}])
            tryCompare(view, "currentFile", 1)
            tryVerify(() => view.reader.coordinate === "B3")
            compare(part(view, "viewerCell").text.replace(/\r\n?/g, "\n"), "🎁\n已完成")
            keyClick(Qt.Key_F, Qt.ControlModifier)
            tryCompare(part(view, "viewerQuery"), "activeFocus", true)
            compare(view.pdfJumps, 0)
        }
        function test_continueFromCollectionHit_data() {
            return [{tag:"text", table:false}, {tag:"table", table:true}]
        }
        function test_continueFromCollectionHit(data) {
            const ui = setupCollection(), needle = "目标"
            const ticket = start(ui, needle)
            const hit = {kind:data.table ? "table" : "text", part:0, start:2,
                matchToken:"d".repeat(64), title:"学习", snippet:"😺目标"}
            if (data.table) { hit.row = 0; hit.column = 1 }
            engine.send(ticket, result(needle, [miss(0), match(1, hit.kind, {hit}), missedPdf(2)]))
            verify(ui.selectResult(0))
            engine.resolve(hit.kind, data.table ? [{title:"学习", rows:[["一","😺目标"],["目标","三"]]}] :
                [{title:"学习", text:"😺目标、目标"}])
            tryCompare(view, "currentFile", 1)
            if (data.table) tryCompare(view.reader, "coordinate", "B1")
            else tryCompare(part(view, "viewerText"), "selectedText", needle)
            compare(part(view, "viewerSearchStatus").text, "1/2")
            click(view, "viewerNextHit")
            compare(part(view, "viewerSearchStatus").text, "2/2")
            if (data.table) compare(view.reader.coordinate, "A2")
            else compare(part(view, "viewerText").selectionStart, 5)
        }
        function test_requestRacesAndScopeChange() {
            const ui = setupCollection()
            const old = start(ui, "序")
            click(ui, "viewerCollectionCancel")
            compare(engine.cancels, 1)
            verify(!ui.searching && !ui.report)
            const middle = start(ui, "序")
            view.addFiles([Fixture.path("/附录.md")])
            verify(!ui.searching)
            compare(engine.cancels, 2)
            verify(part(ui, "viewerCollectionStatus").text.includes("已变化"))
            const fresh = start(ui, "序")
            verify(old !== middle && middle !== fresh)
            engine.send(old, result("序", [match(0,"text"),miss(1),missedPdf(2)]))
            verify(ui.searching && !ui.report)
            engine.send(fresh, result("序", [miss(0),miss(1),missedPdf(2),match(3,"text")]))
            compare(ui.hits[0].name, "附录.md")
            keyClick(Qt.Key_Escape)
            tryCompare(ui, "visible", false)
            verify(view.visible && view.currentFile === 0)
        }
        function test_staleAndInvalidResultsCannotMove() {
            const ui = setupCollection()
            const query = "已完成"
            const id = start(ui, query)
            engine.send(id, result(query, [miss(0),match(1,"text"),missedPdf(2)]))
            verify(ui.selectResult(0))
            engine.resolve("text", [{title:"已改变的文档",text:"假的匹配字样"}])
            verify(view.errorText.includes("未切换文档"))
            compare(view.currentFile, 0)
            compare(part(view, "viewerText").text, "不要改当前预览")
            view.openCollectionSearch()
            tryCompare(ui, "opened", true)
            const stale = start(ui, query)
            engine.send(stale, result(query, [miss(0),match(1,"text"),missedPdf(2)]))
            verify(ui.selectResult(0))
            engine.resolve("", [], "源文件已变化")
            verify(view.errorText.includes("未切换文档"))
            compare(view.currentFile, 0)
            view.openCollectionSearch()
            tryCompare(ui, "opened", true)
            const malformed = start(ui, query)
            engine.send(malformed, result(query, [miss(0),match(1,"text"),missedPdf(1)]))
            compare(ui.report, null)
            verify(!ui.selectResult(0))
        }
        function test_fullScopeShowsChosenMatchAndHidesWorkerErrors() {
            view.addFiles(Array.from({length:29}, (_, i) => Fixture.path("/追加") + (i + 1) + ".md"))
            const ui = setupCollection()
            const q = "末尾"
            const ticket = start(ui, q)
            compare(engine.searches[0].paths.length, 32)
            const report = Array.from({length:32}, (_, i) => i === 31 ? match(i,"text") :
                                      i === 2 ? missedPdf(i) : miss(i))
            engine.send(ticket, result(q, report))
            compare(ui.selectedRow, 31)
            const results = part(ui, "viewerCollectionHits")
            tryVerify(() => results.contentY > 0)
            const again = start(ui, "新的词")
            engine.send(again, null, "/private/project/file.txt: 等待超时")
            verify(part(ui, "viewerCollectionStatus").text.includes("超时"))
            verify(!part(ui, "viewerCollectionStatus").text.includes("/private/"))
            compare(ui.report, null)
            verify(!ui.selectResult(0))
        }
        function test_streamProofAndLiteralUtf16() {
            const ui = setupCollection()
            const ticket = start(ui, "词")
            engine.send(ticket, result("词", [miss(0),match(1,"stream",
                {scope:"stream", hit:{kind:"stream",part:0,start:2,matchToken:"c".repeat(64),streamRevision:"rev-a",
                    byteOffset:65536,title:"流式文字",snippet:"😺词"}}),missedPdf(2)]))
            verify(ui.selectResult(0))
            compare(engine.options, {mode:"text",offset:0,encoding:"auto",revision:"rev-a",
                                    query:"词",direction:1,match_token:"c".repeat(64)})
            engine.resolve("text", [{title:"文字节选",text:"😺词与释义"}], "",
                {layout:"stream-text",stream:{mode:"text",hit:2,hitOffset:65536,revision:"rev-a",
                    offset:65536,canSearch:true,next:-1,previous:0,total:65550}})
            tryCompare(view, "currentFile", 1)
            const body = part(view,"viewerText")
            tryCompare(body, "selectedText", "词")
            compare(view.streamByteMatch, 65536)
        }
    }
}
