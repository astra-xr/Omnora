import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/AllToolsState.js" as State
import "../../desktop/qml/WorkspaceIntakeBatch.js" as IntakeBatch

Item {
    id: root
    width: 760
    height: 570
    property var paths: []
    property double epoch: 0
    onPathsChanged: ++epoch
    property int orderApplications: 0
    readonly property var selection: State.inputProfile(paths, path => backend.inputMetadata(path))
    property var previews: []
    property var removals: []
    property var moves: []
    property var conflicts: []
    property int intakeInvoked: 0
    property bool temporaryBatch: false
    property int canvasWidth: width

    QtObject {
        id: backend
        property var tools: []
        property bool inspecting: false
        // In-place counters do not invalidate the QML snapshot binding.
        readonly property var io: ({calls: 0})
        function inputMetadata(path) {
            ++io.calls
            if (path.includes("/gone/")) return {}
            if (path.includes("/folders/")) return {directory: true, suffix: "PDF"}
            if (path.includes("/unchecked/")) return {file: true, bytes: 12}
            return {file: true, suffix: path.includes(".") ? path.split(".").pop().toUpperCase() : "", bytes: 12}
        }
    }

    Rectangle { anchors.fill: parent; color: C.Theme.canvas }
    C.AllToolsCanvas {
        id: canvas
        width: root.canvasWidth
        height: root.height
        controller: backend
        files: root.paths
        inputProfile: root.selection
        conflictRows: root.conflicts
        intakeBatchActive: root.temporaryBatch
        onIntakeBatchRequested: ++root.intakeInvoked
        inputContext: root.epoch
        onOrderRequested: paths => {
            ++root.orderApplications
            root.paths = paths
        }
        onPreviewRequested: path => root.previews = root.previews.concat([path])
        onRemoveRequested: index => {
            root.removals = root.removals.concat([index])
            root.paths = root.paths.filter((_, i) => i !== index)
        }
        onMoveRequested: (from, to) => {
            root.moves = root.moves.concat([[from,to]])
            const paths = root.paths.slice()
            paths.splice(to, 0, paths.splice(from, 1)[0])
            root.paths = paths
        }
        onClearRequested: root.paths = []
    }

    TestCase {
        name: "WorkspaceInputFilter"
        when: windowShown

        function child(item, name) {
            const value = findChild(item, name)
            verify(!!value, name)
            return value
        }
        function queue() { return child(canvas, "allToolsInputQueue") }
        function query() { return child(canvas, "workspaceInputQuery") }
        function scope() { return child(canvas, "workspaceInputFilterMode") }
        function numbers() { return canvas.visibleInputs.map(row => row.source) }
        function reset() { child(canvas, "workspaceClearInputFilter").clicked() }
        function row(position) {
            const list = queue()
            list.forceLayout()
            list.positionViewAtIndex(position, ListView.Center)
            tryVerify(() => !!list.itemAtIndex(position), 1000, "visible queue row " + position)
            return list.itemAtIndex(position)
        }
        function init() {
            root.paths = []
            root.previews = []
            root.removals = []
            root.moves = []
            root.conflicts = []
            root.intakeInvoked = 0
            root.orderApplications = 0
            root.temporaryBatch = false
            root.canvasWidth = root.width
            C.Theme.dark = true
            wait(0)
            backend.io.calls = 0
            // Duplicate names are intentionally in different private roots.
            root.paths = ["/secret-one/报告[1].PDF", "/folders/分类.PDF", "/secret-two/报告[1].PDF",
                          "/others/README", "/gone/遗失.PDF", "/unchecked/元数据缺失", "/others/café.txt"]
            tryCompare(queue(), "count", 7)
        }
        function test_searchLiteralKeyboardAndMetadata() {
            const original = root.paths.slice()
            compare(backend.io.calls, original.length)
            query().forceActiveFocus()
            keyClick(Qt.Key_C)
            compare(query().text, "c")
            compare(numbers(), [6])
            query().text = "[1].pDf"
            compare(numbers(), [0, 2])
            compare(child(canvas, "workspaceInputFilterCount").text, "显示 2 / 共 7 项")
            verify(child(canvas, "workspaceInputFilterScope").visible)
            query().text = "secret-two"
            compare(numbers(), [])
            verify(child(canvas, "workspaceNoMatchingInputs").visible)
            query().text = ".*"
            compare(numbers(), [])
            query().text = "CAFE\u0301"
            compare(numbers(), [6])
            reset()
            compare(numbers(), [0, 1, 2, 3, 4, 5, 6])
            compare(root.paths, original)
            compare(backend.io.calls, original.length)
        }
        function test_typeFiltersNarrowLight() {
            root.canvasWidth = 264
            C.Theme.dark = false
            scope().activated(1)
            const suffix = child(canvas, "workspaceInputSuffix")
            tryVerify(() => suffix.visible)
            suffix.text = ".pdf"
            compare(numbers(), [0, 2])
            suffix.text = ""
            compare(numbers(), [0, 2, 6])
            scope().activated(2)
            compare(numbers(), [1])
            scope().activated(3)
            compare(numbers(), [3])
            scope().activated(4)
            compare(numbers(), [4, 5])
            tryVerify(() => query().width >= 48 && scope().mapToItem(canvas, scope().width, 0).x <= canvas.width)
            verify(child(canvas, "workspaceClearInputFilter").visible)
            compare(backend.io.calls, root.paths.length)
            reset()
            compare(numbers().length, 7)
        }
        function test_actionsUseOriginalRowOrder() {
            query().text = "报告[1]"
            const selected = row(1)
            compare(selected.sourceIndex, 2)
            compare(child(selected, "workspaceInputRowNumber").text, "3")
            const name = child(selected, "workspaceInputBasename")
            compare(name.text, "报告[1].PDF")
            name.forceActiveFocus()
            const tip = child(selected, "workspaceInputPathTip")
            tryCompare(tip, "text", "/secret-two/报告[1].PDF")
            query().forceActiveFocus()
            verify(!child(selected, "workspaceInputUp").enabled && !child(selected, "workspaceInputDown").enabled)
            child(selected, "workspaceInputUp").clicked()
            compare(root.moves, [])
            child(selected, "workspaceInputPreview").clicked()
            compare(root.previews, ["/secret-two/报告[1].PDF"])
            child(selected, "workspaceInputRemove").clicked()
            compare(root.removals, [2])
            compare(root.paths, ["/secret-one/报告[1].PDF", "/folders/分类.PDF",
                                "/others/README", "/gone/遗失.PDF", "/unchecked/元数据缺失", "/others/café.txt"])
            compare(numbers(), [0])
            reset()
            const folder = row(1)
            verify(child(folder, "workspaceInputUp").enabled)
            child(folder, "workspaceInputUp").clicked()
            compare(root.moves, [[1, 0]])
            compare(root.paths[0], "/folders/分类.PDF")
        }
        function test_locateReturnsToFullOrder() {
            const original = root.paths.slice()
            query().text = "café"
            const selected = row(0)
            compare(selected.sourceIndex, 6)
            child(selected, "workspaceInputLocate").clicked()
            compare(query().text, "")
            compare(canvas.locatedInput, 6)
            tryVerify(() => !!queue().itemAtIndex(6)?.located)
            compare(root.paths, original)
            verify(child(canvas, "workspaceInputLocateNotice").text.includes("第 7 项"))
            const staleRow = canvas.visibleInputs[6]
            root.paths = original.slice().reverse()
            compare(canvas.locatedInput, -1)
            verify(!canvas.currentInput(staleRow))
            query().text = "no-match"
            root.paths = []
            compare(query().text, "")
            root.paths = original
            tryCompare(queue(), "count", original.length)
            compare(canvas.focusedConflict, -1)
        }
        function test_intakeIsExplicitAndFencedByCurrentDisplay() {
            root.canvasWidth = 264
            C.Theme.dark = false
            const original = root.paths.slice()
            const button = child(canvas, "workspaceStartInputBatch")
            verify(!button.visible)
            compare(canvas.currentFilteredSourceIndices(), [])
            query().text = "no match"
            tryVerify(() => button.visible && !button.enabled)
            button.clicked()
            compare(root.intakeInvoked, 0)
            const startingReads = backend.io.calls
            query().text = "报告[1]"
            tryVerify(() => button.enabled && button.width <= canvas.width)
            const revision = canvas.inputFilterRevision
            compare(canvas.currentFilteredSourceIndices(), [0,2])
            button.clicked()
            compare(root.intakeInvoked, 1)
            compare(root.paths, original)
            const draft = IntakeBatch.prepareActivation(root.paths, root.selection.displayRows,
                                                        canvas.currentFilteredSourceIndices())
            verify(draft !== null)
            compare(draft.paths, [original[0],original[2]])
            compare(draft.summary.includedCount, 2)
            query().text = "测试"
            verify(!IntakeBatch.matchesActivation(draft, root.paths, canvas.currentFilteredSourceIndices()))
            query().text = "报告[1]"
            verify(canvas.inputFilterRevision > revision)
            compare(backend.io.calls, startingReads)
            root.temporaryBatch = true
            verify(!button.visible)
            compare(canvas.currentFilteredSourceIndices(), [])
            verify(child(canvas, "workspaceInputFilterScope").text.includes("临时批次"))
            compare(numbers(), [0,2])
            canvas.clearInputFilters()
            compare(numbers().length, original.length)
            compare(root.paths, original)
        }

        function test_intakeLimitDoesNotLimitDisplayFilter() {
            C.Theme.dark = true
            root.paths = Array.from({length: IntakeBatch.MAX_ORIGINAL_INPUTS + 1},
                (_, n) => "/local/" + (n === 236 ? "only-" : "more-") + n + ".pdf")
            query().text = "only"
            compare(numbers(), [236])
            verify(!child(canvas, "workspaceStartInputBatch").visible)
            verify(child(canvas, "workspaceInputBatchLimit").visible)
            compare(canvas.currentFilteredSourceIndices(), [])
            root.paths = root.paths.slice(0,-1)
            compare(canvas.currentFilteredSourceIndices(), [236])
            verify(child(canvas, "workspaceStartInputBatch").enabled)
        }

        function orderButton() { return child(canvas, "workspaceInputOrder") }
        function undoButton() { return child(canvas, "workspaceUndoInputOrder") }
        function reviewOrder() {
            const button = orderButton()
            verify(waitForPolish(canvas.Window.window, 2000))
            tryVerify(() => button.visible && button.width > 0 && button.height > 0 &&
                            button.mapToItem(canvas, button.width, 0).x <= canvas.width)
            canvas.contentItem.contentY = Math.max(0, canvas.contentItem.contentY +
                button.mapToItem(canvas, 0, 0).y - canvas.height / 2)
            mouseClick(button)
            const dialog = child(canvas, "inputOrderReview")
            tryCompare(dialog, "opened", true)
            return dialog
        }

        function test_naturalOrderReviewAndUndo() {
            root.canvasWidth = 264
            C.Theme.dark = false
            const original = ["/secret/页10.pdf", "/secret/页02.PDF", "/private/页1.pdf",
                              "/private/页2.pdf", "/secret/页02.PDF"]
            root.paths = original.slice()
            const reads = backend.io.calls
            const dialog = reviewOrder()
            const preview = child(dialog, "inputOrderPreview")
            const confirm = child(dialog, "confirmInputOrder")
            const mode = child(dialog, "inputOrderMode")
            tryCompare(preview, "count", 5)
            compare(preview.model, [2,1,3,4,0])
            tryVerify(() => !!preview.itemAtIndex(0))
            compare(preview.itemAtIndex(0).text, "1（原 3）  页1.pdf")
            compare(preview.itemAtIndex(0).textFormat, Text.PlainText)
            mode.currentIndex = 1
            compare(preview.model, [0,1,3,4,2])
            mode.currentIndex = 2
            compare(preview.model, [4,3,2,1,0])
            mode.currentIndex = 0
            compare(root.paths, original)
            compare(backend.io.calls, reads)
            compare(root.orderApplications, 0)
            mouseClick(confirm)
            tryCompare(dialog, "visible", false)
            compare(root.orderApplications, 1)
            compare(root.paths, [original[2],original[1],original[3],original[4],original[0]])
            compare(dialog.source, null)
            const undo = undoButton()
            tryVerify(() => undo.visible && undo.width > 0 && undo.mapToItem(canvas, undo.width, 0).x <= canvas.width)
            reviewOrder()
            verify(!confirm.enabled)
            tryCompare(child(dialog, "cancelInputOrder"), "activeFocus", true)
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
            compare(root.orderApplications, 1)
            // The overlay can still intercept a mouse event in the closing frame.
            // Wait for Qt to finish laying out the newly visible undo control.
            verify(waitForPolish(canvas.Window.window, 2000))
            mouseClick(undo)
            compare(root.paths, original)
            verify(!undo.visible && !dialog.undo())
            compare(root.orderApplications, 2)
        }

        function test_numberReviewIsAdvisoryAndLocatesInCurrentMode() {
            root.canvasWidth = 264
            const original = ["/private/第03讲.mp4", "/private/第1讲.mp4", "/private/第3讲.mp4",
                              "/private/第003讲.MP4", "/other/第2讲.mp4", "/folders/第5讲.mp4"]
            root.paths = original.slice()
            const reads = backend.io.calls
            const dialog = reviewOrder()
            const preview = child(dialog, "inputOrderPreview")
            const toggle = child(dialog, "inputSequenceToggle")
            const summary = child(dialog, "inputSequenceSummary")
            const details = child(dialog, "inputSequenceList")
            const confirm = child(dialog, "confirmInputOrder")
            compare(summary.text, "编号 1 组（4 项） · 缺口 1 段 · 重号 1 个")
            verify(!details.visible && toggle.visible && confirm.enabled)
            child(dialog, "inputOrderMode").currentIndex = 2
            mouseClick(toggle)
            tryVerify(() => details.visible && !preview.visible && details.height >= 104)
            tryVerify(() => !!details.itemAtIndex(1))
            const gap = child(details.itemAtIndex(0), "inputSequenceRow")
            const repeated = child(details.itemAtIndex(1), "inputSequenceRow")
            compare(gap.text, "缺口 2 · 原 2、1")
            compare(repeated.text, "重号 3（3 项） · 原 1、3 等")
            compare(gap.textFormat, Text.PlainText)
            verify(!gap.truncated && !repeated.truncated)
            mouseClick(child(details.itemAtIndex(1), "inputSequenceLocate"))
            tryVerify(() => preview.visible && !details.visible)
            compare(preview.currentIndex, 5)
            tryVerify(() => !!preview.itemAtIndex(5)?.marked)
            compare(dialog.marked, [0,2,3])
            mouseClick(toggle)
            mouseClick(child(details.itemAtIndex(0), "inputSequenceLocate"))
            compare(dialog.marked, [1,0])
            compare(preview.currentIndex, 4)
            compare(root.paths, original)
            compare(root.orderApplications, 0)
            compare(backend.io.calls, reads)
            mouseClick(confirm)
            tryCompare(dialog, "visible", false)
            compare(root.paths, original.slice().reverse())
            compare(dialog.sequence, null)
            compare(dialog.marked, [])
            verify(dialog.undo())
            compare(root.paths, original)
        }

        function test_numberReviewLongQueueAndLargeDecimals() {
            const huge = "9".repeat(120)
            root.paths = Array.from({length: 512}, (_, i) => "/home/卷" + i * 2 + ".md")
            root.paths = root.paths.concat(["/home/卷" + huge + ".md"])
            const dialog = reviewOrder()
            const details = child(dialog, "inputSequenceList")
            const preview = child(dialog, "inputOrderPreview")
            mouseClick(child(dialog, "inputSequenceToggle"))
            tryCompare(details, "count", 512)
            details.forceLayout()
            details.positionViewAtEnd()
            tryVerify(() => !!details.itemAtIndex(511))
            const last = details.itemAtIndex(511)
            const label = child(last, "inputSequenceRow")
            tryVerify(() => label.truncated)
            compare(label.text, "缺口 1023–" + "9".repeat(119) + "8 · 原 512、513")
            mouseClick(child(last, "inputSequenceLocate"))
            tryVerify(() => !!preview.itemAtIndex(511)?.marked && !!preview.itemAtIndex(512)?.marked)
            compare(root.orderApplications, 0)
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
        }

        function test_numberReviewNoSortNeededAndStaleFence() {
            C.Theme.dark = false
            root.paths = ["/private/section-001.md", "/private/section-020.md"]
            const dialog = reviewOrder()
            const toggle = child(dialog, "inputSequenceToggle")
            const details = child(dialog, "inputSequenceList")
            const confirm = child(dialog, "confirmInputOrder")
            verify(!confirm.enabled && toggle.visible)
            mouseClick(toggle)
            tryVerify(() => !!details.itemAtIndex(0))
            compare(child(details.itemAtIndex(0), "inputSequenceRow").text, "缺口 2–19 · 原 1、2")
            ++root.epoch
            tryCompare(details, "count", 0)
            verify(!dialog.showingSequence && !toggle.visible && !confirm.enabled)
            dialog.locateIssue(0)
            compare(dialog.marked, [])
            compare(child(dialog, "inputSequenceSummary").text, "")
            mouseClick(child(dialog, "cancelInputOrder"))
            tryCompare(dialog, "visible", false)
            root.paths = ["/A/1.txt", "/B/3.txt", "/gone/1.txt", "/gone/3.txt",
                          "/folders/第1讲", "/folders/第3讲"]
            reviewOrder()
            verify(!toggle.visible && !details.visible)
            compare(dialog.sequence.groups, 0)
            compare(root.orderApplications, 0)
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
        }

        function test_orderPathDisambiguationIsDeliberate() {
            const left = "/private-\u202e<左>\n/第2讲.txt"
            const right = "/private-right/第2讲.txt"
            const longName = "/private-long/" + "截断".repeat(120) + ".txt"
            root.paths = ["/private-tail/第10讲.txt", left, right, longName, "/private-unique/01.txt"]
            const original = root.paths.slice()
            const dialog = reviewOrder()
            const preview = child(dialog, "inputOrderPreview")
            const cancel = child(dialog, "cancelInputOrder")
            mouseMove(cancel)
            tryCompare(preview, "count", 5)
            function fromSource(index) {
                const position = preview.model.indexOf(index)
                tryVerify(() => !!preview.itemAtIndex(position), 1000)
                return preview.itemAtIndex(position)
            }
            const first = fromSource(1), second = fromSource(2), elided = fromSource(3), unique = fromSource(4)
            const firstTip = child(first, "inputOrderPathTip"), secondTip = child(second, "inputOrderPathTip")
            const longTip = child(elided, "inputOrderPathTip"), uniqueTip = child(unique, "inputOrderPathTip")
            for (const [row, tip] of [[first, firstTip], [second, secondTip], [elided, longTip], [unique, uniqueTip]]) {
                verify(!row.text.includes("/private-"))
                verify(!tip.visible && tip.text === "")
                compare(tip.contentItem.textFormat, Text.PlainText)
            }
            verify(first.activeFocusOnTab && second.activeFocusOnTab && !unique.activeFocusOnTab)
            verify(elided.truncated)
            mouseMove(first)
            tryCompare(firstTip, "text", "/private- <左> /第2讲.txt")
            verify(!secondTip.visible && secondTip.text === "")
            mouseMove(cancel)
            tryCompare(firstTip, "text", "")
            second.forceActiveFocus()
            tryCompare(secondTip, "text", right)
            elided.forceActiveFocus()
            tryCompare(secondTip, "text", "")
            tryCompare(longTip, "text", longName)
            // Discard stale visible text even when a row was focused.
            ++root.epoch
            tryVerify(() => !longTip?.visible && !longTip?.text)
            compare(preview.count, 0)
            mouseClick(cancel)
            tryCompare(dialog, "visible", false)
            reviewOrder()
            const fresh = fromSource(1)
            mouseMove(cancel)
            fresh.forceActiveFocus()
            const freshTip = child(fresh, "inputOrderPathTip")
            tryCompare(freshTip, "text", "/private- <左> /第2讲.txt")
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
            tryVerify(() => !freshTip?.visible && !freshTip?.text)
            compare(dialog.source, null)
            compare(root.paths, original)
            compare(root.orderApplications, 0)
        }

        function test_orderScopeStaleAndLatestOnly() {
            const original = ["/one/10", "/two/1", "/three/2"]
            root.paths = original.slice()
            query().text = "1"
            verify(!orderButton().visible)
            orderButton().clicked()
            verify(!canvas.inputOrderVisible)
            reset()
            root.temporaryBatch = true
            verify(!orderButton().visible)
            root.temporaryBatch = false
            const dialog = reviewOrder()
            const confirm = child(dialog, "confirmInputOrder")
            const mode = child(dialog, "inputOrderMode")
            for (const change of ["context", "filter", "batch", "files"]) {
                if (!dialog.visible) reviewOrder()
                verify(confirm.enabled)
                if (change === "context") ++root.epoch
                else if (change === "filter") { query().text = "1"; reset() }
                else if (change === "batch") { root.temporaryBatch = true; root.temporaryBatch = false }
                else { root.paths = root.paths.slice().reverse(); root.paths = original.slice() }
                verify(!confirm.enabled && !dialog.confirmOrder())
                compare(child(dialog, "inputOrderPreview").count, 0)
                mouseClick(child(dialog, "cancelInputOrder"))
                tryCompare(dialog, "visible", false)
                compare(root.paths, original)
            }
            compare(root.orderApplications, 0)
            reviewOrder()
            mode.currentIndex = 1
            mouseClick(confirm)
            tryCompare(dialog, "visible", false)
            const descending = [original[0],original[2],original[1]]
            compare(root.paths, descending)
            reviewOrder()
            mode.currentIndex = 2
            mouseClick(confirm)
            tryCompare(dialog, "visible", false)
            compare(root.paths, descending.slice().reverse())
            verify(dialog.undo())
            compare(root.paths, descending)
            verify(!dialog.undo())
            reviewOrder()
            mouseClick(confirm)
            tryCompare(dialog, "visible", false)
            verify(dialog.canUndo)
            ++root.epoch
            verify(!dialog.canUndo && !dialog.undo())
            compare(root.paths, descending.slice().reverse())
        }

        function test_thousandMixedRowsConflictAndLocate() {
            const original = Array.from({length: 1500}, (_, i) => (i === 117 ? "/gone/" :
                                  i % 2 ? "/folders/" : "/inputs/") + (i === 1496 ? "找我" : "测试") + i + ".PDF")
            root.paths = original
            root.conflicts = [117, 1496]
            tryCompare(queue(), "count", 1500)
            const calls = backend.io.calls
            query().text = "找我"
            compare(numbers(), [1496])
            verify(child(canvas, "workspaceHiddenInputConflicts").text.includes("1 处"))
            child(canvas, "workspacePreviousConflict").clicked()
            compare(canvas.focusedConflict, 1496)
            tryVerify(() => !!queue().itemAtIndex(0)?.located)
            compare(query().text, "找我")
            child(canvas, "workspaceNextConflict").clicked()
            compare(query().text, "")
            compare(canvas.focusedConflict, 117)
            tryCompare(queue(), "count", 1500)
            tryVerify(() => !!queue().itemAtIndex(117)?.located)
            verify(child(canvas, "workspaceInputLocateNotice").text.includes("118"))
            compare(root.paths, original)
            compare(backend.io.calls, calls)
        }
    }
}
