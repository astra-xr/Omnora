import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Real controls and input events; the asynchronous worker is replaceable here
// so a close or a project switch can be interleaved before its completion.
Item {
    QtObject {
        id: backend
        property var tools: []
        property var jobs: []
        property bool inspecting: false
        property string activeProject: "project-a"
        property var requests: []
        property var fixtures: []
        signal renamePreviewReady(var rows, string plan, string error)
        function reset() {
            inspecting = false; activeProject = "project-a"; requests = []; jobs = []
            const data = []
            for (let i = 0; i < 83; ++i) {
                const old = i >= 81 ? "同名<图>.txt" : i === 12 ? "Cafe\u0301.txt" : "Source-" + i + ".txt"
                const dir = i === 81 ? "一轮备考" : i === 82 ? "二轮备考" : "其它"
                const source = "/资料/" + "长目录/".repeat(12) + dir + "/" + old
                data.push({ source, old, name: i >= 81 ? "重复.txt" : i === 12 ? "Re\u0301sume\u0301.txt" : "Note-" + i + ".txt" })
            }
            fixtures = data
        }
        function previewRename(inputs, opts) {
            requests = requests.concat([{inputs: inputs.slice(), opts: JSON.parse(JSON.stringify(opts))}])
            inspecting = true
        }
        function respond(error) {
            const names = requests[requests.length-1].opts.manual_names || {}
            const rows = fixtures.map(item => ({
                source: item.source, old: item.old, name: names[item.source] || item.name,
                custom: !!names[item.source], error: ""
            }))
            for (const row of rows) {
                if (rows.some(other => other !== row && other.name.toLowerCase() === row.name.toLowerCase()))
                    row.error = "新文件名重复"
            }
            inspecting = false
            renamePreviewReady(error ? [] : rows, error ? "" : String(requests.length).padStart(64, "m"), error || "")
        }
        function submit(id, inputs, opts, dest) {
            jobs = jobs.concat([{id, inputs: inputs.slice(), opts: JSON.parse(JSON.stringify(opts)), dest}])
            return "new-job"
        }
    }
    ApplicationWindow {
        id: win; visible: true; width: 684; height: 510
        C.RenamePreview { id: pane; controller: backend }
    }
    TestCase {
        name: "RenameReview"
        when: windowShown
        property var original: ["/资料/原文件夹", "/独立文件.txt"]
        function sizes() { return [{tag:"small", w:684, h:510}, {tag:"large", w:1180, h:790}] }
        function init() { backend.reset(); C.Theme.reduceMotion = true }
        function cleanup() {
            pane.close()
            tryCompare(pane, "visible", false)
            C.Theme.reduceMotion = false
        }
        function named(id, root) {
            const o = findChild(root || win, id); verify(!!o, id); return o
        }
        function inWindow(item) {
            const p = item.mapToItem(win.contentItem, 0, 0)
            verify(item.visible && item.width > 0 && item.height > 0 &&
                p.x >= -1 && p.y >= -1 && p.x+item.width <= win.width+1 && p.y+item.height <= win.height+1, item.objectName)
        }
        function click(o) {
            verify(waitForPolish(win)); inWindow(o); verify(o.enabled, o.objectName); mouseClick(o)
        }
        function open(data) {
            win.width = data.w; win.height = data.h; win.requestActivate()
            pane.showPreview(original, {prefix: "work", manual_names: {"old":"old"}, expected_plan:"old"}, "/out")
            tryCompare(pane, "opened", true); tryVerify(() => win.active)
            verify(backend.inspecting); compare(backend.requests.length, 1)
            compare(backend.requests[0].opts, {prefix:"work"})
            compare(backend.requests[0].inputs, original)
            backend.respond()
            verify(waitForPolish(win))
            compare(pane.issueCount, 2); compare(named("renamePreviewRows").count, 83)
            compare(named("renameSubmit").enabled, false)
        }
        function enterText(field, value) {
            click(field)
            keyClick(Qt.Key_A, Qt.ControlModifier)
            verify(nativeTextInputProbe.inputMethod(field, "", value))
            compare(field.text, value)
        }
        function edit(index, byMouse) {
            const list = named("renamePreviewRows")
            if (byMouse) {
                list.positionViewAtIndex(index, ListView.Contain); list.forceLayout()
                click(named("renameEdit_" + index, list.itemAtIndex(index)))
            } else {
                keyClick(Qt.Key_Return)
            }
            const dlg = named("editRenameRow"); tryCompare(dlg, "opened", true)
            compare(named("renameSourcePath").text, pane.shownRows[index].source)
            tryCompare(named("renameRowName"), "activeFocus", true)
        }
        function test_hiddenAndSameName_data() { return sizes() }
        function test_hiddenAndSameName(data) {
            open(data)
            const field = named("renameSearch"), list = named("renamePreviewRows"), run = named("renameSubmit")
            verify(list.height >= 150)
            for (const id of ["renameSearch","renameIssuesOnly","renameRefresh","renameBack","renameSubmit"]) inWindow(named(id))
            enterText(field, "nOtE-7.TxT"); compare(list.count, 1)
            compare(pane.shownRows[0].old, "Source-7.txt")
            verify(!run.enabled && named("renameRevealIssues").visible)
            pane.submitPreview(); compare(backend.jobs, [])
            enterText(field, "CAFÉ"); compare(list.count, 1)
            compare(pane.shownRows[0].source, backend.fixtures[12].source)
            enterText(field, "RÉSUMÉ"); compare(list.count, 1)
            compare(pane.shownRows[0].name, backend.fixtures[12].name)
            enterText(field, "SOURCE-10"); compare(list.count, 1)
            compare(pane.shownRows[0].name, "Note-10.txt")
            enterText(field, "不存在"); compare(list.count, 0)
            verify(named("renameEmptyState").visible)
            verify(named("renameMatchSummary").text.includes("0 / 83") && !run.enabled)
            click(named("renameRevealIssues"))
            compare(field.text, ""); verify(named("renameIssuesOnly").checked)
            compare(list.count, 2)
            list.forceLayout()
            verify(named("renameRowDirectory_0", list.itemAtIndex(0)).text.endsWith("一轮备考/"))
            verify(named("renameRowDirectory_1", list.itemAtIndex(1)).text.endsWith("二轮备考/"))
            enterText(field, "二轮备考"); compare(list.count, 1)
            keyClick(Qt.Key_Down); tryCompare(list, "activeFocus", true)
            edit(0, false)
            const path = named("renameSourcePath"), editor = named("renameRowName")
            verify(path.readOnly && path.selectByMouse); compare(path.text, backend.fixtures[82].source)
            enterText(editor, "取消，不提交.txt")
            keyClick(Qt.Key_Escape); tryCompare(named("editRenameRow"), "visible", false)
            tryCompare(list, "activeFocus", true); compare(backend.requests.length, 1)
            compare(pane.shownRows[list.currentIndex].source, backend.fixtures[82].source)
            click(named("renameClearFilters")); tryCompare(list, "count", 83)
            tryCompare(field, "activeFocus", true); compare(field.text, ""); verify(!named("renameIssuesOnly").checked)
            verify(!run.enabled && backend.jobs.length === 0)
        }
        function test_fixRefreshFullBatch_data() { return sizes() }
        function test_fixRefreshFullBatch(data) {
            open(data)
            const list = named("renamePreviewRows"), field = named("renameSearch"), run = named("renameSubmit")
            click(named("renameIssuesOnly"))
            enterText(field, "同名"); compare(list.count, 2)
            keyClick(Qt.Key_Down); tryCompare(list, "activeFocus", true)
            keyClick(Qt.Key_Down); compare(list.currentIndex, 1)
            edit(1, false)
            enterText(named("renameRowName"), "归档二轮.txt"); click(named("recheckRenameRow"))
            tryCompare(named("editRenameRow"), "visible", false)
            compare(backend.requests.length, 2); compare(backend.requests[1].inputs, original)
            const fixed = backend.fixtures[82].source
            compare(backend.requests[1].opts.manual_names[fixed], "归档二轮.txt")
            verify(pane.loading && !run.enabled && !named("renameRefresh").enabled)
            backend.respond()
            tryCompare(list, "count", 0); tryCompare(field, "activeFocus", true)
            compare(field.text, "同名"); verify(named("renameIssuesOnly").checked && named("renameEmptyState").visible)
            verify(run.enabled && pane.issueCount === 0 && backend.jobs.length === 0)
            click(named("renameClearFilters"))
            tryCompare(list, "currentIndex", 82)
            enterText(field, "归档"); tryCompare(list, "count", 1)
            click(named("renameRefresh")); verify(!run.enabled)
            compare(backend.requests.length, 3); compare(backend.requests[2].opts, backend.requests[1].opts)
            backend.respond("读取原件失败")
            verify(!run.enabled && !pane.planId && named("renameRefresh").enabled)
            compare(list.count, 0); compare(field.text, "归档"); verify(named("renameMatchSummary").text.includes("失败"))
            click(named("renameRefresh")); backend.respond()
            tryCompare(list, "count", 1); tryCompare(list, "activeFocus", true)
            compare(pane.shownRows[list.currentIndex].source, fixed); verify(run.enabled)
            click(run)
            tryCompare(pane, "visible", false)
            compare(backend.jobs.length, 1); compare(backend.jobs[0].id, "file.rename")
            compare(backend.jobs[0].inputs, original); compare(backend.jobs[0].opts.manual_names[fixed], "归档二轮.txt")
            compare(backend.jobs[0].opts.expected_plan, String(4).padStart(64, "m"))
            compare(pane.rows, []); compare(pane.options, {}); compare(pane.inputs, []); compare(pane.planId, "")
        }
        function test_exactRefreshAndRestoreRule() {
            open({w:544,h:400})
            const list = named("renamePreviewRows"), field = named("renameSearch")
            enterText(field, "备考"); compare(list.count, 2)
            edit(1, true)
            enterText(named("renameRowName"), "唯一名.txt"); keyClick(Qt.Key_Return)
            tryCompare(named("editRenameRow"), "visible", false)
            backend.respond(); tryCompare(list, "activeFocus", true); compare(list.currentIndex, 1)
            click(named("renameRefresh")); backend.respond()
            tryCompare(list, "activeFocus", true); compare(list.currentIndex, 1)
            compare(pane.shownRows[list.currentIndex].source, backend.fixtures[82].source)
            keyClick(Qt.Key_Home); compare(list.currentIndex, 0)
            keyClick(Qt.Key_End); compare(list.currentIndex, 1)
            keyClick(Qt.Key_Enter, Qt.KeypadModifier)
            tryCompare(named("editRenameRow"), "opened", true)
            compare(named("renameRowName").text, "唯一名.txt")
            click(named("renameRestoreRule")); backend.respond()
            tryCompare(list, "activeFocus", true); compare(list.currentIndex, 1)
            compare(backend.requests[3].opts.manual_names, {})
            verify(!named("renameSubmit").enabled); compare(pane.issueCount, 2)
            compare(backend.jobs, [])
        }
        function test_imeAndKeyboard() {
            open({w:684,h:510})
            const list = named("renamePreviewRows"), field = named("renameSearch")
            click(field); verify(nativeTextInputProbe.inputMethod(field, "tong", ""))
            keyClick(Qt.Key_Down); keyClick(Qt.Key_Return)
            verify(field.activeFocus && !list.activeFocus && !named("editRenameRow").visible)
            verify(nativeTextInputProbe.inputMethod(field, "", "同名")); compare(list.count, 2)
            keyClick(Qt.Key_Down); tryCompare(list, "activeFocus", true)
            edit(0, false)
            const name = named("renameRowName")
            verify(nativeTextInputProbe.inputMethod(name, "xin", ""))
            keyClick(Qt.Key_Return)
            verify(named("editRenameRow").visible && backend.requests.length === 1)
            verify(nativeTextInputProbe.inputMethod(name, "", "新名字"))
            keyClick(Qt.Key_Escape)
            tryCompare(list, "activeFocus", true); compare(backend.requests.length, 1)
        }
        function test_nearestWhenFixedRowDisappears() {
            open({w:684,h:510})
            // A third conflicting item remains in view, but is not the row just fixed.
            backend.fixtures = backend.fixtures.concat([{source:"/第三/其它.txt", old:"其它.txt", name:"重复.txt"}])
            click(named("renameRefresh")); backend.respond()
            click(named("renameIssuesOnly")); const list = named("renamePreviewRows")
            tryCompare(list, "count", 3)
            edit(1, true); enterText(named("renameRowName"), "修正.txt")
            click(named("recheckRenameRow")); backend.respond()
            tryCompare(list, "count", 2); tryCompare(list, "activeFocus", true)
            compare(list.currentIndex, 1); compare(pane.shownRows[1].source, "/第三/其它.txt")
            verify(!named("renameSubmit").enabled && !backend.jobs.length)
        }
        function test_projectCloseLateAndNewSession() {
            open({w:684,h:510})
            const field = named("renameSearch")
            enterText(field, "二轮备考"); click(named("renameIssuesOnly")); edit(0, true)
            enterText(named("renameRowName"), "新名.txt")
            click(named("recheckRenameRow")); verify(pane.loading)
            backend.activeProject = "project-b"
            tryCompare(pane, "visible", false); verify(!pane.applicable)
            compare(pane.inputs, []); compare(pane.rows, []); compare(pane.options, {})
            compare(field.text, ""); verify(!named("renameIssuesOnly").checked)
            pane.showPreview(["/other"], {}, "/b")
            verify(!pane.visible && backend.requests.length === 2)
            backend.respond()
            compare(pane.rows, []); compare(pane.planId, ""); compare(backend.jobs, [])
            pane.showPreview(["/other"], {}, "/b")
            tryCompare(pane, "opened", true); backend.respond()
            compare(backend.requests[2].inputs, ["/other"]); compare(backend.requests[2].opts, {})
            compare(pane.previewProject, "project-b"); compare(field.text, "")
            compare(named("renamePreviewRows").count, 83); compare(pane.issueCount, 2)
            click(named("renameBack")); tryCompare(pane, "visible", false)
            pane.submitPreview(); compare(backend.jobs, [])
        }
    }
}
