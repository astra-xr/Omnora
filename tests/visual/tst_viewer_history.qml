import QtQuick
import QtQuick.Controls
import QtTest
import "ViewerFixture.js" as Fixture
import "../../desktop/qml" as C

Item {
    id: scene
    width: 684; height: 530
    QtObject {
        id: engine
        property string path: ""
        property var options: ({})
        property var extensions: [".md", ".csv", ".pdf", ".txt"]
        signal ready(var document, string error, string requestPath)
        function open(file) { path = file; options = ({}) }
        function openView(file, params) { open(file); options = params }
        function clear() { path = ""; options = ({}) }
        function answer(sections, extra = {}) {
            ready(Object.assign({kind: "text", sections, path, name: "同名"}, extra), "", path)
        }
        function page(offset, text, hit = -1, cursor = -1) {
            answer([{title:"分段", text}], {encoding: "utf-8", stream: {
                mode: "text", revision: "checked", offset, start: offset, end: offset + 65536,
                total: 300000, hit, hitOffset: cursor, next: offset + 65536, previous: offset - 65536}})
        }
    }
    QtObject { id: backend; property bool inspecting: false }
    C.DocumentViewer {
        id: view
        controller: backend
        service: engine
    }

    TestCase {
        name: "ViewerHistory"
        when: windowShown
        readonly property string first: Fixture.path("/学习/同名.md")
        readonly property string second: Fixture.path("/工作/同名.md")
        readonly property var chapters: [
            {title: "前言", text: "不应保存这段正文\n".repeat(1800)},
            {title: "章节二", text: "目录\nTLB\nTLB2", outline: [{title:"TLB", offset:3, level:1}]}
        ]
        readonly property var other: [{title: "工作", text: "第二份文档"}]

        function item(name) {
            const object = findChild(view, name)
            verify(!!object, name)
            return object
        }
        function tap(name) {
            const control = item(name)
            tryVerify(() => control.visible && control.enabled, 1000, name)
            waitForRendering(control)
            mouseClick(control)
        }
        function init() {
            view.show([])
            tryCompare(view, "opened", true)
        }
        function cleanup() {
            view.close()
            tryCompare(view, "visible", false)
            compare(view.trail.back.length, 0)
            compare(view.trail.forward.length, 0)
            C.Theme.dark = true
        }

        function test_tabsOutlineAndShortcut_data() {
            return [{tag: "light", dark: false}, {tag: "dark", dark: true}]
        }
        function test_tabsOutlineAndShortcut(data) {
            C.Theme.dark = data.dark
            view.show([first])
            engine.answer(chapters)
            verify(!view.canGoBack && !view.canGoForward)
            const body = item("viewerText")
            tap("viewerNextPage")
            view.reader.restorePosition({page: 1, y: 160})
            tryVerify(() => view.reader.savePosition().y >= 159)
            tap("viewerOutlineToggle")
            const filter = item("viewerOutlineFilter")
            filter.text = "tlb"
            filter.forceActiveFocus()
            keyClick(Qt.Key_Return)
            compare(view.outlineOffset, 3)
            compare(view.part, 1)
            verify(view.canGoBack && !view.canGoForward)
            verify(!JSON.stringify(view.trail).includes("不应保存这段正文"))
            view.load(second)
            engine.answer(other)
            compare(view.trail.back.length, 2)
            tap("viewerHistoryBack")
            compare(engine.path, first)
            compare(view.requested, second)
            verify(view.waiting && view.ready && !view.canGoBack && !view.canGoForward)
            verify(!view.navigateHistory(-1))
            engine.answer(chapters)
            compare(view.requested, first)
            compare(view.outlineOffset, 3)
            compare(view.part, 1)
            verify(view.canGoBack && view.canGoForward)
            item("viewerQuery").forceActiveFocus()
            keyClick(Qt.Key_Left, Qt.AltModifier)
            tryVerify(() => view.waiting)
            engine.answer(chapters)
            compare(view.part, 0)
            tryCompare(view.reader, "page", 1)
            tryVerify(() => view.reader.savePosition().y >= 159)
            keyClick(Qt.Key_Right, Qt.AltModifier)
            tryVerify(() => view.waiting)
            engine.answer(chapters)
            compare(view.outlineOffset, 3)
            tap("viewerHistoryForward")
            compare(engine.path, second)
            engine.answer(other)
            compare(body.text, "第二份文档")
            verify(!view.canGoForward)
        }

        function test_hitsBranchAndNoOp() {
            view.show([first])
            engine.answer(chapters)
            view.query.text = "未命中"
            tap("viewerNextHit")
            verify(!view.canGoBack)
            view.query.text = "TLB"
            tap("viewerNextHit")
            tap("viewerNextHit")
            compare(view.resultIndex, 1)
            const body = item("viewerText")
            compare(body.selectionStart, 7)
            tap("viewerHistoryBack")
            engine.answer(chapters)
            compare(view.resultIndex, 0)
            tryCompare(body, "selectedText", "TLB")
            compare(body.selectionStart, 3)
            verify(view.canGoForward)
            tap("viewerNextHit")
            compare(view.resultIndex, 1)
            verify(!view.canGoForward)
            view.selectEntry(0, -1)
            const depth = view.trail.back.length
            view.selectEntry(0, -1)
            compare(view.trail.back.length, depth)
            view.newSession()
            verify(!view.canGoBack && !view.canGoForward)
        }

        function test_cancelChangedClosedAndForeignReplies() {
            view.show([first])
            engine.answer(chapters)
            view.selectEntry(1, 3)
            view.load(second)
            engine.answer(other)
            tap("viewerHistoryBack")
            engine.ready({sections:chapters}, "", Fixture.path("/其它.md"))
            verify(view.waiting)
            tap("viewerCancelUpdate")
            compare(view.trail.back.length, 2)
            verify(!view.waiting && !view.canGoForward)
            engine.ready({sections:chapters}, "", first)
            compare(view.requested, second)
            tap("viewerHistoryBack")
            engine.answer([{title:"改",text:"已改"},chapters[1]])
            verify(view.errorText.includes("仍停留"))
            compare(view.trail.back.length, 1)
            verify(!view.canGoForward)
            compare(view.requested, second)
            compare(item("viewerText").text, "第二份文档")
            tap("viewerHistoryBack")
            engine.answer(chapters)
            compare(view.requested, first)
            verify(view.canGoForward)
            view.closeCurrent()
            engine.answer(other)
            verify(!view.trail.back.concat(view.trail.forward).some(p => p.key === first))
            verify(!view.canGoBack && !view.canGoForward)
            view.closeCurrent()
            verify(!view.canGoBack && !view.canGoForward)
            view.reopenClosed()
            engine.answer(other)
            verify(!view.canGoBack && !view.canGoForward)
        }

        function test_marksSheetsAndStructure() {
            const sheets = [{title:"表一", rows:[["甲","乙"],["丙","丁"]]}]
            const semantic = [{title:"正文",text:"一\n二\n三",
                blocks:[{kind:"heading", start:0, end:1, level:1},
                        {kind:"paragraph", start:2, end:3},
                        {kind:"heading", start:4, end:5, level:2}]}]
            view.show([first])
            engine.answer(chapters)
            view.reader.restorePosition({page:0, y:145})
            const scrollMark = view.addMark()
            view.reader.reset()
            verify(view.goToMark(scrollMark))
            engine.answer(chapters)
            verify(view.canGoBack)
            tap("viewerHistoryBack")
            engine.answer(chapters)
            tryVerify(() => view.reader.savePosition().y < 1)
            view.show([first])
            engine.answer(semantic)
            view.selectEntry(0, 4)
            const id = view.addMark()
            view.load(Fixture.path("/工作表.csv"))
            engine.answer(sheets, {kind: "table"})
            view.reader.choose(1, 1)
            verify(view.goToMark(id))
            engine.answer(semantic)
            tryCompare(item("viewerSemantic"), "targetBlock", 2)
            tap("viewerHistoryBack")
            engine.answer(sheets, {kind:"table"})
            tryCompare(view.reader, "coordinate", "B2")
            tap("viewerHistoryForward")
            engine.answer(semantic)
            tryCompare(item("viewerSemantic"), "targetBlock", 2)
        }

        function test_streamSeekAndChangedRevision() {
            view.show([Fixture.path("/长文.txt")])
            engine.page(0, "首段")
            view.seek(65536)
            engine.page(65536, "跳转")
            view.query.text = "目标"
            view.find(1)
            engine.page(131072, "定位目标", 2, 131078)
            tap("viewerHistoryBack")
            compare(engine.options.offset, 65536)
            compare(engine.options.revision, "checked")
            engine.page(65536, "跳转")
            tap("viewerHistoryForward")
            compare(engine.options.offset, 131078)
            compare(engine.options.query, "目标")
            engine.page(131072, "定位目标", 2, 131078)
            tryCompare(item("viewerText"), "selectedText", "目标")
            tap("viewerHistoryBack")
            engine.ready({}, "私密诊断信息", engine.path)
            verify(!view.errorText.includes("私密"))
            compare(view.stream.offset, 131072)
            verify(!view.canGoForward)
        }
    }
}
