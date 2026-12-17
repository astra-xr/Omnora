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
        property var tools: [{
            id: "text.number_lines", label: "文本添加行号", minimum: 1, maximum: 1, missing_engines: [],
            params: [{key: "start", kind: "number", label: "起始编号", default: "1"}],
            input_contract: {kind: "file", suffixes: ["txt"], strict: true}
        }]
        property int timestamp: 1
        property var applied: []
        function reviewTaskDraft(id, paths) {
            if (!draftTaskIds.includes(id)) return {}
            const row = path => ({name: path, path: path, suffix: path.split(".").pop(), file: true, modifiedMs: timestamp})
            return {taskId: id, toolId: tools[0].id, params: {start: "23"}, workspaceValid: true,
                    workspace: paths.map(row), originals: [row("甲.txt")]}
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
            backend.draftTaskIds = ["one"]
            backend.applied = []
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
