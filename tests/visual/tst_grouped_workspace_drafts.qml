import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    width: 960
    height: 700
    ApplicationWindow {
        id: win
        width: 900
        height: 650
        visible: true
        header: ToolBar { height: 53 }
        footer: ToolBar { height: 28 }
        QtObject {
            id: backend
            property var tools: [
                {id: "alpha", label: "A", minimum: 0, params: [
                    {key: "value", label: "prefix", kind: "text", default: "default"},
                    {key: "flag", label: "include", kind: "bool", default: "true"},
                    {key: "pass", label: "secret", kind: "password", default: ""},
                    {key: "hidden", kind: "internal", default: ""}]},
                {id: "beta", label: "B", minimum: 0, params: [
                    {key: "value", label: "prefix", kind: "text", default: "other"}]}]
            property var jobs: []
            property bool inspecting: false
            function localPath(url) { return String(url) }
            function helpEntry(id) {
                return id === "alpha" ? {summary: "参数说明", steps: ["选择设置", "执行"]} : {}
            }
            function inputMetadata(path) { return {path, file: true, suffix: "txt"} }
        }
        C.ToolWorkspace {
            id: pane
            controller: backend
            outputDirectory: "/tmp/out"
        }
    }

    TestCase {
        name: "GroupedWorkspaceDrafts"
        when: windowShown
        function open() {
            win.requestActivate()
            pane.show("A+B", ["alpha", "beta"], ["/tmp/test.txt"], "documents")
            tryCompare(pane, "opened", true)
        }
        function pick(i) {
            const list = findChild(pane.contentItem, "workspaceOperations")
            verify(!!list)
            const row = list.itemAtIndex(i)
            verify(!!row)
            mouseClick(row)
            tryCompare(list, "currentIndex", i)
            compare(pane.selected.id, i === 0 ? "alpha" : "beta")
        }
        function control(key) {
            let edit = null
            function visit(item) {
                if (!item || edit) return
                if (item.objectName === "toolParameterEditor" && item.parameter.key === key) {
                    edit = item.control
                    return
                }
                for (const child of item.children || []) visit(child)
            }
            visit(pane.contentItem)
            verify(!!edit, "No editor: "+key)
            return edit
        }
        function test_staleAdmissionAndRuntimeClearedOnlyForEditingContext() {
            open()
            function warning() { return findChild(pane.contentItem,"groupErrorFeedback") }
            const revision = pane.admissionRevision
            pane.admissionFeedback = {reason:"示例范围是 1–3。",field:"value",copyText:"安全格式。"}
            tryVerify(() => warning()?.visible && warning().reason.includes("1–3"))
            const go = findChild(warning(),"feedbackFix")
            verify(go.visible); mouseClick(go)
            tryVerify(() => control("value").activeFocus)
            pane.setParameter("value", "2")
            tryVerify(() => !warning()?.visible && pane.admissionRevision > revision)
            backend.jobs = [{taskId:"old",state:"失败",message:"错误仍在历史里。"}]
            pane.submittedJobId = "old"
            tryVerify(() => warning()?.visible && warning().reason === backend.jobs[0].message)
            pane.paths = ["/tmp/changed.txt"]
            tryVerify(() => !warning()?.visible)
            compare(backend.jobs[0].message,"错误仍在历史里。")
        }

        function test_differentInputBatchDoesNotRestoreInactiveParameters() {
            open()
            pane.setParameter("value", "settings for first file")
            pick(1)
            pane.addFiles(["/tmp/test.txt", ""])
            pick(0)
            compare(control("value").text, "settings for first file")
            pick(1)
            pane.addFiles(["/tmp/second.txt", "/tmp/second.txt"])
            pick(0)
            compare(control("value").text, "default")
            compare(pane.paths, ["/tmp/test.txt", "/tmp/second.txt"])
        }
        function test_compactPopupUsesOverlayViewport() {
            win.width = 684; win.height = 510
            open()
            waitForPolish(win)
            verify(Math.abs(pane.height - (win.height - 32)) < 1,
                   "Popup deducted the main window chrome a second time: " + pane.height)
            const first = control("value")
            const center = first.mapToItem(null, first.width / 2, first.height / 2)
            for (let it = first; it; it = it.parent) {
                if (it.clip) {
                    const at = it.mapFromItem(null, center.x, center.y)
                    verify(at.x >= 0 && at.y >= 0 && at.x < it.width && at.y < it.height,
                           "First editable control was clipped")
                }
            }
            mouseClick(first)
            tryCompare(first, "activeFocus", true)
        }
        function cleanup() {
            pane.close()
            tryCompare(pane, "visible", false)
            win.width = 900; win.height = 650
        }
        function test_uncommittedEditsSurviveOperationSwitchButNotClose() {
            open()
            tryVerify(() => pane.selected && pane.selected.id === "alpha")
            let edit = control("value")
            mouseClick(edit); edit.selectAll(); keyClick(Qt.Key_0)
            tryCompare(edit, "text", "0")
            const toggle = control("flag"); mouseClick(toggle)
            tryCompare(toggle, "checked", false)
            pane.setParameter("pass", "TEST-ONLY")
            pane.setParameter("hidden", "internal")
            pick(1)
            compare(control("value").text, "other")
            pick(0)
            compare(control("value").text, "0")
            compare(control("flag").checked, false)
            compare(control("pass").text, "")
            compare(pane.parameters.hidden, "")
            compare(pane.paths, ["/tmp/test.txt"])
            edit = control("value")
            waitForPolish(win)
            verify(waitForRendering(edit))
            mouseClick(edit)
            tryCompare(edit, "activeFocus", true)
            edit.selectAll()
            keyClick(Qt.Key_Backspace)
            tryCompare(edit, "text", "")
            compare(pane.parameters.value, "")
            pick(1); pick(0)
            compare(control("value").text, "")
            pane.close(); tryCompare(pane, "visible", false)
            open()
            compare(control("value").text, "default")
            compare(control("flag").checked, true)
        }
    }
}
