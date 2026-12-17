import QtQuick
import QtQuick.Controls
import QtTest
import "ViewerFixture.js" as Fixture
import "../../desktop/qml" as C

Item {
    width: 624; height: 500
    QtObject {
        id: service
        property string path: ""
        property var options: ({})
        property int reads: 0
        property var extensions: [".md", ".csv", ".pdf", ".txt"]
        signal ready(var document, string error, string requestPath)
        function open(file) { ++reads; path = file; options = ({}) }
        function openView(file, params) { open(file); options = params }
        function clear() { path = ""; options = ({}) }
        function answer(kind, sections, extra = {}) {
            ready(Object.assign({kind, sections, path, name: path.split("/").pop()}, extra), "", path)
        }
        function fail(error) { ready({}, error, path) }
        function chunk(text, sample = {}) {
            answer("text", [{title: "分段原文", text}], {canStream: true, encoding: "utf-8",
                stream: Object.assign({mode: "text", revision: "stable", offset: 65536, start: 65536,
                    end: 131072, total: 300000, next: 131072, previous: 0, hit: -1}, sample)})
        }
    }
    QtObject {
        id: backend
        property bool inspecting: false
        function localPath(url) { return Fixture.localPath(url) }
    }
    C.DocumentViewer {
        id: view
        service: service
        controller: backend
        property string pdf: ""
        onPdfRequested: path => pdf = path
    }

    TestCase {
        name: "ViewerMarks"
        when: windowShown

        function obj(name, root = view) {
            const found = findChild(root, name)
            verify(!!found, name)
            return found
        }
        function tap(name, root = view) {
            const found = obj(name, root)
            tryVerify(() => found.visible && found.enabled, 1000, name)
            waitForRendering(found)
            mouseClick(found)
        }
        function record(id) { return view.marks.find(row => row.id === id) }
        function init() {
            view.pdf = ""
            view.show([])
            tryCompare(view, "opened", true)
        }
        function cleanup() {
            const dialog = obj("viewerMarksDialog")
            dialog.close()
            view.close()
            tryCompare(view, "visible", false)
            view.newSession()
            compare(view.marks, [])
            C.Theme.dark = true
        }

        function test_displayAndJump_data() {
            return [{tag:"light", dark:false}, {tag:"dark", dark:true}]
        }
        function test_displayAndJump(data) {
            C.Theme.dark = data.dark
            const a = Fixture.path("/secret/first/同名.md"), b = Fixture.path("/secret/second/同名.md")
            const original = [
                {title:"目录", text:"并非标记内容"},
                {title:"正文", text:"原内容仅用于查看\n".repeat(1900)}
            ]
            view.show([a,b])
            view.load(a)
            service.answer("text", original)
            view.part = 1
            view.zoom(4)
            tryVerify(() => view.reader.starts.length > 1)
            view.reader.turn(1)
            view.query.text = "查询不会写进标记"
            waitForRendering(obj("viewerText"))
            view.reader.restorePosition({page: 1, y: 72})
            tryVerify(() => view.reader.savePosition().y > 70)

            tap("viewerMarksButton")
            const dialog = obj("viewerMarksDialog")
            tryCompare(dialog, "opened", true)
            const field = obj("viewerMarkLabel")
            field.text = "<b>原位置</b>"
            tap("viewerAddMark")
            compare(view.marks.length, 1)
            const first = view.marks[0].id
            verify(record(first).location.y > 70)
            compare(record(first).part, 1)
            verify(!JSON.stringify(record(first)).includes("并非标记内容"))
            verify(!JSON.stringify(record(first)).includes("查询不会"))
            const list = obj("viewerMarkList")
            tryCompare(list, "count", 1)
            tryVerify(() => list.itemAtIndex(0) !== null)
            const name = obj("viewerMarkTitle", list.itemAtIndex(0))
            compare(name.text, "<b>原位置</b>")
            compare(name.textFormat, Text.PlainText)
            tap("viewerMarkRename", list.itemAtIndex(0))
            field.text = "章节二"
            tap("viewerAddMark")
            compare(record(first).title, "章节二")
            tap("viewerMarksClose")
            tryCompare(dialog, "visible", false)

            view.load(b)
            service.answer("text", [{title:"第二文档", text:"另一份原文"}])
            const second = view.addMark("")
            verify(second > first)
            verify(view.markRows[0].subtitle.startsWith("文件 2 · 同名.md"))
            verify(view.markRows[1].subtitle.startsWith("文件 1 · 同名.md"))
            verify(!JSON.stringify(view.markRows).includes("/secret"))

            tap("viewerMarksButton")
            tryCompare(dialog, "opened", true)
            tryCompare(list, "count", 2)
            tryVerify(() => list.itemAtIndex(1) !== null)
            const reads = service.reads
            tap("viewerMarkJump", list.itemAtIndex(1))
            compare(service.path, a)
            compare(service.reads, reads + 1)
            verify(!view.ready && view.waiting)
            service.answer("text", original)
            tryCompare(view, "part", 1)
            tryCompare(view.reader, "page", 1)
            tryVerify(() => view.reader.savePosition().y > 70)
            compare(view.textSize, 20)
            compare(view.query.text, "")
            tryCompare(dialog, "visible", false)

            view.closeCurrent()
            service.answer("text", [{title:"第二文档", text:"另一份原文"}])
            verify(!view.markRows[1].open)
            const before = service.reads
            verify(!view.goToMark(first))
            compare(service.reads, before)
            view.reopenClosed()
            service.answer("text", original)
            verify(view.markRows[1].open)
            verify(view.goToMark(first))
            service.answer("text", [{title:"已更改", text:"新内容"}])
            verify(view.viewNotice.includes("未跳"))
            verify(record(first).stale)
            compare(view.part, 0)
            compare(view.textSize, 16)
            verify(view.deleteMark(first))
            compare(view.marks.length, 1)
            view.newSession()
            compare(view.marks, [])
        }

        function test_tableAndStructure() {
            view.show([Fixture.path("/工作簿.csv"), Fixture.path("/章节.md")])
            view.load(Fixture.path("/工作簿.csv"))
            const sheets = [{title:"表一", rows:[["盐"]]},
                            {title:"另表", rows:[["一","二"], ["三","四"],["五","目标"]]}]
            service.answer("table", sheets)
            view.part = 1
            view.reader.choose(2, 1)
            compare(view.reader.coordinate, "B3")
            const cell = view.addMark()
            compare(record(cell).where, "表 2 · B3")
            const section = {title:"正文", text:"前言\n段落\n最后",
                             blocks:[{kind:"heading",start:0,end:2,level:1},
                                     {kind:"paragraph",start:3,end:5},
                                     {kind:"heading",start:6,end:8,level:2}]}
            view.load(Fixture.path("/章节.md"))
            service.answer("text", [section])
            const semantic = obj("viewerSemantic")
            tryVerify(() => semantic.blocks.length === 3)
            verify(semantic.jump(6))
            const block = view.addMark()
            compare(record(block).location.selected, 2)
            verify(view.goToMark(cell))
            service.answer("table", sheets)
            tryCompare(view.reader, "coordinate", "B3")
            verify(view.goToMark(block))
            service.answer("text", [section])
            tryCompare(semantic, "targetBlock", 2)
        }

        function test_streamStaleAndPdfHandoff() {
            view.show([Fixture.path("/log.txt"), Fixture.path("/纸.pdf")])
            view.load(Fixture.path("/log.txt"))
            service.chunk("旧的文件内容")
            const saved = view.addMark()
            compare(record(saved).where, "纯文本分段 · 字节 65536")
            view.load(Fixture.path("/纸.pdf"))
            service.answer("pdf", [])
            verify(view.pdfCard)
            compare(view.addMark("PDF 自有书签"), 0)
            verify(view.launchPdf())
            tryCompare(view, "visible", false)
            compare(view.pdf, Fixture.path("/纸.pdf"))
            compare(view.marks.length, 1)
            view.show([Fixture.path("/不会加入.txt")])
            service.answer("pdf", [])
            verify(view.goToMark(saved))
            compare(service.path, Fixture.path("/log.txt"))
            compare(service.options.offset, 65536)
            compare(service.options.revision, "stable")
            service.chunk("旧的文件内容")
            verify(!record(saved).stale)
            verify(view.goToMark(saved))
            service.fail("源文件已变化")
            verify(view.waiting)
            compare(service.options, {})
            service.chunk("新内容", {revision:"new", offset:0})
            verify(record(saved).stale)
            compare(view.stream.offset, 0)
            verify(view.viewNotice.includes("无法核对"))
        }

        function test_limitAndCleanup() {
            view.show([Fixture.path("/示例.md")])
            service.answer("text", [{title:"项", text:"可查看"}])
            for (let i = 0; i < 48; ++i) verify(view.addMark("字".repeat(80)) > 0)
            compare(view.marks.length, 48)
            compare(view.marks[0].title.length, 64)
            compare(view.addMark(), 0)
            view.close()
            tryCompare(view, "visible", false)
            compare(view.marks, [])
        }
    }
}
