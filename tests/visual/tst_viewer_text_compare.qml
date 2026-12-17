import QtQuick
import QtQuick.Controls
import QtTest
import "ViewerFixture.js" as Fixture
import "../../desktop/qml" as C

Item {
    id: surface
    width: 684; height: 510
    QtObject {
        id: controller
        property bool inspecting: false
        function localPath(url) { return Fixture.localPath(url) }
    }
    QtObject {
        id: service
        property bool busy: false
        property string path: ""
        property var extensions: [".md", ".txt", ".csv", ".pdf", ".docx"]
        property var compareCalls: []
        property int cancels: 0
        property int viewerOpens: 0
        signal ready(var document, string error, string requestPath)
        signal compareReady(var result, string error, real requestId)
        function open(next) { path = next; busy = true; viewerOpens += 1 }
        function openView(next, options) { return open(next) }
        function clear() { busy = false }
        function textCompareEligible(file) { return /\.(md|txt|csv)$/i.test(file) }
        function compareText(first, second, id) { compareCalls = compareCalls.concat([{first, second, id}]) }
        function cancelTextCompare() { cancels += 1 }
        function mockReady(text) {
            busy = false
            ready({kind:"text",path,name:"同名.md",sections:[{title:"原文",text}]}, "", path)
        }
    }
    C.DocumentViewer {
        id: viewer
        controller: controller
        service: service
    }
    TestCase {
        name: "ViewerTextCompare"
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
        function header(lineCount = 2, finalNewline = false, encodingLabel = "UTF-8", crlf = 0) {
            const separators = Math.max(0, lineCount - Number(!finalNewline))
            return {encoding:encodingLabel.toLowerCase(), encodingLabel, lineCount, finalNewline,
                    newlineCounts:{lf:separators-crlf, crlf, cr:0}}
        }
        function row(kind, oldLine, newLine, text, fields = {}) {
            return Object.assign({kind,oldLine,newLine,text,clipped:false,hunk:1}, fields)
        }
        function data(rows = [], fields = {}) {
            return Object.assign({kind:"raw-text-lines",schemaVersion:1,left:header(),right:header(),
                rows, added:rows.filter(x => x.kind === "insert").length, removed:rows.filter(x => x.kind === "delete").length,
                sameDecodedText:!rows.length,sameNormalizedText:!rows.length,totalHunks:Number(!!rows.length),
                limited:false,omittedRows:0}, fields)
        }
        function openCompare() {
            tryCompare(viewer,"opened",true)
            const control = child(viewer,"viewerTextCompareButton")
            tryVerify(() => control.x > 0)
            click(viewer,"viewerTextCompareButton")
            tryVerify(() => findChild(viewer,"viewerTextCompare")?.opened === true)
            return child(viewer,"viewerTextCompare")
        }
        function start(comparison, oldIndex = 0, newIndex = 2) {
            verify(comparison.selectPair(oldIndex,newIndex))
            click(comparison,"viewerTextCompareStart")
            verify(comparison.waiting)
            return service.compareCalls[service.compareCalls.length - 1].id
        }
        function init() {
            surface.Window.window.width = 684
            surface.Window.window.height = 510
            C.Theme.dark = true
            C.Theme.reduceMotion = true
            service.compareCalls = []
            service.cancels = 0
            service.viewerOpens = 0
            viewer.show([Fixture.path("/第一个/同名.md"), Fixture.path("/扫描.pdf"), Fixture.path("/第二个/同名.md"), Fixture.path("/办公.docx"), Fixture.path("/source.csv")])
            viewer.activate(0)
            service.mockReady("继续原来的阅读\n定位在这里")
            tryCompare(viewer,"opened",true)
            verify(viewer.ready)
        }
        function cleanup() {
            viewer.close()
            tryCompare(viewer,"visible",false)
            compare(viewer.files.length,0)
            C.Theme.dark = true
            C.Theme.reduceMotion = false
        }
        function test_explicitOnlySupportedPairAndLiteralReadOnly() {
            C.Theme.dark = false
            const q = child(viewer,"viewerQuery")
            q.text = "定位"
            viewer.find(1)
            const original = child(viewer,"viewerText")
            tryCompare(original,"selectedText","定位")
            const comparison = openCompare()
            compare(comparison.oldIndex,-1)
            compare(comparison.newIndex,-1)
            compare(comparison.candidates.map(tab => tab.index),[0,2,4])
            compare(child(comparison,"viewerTextCompareOld").currentIndex,0)
            compare(child(comparison,"viewerTextCompareNew").currentIndex,0)
            verify(!child(comparison,"viewerTextCompareStart").enabled)
            verify(!comparison.selectPair(0,0) && !comparison.selectPair(0,1) && !comparison.selectPair(0,3))
            verify(!comparison.startComparison())
            compare(service.compareCalls.length,0)
            // Use the actual ComboBoxes, with placeholder at index 0.
            child(comparison,"viewerTextCompareOld").forceActiveFocus()
            keyClick(Qt.Key_Down)
            child(comparison,"viewerTextCompareNew").forceActiveFocus()
            keyClick(Qt.Key_Down)
            keyClick(Qt.Key_Down)
            compare(comparison.oldIndex,0)
            compare(comparison.newIndex,2)
            click(comparison,"viewerTextCompareStart")
            const op = service.compareCalls[0]
            compare(op.first,Fixture.path("/第一个/同名.md"))
            compare(op.second,Fixture.path("/第二个/同名.md"))
            service.compareReady(data([
                row("equal",1,1,"共同首行"),
                row("delete",2,0,"<img src='https://example.invalid/assets'>"),
                row("insert",0,2,"新文本\u202e 保持原文记录")
            ]),"",op.id)
            verify(!comparison.waiting && !!comparison.report)
            compare(comparison.report.kind,"raw-text-lines")
            compare(comparison.report.schemaVersion,1)
            compare(comparison.rows.length,3)
            compare(comparison.rows[1].text,"<img src='https://example.invalid/assets'>")
            const list = child(comparison,"viewerTextCompareRows")
            list.forceLayout()
            tryVerify(() => !!list.itemAtIndex(1) && !!list.itemAtIndex(2))
            const oldLine = child(list.itemAtIndex(1),"viewerTextCompareLine")
            const newLine = child(list.itemAtIndex(2),"viewerTextCompareLine")
            compare(oldLine.textFormat,Text.PlainText)
            compare(oldLine.text,"<img src='https://example.invalid/assets'>")
            verify(newLine.text.includes("\\u202E"))
            keyClick(Qt.Key_W,Qt.ControlModifier)
            keyClick(Qt.Key_Tab,Qt.ControlModifier)
            compare(viewer.currentFile,0)
            compare(viewer.files.length,5)
            keyClick(Qt.Key_Escape)
            tryCompare(comparison,"visible",false)
            compare(q.text,"定位")
            compare(original.selectedText,"定位")
            compare(service.viewerOpens,1)
            keyClick(Qt.Key_F,Qt.ControlModifier)
            tryCompare(q,"activeFocus",true)
            compare(q.selectedText,"定位")
        }
        function test_swapCancelStaleReplyThenFreshScope() {
            const comparison = openCompare()
            const first = start(comparison)
            click(comparison,"viewerTextCompareSwap")
            compare(service.cancels,1)
            compare(comparison.oldIndex,2)
            compare(comparison.newIndex,0)
            verify(!comparison.waiting && !comparison.report)
            click(comparison,"viewerTextCompareStart")
            const reverse = service.compareCalls[1]
            verify(reverse.id !== first)
            compare(reverse.first,Fixture.path("/第二个/同名.md"))
            compare(reverse.second,Fixture.path("/第一个/同名.md"))
            service.compareReady(data(),"",first)
            verify(comparison.waiting && !comparison.report)
            click(comparison,"viewerTextCompareCancel")
            compare(service.cancels,2)
            service.compareReady(data(),"",reverse.id)
            verify(!comparison.waiting && !comparison.report)
            const third = start(comparison)
            viewer.addFiles([Fixture.path("/另一文件.txt")])
            compare(service.cancels,3)
            compare(comparison.oldIndex,-1)
            compare(comparison.newIndex,-1)
            verify(!comparison.waiting && comparison.notice.includes("变更"))
            service.compareReady(data(),"",third)
            verify(!comparison.report)
            const current = start(comparison,4,5)
            service.compareReady(data(),"",current)
            compare(comparison.report.left.lineCount,2)
            compare(service.viewerOpens,1)
        }
        function test_metadataWithoutFalseByteEquality() {
            surface.Window.window.width = 540
            surface.Window.window.height = 445
            const comparison = openCompare()
            let request = start(comparison,0,4)
            service.compareReady(data([], {left:header(2,false,"UTF-8"),right:header(2,false,"GB18030",1),
                                           sameDecodedText:false}),"",request)
            const status = child(comparison,"viewerTextCompareStatus")
            verify(status.text.includes("换行符不同"))
            compare(comparison.rows.length,0)
            compare(comparison.report.right.encodingLabel,"GB18030")
            request = start(comparison,0,4)
            service.compareReady(data([], {left:header(2,false),right:header(2,true),
                                           sameDecodedText:false,sameNormalizedText:false}),"",request)
            verify(status.text.includes("末尾换行不同"))
            request = start(comparison,0,4)
            service.compareReady(data(),"",request)
            verify(status.text.includes("不比较文件字节"))
            const body = child(comparison,"viewerTextCompareRows")
            tryVerify(() => body.height > 70)
            verify(child(comparison,"viewerTextCompareClose").visible)
        }
        function test_boundedReportsAndSafeErrors() {
            const comparison = openCompare()
            let request = start(comparison)
            service.compareReady(data(Array.from({length:601},()=>row("delete",1,0,"伪造过量"))),"",request)
            verify(!comparison.report && comparison.failed)
            verify(comparison.notice.includes("不完整"))
            request = start(comparison)
            service.compareReady(null,Fixture.path("/private/never/emit/malformed.txt"),request)
            verify(!comparison.notice.includes("/private/"))
            request = start(comparison)
            service.compareReady(null,"右侧文件超过 4000 行，未进行比较。",request)
            verify(comparison.notice.includes("4000"))
            request = start(comparison)
            const clip = "🐼".repeat(512)
            service.compareReady(data([
                row("delete",1,0,"很长的行"),
                row("insert",0,1,clip,{clipped:true}),
                row("gap",0,0,"",{hunk:2,skippedOld:2,skippedNew:2}),
                row("delete",4,0,"旧第 4 行",{hunk:2}),
                row("insert",0,4,"新第 4 行",{hunk:2})
            ], {left:header(4),right:header(4),totalHunks:2,limited:true}),"",request)
            verify(!!comparison.report && comparison.report.limited)
            compare(comparison.rows[1].text.length,1024)
            compare(comparison.rows[2].skippedOld,2)
        }
        function hunkFixture() {
            return data([
                row("equal",1,1,"长的相同上下文".repeat(34)),
                row("delete",2,0,"旧第一处"),
                row("insert",0,2,"新第一处"),
                row("equal",3,3,"相同行"),
                row("gap",0,0,"",{hunk:2,skippedOld:2,skippedNew:2}),
                row("equal",6,6,"第二组前的共同上下文",{hunk:2}),
                row("delete",7,0,"旧第二处",{hunk:2}),
                row("insert",0,7,"新第二处",{hunk:2}),
                row("equal",8,8,"相同",{hunk:2}),
                row("gap",0,0,"",{hunk:3,skippedOld:1,skippedNew:1}),
                row("equal",10,10,"同",{hunk:3}),
                row("delete",11,0,"旧第三处",{hunk:3}),
                row("insert",0,11,"新第三处",{hunk:3}),
                row("equal",12,12,"结尾相同",{hunk:3})
            ], {left:header(12),right:header(12),totalHunks:3})
        }
        function verifyAnchorInView(comparison) {
            const view = child(comparison,"viewerTextCompareRows")
            tryVerify(() => {
                const item = view.itemAtIndex(comparison.activeAnchorIndex)
                return item && item.y < view.contentY + view.height && item.y + item.height > view.contentY
            })
        }
        function test_hunkNavigationAndFilterContinuity() {
            surface.Window.window.width = 540
            surface.Window.window.height = 445
            const comparison = openCompare()
            const ticket = start(comparison)
            service.compareReady(hunkFixture(),"",ticket)
            const report = comparison.report
            const previous = child(comparison,"viewerTextComparePrevHunk")
            const next = child(comparison,"viewerTextCompareNextHunk")
            const filter = child(comparison,"viewerTextCompareChangesOnly")
            const hunkStatus = child(comparison,"viewerTextCompareHunkStatus")
            const display = child(comparison,"viewerTextCompareDisplayStatus")
            compare(comparison.visibleHunks,[1,2,3])
            compare(comparison.activeVisibleHunk,1)
            compare(comparison.activeAnchorIndex,1)
            compare(comparison.rows.length,14)
            compare(comparison.visibleRows.length,14)
            verify(!previous.enabled && next.enabled && filter.enabled)
            verify(!comparison.stepHunk(-1) && !comparison.stepHunk(0))
            verify(display.text.includes("6 / 6") && display.text.includes("另显示 6 行"))
            click(comparison,"viewerTextCompareNextHunk")
            compare(comparison.activeVisibleHunk,2)
            compare(comparison.activeAnchorIndex,6)
            verifyAnchorInView(comparison)
            click(comparison,"viewerTextCompareChangesOnly")
            verify(comparison.onlyChanges && filter.checked)
            compare(comparison.activeVisibleHunk,2)
            compare(comparison.activeAnchorIndex,2)
            compare(comparison.visibleRows.map(r => r.kind),["delete","insert","delete","insert","delete","insert"])
            compare(comparison.visibleRows.map(r => r.oldLine || r.newLine),[2,2,7,7,11,11])
            compare(comparison.rows.length,14)
            compare(comparison.report,report)
            compare(comparison.report.added,3)
            compare(comparison.report.removed,3)
            verify(hunkStatus.text.includes("2 / 3"))
            verify(display.text.includes("已隐藏 6 行") && display.text.includes("已隐藏 2 条间隔"))
            verifyAnchorInView(comparison)
            const view = child(comparison,"viewerTextCompareRows")
            view.forceActiveFocus()
            keyClick(Qt.Key_Down,Qt.AltModifier)
            compare(comparison.activeVisibleHunk,3)
            verify(!next.enabled && !comparison.stepHunk(1))
            keyClick(Qt.Key_Up,Qt.AltModifier)
            compare(comparison.activeVisibleHunk,2)
            click(comparison,"viewerTextCompareChangesOnly")
            verify(!comparison.onlyChanges && !filter.checked)
            compare(comparison.activeVisibleHunk,2)
            compare(comparison.activeAnchorIndex,6)
            compare(comparison.visibleRows.length,14)
            verifyAnchorInView(comparison)
            compare(service.compareCalls.length,1)
            compare(service.viewerOpens,1)
        }
        function test_hunkCapNeverOffersContextOnlyTail() {
            const comparison = openCompare()
            const ticket = start(comparison)
            const rows = Array.from({length:598}, (_, i) =>
                row("delete",i+1,0,i === 0 ? "🐼".repeat(512) : "源行 " + (i+1), {clipped:i===0}))
            rows.push(row("gap",0,0,"",{hunk:2,skippedOld:2,skippedNew:2}))
            rows.push(row("equal",601,3,"下一组的等值开头，不可作为改动",{hunk:2}))
            service.compareReady(data(rows,{left:header(602),right:header(4),totalHunks:2,
                                           added:1,removed:599,limited:true,omittedRows:2}),"",ticket)
            compare(comparison.rows.length,600)
            compare(comparison.visibleHunks,[1])
            compare(comparison.activeVisibleHunk,1)
            const display = child(comparison,"viewerTextCompareDisplayStatus")
            const nav = child(comparison,"viewerTextCompareHunkStatus")
            verify(nav.text.includes("1 / 1") && nav.text.includes("全文 2"))
            verify(display.text.includes("598 / 600") && display.text.includes("另省略 2") &&
                   display.text.includes("1 个可见长行"))
            verify(!child(comparison,"viewerTextComparePrevHunk").enabled &&
                   !child(comparison,"viewerTextCompareNextHunk").enabled && !comparison.stepHunk(1))
            const list = child(comparison,"viewerTextCompareRows")
            tryCompare(list,"count",600)
            list.forceLayout()
            verify(list.reuseItems && list.contentItem.children.length < 120)
            click(comparison,"viewerTextCompareChangesOnly")
            compare(comparison.visibleRows.length,598)
            compare(comparison.activeVisibleHunk,1)
            compare(comparison.visibleHunks,[1])
            verify(display.text.includes("已隐藏 1 行") && display.text.includes("已隐藏 1 条间隔") &&
                   display.text.includes("另省略 2"))
            compare(service.compareCalls.length,1)
        }
        function test_emptyHunkControlsAndResetOnNewSelection() {
            const comparison = openCompare()
            let ticket = start(comparison)
            service.compareReady(data(),"",ticket)
            verify(!child(comparison,"viewerTextCompareChangesOnly").enabled)
            verify(!child(comparison,"viewerTextComparePrevHunk").enabled)
            verify(!child(comparison,"viewerTextCompareNextHunk").enabled)
            verify(!comparison.setOnlyChanges(true) && !comparison.stepHunk(1))
            compare(comparison.activeVisibleHunk,0)
            compare(comparison.visibleHunks,[])
            compare(comparison.visibleRows,[])
            ticket = start(comparison)
            service.compareReady(hunkFixture(),"",ticket)
            verify(comparison.stepHunk(1) && comparison.setOnlyChanges(true))
            verify(comparison.startComparison())
            verify(comparison.waiting && !comparison.onlyChanges && !comparison.report)
            compare(comparison.activeVisibleHunk,0)
            compare(comparison.visibleRows,[])
            verify(comparison.cancelComparison())
            service.compareReady(hunkFixture(),"",service.compareCalls[service.compareCalls.length-1].id)
            verify(!comparison.report)
            ticket = start(comparison)
            service.compareReady(hunkFixture(),"",ticket)
            verify(comparison.stepHunk(1) && comparison.setOnlyChanges(true))
            verify(comparison.swapSides())
            verify(!comparison.onlyChanges && !comparison.report && !comparison.waiting)
            compare(comparison.activeVisibleHunk,0)
            compare(comparison.visibleHunks,[])
            tryCompare(child(comparison,"viewerTextCompareRows"),"count",0)
            ticket = start(comparison,2,0)
            service.compareReady(hunkFixture(),"",ticket)
            compare(comparison.activeVisibleHunk,1)
            verify(comparison.setOnlyChanges(true) && comparison.stepHunk(1))
            verify(comparison.selectPair(0,4))
            verify(!comparison.onlyChanges && !comparison.report && !comparison.waiting)
            compare(comparison.activeVisibleHunk,0)
            compare(service.compareCalls.length,5)
        }
        function test_viewerSessionResetsReportAndNonce() {
            const comparison = openCompare()
            const first = start(comparison)
            viewer.close()
            tryCompare(viewer,"visible",false)
            compare(service.cancels,1)
            viewer.show([Fixture.path("/第一个/同名.md"),Fixture.path("/第二个/同名.md"),Fixture.path("/扫描.pdf")])
            viewer.activate(0)
            service.mockReady("新会话正文")
            const openedAgain = openCompare()
            const second = start(openedAgain,0,1)
            verify(first !== second)
            service.compareReady(data(),"",first)
            verify(openedAgain.waiting && !openedAgain.report)
            service.compareReady(data(),"",second)
            verify(!!openedAgain.report && !openedAgain.waiting)
            click(openedAgain,"viewerTextCompareClose")
            tryCompare(openedAgain,"visible",false)
            verify(!openedAgain.report)
        }
    }
}
