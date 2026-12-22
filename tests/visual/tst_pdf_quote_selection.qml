import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    id: host
    width: 1180
    height: 790
    readonly property string sample: "私有首行\n甲段📚\n乙段 <b>原文</b>\n私有尾行"
    readonly property string excerpt: "甲段📚\n乙段 <b>原文</b>"
    QtObject {
        id: backend
        // Suppress automatic rendering. The page-text state below models
        // an already completed extraction, not an actual PDF engine.
        property bool inspecting: true
        property var tools: []
        property var writes: []
        property string error: ""
        signal pdfReaderReady(string action, var result, string error, string requestId)
        function copyText(text) { writes = writes.concat(text); return error }
        function clearWorkbench(kind) {}
    }
    C.PdfReader { id: pane; controller: backend; outputDirectory: "" }
    TestCase {
        name: "PdfQuoteSelection"
        when: windowShown
        function part(name) {
            const item = findChild(pane, name)
            verify(!!item, name)
            return item
        }
        function showPage() {
            pane.open()
            tryCompare(pane, "opened", true)
            pane.sourcePath = "/private-test-only/阅读 样本.pdf"
            pane.signature = "test-a"
            pane.sizes = [[300, 430], [300, 430]]
            part("pdfSidebarMode").currentIndex = 3
            pane.pageText = host.sample
            pane.textPage = 0
            tryVerify(() => part("pdfCopyPageQuote").visible && part("pdfCopyPageQuote").enabled)
        }
        function init() {
            host.Window.window.width = 1180
            host.Window.window.height = 790
            C.Theme.reduceMotion = true
            backend.writes = []
            backend.error = ""
            showPage()
        }
        function cleanup() {
            pane.close()
            tryCompare(pane, "visible", false)
            tryCompare(pane, "sourcePath", "")
        }
        function selectByDrag(area) {
            const start = host.sample.indexOf(host.excerpt)
            const first = area.positionToRectangle(start)
            const last = area.positionToRectangle(start + host.excerpt.length)
            mousePress(area, Math.round(first.x), Math.round(first.y + first.height / 2))
            mouseMove(area, Math.round(last.x), Math.round(last.y + last.height / 2), 30, Qt.LeftButton)
            mouseRelease(area, Math.round(last.x), Math.round(last.y + last.height / 2))
            compare(area.selectedText, host.excerpt)
        }
        function test_mouseUsesSelectedTextNotSurroundingPage() {
            const area = part("pdfPageTextView")
            const copy = part("pdfCopyPageQuote")
            selectByDrag(area)
            compare(backend.writes.length, 0) // Selection alone never calls the clipboard bridge.
            compare(copy.text, "复制选区和页码")
            mouseClick(copy) // A synthetic clicked() signal would miss focus loss.
            compare(backend.writes, [host.excerpt + "\n\n来源：阅读 样本.pdf，第 1 页"])
            compare(area.selectedText, host.excerpt)
            compare(pane.message, "已复制选中文字和页码")
            // Avoid interpreting a fresh pointer action as a double/triple click.
            wait(Qt.styleHints.mouseDoubleClickInterval + 20)
            const last = area.positionToRectangle(host.sample.length)
            mouseClick(area, Math.round(last.x), Math.round(last.y + last.height / 2))
            compare(area.selectedText, "")
            compare(copy.text, "复制本页和页码")
            pane.textTruncated = true
            mouseClick(copy)
            compare(backend.writes[1], host.sample + "\n\n来源：阅读 样本.pdf，第 1 页\n（本页文字过长，摘录仅含前 50,000 字符）")
        }
        function test_keyboardActivationAndRejectedWrite() {
            const area = part("pdfPageTextView")
            const copy = part("pdfCopyPageQuote")
            const start = host.sample.indexOf(host.excerpt)
            area.forceActiveFocus()
            tryVerify(() => area.activeFocus)
            area.cursorPosition = start
            keyClick(Qt.Key_Right, Qt.ShiftModifier)
            compare(area.selectedText, "甲")
            copy.forceActiveFocus(Qt.TabFocusReason)
            tryVerify(() => copy.activeFocus)
            backend.error = "测试拒绝：剪贴板正忙"
            keyClick(Qt.Key_Space)
            compare(backend.writes, ["甲\n\n来源：阅读 样本.pdf，第 1 页"])
            compare(pane.message, backend.error)
            compare(area.selectedText, "甲")
            backend.error = ""
            keyClick(Qt.Key_Space)
            compare(backend.writes[1], backend.writes[0])
            compare(pane.message, "已复制选中文字和页码")
        }
        function test_pageAndDocumentChangesDiscardSelection() {
            const area = part("pdfPageTextView")
            const copy = part("pdfCopyPageQuote")
            selectByDrag(area)
            pane.goToPage(1)
            verify(!copy.enabled)
            pane.copyPageQuote()
            compare(backend.writes.length, 0)
            // The next page intentionally has identical content.
            pane.textPage = 1
            tryCompare(area, "selectedText", "")
            mouseClick(copy)
            compare(backend.writes, [host.sample + "\n\n来源：阅读 样本.pdf，第 2 页"])
            selectByDrag(area)
            pane.resetDocument()
            verify(!copy.enabled)
            pane.sourcePath = "/elsewhere/另一份.pdf"
            pane.signature = "test-b"
            pane.sizes = [[300, 430]]
            part("pdfSidebarMode").currentIndex = 3
            pane.pageText = host.sample
            pane.textPage = 0
            tryCompare(area, "selectedText", "")
            mouseClick(copy)
            compare(backend.writes[1], host.sample + "\n\n来源：另一份.pdf，第 1 页")
        }
    }
}
