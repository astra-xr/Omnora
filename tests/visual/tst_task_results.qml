import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// The real TaskResults popup and controls. The fixture can change while the
// popup is open; --verify-ui exercises equivalent changes on real JPEG files.
Item {
    width: 700; height: 520
    QtObject {
        id: backend
        property var jobs: []
        property var current: []
        property var handedOff: []
        property int checks: 0
        property bool inspecting: false
        property var documentChecks: []
        property var openedDocuments: []
        property var externalOpens: []
        property bool reverseDocumentReply: false
        function resultItems(index) { return current }
        function useResults(index, paths) {
            checks++
            // Deliberately simulate the old backend returning a subset.
            const request = new Set(paths)
            return current.filter(row => row.canReuse && request.has(row.path)).map(row => row.path)
        }
        function isDocumentFormat(value) {
            const name = value.toLowerCase()
            return [".gitignore", "dockerfile", "makefile"].includes(name) ||
                /[^.].*\.(pdf|txt|csv|md|docx)$/i.test(value)
        }
        function readableTaskDocuments(index, task, paths) {
            documentChecks = documentChecks.concat([{index, task, paths: Array.from(paths)}])
            const requested = new Set(paths)
            const accepted = current.filter(row => row.canReuse && !row.folder &&
                isDocumentFormat(row.name) && requested.has(row.path)).map(row => row.path)
            return reverseDocumentReply ? accepted.reverse() : accepted
        }
        function openResult(index, path) {
            externalOpens = externalOpens.concat([{index, path}])
            return true
        }
    }
    ApplicationWindow {
        id: win
        width: 684; height: 510; visible: true
        C.TaskResults {
            id: dialog
            controller: backend
            outputPath: "out"
            onResultFilesChosen: paths => backend.handedOff = ["inputs", paths]
            onLibraryRequested: (task, paths) => backend.handedOff = [task, paths]
            onDocumentsRequested: (paths, task, directory) => {
                backend.openedDocuments = backend.openedDocuments.concat([{
                    paths: Array.from(paths), task, directory, dialogClosed: !dialog.opened && !dialog.visible
                }])
            }
        }
    }
    TestCase {
        name: "TaskResults"
        when: windowShown
        function row(name, extra = {}) {
            return Object.assign({name: name.split("/").pop(), relativeName: name, path: "/private-root/" + name,
                bytes: 50, modifiedMs:1797000000000, folder: false, canReuse: true, available: true, canOpen: true}, extra)
        }
        function init() {
            backend.jobs = [{taskId:"source", state:"完成", directory:"/private-root", title:"转换"}]
            backend.current = [row("甲/复习[1].JPG"), row("乙/复习[1].JPG"), row("讲义.PDF", {pdf:true}),
                row("附录", {folder:true}), row("索引.sqlite", {scanIndex:true, canOpen:false}),
                row("移走.txt", {canReuse:false, available:false, canOpen:false}),
                row("变化.png", {canReuse:false, timeChanged:true})]
            backend.handedOff = []
            backend.checks = 0
            backend.documentChecks = []
            backend.openedDocuments = []
            backend.externalOpens = []
            backend.reverseDocumentReply = false
            dialog.documentPreviewAvailable = true
            C.Theme.dark = true
            open()
        }
        function open() {
            dialog.showJob(0, "/private-root")
            tryCompare(dialog, "opened", true)
            wait(25)
        }
        function cleanup() { dialog.close() }
        function click(name) {
            let button = null
            tryVerify(() => {
                button = findChild(dialog, name)
                return !!button && button.visible && button.enabled && button.width > 0
            })
            wait(25)
            mouseClick(button)
        }
        function test_searchAndSelection() {
            compare(dialog.issueCount, 2)
            dialog.query = "private-root"
            compare(dialog.displayedItems.length, 0)
            dialog.query = "  复习[1]   jPg "
            compare(dialog.displayedItems.length, 2)
            click("toggleResultMatches")
            compare(dialog.selected.length, 2)
            dialog.query = "乙/"
            compare(dialog.matches.length, 1)
            compare(dialog.hiddenCount, 1)
            verify(!dialog.useSelected())
            verify(!dialog.openLibrary())
            verify(!findChild(dialog, "reuseTaskResults").enabled)
            compare(backend.checks, 0)
            click("keepMatchingResults")
            compare(dialog.selected, [backend.current[1].path])
            dialog.query = "甲"
            click("toggleResultMatches")
            compare(dialog.selected.length, 2)
            click("reviewAllResultSelections")
            compare(dialog.stateFilter, 3)
            compare(dialog.query, "")
            compare(dialog.displayedItems.length, 2)
            click("reuseTaskResults")
            compare(backend.handedOff, ["inputs", [backend.current[0].path, backend.current[1].path]])
            open()
            verify(!dialog.filtered && !dialog.selected.length)
        }
        function test_unavailableAndMixedTypes() {
            dialog.stateFilter = 2
            compare(dialog.displayedItems.length, 2)
            verify(!findChild(dialog, "toggleResultMatches").enabled)
            const rows = findChild(dialog, "taskResultRows")
            rows.forceLayout()
            tryVerify(() => !!rows.itemAtIndex(0))
            verify(!findChild(rows.itemAtIndex(0), "selectTaskResult").enabled)
            dialog.stateFilter = 1
            compare(dialog.displayedItems.length, 5)
            click("toggleResultMatches")
            verify(dialog.ready && !dialog.forLibrary)
            click("toggleResultMatches")
            compare(dialog.selected.length, 0)
            click("selectScanPdfs")
            compare(dialog.selected, [backend.current[2].path])
            click("openLibraryForTaskResults")
            compare(backend.handedOff, ["source", [backend.current[2].path]])
        }
        function test_changedAfterSelecting() {
            dialog.query = ".jpg"
            click("toggleResultMatches")
            const original = backend.current
            backend.current = [original[0], row("乙/复习[1].JPG", {canReuse:false, typeChanged:true})]
            click("openLibraryForTaskResults")
            verify(dialog.visible)
            compare(backend.handedOff.length, 0)
            compare(dialog.selected, [original[0].path])
            verify(dialog.notice.includes("已保留 1 项"))
            backend.current = original
            click("refreshTaskResults")
            compare(dialog.selected, [original[0].path])
            backend.jobs = [{taskId:"replacement", state:"完成", directory:"/private-root", title:"新任务"}]
            verify(!dialog.useSelected())
            compare(backend.checks, 1)
            verify(dialog.notice.includes("来源任务"))
            compare(backend.handedOff.length, 0)
        }
        function test_singleCheckboxAndNoAutomaticHandoff() {
            dialog.query = "甲/"
            const rows = findChild(dialog, "taskResultRows")
            rows.forceLayout()
            tryVerify(() => !!rows.itemAtIndex(0))
            const check = findChild(rows.itemAtIndex(0), "selectTaskResult")
            mouseClick(check)
            compare(dialog.selected, [backend.current[0].path])
            mouseClick(check)
            compare(dialog.selected, [])
            mouseClick(check)
            backend.current = [row("甲/复习[1].JPG", {canReuse:false, timeChanged:true})]
            click("reuseTaskResults")
            compare(dialog.selected, [])
            verify(dialog.visible)
            compare(backend.handedOff.length, 0)
        }
        function test_oversizeShortcutRespectsQuery() {
            backend.jobs = [Object.assign({}, backend.jobs[0], {toolId:"image.compress"})]
            backend.current = [row("甲/a.jpg", {imageTargetRetry:{}}), row("乙/b.jpg", {imageTargetRetry:{}}),
                               row("乙/c.jpg"), row("乙/d.jpg", {imageTargetRetry:{}, canReuse:false, sizeChanged:true})]
            open()
            dialog.query = "乙/"
            click("selectOversizeImageResults")
            compare(dialog.selected, [backend.current[1].path])
            compare(dialog.selectedOversize, dialog.selected)
            verify(dialog.onlyOversize)
            click("resetTaskResultFilters")
            compare(dialog.displayedItems.length, 4)
            verify(!dialog.onlyOversize)
        }
        function readingButton(match) {
            dialog.query = match
            const rows = findChild(dialog, "taskResultRows")
            rows.forceLayout()
            tryCompare(rows, "count", 1)
            tryVerify(() => !!rows.itemAtIndex(0))
            return findChild(rows.itemAtIndex(0), "taskResultReadDocument")
        }
        function test_documentIndividualFormatAndOriginalOpen() {
            const documents = [row("说明/中文讲义.PDF"), row("配置/DOCKERFILE"),
                row("限制/DOCKERFILE.old"), row("文档夹.pdf", {folder:true}),
                row("附件/旧式.doc"), row("展示/变化.MD", {canReuse:false, timeChanged:true}),
                row("复核/.gitignore"), row("后缀诱导.pdf.exe")]
            backend.current = documents
            open()
            for (const badName of ["DOCKERFILE.old", "文档夹.pdf", "旧式.doc", "诱导.pdf.exe"])
                verify(!readingButton(badName).visible)
            verify(readingButton("变化.MD").visible && !readingButton("变化.MD").enabled)
            verify(readingButton(".gitignore").visible && readingButton(".gitignore").enabled)
            verify(readingButton("配置/").visible && readingButton("配置/").enabled)
            const button = readingButton("中文讲义")
            tryVerify(() => button.visible && button.enabled)
            compare(button.Accessible.name, "在万象中阅读 中文讲义.PDF")
            dialog.openItem(documents[0].path)
            compare(backend.externalOpens, [{index:0, path:documents[0].path}])
            compare(backend.openedDocuments.length, 0)
            mouseClick(button)
            tryCompare(backend, "openedDocuments", [{task:"source", directory:"/private-root",
                paths:[documents[0].path], dialogClosed:true}])
            compare(backend.documentChecks, [{index:0, task:"source", paths:[documents[0].path]}])
            compare(backend.handedOff.length, 0)
            verify(!dialog.resumeDocuments("source", "/different"))
            verify(dialog.resumeDocuments("source", "/private-root"))
            tryCompare(dialog, "opened", true)
            compare(dialog.query, "中文讲义")
            verify(!dialog.selected.length)
        }
        function test_legacyResultWithoutReadSnapshotKeepsExternalOpen() {
            const legacy = row("老结果.TXT", {modifiedMs:undefined})
            backend.current = [legacy]
            open()
            const button = readingButton("老结果")
            verify(button.visible && !button.enabled)
            verify(button.Accessible.description.includes("缺少"))
            dialog.toggleMatches()
            verify(!dialog.canReadSelection && !dialog.readSelected())
            verify(dialog.notice.includes("修改时间"))
            dialog.openItem(legacy.path)
            compare(backend.externalOpens[0].path, legacy.path)
            compare(backend.documentChecks.length, 0)
        }
        function test_partialReadingRequiresSuccessfulMemberAndCompletedReceipt() {
            const index = dialog.jobIndex
            const old = backend.jobs[index]
            const update = (state, batch) => {
                const rows = backend.jobs.slice()
                rows[index] = Object.assign({}, old, {state, batch})
                backend.jobs = rows
            }
            update("部分成功", {total:2, succeeded:1, failed:1, failures:[{index:1, name:"bad.pdf", code:"invalid_pdf", message:"无法读取 PDF"}]})
            verify(dialog.documentSourceReady)
            update("部分成功", {total:2, succeeded:0, failed:2, failures:[]})
            verify(!dialog.documentSourceReady)
            update("已取消", {total:2, succeeded:0, failed:0, uncommitted:2, cancelled:true, failures:[]})
            verify(!dialog.documentSourceReady)
        }

        function test_documentBatchRequiresWholeVisibleSelectionAndResultOrder() {
            const results = [row("作业/a.CSV"), row("截图.JPG"), row("作业/b.MD"), row("作业/c.PDF")]
            backend.current = results
            open()
            for (const index of [3, 2, 1, 0]) dialog.choose(results[index].path, true)
            verify(dialog.documentReadIssue.includes("不支持"))
            verify(!dialog.readSelected())
            compare(dialog.selected, results.slice().reverse().map(item => item.path))
            compare(backend.documentChecks.length, 0)
            dialog.choose(results[1].path, false)
            dialog.query = "b.MD"
            verify(!dialog.canReadSelection && !dialog.readSelected())
            compare(dialog.hiddenCount, 2)
            compare(backend.documentChecks.length, 0)
            dialog.resetFilters()
            dialog.stateFilter = 3
            click("taskResultsReadSelected")
            const expected = [results[0].path, results[2].path, results[3].path]
            tryCompare(backend, "openedDocuments",
                [{task:"source", directory:"/private-root", paths:expected, dialogClosed:true}])
            compare(backend.documentChecks[0].paths, expected)
            verify(dialog.resumeDocuments("source", "/private-root"))
            tryCompare(dialog, "opened", true)
            compare(dialog.stateFilter, 3)
            compare(dialog.selected, [results[3].path, results[2].path, results[0].path])
        }
        function test_documentReadLimitAndUnavailableSessionStayAtResults() {
            const files = []
            for (let i = 0; i < 33; ++i) files.push(row("复习/文档 " + i + ".txt"))
            backend.current = files
            open()
            dialog.toggleMatches()
            verify(!dialog.canReadSelection)
            verify(dialog.documentReadIssue.includes("32"))
            verify(!dialog.readSelected())
            compare(backend.documentChecks.length, 0)
            dialog.choose(files[32].path, false)
            verify(dialog.canReadSelection)
            dialog.documentPreviewAvailable = false
            verify(!dialog.canReadSelection)
            verify(!dialog.readItem(files[0].path))
            verify(dialog.notice.includes("已有"))
            compare(backend.documentChecks.length, 0)
            compare(dialog.selected.length, 32)
            dialog.documentPreviewAvailable = true
            click("taskResultsReadSelected")
            tryCompare(backend, "openedDocuments", [{task:"source", directory:"/private-root",
                paths:files.slice(0, 32).map(item => item.path), dialogClosed:true}])
            verify(!dialog.releaseDocuments("other", "/private-root"))
            verify(dialog.releaseDocuments("source", "/private-root"))
            verify(!dialog.resumeDocuments("source", "/private-root"))
        }
        function test_incompleteOrReorderedDocumentReplyStopsWithoutDroppingSelections() {
            const original = [row("一.md"), row("二.pdf")]
            backend.current = original
            open()
            dialog.toggleMatches()
            backend.current = [original[0], Object.assign({}, original[1], {canReuse:false, timeChanged:true})]
            click("taskResultsReadSelected")
            tryCompare(dialog, "opened", true)
            compare(backend.openedDocuments.length, 0)
            compare(backend.documentChecks.length, 1)
            compare(dialog.selected, original.map(item => item.path))
            verify(dialog.notice.includes("未打开任何文档"))
            backend.current = original
            backend.reverseDocumentReply = true
            click("taskResultsReadSelected")
            tryCompare(dialog, "opened", true)
            compare(backend.openedDocuments.length, 0)
            compare(backend.documentChecks.length, 2)
            compare(dialog.selected, original.map(item => item.path))
            verify(!dialog.resumeDocuments("source", "/private-root"))
        }
        function test_documentReturnRestoresScrollAndRechecksRowsWithoutDroppingSelection() {
            const files = []
            for (let i = 0; i < 44; ++i) files.push(row("复盘/第 " + i + " 节.md"))
            backend.current = files
            open()
            dialog.query = "复盘"
            dialog.stateFilter = 1
            dialog.choose(files[28].path, true)
            const rows = findChild(dialog, "taskResultRows")
            rows.forceLayout()
            rows.positionViewAtIndex(24, ListView.Beginning)
            tryVerify(() => rows.contentY - rows.originY > 300)
            const anchor = dialog.captureReviewScroll()
            compare(anchor.path, files[24].path)
            click("taskResultsReadSelected")
            tryCompare(backend, "openedDocuments", [{task:"source", directory:"/private-root",
                paths:[files[28].path], dialogClosed:true}])
            backend.current = files.map((item, i) =>
                i === 28 ? Object.assign({}, item, {canReuse:false, sizeChanged:true}) : item)
            verify(dialog.resumeDocuments("source", "/private-root"))
            tryCompare(dialog, "opened", true)
            tryVerify(() => dialog.captureReviewScroll().path === anchor.path)
            verify(Math.abs(dialog.captureReviewScroll().into - anchor.into) < 2)
            compare(dialog.query, "复盘")
            compare(dialog.stateFilter, 1)
            compare(dialog.selected, [files[28].path])
            verify(dialog.items[28].sizeChanged)
            verify(!dialog.canReadSelection)
            const warning = findChild(dialog, "resultSelectionWarning")
            verify(warning.visible && warning.text.includes("筛选外还有 1 项"))
            verify(!dialog.resumeDocuments("source", "/private-root"))
        }
        function test_removeChangedSelectionAfterReader_data() {
            return [{tag:"鼠标", keyboard:false}, {tag:"空格键", keyboard:true}]
        }
        function test_removeChangedSelectionAfterReader(data) {
            const files = [row("保留/甲.md"), row("变化/乙.txt"), row("保留/丙.md")]
            backend.current = files
            open()
            click("toggleResultMatches")
            click("taskResultsReadSelected")
            tryVerify(() => backend.openedDocuments.length === 1)
            backend.current = [files[0], Object.assign({}, files[1], {canReuse:false, sizeChanged:true}), files[2]]
            verify(dialog.resumeDocuments("source", "/private-root"))
            tryCompare(dialog, "opened", true)
            const rows = findChild(dialog, "taskResultRows")
            rows.forceLayout()
            tryVerify(() => !!rows.itemAtIndex(1))
            const changed = findChild(rows.itemAtIndex(1), "selectTaskResult")
            verify(changed.checked)
            verify(!dialog.ready && !dialog.canReadSelection && !dialog.forLibrary)
            if (data.keyboard) {
                win.requestActivate()
                tryCompare(win, "active", true)
                changed.forceActiveFocus(Qt.TabFocusReason)
                tryCompare(changed, "activeFocus", true)
                keyClick(Qt.Key_Space)
            } else {
                mouseClick(changed)
            }
            tryCompare(dialog, "selected", [files[0].path, files[2].path])
            verify(!changed.enabled && !changed.checked)
            verify(!findChild(dialog, "resultSelectionWarning").visible)
            verify(!dialog.notice)
            dialog.choose(files[1].path, true)
            compare(dialog.selected, [files[0].path, files[2].path])
            verify(dialog.ready && dialog.canReadSelection && dialog.forLibrary)
            compare(backend.handedOff, [])
        }
        function test_separateUnlistedAndFilteredSelectionAfterReader() {
            const files = [row("原样.md"), row("将移出结果清单.md"), row("被改写.md")]
            backend.current = files
            open()
            click("toggleResultMatches")
            click("taskResultsReadSelected")
            tryVerify(() => backend.openedDocuments.length === 1)
            backend.current = [files[0], Object.assign({}, files[2], {canReuse:false, available:false})]
            verify(dialog.resumeDocuments("source", "/private-root"))
            tryCompare(dialog, "opened", true)
            compare(dialog.hiddenCount, 0) // A listed but unusable row is not hidden by a filter.
            compare(dialog.missingSelection.length, 1)
            compare(dialog.visibleIssueCount, 1)
            dialog.query = "原样"
            compare(dialog.hiddenCount, 1)
            compare(dialog.missingSelection.length, 1)
            compare(dialog.visibleIssueCount, 0)
            click("dropUnlistedResultSelections")
            compare(dialog.selected, [files[0].path, files[2].path])
            verify(!dialog.ready) // Never discard the hidden selection implicitly.
            click("reviewAllResultSelections")
            compare(dialog.hiddenCount, 0)
            compare(dialog.visibleIssueCount, 1)
            compare(dialog.displayedItems.length, 2)
            verify(!dialog.useSelected())
            const rows = findChild(dialog, "taskResultRows")
            rows.forceLayout()
            tryVerify(() => !!rows.itemAtIndex(1))
            mouseClick(findChild(rows.itemAtIndex(1), "selectTaskResult"))
            tryCompare(dialog, "selected", [files[0].path])
            verify(dialog.ready)
            compare(backend.checks, 0)
            compare(backend.handedOff, [])
        }
        function test_everyResultUnlistedAfterReader() {
            const files = [row("原文件.txt")]
            backend.current = files
            open()
            click("toggleResultMatches")
            click("taskResultsReadSelected")
            tryVerify(() => backend.openedDocuments.length === 1)
            backend.current = []
            verify(dialog.resumeDocuments("source", "/private-root"))
            tryCompare(dialog, "opened", true)
            compare(dialog.selected, [files[0].path])
            compare(dialog.hiddenCount, 0)
            verify(findChild(dialog, "resultSelectionWarning").text.includes("不在结果清单"))
            verify(!dialog.openLibrary() && !dialog.useSelected() && !dialog.readSelected())
            click("dropUnlistedResultSelections")
            compare(dialog.selected, [])
            verify(!findChild(dialog, "resultSelectionWarning").visible)
            verify(!dialog.notice && !dialog.ready)
            compare(backend.checks, 0)
            compare(backend.handedOff, [])
            compare(backend.externalOpens, [])
        }
        function test_documentReturnRefusesReplacedRecordAndNewShowDiscardsPausedContext() {
            backend.current = [row("阶段结果.PDF")]
            open()
            mouseClick(readingButton("阶段结果"))
            tryCompare(backend, "openedDocuments", [{task:"source", directory:"/private-root",
                paths:[backend.current[0].path], dialogClosed:true}])
            backend.jobs = [{taskId:"source", state:"完成", directory:"/different-root"}]
            verify(!dialog.resumeDocuments("source", "/private-root"))
            verify(!dialog.releaseDocuments("source", "/private-root"))
            backend.jobs = [{taskId:"source", state:"完成", directory:"/private-root"},
                {taskId:"another", state:"完成", directory:"/another-root"}]
            open()
            mouseClick(readingButton("阶段结果"))
            tryVerify(() => backend.openedDocuments.length === 2)
            dialog.showJob(1, "/another-root")
            tryCompare(dialog, "opened", true)
            dialog.close()
            tryCompare(dialog, "opened", false)
            verify(!dialog.resumeDocuments("source", "/private-root"))
        }
        function test_documentActionsFitNarrowWindow_data() {
            return [{tag:"dark", dark:true}, {tag:"light", dark:false}]
        }
        function test_documentActionsFitNarrowWindow(data) {
            C.Theme.dark = data.dark
            backend.current = [row("展 01/一份很长名字的任务结果.pdf"), row("展 01/另一份.md")]
            backend.jobs = backend.jobs.concat([{taskId:"compare", directory:"/a", state:"完成", files:["/a/a.pdf"]}])
            open()
            dialog.toggleMatches()
            const actionBar = findChild(dialog, "taskResultActions")
            const openReader = findChild(dialog, "taskResultsReadSelected")
            tryVerify(() => openReader.width > 0 && actionBar.width > 0)
            verify(openReader.enabled && openReader.x + openReader.width <= actionBar.width)
            const allowedBottom = actionBar.height + 1
            for (const button of actionBar.children) {
                if (button.visible && button.width > 0) {
                    verify(button.x + button.width <= actionBar.width + 1)
                    verify(button.y + button.height <= allowedBottom)
                }
            }
        }
        function test_largeBatch() {
            const batch = []
            for (let i = 0; i < 1000; ++i)
                batch.push(row("批次" + Math.floor(i / 200) + "/第" + i + "页.pdf", {pdf:true}))
            backend.current = batch
            open()
            click("toggleResultMatches")
            compare(dialog.selected.length, 1000)
            verify(!dialog.forLibrary)
            dialog.query = "批次2/"
            compare(dialog.hiddenCount, 800)
            click("keepMatchingResults")
            verify(dialog.forLibrary)
            compare(dialog.selected.length, 200)
            click("openLibraryForTaskResults")
            compare(backend.handedOff[1].length, 200)
            compare(backend.handedOff[1][0], batch[400].path)
            compare(backend.handedOff[1][199], batch[599].path)
        }
    }
}
