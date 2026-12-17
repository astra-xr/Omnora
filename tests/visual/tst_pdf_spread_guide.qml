import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    id: sandbox
    width: 684
    height: 510
    property string context: "selection-1"
    property url landscapePng
    property url portraitPng

    // A pair of test-only images for exercising QML geometry. The native
    // app check separately uses real PDFs/CropBox/Rotate and the worker.
    Rectangle {
        id: wide
        width: 240; height: 120
        color: "#F3E5BC"
        Rectangle { x: 20; y: 20; width: 62; height: 80; color: "#9A342E" }
        Rectangle { x: 158; y: 20; width: 62; height: 80; color: "#4B679A" }
    }
    Rectangle { id: tall; x: 320; width: 120; height: 240; color: "#E4EBF7" }

    QtObject {
        id: worker
        property bool busy: false
        property var calls: []
        property int cancels: 0
        property string sourceVersion: "a".repeat(64)
        signal ready(string kind, real id, var result, string error)
        function previewSpread(path, page, id, expected) {
            busy = true
            calls = calls.concat([{path, page, id, expected}])
        }
        function cancel() { cancels += 1; busy = false }
        function finish(index, options = {}) {
            const op = calls[index]
            if (index === calls.length - 1) busy = false
            const isPortrait = options.portrait === true
            const result = Object.assign({
                page:op.page, total:3, width:isPortrait ? 120 : 240,
                height:isPortrait ? 240 : 120, orientation:isPortrait ? "other" : "landscape",
                image:String(isPortrait ? sandbox.portraitPng : sandbox.landscapePng), revision: sourceVersion
            }, options.result || {})
            ready(options.kind || "pdf", op.id, result, options.error || "")
        }
    }
    C.PdfSpreadGuide {
        id: guide
        service: worker
        currentRevision: sandbox.context
    }
    SignalSpy { id: applied; target: guide; signalName: "confirmed" }

    TestCase {
        name: "PdfSpreadGuide"
        when: windowShown
        function capture(fixture, name) {
            const url = Qt.resolvedUrl(name)
            let path = decodeURIComponent(String(url).slice(7))
            if (/^\/[A-Za-z]:\//.test(path)) path = path.slice(1)
            grabImage(fixture).save(path)
            return url
        }
        function initTestCase() {
            sandbox.landscapePng = capture(wide, "pdf-guide-fixture-wide.png")
            sandbox.portraitPng = capture(tall, "pdf-guide-fixture-tall.png")
            wide.visible = false
            tall.visible = false
        }
        function init() {
            sandbox.Window.window.width = 684
            sandbox.Window.window.height = 510
            sandbox.context = "selection-1"
            C.Theme.dark = true
            C.Theme.reduceMotion = true
            worker.busy = false
            worker.calls = []
            worker.cancels = 0
            applied.clear()
        }
        function cleanup() {
            if (guide.visible) guide.close()
            tryCompare(guide, "visible", false)
            C.Theme.dark = true
        }
        function part(name) {
            const item = findChild(guide, "pdfSpreadGuide" + name)
            verify(!!item, "pdfSpreadGuide" + name)
            return item
        }
        function click(name) {
            const action = part(name)
            verify(action.visible && action.enabled, name)
            mouseClick(action)
        }
        function show(cut = 47, order = "left_first", policy = "reject") {
            verify(guide.show("/only-local/双页扫描.pdf", cut, order, policy, sandbox.context))
            tryCompare(guide, "opened", true)
            verify(guide.waiting && !guide.canApply)
            const last = worker.calls[worker.calls.length - 1]
            compare(last.page, 0)
            compare(last.expected, "")
            compare(last.path, "/only-local/双页扫描.pdf")
        }
        function waitForImage() { tryCompare(guide, "imageReady", true) }
        function near(a, b, tolerance = 0.4) {
            verify(Math.abs(a - b) <= tolerance, String(a) + " ≈ " + String(b))
        }
        function test_visibleGeometryAndKeyboard() {
            C.Theme.dark = false
            sandbox.Window.window.width = 530
            sandbox.Window.window.height = 445
            show(50, "right_first")
            worker.ready("csv", worker.calls[0].id, {}, "")
            verify(guide.waiting)
            worker.finish(0)
            waitForImage()
            const image = part("Image")
            const paint = part("Paint")
            const line = part("CutLine")
            compare(guide.pageNumber, 1)
            compare(guide.pageCount, 3)
            compare(part("LeftOrder").ordinal, 2)
            compare(part("RightOrder").ordinal, 1)
            verify(part("Order").text.includes("右"))
            near(paint.width, image.paintedWidth)
            near(paint.height, image.paintedHeight)
            near(line.height, paint.height)
            near(paint.x, image.x + (image.width - paint.width) / 2)
            near(paint.y, image.y + (image.height - paint.height) / 2)
            const pointer = part("Pointer")
            mousePress(pointer, Math.round(pointer.width * .5), 30)
            mouseMove(pointer, Math.round(pointer.width * .72), 30)
            mouseRelease(pointer, Math.round(pointer.width * .72), 30)
            near(guide.cutPercent, 72, 0.6)
            near(line.x + line.width / 2, paint.width * guide.cutPercent / 100)
            const before = guide.cutPercent
            verify(part("Slider").activeFocus)
            keyClick(Qt.Key_Right)
            near(guide.cutPercent, before + 1, 0.11)
            compare(worker.calls.length, 1)  // No render every time the seam moves.
            verify(guide.setCut(1000))
            compare(guide.cutPercent, 90)
            verify(guide.setCut(-10))
            compare(guide.cutPercent, 10)
            verify(!guide.setCut(Infinity))
            verify(part("Apply").visible && part("Close").enabled)
        }
        function test_applyIsExplicitRechecksAndKeepsPrecision() {
            show(42.125)
            worker.finish(0)
            waitForImage()
            compare(guide.cutPercent, 42.125)
            click("Apply")
            verify(guide.waiting && !guide.canApply && !guide.canAdjust)
            compare(applied.count, 0)
            compare(worker.calls[1].page, 0)
            compare(worker.calls[1].expected, worker.sourceVersion)
            verify(!guide.setCut(61))
            worker.finish(1)
            tryCompare(guide, "visible", false)
            compare(applied.count, 1)
            compare(Array.from(applied.signalArguments[0]), [42.125, "selection-1"])
            compare(worker.cancels, 1)
            verify(!guide.pageView && !guide.pending)
        }
        function test_nonLandscapeSemanticsAndPhysicalPageRequests() {
            show(35, "left_first", "keep")
            worker.finish(0, {portrait:true})
            waitForImage()
            verify(!part("CutLine").visible && !part("Slider").enabled && !part("Apply").enabled)
            verify(part("Status").text.includes("保留整页"))
            click("Next")
            compare(worker.calls[1].page, 1)
            compare(worker.calls[1].expected, worker.sourceVersion)
            verify(!guide.imageReady && !guide.canApply)
            worker.finish(1)
            waitForImage()
            compare(guide.pageNumber, 2)
            compare(guide.cutPercent, 35)
            verify(part("CutLine").visible)
            keyClick(Qt.Key_Escape)
            tryCompare(guide, "visible", false)
            compare(applied.count, 0)

            show(78, "left_first", "reject")
            worker.finish(2, {portrait:true})
            waitForImage()
            verify(part("Status").text.includes("停止"))
            compare(guide.cutPercent, 78)
            verify(!guide.canApply && !guide.applyCut())
        }
        function test_mismatchAndAnchorRevisionRevoke() {
            show()
            worker.finish(0)
            waitForImage()
            verify(guide.applyCut())
            worker.finish(1, {result:{width:250}})  // Same source hash but changed visible geometry.
            verify(guide.failed && !guide.canApply && !guide.imageReady)
            compare(applied.count, 0)
            click("Retry")
            compare(worker.calls[2].expected, worker.sourceVersion)
            worker.finish(2)
            waitForImage()
            verify(guide.applyCut())
            sandbox.context = "external tool / input / parameter change"
            compare(worker.cancels, 1)
            verify(!guide.current && !guide.canApply && !guide.waiting)
            verify(part("Status").text.includes("变更"))
            worker.finish(3)
            compare(applied.count, 0)
            verify(guide.visible)
        }
        function test_shaMismatchRemoteImageAndCancelRace() {
            show()
            worker.finish(0, {result:{image:"https://example.invalid/not-local.png"}})
            verify(guide.failed && !guide.imageReady && !guide.canApply)
            compare(String(part("Image").source), "")
            click("Retry")
            worker.finish(1)
            waitForImage()
            click("Next")
            worker.finish(2, {result:{revision:"b".repeat(64)}})
            verify(guide.failed && !guide.imageReady)
            compare(applied.count, 0)
            keyClick(Qt.Key_Escape)
            tryCompare(guide, "visible", false)

            show()
            worker.finish(2)  // Old valid-looking reply must not steal the new preview.
            verify(guide.waiting && !guide.imageReady)
            worker.finish(3)
            waitForImage()
            verify(guide.applyCut())
            keyClick(Qt.Key_Escape)
            tryCompare(guide, "visible", false)
            worker.finish(4)
            compare(applied.count, 0)
        }
    }
}
