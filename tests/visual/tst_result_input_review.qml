import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// UI state tests; filesystem checks and real C++ results are exercised by --verify-ui.
Item {
    id: harness
    width: 700; height: 520
    property var events: []
    property var old: []
    property var selection: []
    property bool batch: false
    property string project: "one"
    property string queueRevision: "q0"
    property int pickRevision: 1
    property int abandoned: 0
    readonly property var paths: ["/out/甲/a.txt", "/out/乙/a.txt"]
    QtObject {
        id: backend
        property var jobs: []
        property var reply: []
        property var requests: []
        function useResults(index, paths) {
            requests = requests.concat([{index: index, paths: Array.from(paths)}])
            return reply
        }
    }
    ApplicationWindow {
        id: win
        width: 684; height: 510; visible: true
        C.ResultInputReview {
            id: review
            controller: backend; workspaceInputs: harness.old; temporaryBatch: harness.batch
            projectKey: harness.project; revision: harness.queueRevision
            selectionRevision: harness.pickRevision; visibleSelection: harness.selection
            onTransferred: (mode, paths, history) => harness.events =
                harness.events.concat([{mode: mode, paths: Array.from(paths), history: history}])
            onProjectAbandoned: history => { if (history) ++harness.abandoned }
        }
    }
    TestCase {
        name: "ResultInputReview"
        when: windowShown
        function init() {
            review.close()
            tryCompare(review, "visible", false)
            harness.events = []
            harness.old = ["/source/a.txt", harness.paths[0], "/source/a.txt"]
            harness.selection = harness.paths.slice()
            harness.batch = false; harness.project = "one"; harness.queueRevision = "q0"
            harness.pickRevision = 1; harness.abandoned = 0
            backend.jobs = [{taskId: "first", state: "完成", directory: "/out", outputs: harness.paths.slice()}]
            backend.reply = harness.paths.slice(); backend.requests = []
        }
        function open(history = false) {
            verify(review.offer(0, harness.paths.slice(), history))
            tryCompare(review, "opened", true)
            tryCompare(review, "actionable", true)
            wait(20)
        }
        function click(name) {
            const control = findChild(review, name)
            verify(control && control.visible && control.enabled && control.width > 0)
            mouseClick(control)
        }
        function test_appendPreservesExistingOrderAndDuplicates() {
            open(true)
            compare(review.proposal.additions, [harness.paths[1]])
            compare(review.resultLabel(harness.paths[0]), "甲/a.txt")
            click("appendResultInputs")
            compare(harness.events, [{mode:"append", paths:harness.old.concat([harness.paths[1]]), history:true}])
            compare(backend.requests, [{index:0, paths:harness.paths}])
            verify(!review.applyChoice("replace"))
        }
        function test_keepEverythingAlreadyPresent() {
            harness.old = harness.paths.slice().reverse()
            open()
            compare(review.proposal.additions, [])
            compare(findChild(review, "appendResultInputs").text, "保留现有输入")
            click("appendResultInputs")
            compare(harness.events[0].paths, harness.old)
        }
        function test_replaceAndCancel() {
            open()
            click("cancelResultInputs")
            tryCompare(review, "visible", false)
            compare(harness.events.length, 0); compare(backend.requests.length, 0)
            open()
            click("replaceWithResultInputs")
            compare(harness.events, [{mode:"replace", paths:harness.paths, history:false}])
        }
        function test_escapeReturnsWithoutWriting() {
            win.requestActivate()
            tryCompare(win, "active", true)
            open(true)
            tryCompare(findChild(review, "cancelResultInputs"), "activeFocus", true)
            keyClick(Qt.Key_Escape)
            tryCompare(review, "visible", false)
            compare(backend.requests, []); compare(harness.events, [])
        }
        function test_emptyNormalQueueDirectButEmptyBatchProtected() {
            harness.old = []
            verify(review.offer(0, harness.paths, false))
            compare(harness.events[0].paths, harness.paths); verify(!review.visible)
            harness.events = []; harness.batch = true
            open()
            verify(review.proposal.batch); compare(harness.events, [])
            click("cancelResultInputs"); compare(harness.events, [])
        }
        function test_badOrDuplicateProposalDoesNotOpen() {
            verify(!review.offer(0, [], true))
            verify(!review.offer(-1, harness.paths, true))
            verify(!review.offer(0, [harness.paths[1]], false))
            verify(!review.offer(0, harness.paths.slice().reverse(), true))
            open(true)
            verify(!review.offer(0, harness.paths, false)); compare(backend.requests, [])
        }
        function test_noPartialAcceptance_data() {
            return [{tag:"partial", reply:[harness.paths[0]]}, {tag:"reordered", reply:harness.paths.slice().reverse()},
                    {tag:"changed", reply:[harness.paths[0], "/out/replacement.txt"]}, {tag:"unavailable", reply:[]}]
        }
        function test_noPartialAcceptance(data) {
            open(true); backend.reply = data.reply
            click("appendResultInputs")
            verify(review.visible && review.failure && !review.actionable)
            verify(!findChild(review, "replaceWithResultInputs").enabled)
            compare(harness.events, []); compare(backend.requests.length, 1)
            click("cancelResultInputs")
        }
        function test_changedSourceOrQueue_data() {
            return ["task", "directory", "state", "count", "queue", "batch", "filter", "selection"].map(tag => ({tag:tag}))
        }
        function test_changedSourceOrQueue(data) {
            const history = ["filter", "selection"].includes(data.tag)
            open(history)
            if (data.tag === "queue") harness.queueRevision = "q1"
            if (data.tag === "batch") harness.batch = true
            if (data.tag === "filter") harness.pickRevision += 1
            if (data.tag === "selection") harness.selection = [harness.paths[0]]
            if (["task", "directory", "state", "count"].includes(data.tag)) {
                const job = Object.assign({}, backend.jobs[0])
                if (data.tag === "task") job.taskId = "other"
                if (data.tag === "directory") job.directory = "/somewhere"
                if (data.tag === "state") job.state = "中断"
                if (data.tag === "count") job.outputs = []
                backend.jobs = [job]
            }
            tryCompare(review, "actionable", false)
            verify(!review.applyChoice("replace")); verify(!review.applyChoice("append"))
            compare(harness.events, []); compare(backend.requests, [])
            click("cancelResultInputs")
        }
        function test_legacyHistoryNeedsUniqueDirectoryAndUnchangedRecord() {
            const rows = harness.paths.map(path => ({path: path, bytes: 11, modifiedMs: 100, folder: false}))
            const oldJob = {directory: "/out", toolId: "split", state: "完成", outputs: rows}
            backend.jobs = [oldJob, oldJob]
            verify(!review.offer(0, harness.paths, true))
            backend.jobs = [oldJob]
            open(true)
            backend.jobs = [Object.assign({}, oldJob, {outputs: [rows[0], Object.assign({}, rows[1], {bytes:19})]})]
            tryCompare(review, "actionable", false)
            click("cancelResultInputs")
            tryCompare(review, "visible", false)
            backend.jobs = [oldJob]
            open(true)
            click("appendResultInputs")
            compare(harness.events[0].paths, harness.old.concat([harness.paths[1]]))
        }
        function test_changeProjectAbandonsHistory() {
            open(true)
            harness.project = "other"
            tryCompare(review, "visible", false)
            compare(harness.abandoned, 1); compare(harness.events, [])
        }
        function cleanup() {
            review.close()
            tryCompare(review, "visible", false)
        }
    }
}
