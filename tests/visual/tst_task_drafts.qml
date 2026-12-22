import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Mouse and focus exercise with a catalogue fixture; --verify-ui repeats the
// handoff with the real controller, worker, files and history list.
Item {
    width: 684; height: 510
    QtObject {
        id: backend
        property var draftTaskIds: ["one"]
        property var jobs: []
        property int inputLimit: 1
        property var originalPaths: ["甲.txt"]
        property var tools: [{
            id: "text.number_lines", label: "文本添加行号", minimum: 1, maximum: inputLimit, missing_engines: [],
            params: [{key: "start", kind: "number", label: "起始编号", default: "1"}],
            input_contract: {kind: "file", suffixes: ["txt"], strict: true}
        }]
        property int timestamp: 1
        property int revision: 0
        property bool stillFailed: true
        property var applied: []
        function reviewTaskDraft(id, paths) {
            const failure = id === "failed"
            if (!draftTaskIds.includes(id) || (failure && !stillFailed)) return {}
            const row = path => ({name: path, path: path, suffix: path.split(".").pop(), file: true, modifiedMs: timestamp})
            const originals = originalPaths.map(path => {
                const original = row(path)
                if (failure && path === "甲.txt" && revision > 0) original.issue = "大小或修改时间有变化"
                return original
            })
            return {taskId: id, toolId: tools[0].id, fromFailure: failure, params: {start: "23"}, workspaceValid: true,
                    workspace: paths.map(path => {
                        const value = row(path)
                        if (failure && path === "甲.txt" && revision > 0) {
                            value.modifiedMs += revision
                            value.revisedInput = true
                        }
                        return value
                    }), originals: originals}
        }
    }
    C.TaskDraftDialog {
        id: dialog
        controller: backend
        workspaceInputs: []
        onDraftChosen: (tool, paths, values) => backend.applied = [tool.id, paths, values.start]
    }
    TestCase {
        name: "TaskDrafts"
        when: windowShown
        function init() {
            backend.draftTaskIds = ["one", "failed"]
            backend.stillFailed = true
            backend.revision = 0
            backend.timestamp = 1
            backend.applied = []
            backend.jobs = []
            backend.originalPaths = ["甲.txt"]
            backend.inputLimit = 1
            dialog.temporaryBatch = false
            dialog.contextToken = ""
            dialog.workspaceInputs = []
        }
        function cleanup() { dialog.close() }
        function open() {
            dialog.showTask("one")
            tryCompare(dialog, "opened", true)
        }
        function button(name) { return findChild(dialog, name) }
        function test_currentFiles() {
            dialog.workspaceInputs = ["乙.txt"]
            open()
            verify(!dialog.originals)
            mouseClick(button("applyTaskDraft"))
            compare(backend.applied, ["text.number_lines", ["乙.txt"], "23"])
            tryCompare(dialog, "visible", false)
            compare(dialog.picked.length, 0)
        }
        function test_staleRefreshThenSelect() {
            dialog.workspaceInputs = ["wrong.bin"]
            open()
            const apply = button("applyTaskDraft")
            verify(!apply.enabled)
            mouseClick(button("draftOriginals"))
            verify(apply.enabled)
            mouseClick(button("draftToggleAll"))
            verify(!apply.enabled)
            mouseClick(button("draftToggleAll"))
            backend.timestamp++
            mouseClick(apply)
            verify(dialog.visible && dialog.notice && !apply.enabled)
            compare(backend.applied, [])
            mouseClick(button("recheckTaskDraft"))
            verify(apply.enabled)
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", ["甲.txt"], "23"])
        }
        function openFailure(paths) {
            dialog.workspaceInputs = paths
            dialog.showTask("failed")
            tryCompare(dialog, "opened", true)
            verify(dialog.recovery)
            compare(backend.applied, [])
        }
        function test_correctedOriginalNeedsExplicitCurrentVersion() {
            backend.revision = 1
            openFailure(["甲.txt"])
            const apply = button("applyTaskDraft"), accept = button("acceptRevisedInputs")
            verify(dialog.originals && !apply.enabled && !accept.visible)
            mouseClick(button("draftWorkspace"))
            verify(!dialog.originals && accept.visible && !accept.checked && !apply.enabled)
            accept.forceActiveFocus(Qt.TabFocusReason)
            keyClick(Qt.Key_Space)
            verify(accept.checked && apply.enabled)
            mouseClick(button("draftOriginals"))
            verify(!accept.visible && !apply.enabled)
            mouseClick(button("draftWorkspace"))
            verify(accept.visible && !accept.checked && !apply.enabled)
            mouseClick(accept)
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", ["甲.txt"], "23"])
        }
        function test_anotherRevisionRequiresFreshReviewAndFreshConsent() {
            backend.revision = 1
            openFailure(["甲.txt"])
            const apply = button("applyTaskDraft"), accept = button("acceptRevisedInputs")
            mouseClick(button("draftWorkspace"))
            mouseClick(accept)
            backend.revision = 2
            mouseClick(apply)
            verify(dialog.visible && dialog.notice && !apply.enabled)
            compare(backend.applied, [])
            const notice = dialog.notice
            mouseClick(button("draftOriginals"))
            dialog.pick("甲.txt", false)  // same callback as unchecking the stale original
            compare(dialog.notice, notice)
            mouseClick(button("draftLater"))
            compare(dialog.notice, notice)
            // An old snapshot looking current again is still not explicit review.
            backend.revision = 1
            verify(!dialog.applyReviewed())
            backend.revision = 3
            mouseClick(button("draftWorkspace"))
            mouseClick(button("recheckTaskDraft"))
            verify(!dialog.notice && !accept.checked && !apply.enabled)
            mouseClick(accept)
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", ["甲.txt"], "23"])
        }
        function test_deferredDoesNotRunOrTakeUnchosenFiles() {
            openFailure(["不适用.bin"])
            const apply = button("applyTaskDraft")
            verify(!dialog.originals && !apply.enabled)
            const later = button("draftLater")
            verify(later.visible)
            mouseClick(later)
            verify(apply.enabled && !button("acceptRevisedInputs").visible)
            compare(dialog.selected.length, 0)
            mouseClick(button("draftWorkspace"))
            verify(!apply.enabled)
            mouseClick(later)
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
            compare(backend.applied, [])
            compare(dialog.workspaceInputs, ["不适用.bin"])
            openFailure(["不适用.bin"])
            verify(!apply.enabled)  // reopening cannot implicitly consent to dropping inputs
            mouseClick(later)
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", [], "23"])
        }
        function test_batchWarningDistinguishesExactOrderAndDeferring() {
            dialog.temporaryBatch = true
            dialog.contextToken = "projectA:1"
            backend.inputLimit = 2
            backend.originalPaths = ["甲.txt", "乙.txt"]
            openFailure(["乙.txt", "甲.txt"])
            const message = button("draftHandoffNotice"), apply = button("applyTaskDraft")
            verify(message.visible && !dialog.replacingBatch && apply.enabled)
            verify(message.text.includes("保留") && message.text.includes("返回原队列"))
            mouseClick(button("draftOriginals"))
            verify(dialog.replacingBatch && apply.enabled)
            verify(message.text.includes("结束临时批次")) // same set but a different order is replacement
            mouseClick(button("draftLater"))
            verify(dialog.replacingBatch && message.text.includes("结束临时批次"))
            mouseClick(button("draftWorkspace"))
            verify(!dialog.replacingBatch && message.text.includes("保留"))
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", ["乙.txt", "甲.txt"], "23"])
        }
        function test_batchContextChangesTwiceWithoutChangingThePaths() {
            dialog.temporaryBatch = true
            dialog.contextToken = "projectA:1"
            backend.revision = 1
            openFailure(["甲.txt"])
            const apply = button("applyTaskDraft"), accept = button("acceptRevisedInputs")
            const message = button("draftHandoffNotice"), recheck = button("recheckTaskDraft")
            mouseClick(button("draftWorkspace"))
            mouseClick(accept)
            verify(!dialog.replacingBatch && apply.enabled)
            dialog.contextToken = "projectA:2"
            verify(!apply.enabled && message.text.includes("重新检查") && !dialog.applyReviewed())
            compare(backend.applied, [])
            mouseClick(recheck)
            verify(!accept.checked && !apply.enabled)
            mouseClick(accept)
            verify(apply.enabled)
            dialog.contextToken = "projectB:3"
            verify(!apply.enabled && !dialog.applyReviewed())
            mouseClick(button("draftLater"))
            verify(!apply.enabled && message.text.includes("重新检查"))
            mouseClick(recheck)
            verify(dialog.replacingBatch && message.text.includes("结束临时批次") && apply.enabled)
            compare(backend.applied, [])
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", [], "23"])
        }
        function test_localRetryAndPeerClearNeverApplyAnOldFailure() {
            backend.jobs = [{taskId:"failed", state:"失败", message:"该文件：\n<b>无效</b>"},
                            {taskId:"unrelated", state:"失败", message:"不应出现在这里"}]
            openFailure(["另一批.txt"])
            const reason = button("draftFailureReason")
            verify(reason.visible && reason.textFormat === Text.PlainText)
            compare(reason.text, "上次失败：该文件： <b>无效</b>")
            const apply = button("applyTaskDraft")
            verify(apply.enabled)
            backend.stillFailed = false // a different window changed the DB; the visible list is stale
            mouseClick(apply)
            verify(dialog.visible && dialog.notice && !apply.enabled)
            compare(backend.applied, [])
            mouseClick(button("recheckTaskDraft"))
            verify(!apply.enabled && !dialog.tool)
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
            backend.stillFailed = true
            openFailure(["另一批.txt"])
            backend.draftTaskIds = ["one"] // this window requeued the task
            verify(!apply.enabled && !dialog.tool && !dialog.rows.length)
            backend.draftTaskIds = ["one", "failed"] // same ID, now a later failure
            verify(!apply.enabled && !dialog.applyReviewed())
            compare(backend.applied, [])
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
            open()
            verify(!dialog.recovery && !reason.visible && !button("draftLater").visible && !button("acceptRevisedInputs").visible)
            mouseClick(apply)
            compare(backend.applied, ["text.number_lines", ["另一批.txt"], "23"])
        }
        function test_evictionAndKeyboardCancel() {
            open()
            backend.draftTaskIds = []
            verify(!button("applyTaskDraft").enabled)
            compare(dialog.rows.length, 0)
            compare(dialog.picked.length, 0)
            verify(!dialog.applyReviewed())
            compare(backend.applied, [])
            keyClick(Qt.Key_Escape)
            tryCompare(dialog, "visible", false)
            compare(dialog.sourceId, "")
        }
    }
}
