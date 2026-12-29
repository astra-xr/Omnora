import QtQuick
import QtQuick.Controls
import QtTest
import "ViewerFixture.js" as Fixture
import "../../desktop/qml" as C

Item {
    width: 684; height: 510
    QtObject {
        id: backend
        property bool inspecting: false
        function localPath(url) { return Fixture.localPath(url) }
    }
    QtObject {
        id: engine
        property bool busy: false
        property string opened: ""
        property var args: ({})
        property var encodingOptions: ["auto", "utf-8", "gb18030", "big5"]
        property var extensions: [".md", ".json", ".xlsx", ".pdf"]
        signal ready(var document, string error, string requestPath)
        function open(path) { busy = true; opened = path; args = ({}) }
        function openView(path, options) { open(path); args = options }
        function clear() { busy = false; opened = ""; args = ({}) }
        function resolve(kind, sections, error = "", fields = {}) {
            busy = false
            ready(Object.assign({kind, name: "测试文件", path: opened, sections}, fields), error, opened)
        }
        function page(text, stream) {
            resolve("text", [{title: "文本", text}], "", {encoding: "utf-8", encodingLabel: "UTF-8",
                encodingOptions, stream: Object.assign({mode: "text", offset: 0, start: 0, end: 65536, total: 500000,
                    revision: "stable", next: 65536, previous: -1, hit: -1, hitOffset: -1, canSearch: true}, stream)})
        }
    }
    C.DocumentViewer {
        id: view
        controller: backend
        service: engine
        property string routed: ""
        onPdfRequested: path => routed = path
    }
    TestCase {
        name: "DocumentViewer"
        when: windowShown
        function part(name) {
            const item = findChild(view, name)
            verify(!!item, name)
            return item
        }
        function tap(name) {
            const item = part(name)
            verify(item.visible && item.enabled, name)
            mouseClick(item)
        }
        function choose(name, index) {
            wait(60)
            const dropdown = part(name)
            tap(name)
            tryCompare(dropdown.popup, "opened", true)
            tryVerify(() => dropdown.popup.contentItem.itemAtIndex(index) !== null)
            mouseClick(dropdown.popup.contentItem.itemAtIndex(index))
            tryCompare(dropdown.popup, "visible", false)
        }
        function init() {
            view.textSize = 16
            view.routed = ""
            backend.inspecting = false
            view.show([])
            tryCompare(view, "opened", true)
        }
        function cleanup() {
            C.Theme.dark = true
            view.close()
            tryCompare(view, "visible", false)
            if (view.suspended) view.newSession()
            compare(view.requested, "")
            compare(view.choices, [])
            compare(view.preview, {})
        }
        function test_view() {
            view.load(Fixture.path("/样例.json"))
            engine.resolve("text", [{title: "JSON 缩进", text: "A <b>标题</b> 页表\n共两处页表"},
                                    {title: "JSON 原文", text: '["source"]'}])
            tryCompare(view, "ready", true)
            const body = part("viewerText")
            compare(body.textFormat, TextEdit.PlainText)
            verify(body.readOnly)
            compare(body.text, "A <b>标题</b> 页表\n共两处页表")
            keyClick(Qt.Key_F, Qt.ControlModifier)
            const query = part("viewerQuery")
            tryCompare(query, "activeFocus", true)
            query.text = "页表"
            tap("viewerNextHit")
            compare(body.selectedText, "页表")
            compare(view.matches.length, 2)
            query.forceActiveFocus()
            keyClick(Qt.Key_Return, Qt.ShiftModifier)
            compare(view.resultIndex, 1)
            tap("viewerLarger")
            compare(body.font.pixelSize, 18)
            tap("viewerSmaller")
            const sections = part("viewerSections")
            sections.forceActiveFocus()
            keyClick(Qt.Key_Down)
            tryCompare(view, "part", 1)
            compare(body.text, '["source"]')
            tap("viewerNextHit")
            compare(view.matches.length, 2)
            compare(view.part, 0)
            choose("viewerSearchScope", 1)
            view.part = 1
            tap("viewerNextHit")
            compare(view.matches.length, 0)
            tap("viewerClose")
        }
        function test_cells() {
            view.load(Fixture.path("/示例.xlsx"))
            engine.resolve("table", [{title: "表", rows: [["行1", "3"], ["行2", "<a>原值</a>"]]},
                                     {title: "表二", rows: []}])
            tryCompare(view, "ready", true)
            const cell = part("viewerCell")
            compare(cell.textFormat, TextEdit.PlainText)
            compare(cell.text, "行1")
            part("viewerQuery").text = "原值"
            tap("viewerNextHit")
            compare(cell.text, "<a>原值</a>")
            const grid = part("viewerGrid")
            grid.forceActiveFocus()
            keyClick(Qt.Key_Left)
            compare(cell.text, "行2")
            // Settle the table viewport after keyboard navigation before hit testing.
            verify(waitForPolish(grid.Window.window, 2000))
            mouseClick(grid, 92, 15)
            compare(cell.text, "行1")
            const sections = part("viewerSections")
            tap("viewerSections")
            tryCompare(sections.popup, "opened", true)
            tryVerify(() => sections.popup.contentItem.itemAtIndex(1) !== null)
            mouseClick(sections.popup.contentItem.itemAtIndex(1))
            tryCompare(view, "part", 1)
            compare(cell.text, "")
            view.part = 0
            compare(cell.text, "行1")
        }
        function test_multipleAndCancel() {
            view.show([Fixture.path("/first.md"), Fixture.path("/second.json")])
            verify(!view.waiting)
            compare(engine.opened, "")
            const files = part("viewerFiles")
            tryCompare(files, "count", 2)
            tryVerify(() => files.itemAtIndex(1) !== null)
            mouseClick(files.itemAtIndex(1))
            compare(engine.opened, Fixture.path("/second.json"))
            tap("viewerCancel")
            verify(!engine.busy)
            engine.resolve("text", [{title: "过期", text: "不要显示"}])
            verify(!view.ready)
            tryVerify(() => files.itemAtIndex(0) !== null)
            mouseClick(files.itemAtIndex(0))
            engine.resolve("text", [{title: "阅读", text: "标题"}])
            compare(part("viewerText").text, "标题")
            choose("viewerSessionFiles", 1)
            compare(part("viewerText").text, "")
            compare(view.files.length, 2)
            compare(engine.opened, Fixture.path("/second.json"))
        }
        function test_failuresAndPdf() {
            view.show([Fixture.path("/incompatible.doc")])
            compare(engine.opened, Fixture.path("/incompatible.doc"))
            engine.resolve("", [], "格式不支持")
            compare(view.errorText, "格式不支持")
            verify(!view.ready)
            backend.inspecting = true
            view.load(Fixture.path("/a.pdf"))
            engine.resolve("pdf", [])
            verify(view.pdfCard && view.visible)
            tap("viewerLaunchPdf")
            verify(view.visible && view.errorText.includes("PDF"))
            compare(view.routed, "")
            backend.inspecting = false
            view.load(Fixture.path("/b.pdf"))
            engine.resolve("pdf", [])
            verify(view.visible && view.pdfCard)
            tap("viewerLaunchPdf")
            tryCompare(view, "visible", false)
            compare(view.routed, Fixture.path("/b.pdf"))
            verify(view.suspended)
            compare(view.files.length, 3)
            view.show([Fixture.path("/main-selection-is-not-imported.md")])
            verify(view.visible && view.waiting)
            compare(engine.opened, Fixture.path("/b.pdf"))
            engine.resolve("pdf", [])
            verify(view.pdfCard)
            compare(view.files.length, 3)
        }
        function test_dropFilter() {
            for (const url of ["http://host/a.md", "file://host/a.md", "file:////host/a.md",
                               "file:///%2Fhost/a.md", Fixture.url("/if%20ok.md")]) {
                const ok = url.includes("ok")
                compare(view.receive([Fixture.url("/folder/first.txt"), url]), ok)
                verify(!view.waiting)
                compare(view.choices.length, ok ? 2 : 0)
                compare(!!view.errorText, !ok)
            }
            compare(view.choices[1], Fixture.path("/if ok.md"))
            verify(view.receive([Fixture.url("/A%20B.md")]))
            compare(view.choices.length, 3)
            compare(engine.opened, "")
            view.activate(2)
            compare(engine.opened, Fixture.path("/A B.md"))
            keyClick(Qt.Key_Escape)
            tryCompare(view, "visible", false)
            verify(!engine.busy)
        }
        function test_sessionPreservesViewOnlyAfterRereading_data() {
            return [{tag: "dark", dark: true}, {tag: "light", dark: false}]
        }
        function test_sessionPreservesViewOnlyAfterRereading(data) {
            C.Theme.dark = data.dark
            const docs = [{title: "目录", text: "标题"}, {title: "正文", text: "甲\n".repeat(12001)}]
            view.show([Fixture.path("/阅读.md")])
            engine.resolve("text", docs)
            view.part = 1
            view.zoom(4)
            view.query.text = "甲"
            view.wholeSearch = false
            part("viewerNextPage").clicked()
            const previousPage = view.reader.page
            verify(previousPage > 0)
            view.reader.restorePosition({page: previousPage, y: 130})
            tryVerify(() => view.reader.savePosition().y >= 129)
            const previousY = view.reader.savePosition().y
            verify(view.receive([Fixture.url("/%E9%98%85%E8%AF%BB.md"), Fixture.url("/数据.json")]))
            compare(view.choices, [Fixture.path("/阅读.md"), Fixture.path("/数据.json")])
            compare(view.requested, Fixture.path("/阅读.md"))
            compare(view.reader.page, previousPage)
            part("viewerQuery").forceActiveFocus()
            keyClick(Qt.Key_Tab, Qt.ControlModifier)
            tryCompare(view, "requested", Fixture.path("/数据.json"))
            verify(!view.ready && view.waiting)
            engine.ready({kind:"text", name:"旧", path:Fixture.path("/阅读.md"), sections:docs}, "", Fixture.path("/阅读.md"))
            verify(!view.ready && view.waiting)
            engine.resolve("text", [{title:"源", text:"新版"}])
            compare(view.part, 0)
            compare(view.query.text, "")
            compare(view.textSize, 16)
            part("viewerQuery").forceActiveFocus()
            keyClick(Qt.Key_Tab, Qt.ControlModifier | Qt.ShiftModifier)
            tryCompare(view, "requested", Fixture.path("/阅读.md"))
            verify(!view.ready)
            engine.resolve("text", docs)
            compare(view.part, 1)
            compare(view.query.text, "甲")
            compare(view.textSize, 20)
            compare(view.wholeSearch, false)
            tryCompare(view.reader, "page", previousPage)
            tryVerify(() => Math.abs(view.reader.savePosition().y - previousY) < 1)
            compare(view.matches, [])
            tap("viewerCloseFile")
            compare(view.choices, [Fixture.path("/数据.json")])
            engine.resolve("text", [{title:"源", text:"新版"}])
            tap("viewerReopenFile")
            compare(engine.opened, Fixture.path("/阅读.md"))
            engine.resolve("text", [{title:"已变化", text:"不同内容"}])
            compare(view.part, 0)
            compare(view.query.text, "")
            compare(view.textSize, 16)
            compare(part("viewerText").text, "不同内容")
            verify(view.viewNotice.includes("变化"))
            tap("viewerNewSession")
            compare(view.choices, [])
            verify(!view.ready && !view.canReopen)
        }
        function test_resumeFindAcrossDocuments_data() {
            return [{tag:"text-tab", table:false, reopen:false}, {tag:"sheet-reopen", table:true, reopen:true}]
        }
        function test_resumeFindAcrossDocuments(data) {
            const a = Fixture.path(data.table ? "/甲.xlsx" : "/甲.txt"), b = Fixture.path("/乙.txt")
            const content = data.table ?
                [{title:"表甲",rows:[["词"]]}, {title:"表乙",rows:[["x","词二"],["词三"]]}] :
                [{title:"前言",text:"😺词"}, {title:"正文",text:"二词，三词。"}]
            const kind = data.table ? "table" : "text"
            view.show([a])
            view.addFiles([b])
            engine.resolve(kind, content)
            view.query.text = "词"
            tap("viewerNextHit")
            tap("viewerNextHit")
            compare(part("viewerSearchStatus").text, "2/3")
            compare(view.part, 1)
            view.query.forceActiveFocus()
            if (data.reopen) tap("viewerCloseFile")
            else keyClick(Qt.Key_Tab, Qt.ControlModifier)
            compare(engine.opened, b)
            engine.resolve("text", [{title:"不同文档",text:"词不相干"}])
            compare(view.query.text, "")
            if (data.reopen) tap("viewerReopenFile")
            else {
                view.query.forceActiveFocus()
                keyClick(Qt.Key_Tab, Qt.ControlModifier | Qt.ShiftModifier)
            }
            compare(engine.opened, a)
            verify(!view.ready && view.waiting)
            engine.resolve(kind, content)
            compare(view.part, 1)
            compare(view.query.text, "词")
            compare(part("viewerSearchStatus").text, "2/3")
            if (data.table) tryCompare(view.reader, "coordinate", "B1")
            else tryCompare(part("viewerText"), "selectionStart", 1)
            tap("viewerNextHit")
            compare(part("viewerSearchStatus").text, "3/3")
            if (data.table) compare(view.reader.coordinate, "A2")
            else compare(part("viewerText").selectionStart, 4)
            tap("viewerPreviousHit")
            compare(part("viewerSearchStatus").text, "2/3")
        }
        function test_resumeFindChangedPreview() {
            const a = Fixture.path("/单词.txt"), b = Fixture.path("/乙.txt")
            view.show([a])
            view.addFiles([b])
            engine.resolve("text", [{title:"笔记",text:"词、词、词"}])
            view.query.text = "词"
            tap("viewerNextHit")
            tap("viewerNextHit")
            view.stepFile(1)
            engine.resolve("text", [{title:"笔记",text:"乙"}])
            view.stepFile(1)
            engine.resolve("text", [{title:"笔记",text:"词、词、新"}])
            verify(view.viewNotice.includes("变化"))
            compare(view.query.text, "")
            compare(part("viewerSearchStatus").text, "")
            compare(part("viewerText").selectedText, "")
        }
        function test_resumeStreamFind_data() {
            return [{tag:"span", moved:false}, {tag:"mismatched-byte", moved:true}]
        }
        function test_resumeStreamFind(data) {
            const a = Fixture.path("/流.log"), b = Fixture.path("/乙.txt")
            // Each CRLF normalises to one UTF-16 unit. The UTF-8 byte
            // position and the text selection index are deliberately different.
            const prefix = "a\r\n".repeat(21844) + "x"
            const start = 21844 * 2 + 1, hitByte = 65533, needle = "NEEDLE"
            const page = {hit:start, hitOffset:hitByte, end:65539}
            view.show([a])
            view.addFiles([b])
            engine.page(prefix + "NEE", {})
            view.query.text = needle
            tap("viewerNextHit")
            engine.page(prefix + needle, page)
            compare(part("viewerText").selectedText, needle)
            view.stepFile(1)
            engine.resolve("text", [{title:"乙",text:"第二份"}])
            view.stepFile(1)
            compare(engine.opened, a)
            if (!data.moved) {
                compare(engine.args.revision, "stable")
                compare(engine.args.query, needle)
                compare(engine.args.direction, 1)
                compare(engine.args.offset, hitByte)
            }
            // Same displayed text can contain duplicate matches. Never resume
            // at a different byte position based solely on a matching preview.
            engine.page(prefix + needle, Object.assign({}, page, {hitOffset:hitByte + (data.moved ? 1 : 0)}))
            if (data.moved) {
                verify(view.waiting)
                compare(engine.args, {})
                engine.page(prefix + "NEE", {})
                verify(view.viewNotice.includes("旧位置"))
                compare(view.query.text, "")
                compare(part("viewerText").selectedText, "")
                return
            }
            verify(!view.waiting)
            compare(view.streamByteMatch, hitByte)
            compare(view.streamMatch, start)
            compare(part("viewerSearchStatus").text, "已定位")
            tryCompare(part("viewerText"), "selectedText", needle)
            tap("viewerNextHit")
            compare(engine.args.offset, hitByte + 1)
            compare(engine.args.query, needle)
        }
        function test_sessionCancelAndStreamRevision() {
            view.show([Fixture.path("/log.txt")])
            engine.page("第一段", {})
            view.changeView("text", "gb18030")
            engine.page("第一段", {})
            view.seek(65536)
            engine.page("第二段", {offset:65536, start:65536, end:131072, previous:0})
            view.query.text = "探针"
            view.zoom(2)
            view.addFiles([Fixture.path("/别的.txt")])
            view.stepFile(1)
            compare(engine.opened, Fixture.path("/别的.txt"))
            view.closeCurrent()
            compare(view.choices, [Fixture.path("/log.txt")])
            compare(engine.opened, Fixture.path("/log.txt"))
            compare(engine.args.mode, "text")
            compare(engine.args.encoding, "gb18030")
            compare(engine.args.offset, 65536)
            compare(engine.args.revision, "stable")
            engine.ready({}, "后台已停止", Fixture.path("/别的.txt"))
            verify(view.waiting)
            engine.page("第二段", {offset:65536, start:65536, end:131072, previous:0})
            compare(view.query.text, "探针")
            compare(view.textSize, 18)
            compare(part("viewerText").text, "第二段")
            view.reopenClosed()
            engine.resolve("text", [{title:"其它", text:"别的文档"}])
            view.stepFile(-1)
            compare(engine.args.revision, "stable")
            engine.resolve("", [], "预览源已变化")
            verify(view.waiting && !view.ready)
            compare(engine.opened, Fixture.path("/log.txt"))
            compare(engine.args, {})
            engine.page("改变后的第一页", {revision:"changed"})
            compare(view.query.text, "")
            compare(view.encoding, "auto")
            compare(view.textSize, 16)
            compare(part("viewerText").text, "改变后的第一页")
        }
        function test_sessionBoundAndActiveLoadAfterRemoval() {
            view.show([Fixture.path("/a.md")])
            verify(engine.busy)
            view.addFiles([Fixture.path("/a.md"), Fixture.path("/dir/../a.md"), ...Array.from({length:40}, (_, i) => Fixture.path("/文件") + i + ".txt")])
            compare(view.choices.length, 32)
            compare(view.requested, Fixture.path("/a.md"))
            verify(view.sessionNotice.includes("32"))
            view.closeCurrent()
            compare(view.requested, Fixture.path("/文件0.txt"))
            verify(view.waiting)
            engine.ready({kind:"text", name:"旧", path:Fixture.path("/a.md"), sections:[{title:"错", text:"错"}]}, "", Fixture.path("/a.md"))
            verify(!view.ready && view.waiting)
            engine.resolve("text", [{title:"新", text:"新"}])
            compare(part("viewerText").text, "新")
            view.reopenClosed()
            compare(engine.opened, Fixture.path("/a.md"))
            compare(view.choices[0], Fixture.path("/a.md"))
            compare(view.choices.length, 32)
            verify(!view.canReopen)
        }
        function test_longLines() {
            const a = "a".repeat(11999), b = "中".repeat(230000)
            view.show([Fixture.path("/长文.md")])
            engine.resolve("text", [{title: "原文", text: a + "🎁" + b + "尾部"}])
            const body = part("viewerText")
            compare(body.text.length, a.length)
            tap("viewerNextPage")
            verify(body.text.startsWith("🎁"))
            tap("viewerPreviousPage")
            const query = part("viewerQuery")
            query.text = "a🎁中"
            tap("viewerNextHit")
            compare(body.selectedText, query.text)
            query.text = "尾部"
            tap("viewerNextHit")
            compare(body.selectedText, "尾部")
            verify(view.reader.page > 18 && body.text.length <= 12000)
            query.text = "aaaa"
            tap("viewerNextHit")
            compare(view.reader.page, 0)
            compare(body.selectedText, "aaaa")
        }
        function test_largeSheet() {
            C.Theme.dark = false
            view.show([Fixture.path("/data.xlsx")])
            const rows = []
            for (let i = 0; i < 300; ++i)
                rows.push(Array(100).fill(""))
            rows[299][99] = "甲\n乙"
            engine.resolve("table", [{title: "总表", rows: rows}])
            const grid = part("viewerGrid")
            tryVerify(() => grid.height > 60)
            part("viewerQuery").text = "乙"
            tap("viewerNextHit")
            compare(view.reader.coordinate, "CV300")
            compare(part("viewerCell").text, "甲\n乙")
            tryVerify(() => grid.contentX > 12000 && grid.contentY > 9200)
            verify(view.reader.count < 20)
            keyClick(Qt.Key_Escape)
            tryCompare(view, "visible", false)
            view.show([Fixture.path("/empty.txt")])
            engine.resolve("text", [{title: "原文", text: ""}])
            verify(view.ready)
            compare(view.reader.page, 0)
            compare(part("viewerText").text, "")
        }
        function test_outlineZoomAndWholeSearch() {
            const leading = "🙂".repeat(6200) + "\n"
            view.show([Fixture.path("/小说.epub")])
            engine.resolve("text", [
                {title: "序", text: leading + "预备章\n共同一句", outline: [
                    {title: "预备章", offset: leading.length, level: 1}
                ]},
                {title: "<img src=x>第二章", text: "今天，共同一句"},
                {title: "尾声", text: "终点"}
            ])
            tryCompare(view, "ready", true)
            waitForRendering(part("viewerOutlineToggle"))
            tap("viewerOutlineToggle")
            tryCompare(view, "outlineOpen", true)
            const list = part("viewerOutlineList")
            tryCompare(list, "count", 4)
            tryVerify(() => list.itemAtIndex(1) !== null)
            // Expansion exposes the model before the adjacent reader has
            // finished resizing. Click only once the new layout is on screen.
            waitForRendering(list)
            mouseClick(list.itemAtIndex(1))
            compare(view.outlineOffset, leading.length)
            compare(view.reader.page, 1)
            verify(part("viewerText").text.startsWith("🙂"))
            mouseClick(list.itemAtIndex(2))
            compare(view.part, 1)
            compare(part("viewerText").text, "今天，共同一句")
            keyClick(Qt.Key_F, Qt.ControlModifier)
            const field = part("viewerQuery")
            tryCompare(field, "activeFocus", true)
            field.text = "共同"
            keyClick(Qt.Key_Return)
            compare(view.part, 0)
            compare(part("viewerText").selectedText, "共同")
            compare(view.matches.length, 2)
            compare(part("viewerSearchStatus").text, "1/2")
            keyClick(Qt.Key_Return)
            compare(view.part, 1)
            compare(part("viewerSearchStatus").text, "2/2")
            keyClick(Qt.Key_Equal, Qt.ControlModifier)
            compare(view.textSize, 18)
            compare(part("viewerText").selectedText, "共同")
            compare(part("viewerZoomReset").text, "113%")
            keyClick(Qt.Key_0, Qt.ControlModifier)
            compare(view.textSize, 16)
        }
        function test_outlineFilterNavigation() {
            C.Theme.dark = false
            const title = "连线 ＴＣＰ " + "章节".repeat(30) + "<img src=x>"
            view.show([Fixture.path("/复习.epub")])
            engine.resolve("text", [
                {title: "绪论", text: "一\n连线 tcp", outline: [{title:"连线 tcp", offset:2, level:2}]},
                {title: "网络", text: "🙂连接\n" + title, outline: [
                    {title:"连接", offset:2, level:1}, {title, offset:5, level:2}]}
            ])
            waitForRendering(part("viewerOutlineToggle"))
            tap("viewerOutlineToggle")
            const field = part("viewerOutlineFilter"), list = part("viewerOutlineList")
            tryCompare(list, "count", 5)
            verify(!field.activeFocus)
            waitForRendering(field)
            tap("viewerOutlineFilter")
            tryCompare(field, "activeFocus", true)
            field.text = "ｔＣp　 连线"
            tryCompare(list, "count", 2)
            compare(part("viewerOutlineCount").text, "2/5")
            compare(list.currentIndex, 0)
            keyClick(Qt.Key_Down)
            compare(list.currentIndex, 1)
            compare(view.part, 0)
            compare(view.outlineOffset, -1)
            tryVerify(() => !!list.currentItem)
            compare(list.currentItem.text, title)
            compare(list.currentItem.modelData.path, "网络 › 连接")
            compare(list.currentItem.modelData.number, 5)
            keyClick(Qt.Key_Return)
            compare(view.part, 1)
            compare(view.outlineOffset, 5)
            compare(part("viewerText").cursorPosition, 5)
            verify(list.currentItem.highlighted && field.activeFocus)
            keyClick(Qt.Key_Up)
            compare(list.currentIndex, 0)
            compare(view.part, 1)
            keyClick(Qt.Key_Return)
            compare(view.part, 0)
            compare(view.outlineOffset, 2)
            keyClick(Qt.Key_F, Qt.ControlModifier)
            tryCompare(view.query, "activeFocus", true)
            compare(view.query.text, "")
            view.query.text = "连线"
            keyClick(Qt.Key_Return)
            compare(view.matches.length, 2)
            compare(field.text, "ｔＣp　 连线")
            waitForRendering(field)
            tap("viewerOutlineFilter")
            tryCompare(field, "activeFocus", true)
            field.text = "不存在"
            tryCompare(list, "count", 0)
            compare(list.currentIndex, -1)
            verify(part("viewerOutlineEmpty").visible)
            keyClick(Qt.Key_Return)
            compare(part("viewerText").selectedText, "连线")
            keyClick(Qt.Key_Escape)
            tryCompare(list, "count", 5)
            verify(view.visible)
            compare(field.text, "")
            compare(view.query.text, "连线")
        }
        function test_outlineFilterScroll() {
            const headings = Array.from({length:120}, (_, i) => ({
                title:"第" + i + "章 " + (i % 2 ? "考试" : "其他") + " 长标题 ".repeat(12) + "<img src=x>",
                offset:i * 2, level:i % 4 + 1}))
            view.show([Fixture.path("/长文.epub")])
            engine.resolve("text", [{title:"笔记", text:"a\n".repeat(120), outline:headings}])
            waitForRendering(part("viewerOutlineToggle"))
            tap("viewerOutlineToggle")
            const field = part("viewerOutlineFilter"), list = part("viewerOutlineList")
            waitForRendering(field)
            tap("viewerOutlineFilter")
            tryCompare(field, "activeFocus", true)
            field.text = "考试"
            tryCompare(list, "count", 60)
            for (let i = 0; i < 50; ++i) keyClick(Qt.Key_Down)
            compare(list.currentIndex, 50)
            compare(view.outlineOffset, -1)
            const tip = findChild(list.currentItem, "viewerOutlineTip")
            tryCompare(tip, "opened", true)
            compare(tip.contentItem.textFormat, Text.PlainText)
            verify(tip.contentItem.text.includes(headings[101].title))
            keyClick(Qt.Key_Return)
            compare(view.outlineOffset, 202)
            tryCompare(tip, "visible", false)
            keyClick(Qt.Key_Escape)
            tryCompare(list, "count", 121)
            compare(list.currentIndex, 102)
            verify(list.currentItem.highlighted)
            tryVerify(() => list.currentItem.y >= list.contentY - 1 &&
                list.currentItem.y + list.currentItem.height <= list.contentY + list.height + 1)
            mouseClick(list.currentItem)
            verify(list.activeFocus)
            keyClick(Qt.Key_Down)
            compare(list.currentIndex, 103)
            keyClick(Qt.Key_Return)
            compare(view.outlineOffset, 204)
        }
        function test_outlineFilterLifecycle() {
            const sheets = [{title:"第一页", rows:[["1"]]}, {title:"收支 ２０２６", rows:[["2"]]}]
            view.show([Fixture.path("/数据.xlsx")])
            view.addFiles([Fixture.path("/其他.xlsx")])
            engine.resolve("table", sheets)
            waitForRendering(part("viewerOutlineToggle"))
            tap("viewerOutlineToggle")
            const field = part("viewerOutlineFilter"), list = part("viewerOutlineList")
            waitForRendering(field)
            tap("viewerOutlineFilter")
            tryCompare(field, "activeFocus", true)
            field.text = "2026"
            tryCompare(list, "count", 1)
            tryVerify(() => !!list.itemAtIndex(0))
            mouseClick(list.itemAtIndex(0))
            compare(view.part, 1)
            compare(view.outlineOffset, -1)
            compare(part("viewerCell").text, "2")
            tap("viewerOutlineClear")
            compare(field.text, "")
            compare(list.currentIndex, 1)
            verify(field.activeFocus)
            field.text = "2026"
            tap("viewerOutlineToggle")
            compare(field.text, "")
            tap("viewerOutlineToggle")
            waitForRendering(field)
            tap("viewerOutlineFilter")
            tryCompare(field, "activeFocus", true)
            field.text = "2026"
            keyClick(Qt.Key_Tab, Qt.ControlModifier)
            tryCompare(view, "requested", Fixture.path("/其他.xlsx"))
            engine.resolve("table", sheets)
            compare(field.text, "")
            compare(view.part, 0)
            tap("viewerOutlineToggle")
            tryCompare(list, "count", 2)
            verify(!field.activeFocus)
            keyClick(Qt.Key_Tab, Qt.ControlModifier | Qt.ShiftModifier)
            tryCompare(view, "requested", Fixture.path("/数据.xlsx"))
            engine.resolve("table", sheets)
            tryCompare(list, "count", 2)
            compare(list.currentIndex, 1)
            compare(field.text, "")
            compare(view.part, 1)
            verify(list.currentItem.highlighted)
        }
        function test_crossSheetSearch() {
            view.show([Fixture.path("/多表.xlsx")])
            engine.resolve("table", [
                {title: "会计", rows: [["x"], ["x 1"]]},
                {title: "统计", rows: [["", "x 2"]]}
            ])
            part("viewerQuery").text = "x"
            tap("viewerPreviousHit")
            compare(view.part, 1)
            compare(view.reader.coordinate, "B1")
            compare(part("viewerCell").text, "x 2")
            tap("viewerPreviousHit")
            compare(view.part, 0)
            compare(view.reader.coordinate, "A2")
            compare(part("viewerCell").text, "x 1")
        }
        function test_streamPagingSearchFallback() {
            C.Theme.dark = false
            view.show([Fixture.path("/日志.log")])
            engine.page("第一段日志", {})
            compare(part("viewerStreamPosition").text, "0 B–64.0 KiB / 488.3 KiB")
            verify(!part("viewerStreamPrev").enabled)
            tap("viewerStreamNext")
            compare(engine.args, {mode: "text", offset: 65536, encoding: "auto", query: "", revision: "stable", direction: 1})
            compare(part("viewerText").text, "第一段日志")
            tap("viewerCancelUpdate")
            engine.page("取消后不能覆盖", {offset: 65536, previous: 0, next: 131072})
            compare(part("viewerText").text, "第一段日志")
            tap("viewerStreamNext")
            engine.page("第二段日志", {offset: 65536, previous: 0, next: 131072})
            compare(part("viewerText").text, "第二段日志")
            tap("viewerStreamPrev")
            engine.resolve("", [], "源文件已变动，请重新打开")
            compare(part("viewerText").text, "第二段日志")
            verify(view.errorText.includes("重新打开"))
            choose("viewerEncoding", 2)
            compare(engine.args.encoding, "gb18030")
            engine.page("编码改了 · 第一段", {encoding: "gb18030"})
            compare(view.encoding, "gb18030")
            const field = part("viewerQuery")
            field.text = "针尖"
            tap("viewerNextHit")
            compare(engine.args.query, "针尖")
            compare(engine.args.offset, 0)
            engine.page("😺针尖在这里", {offset: 458752, previous: 393216, next: -1, hit: 2, hitOffset: 461345})
            verify(!part("viewerStreamNext").enabled)
            compare(view.streamMatch, 2)
            compare(part("viewerText").selectedText, "针尖")
            compare(part("viewerSearchStatus").text, "已定位")
            tap("viewerNextHit")
            compare(engine.args.offset, 461346)
            engine.page("", {hit: -1})
            compare(part("viewerSearchStatus").text, "文件内未找到")
            compare(part("viewerText").text, "😺针尖在这里")
            tap("viewerPreviousHit")
            compare(engine.args.offset, 461345)
            compare(engine.args.direction, -1)
            engine.page("🎉针尖在这一段", {offset: 196608, previous: 131072, next: -1, hit: 2, hitOffset: 198055})
            compare(part("viewerText").selectedText, "针尖")
            choose("viewerFallback", 2)
            compare(engine.args.mode, "hex")
            engine.page("00001000   AA FF  ..", {mode: "hex", canSearch: false})
            compare(part("viewerText").text, "00001000   AA FF  ..")
            verify(!part("viewerSearchScope").visible)
            verify(part("viewerEncoding").visible)
            field.text = "FF"
            tap("viewerNextHit")
            verify(!view.waiting)
            compare(part("viewerText").selectedText, "FF")
            // Override from hex when automatic encoding selection misfires.
            choose("viewerEncoding", 1)
            compare(engine.args, {mode: "text", offset: 0, encoding: "utf-8", query: "", revision: "stable", direction: 1})
            engine.page("源文件大于搜索预算", {canSearch: false})
            verify(!part("viewerSearchScope").visible)
            field.text = "预算"
            tap("viewerNextHit")
            verify(!view.waiting)
            compare(part("viewerText").selectedText, "预算")
            choose("viewerFallback", 0)
            compare(engine.args.mode, "auto")
            compare(engine.args.revision, "")
        }
        function test_cappedMatches() {
            view.show([Fixture.path("/many.txt")])
            engine.resolve("text", [{title: "原文", text: "x".repeat(7000)}])
            part("viewerQuery").text = "x"
            tap("viewerNextHit")
            compare(view.matches.length, 5000)
            compare(part("viewerSearchStatus").text, "1/5000+")
            tap("viewerPreviousHit")
            compare(part("viewerSearchStatus").text, "5000/5000+")
        }
        function test_semanticLayoutIsInert() {
            const parts = [
                {kind: "heading", text: "<img src=https://example.com/test.png>标题", level: 1},
                {kind: "paragraph", text: "这只是纯文字，不加载链接。"},
                {kind: "quote", text: "这是引用"},
                {kind: "listItem", text: "真实目录"},
                {kind: "table", text: "列甲\t列乙\n行一\t单元格"},
                {kind: "pre", text: "    console.log('不能执行')"}
            ]
            let content = ""
            const blocks = [], headings = []
            for (const part of parts) {
                if (content) content += "\n"
                const start = content.length
                content += part.text
                blocks.push({kind: part.kind, start, end: content.length, level: part.level})
                if (part.kind === "heading")
                    headings.push({offset: start, title: part.text, level: part.level})
            }
            view.show([Fixture.path("/排版.docx")])
            engine.resolve("text", [{title: "正文", text: content, outline: headings, blocks}])
            const semantic = part("viewerSemantic")
            tryCompare(semantic, "visible", true)
            const list = part("viewerSemanticList")
            tryCompare(list, "count", 7)
            tryVerify(() => !!list.itemAtIndex(0)?.item)
            const header = findChild(list.itemAtIndex(0).item, "viewerSemanticHeading")
            compare(header.text, parts[0].text)
            verify(header.font.pixelSize > view.textSize)
            compare(header.textFormat, TextEdit.PlainText)
            tryVerify(() => !!list.itemAtIndex(4)?.item)
            const cellItem = list.itemAtIndex(4)
            const cell = findChild(cellItem.item, "viewerSemanticCell")
            compare(cell.text, "列甲")
            compare(cell.textFormat, TextEdit.PlainText)
            verify(cell.width > 40)
            tap("viewerOutlineToggle")
            const outline = part("viewerOutlineList")
            tryVerify(() => outline.itemAtIndex(1) !== null)
            wait(60)
            mouseClick(outline.itemAtIndex(1))
            tryCompare(view, "outlineOffset", 0)
            compare(semantic.targetBlock, 0)
            const field = part("viewerQuery")
            field.text = "单元格"
            tap("viewerNextHit")
            verify(!semantic.visible)
            compare(part("viewerText").selectedText, "单元格")
            tap("viewerLayoutToggle")
            tryCompare(semantic, "visible", true)
            compare(semantic.targetBlock, 5)
        }
    }
}
