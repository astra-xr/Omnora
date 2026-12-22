import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Exercise real controls and popup lifecycle, with a controllable signal source.
// test_workflow_preflight.py and --verify-library-workflow use the real worker.
Item {
    width: 900; height: 650
    QtObject {
        id: backend
        signal flowPreviewReady(var result, string error)
        property bool inspecting: false
        property bool keepInTray: false
        property var tools: [{id:"file.hash", label:"哈希", minimum:1, params:[]}]
        property var calls: []
        property var jobs: []
        property var clipboard: []
        property var submittedSnapshots: []
        property string handoffError: ""
        property string storedGraph: ""
        property var libraryPaths: []
        property int libraryReads: 0
        property int planReads: 0
        function readLocalWorkflow(url) { ++planReads; return {text: storedGraph} }
        function selectedLibraryInputs(id, filter, shown, selection) { ++libraryReads; return {paths: libraryPaths} }
        function localPath(url) { return "/private/saved-workflow.json" }
        function copyText(text) {
            clipboard = clipboard.concat([text])
            return ""
        }
        function previewGraph(graph, files) {
            calls = calls.concat([graph])
            inspecting = true
        }
        function submitGraph(graph, files, output) {
            jobs = jobs.concat([graph])
            return ""
        }
        function submitReviewedGraph(graph, files, output, snapshot) {
            submittedSnapshots = submittedSnapshots.concat([snapshot])
            if (handoffError) return handoffError
            jobs = jobs.concat([graph])
            return ""
        }
        function respond(result, error) {
            inspecting = false
            flowPreviewReady(result, error || "")
        }
    }
    ApplicationWindow {
        id: window
        width: 900; height: 650; visible: true
        C.FlowEditor { id: editor; controller: backend; property bool trayAvailable: false }
        C.FlowPreview { id: libraryPreview; controller: backend }
    }
    TestCase {
        name: "WorkflowPreview"
        when: windowShown
        property var pane
        function result(token, issue) {
            return {snapshot: token.repeat(64), hashed: 1, inputs: 1,
                    summary: {routed: 1, no_tool_route: 0, uncertain: 0},
                    nodes: [{id: "first", kind: "tool", incoming: 1, matched: 1, issues: []},
                            {id: "last", kind: "tool", incoming: 1, matched: 1,
                             issues: issue ? [{code:"count", message:"整批数量错误", action:"调整输入数量", blocking:true}] : []}]}
        }
        function click(root, name) {
            const button = findChild(root, name)
            verify(!!button, name)
            tryVerify(() => button.visible && button.enabled, 1000, name)
            verify(waitForPolish(window, 1000), "layout settled for " + name)
            mouseClick(button)
        }
        function init() {
            backend.calls = []
            backend.jobs = []
            backend.submittedSnapshots = []
            backend.handoffError = ""
            backend.clipboard = []
            backend.libraryReads = 0
            backend.planReads = 0
            backend.libraryPaths = []
            backend.storedGraph = ""
            backend.inspecting = false
            window.width = 900
            window.height = 650
            C.Theme.dark = true
            editor.show(["/in.txt"], "/out")
            editor.nodes = [{id:"first", kind:"tool", from:["input"], tool:"file.hash"},
                            {id:"last", kind:"tool", from:["first"], tool:"file.hash", position:{x:1300,y:750}}]
            editor.chosenId = "first"
            editor.showNodeProperties = false
            pane = findChild(editor, "editorFlowPreview")
            tryCompare(editor, "opened", true)
        }
        function cleanup() {
            pane.close()
            libraryPreview.close()
            editor.close()
            tryCompare(editor, "visible", false)
        }
        function preview() {
            click(editor, "previewEditorFlow")
            tryCompare(pane, "opened", true)
            verify(pane.pending)
        }
        function test_locateAndBlock() {
            preview()
            backend.respond(result("a", true))
            compare(pane.blocked, 1)
            verify(!findChild(pane, "confirmEditorFlow").enabled)
            verify(!pane.run())
            click(pane, "workflowPreviewFilterBlocked")
            const list = findChild(pane, "flowPreviewRows")
            tryCompare(list, "count", 1)
            list.forceLayout()
            tryVerify(() => !!list.itemAtIndex(0))
            click(list.itemAtIndex(0), "locateWorkflowNode")
            tryCompare(editor, "chosenId", "last")
            verify(editor.showNodeProperties)
            verify(editor.notice.includes("调整输入数量"))
            const area = findChild(editor, "flowCanvasScroll").contentItem
            tryVerify(() => area.contentX > 0 && area.contentY > 0)
            verify(1300 >= area.contentX && 1436 <= area.contentX + area.width + 1)
            click(editor, "runEditorFlow")
            tryCompare(pane, "opened", true)
            compare(backend.calls.length, 2)
            compare(backend.jobs.length, 0)
        }
        function test_staleThenRetryAndExactlyOnce() {
            preview()
            backend.respond(result("a"))
            click(pane, "confirmEditorFlow")
            verify(!pane.run())
            backend.respond(result("b"))
            verify(!pane.ready && !pane.rows.length && pane.notice.includes("已变化"))
            compare(backend.jobs.length, 0)
            click(pane, "rescanWorkflow")
            backend.respond(result("b"))
            compare(backend.jobs.length, 0)
            click(pane, "confirmEditorFlow")
            backend.respond(result("b"))
            backend.respond(result("b"))
            tryCompare(editor, "visible", false)
            compare(backend.jobs.length, 1)
            compare(backend.submittedSnapshots, ["b".repeat(64)])
        }
        function test_confirmationRejectedBySchedulerIsNotSuccess() {
            preview()
            backend.respond(result("c"))
            backend.handoffError = "工作流或输入已变化，请重新预演。"
            click(pane, "confirmEditorFlow")
            backend.respond(result("c"))
            verify(pane.opened && !pane.ready && pane.notice === backend.handoffError)
            compare(pane.snapshot, "")
            compare(backend.submittedSnapshots, ["c".repeat(64)])
            compare(backend.jobs, [])
        }
        function test_stopAtNodeAndCloseBeforeReply() {
            preview()
            backend.respond(result("a"))
            pane.close()
            click(editor, "runFlowToNode")
            tryCompare(pane, "opened", true)
            compare(backend.calls[1].nodes.length, 1)
            compare(pane.stopId, "first")
            backend.respond(result("a"))
            click(pane, "confirmEditorFlow")
            pane.close()
            backend.respond(result("a"))
            compare(backend.jobs.length, 0)
        }
        function test_editorChangeAndBadNode() {
            preview()
            backend.respond({}, "last：需要整批")
            click(pane, "locateWorkflowError")
            compare(editor.chosenId, "last")
            preview()
            backend.respond(result("a"))
            editor.files = ["/another.txt"]
            verify(!pane.run() && !pane.ready)
            compare(backend.jobs.length, 0)
        }
        function detailed() {
            return {
                snapshot: "c".repeat(64), hashed: 1, inputs: 2,
                summary: {routed: 1, no_tool_route: 0, uncertain: 1},
                nodes: [
                    {id:"first", kind:"tool", incoming:2, matched:0, input_files:["/private/source-a.txt"],
                     issues:[{blocking:true, code:"count", message:"private-error", action:"hidden-fix"},
                             {blocking:false, code:"edge", message:"edge raw", action:"hidden-prefix"}]},
                    {id:"last", kind:"tool", incoming:1, matched:1, pending:1,
                     issues:[{blocking:false, code:"engine", message:"private-warning", action:"private-advice"}]},
                    {id:"excluded", kind:"filter", incoming:2, matched:0, input_files:["C:\\private\\original.png"],
                     issues:[{blocking:false, code:"empty_filter", message:"private-file-marker", action:"hidden"}]},
                    {id:"unfed", kind:"tool", incoming:0, matched:0, issues:[]}
                ]
            }
        }
        function fullGraph() {
            return {version:1, nodes: [
                {id:"first", kind:"tool", from:["input"], tool:"file.hash", params:{original:"private-parameter"}},
                {id:"last", kind:"tool", from:["first"], tool:"file.hash", position:{x:1300,y:750}},
                {id:"excluded", kind:"filter", from:["input"], extensions:["png"]},
                {id:"unfed", kind:"tool", from:["excluded"], tool:"file.hash"}
            ]}
        }
        function test_filteredRowsNeverChangeRunOrSearchPrivateDetails() {
            editor.nodes = fullGraph().nodes
            preview()
            backend.respond(detailed())
            const list = findChild(pane, "flowPreviewRows")
            const search = findChild(pane, "workflowPreviewSearch")
            const count = findChild(pane, "workflowPreviewShownCount")
            const token = pane.snapshot
            tryCompare(list, "count", 4)
            verify(!pane.canRun && pane.blocked === 1)
            compare(pane.stateCounts, {all:4, blocked:1, warning:2, empty:2})
            search.text = "哈希 FIRST"
            tryCompare(list, "count", 1)
            verify(count.text.includes("1 / 4") && count.text.includes("不改变运行范围"))
            search.text = "筛选分支"
            tryCompare(list, "count", 1)
            compare(pane.shownRows[0].row.id, "excluded")
            for (const hidden of ["original.png", "private-error", "private-warning", "private-parameter", "file.hash"]) {
                search.text = hidden
                tryCompare(list, "count", 0)
            }
            search.text = ""
            click(pane, "workflowPreviewFilterWarning")
            tryCompare(list, "count", 2)
            compare(pane.shownRows.map(item => item.row.id), ["last", "excluded"])
            verify(!pane.canRun) // A display filter cannot hide a blocking gate.
            click(pane, "workflowPreviewFilterEmpty")
            tryCompare(list, "count", 2)
            compare(pane.shownRows.map(item => item.row.id), ["excluded", "unfed"])
            click(pane, "workflowPreviewClearFilter")
            tryCompare(list, "count", 4)
            compare(pane.snapshot, token)
            compare(pane.rows.length, 4)
            compare(backend.calls.length, 1)
            compare(backend.jobs.length, 0)
        }
        function test_anonymousReviewThenCopyAndExpiry() {
            editor.nodes = fullGraph().nodes
            preview()
            backend.respond(detailed())
            findChild(pane, "workflowPreviewSearch").text = "does not match"
            compare(pane.shownRows.length, 0)
            verify(!pane.copyAnonymousSummary())
            click(pane, "openWorkflowPreviewSummary")
            const review = findChild(pane, "workflowPreviewAnonymousSummary")
            tryCompare(review, "opened", true)
            const report = findChild(review, "workflowPreviewAnonymousText")
            compare(report.textFormat, Text.PlainText)
            verify(report.text.includes("已检查 2 个源文件") && report.text.includes("共 4 个节点") &&
                   report.text.includes("需修正：1 个") && report.text.includes("仅提示：2 个") &&
                   report.text.includes("不是任务结果"))
            for (const forbidden of ["private", "source-a", "first", "last", "unfed", "excluded",
                                     "file.hash", "原始", "/out", pane.snapshot])
                verify(!report.text.includes(forbidden), forbidden)
            compare(backend.clipboard, [])
            click(review, "copyWorkflowPreviewSummary")
            compare(backend.clipboard, [report.text])
            compare(backend.calls.length, 1)
            compare(backend.jobs.length, 0)
            editor.outputDirectory = "/changed-output"
            tryCompare(review, "opened", false)
            verify(!pane.copyAnonymousSummary() && !pane.beginAnonymousSummary())
            compare(backend.clipboard.length, 1)
            verify(!pane.ready) // Existing sameSelection scope gate, not modified by filter.
        }
        function test_sameTokenRescanAndTamperedReviewText() {
            preview()
            backend.respond(result("a"))
            verify(pane.beginAnonymousSummary())
            const review = findChild(pane, "workflowPreviewAnonymousSummary")
            tryCompare(review, "opened", true)
            pane.reviewedSummary = Object.assign({}, pane.reviewedSummary, {text: "different"})
            verify(!pane.copyAnonymousSummary())
            tryCompare(review, "opened", false)
            verify(pane.beginAnonymousSummary())
            tryCompare(review, "opened", true)
            pane.scan()
            tryCompare(review, "opened", false)
            backend.respond(result("a"))
            verify(!pane.copyAnonymousSummary()) // Identical new result is still a new review.
            compare(backend.clipboard, [])
            verify(pane.beginAnonymousSummary())
            tryCompare(review, "opened", true)
            pane.close()
            tryCompare(review, "opened", false)
            verify(!pane.copyAnonymousSummary())
        }
        function test_librarySnapshotRecheckWithoutPerKeystrokeReads() {
            backend.storedGraph = JSON.stringify(fullGraph())
            backend.libraryPaths = ["/library/private-source.txt"]
            libraryPreview.showLibraryPlan({id:"private-library", filter:{}, shown:[], selection:[]},
                                           "file:///private/saved-workflow.json", "/out")
            tryCompare(libraryPreview, "opened", true)
            backend.respond(detailed())
            compare(backend.planReads, 1)
            compare(backend.libraryReads, 1)
            const search = findChild(libraryPreview, "workflowPreviewSearch")
            search.text = "last"
            tryCompare(findChild(libraryPreview, "flowPreviewRows"), "count", 1)
            compare(backend.planReads, 1)
            compare(backend.libraryReads, 1)
            verify(libraryPreview.beginAnonymousSummary())
            const review = findChild(libraryPreview, "workflowPreviewAnonymousSummary")
            tryCompare(review, "opened", true)
            compare(backend.planReads, 2)
            compare(backend.libraryReads, 2)
            backend.libraryPaths = ["/different-file"]
            verify(!libraryPreview.copyAnonymousSummary())
            tryCompare(review, "opened", false)
            compare(backend.planReads, 3)
            compare(backend.libraryReads, 3)
            compare(backend.clipboard, [])
            compare(backend.jobs, [])
        }
        function test_previewLightAndNarrow() {
            C.Theme.dark = false
            window.width = 544
            window.height = 460
            preview()
            backend.respond(result("a"))
            const search = findChild(pane, "workflowPreviewSearch")
            verify(search.visible && search.width > 150)
            verify(pane.beginAnonymousSummary())
            const review = findChild(pane, "workflowPreviewAnonymousSummary")
            tryCompare(review, "opened", true)
            verify(review.width < 530 && review.height < 450)
            verify(findChild(review, "copyWorkflowPreviewSummary").visible)
            click(review, "closeWorkflowPreviewSummary")
            tryCompare(review, "opened", false)
            compare(backend.clipboard, [])
        }
        function test_nodeInspection_data() {
            return [
                {tag: "small", width: 684, height: 510, key: Qt.Key_Return},
                {tag: "short", width: 544, height: 460, key: Qt.Key_Enter},
                {tag: "desktop", width: 1180, height: 790, key: Qt.Key_Return}
            ]
        }
        function test_nodeInspection(data) {
            window.width = data.width
            window.height = data.height
            window.requestActivate()
            preview()
            backend.respond(result("a", true))
            const list = findChild(pane, "flowPreviewRows")
            const search = findChild(pane, "workflowPreviewSearch")
            tryVerify(() => list.itemAtIndex(1) && list.height >= list.itemAtIndex(1).height)
            // The blocking advice is actually visible in the viewport, not
            // merely enabled on a delegate below a zero-height clip.
            list.positionViewAtIndex(1, ListView.Contain)
            const row = list.itemAtIndex(1)
            const button = findChild(row, "locateWorkflowNode")
            const point = button.mapToItem(list, button.width/2, button.height/2)
            verify(point.x >= 0 && point.x < list.width && point.y >= 0 && point.y < list.height)
            verify(waitForPolish(window, 1000))
            mouseClick(search)
            tryCompare(search, "activeFocus", true)
            keyClick(Qt.Key_Down)
            tryCompare(list, "activeFocus", true)
            compare(list.currentIndex, 0)
            keyClick(Qt.Key_Down)
            tryCompare(list, "currentIndex", 1)
            keyClick(data.key, data.key === Qt.Key_Enter ? Qt.KeypadModifier : Qt.NoModifier)
            tryCompare(editor, "chosenId", "last")
            tryCompare(pane, "visible", false)
            verify(editor.notice.includes("调整输入数量"))
            compare(backend.jobs, [])
            compare(backend.calls.length, 1)
        }
        function test_rescanKeepsDisplayOnlyThenCloseResets() {
            window.requestActivate()
            preview()
            backend.respond(result("a", true))
            const search = findChild(pane, "workflowPreviewSearch")
            tryVerify(() => search.visible && search.width > 0)
            verify(waitForPolish(window, 1000))
            mouseClick(search)
            tryCompare(search, "activeFocus", true)
            keyClick("l"); keyClick("a")
            compare(search.text, "la")
            click(pane, "workflowPreviewFilterBlocked")
            compare(pane.shownRows.map(entry => entry.row.id), ["last"])
            click(pane, "rescanWorkflow")
            verify(!pane.ready && !pane.rows.length && !pane.snapshot)
            backend.respond(result("b"))
            // The blocker went away. Do not restore it from the old review.
            compare(pane.snapshot, "b".repeat(64))
            compare(search.text, "la")
            compare(pane.nodeFilter, "blocked")
            compare(pane.shownRows.length, 0)
            compare(pane.blocked, 0)
            click(pane, "workflowPreviewClearFilter")
            compare(pane.shownRows.length, 2)
            search.text = "last"
            pane.close()
            tryCompare(pane, "visible", false)
            preview()
            backend.respond(result("c"))
            compare(search.text, "")
            compare(pane.nodeFilter, "all")
            compare(pane.shownRows.length, 2)
            compare(backend.jobs, [])
        }
        function test_composingSearchKeepsCandidateKeysInField() {
            window.requestActivate()
            preview()
            backend.respond(result("a", true))
            const search = findChild(pane, "workflowPreviewSearch")
            const list = findChild(pane, "flowPreviewRows")
            verify(waitForPolish(window,1000))
            mouseClick(search)
            tryCompare(search, "activeFocus", true)
            verify(nativeTextInputProbe.inputMethod(search, "ha", ""))
            keyClick(Qt.Key_Down)
            verify(search.activeFocus && !list.activeFocus)
            keyClick(Qt.Key_Return)
            verify(search.activeFocus && pane.opened && !backend.jobs.length)
            verify(nativeTextInputProbe.inputMethod(search, "", "哈希"))
            compare(search.text, "哈希")
            keyClick(Qt.Key_Down)
            tryCompare(list, "activeFocus", true)
            keyClick(Qt.Key_Down)
            keyClick(Qt.Key_Return)
            tryCompare(editor, "chosenId", "last")
            compare(backend.jobs, [])
        }
        function test_revealHiddenBlockersWithoutSubmitting() {
            editor.nodes = fullGraph().nodes
            window.width = 544
            window.height = 460
            window.requestActivate()
            preview()
            backend.respond(detailed())
            const search = findChild(pane, "workflowPreviewSearch")
            const list = findChild(pane, "flowPreviewRows")
            const reveal = findChild(pane, "workflowPreviewRevealBlockers")
            verify(!reveal.visible)
            search.text = "last"
            click(pane, "workflowPreviewFilterWarning")
            compare(pane.shownRows.map(entry => entry.row.id), ["last"])
            verify(!pane.canRun && reveal.visible)
            click(pane, "workflowPreviewRevealBlockers")
            compare(search.text, "")
            compare(pane.nodeFilter, "blocked")
            compare(pane.shownRows.map(entry => entry.row.id), ["first"])
            verify(!reveal.visible && !pane.canRun)
            verify(list.height >= 40)
            compare(backend.calls.length, 1)
            compare(backend.jobs, [])
        }
        function test_keyboardUsesFilteredNodeAndRejectsChangedPlan() {
            window.requestActivate()
            preview()
            backend.respond(result("a", true))
            const list = findChild(pane, "flowPreviewRows")
            const search = findChild(pane, "workflowPreviewSearch")
            search.text = "last"
            tryCompare(list, "count", 1)
            verify(waitForPolish(window, 1000))
            mouseClick(search)
            keyClick(Qt.Key_Down)
            tryCompare(list, "activeFocus", true)
            editor.files = ["/changed-input.txt"]
            keyClick(Qt.Key_Return)
            tryVerify(() => pane.opened && !pane.ready)
            compare(editor.chosenId, "first")
            compare(backend.jobs, [])
            click(pane, "rescanWorkflow")
            backend.respond(result("b", true))
            compare(search.text, "last")
            tryCompare(list, "count", 1)
            verify(waitForPolish(window, 1000))
            mouseClick(search)
            tryCompare(search, "activeFocus", true)
            keyClick(Qt.Key_Down)
            tryCompare(list, "activeFocus", true)
            keyClick(Qt.Key_Return)
            tryCompare(editor, "chosenId", "last") // filtered index 0, graph index 1
            compare(backend.jobs, [])
        }
        function test_libraryListReturnIsNotRunOrAnEditorJump() {
            window.requestActivate()
            backend.storedGraph = JSON.stringify(fullGraph())
            backend.libraryPaths = ["/library/source.txt"]
            libraryPreview.showLibraryPlan({id:"lib", filter:{}, shown:[], selection:[]},
                                           "file:///library/saved-workflow.json", "/out")
            tryCompare(libraryPreview, "opened", true)
            backend.respond(result("a"))
            verify(libraryPreview.canRun)
            const list = findChild(libraryPreview, "flowPreviewRows")
            const search = findChild(libraryPreview, "workflowPreviewSearch")
            verify(waitForPolish(window, 1000))
            mouseClick(search)
            keyClick(Qt.Key_Down)
            tryCompare(list, "activeFocus", true)
            keyClick(Qt.Key_Enter)
            verify(libraryPreview.opened && !libraryPreview.pending)
            compare(backend.calls.length, 1)
            compare(backend.jobs, [])
        }
        function test_directWithoutPreview() {
            click(editor, "runEditorFlow")
            compare(backend.calls.length, 0)
            compare(backend.jobs.length, 1)
            compare(backend.submittedSnapshots, [])
        }
    }
}
