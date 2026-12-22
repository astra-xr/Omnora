import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// Interaction contract; verify_library_input_receipt uses real files and catalog.
Item {
    id: h
    width: 684; height: 510
    property var current: []
    property var events: []
    property int refreshes: 0
    property bool temporary: false
    property string token: "a:1"
    property int sourceEpoch: 0
    readonly property var a: "/one/资料.txt"
    readonly property var b: "/two/资料.txt"
    property var live: null
    readonly property var scope: ({mode:"selected", asset:"", id:"library", filter:{source:""}, shown:["Y","X","Z"], selection:{X:b,Y:a,Z:b}})
    QtObject {
        id: receiptBackend
        property int calls: 0
        property var reply: null
        function libraryInputReceipt(id, filter, shown, selection) {
            ++calls
            return reply
        }
    }
    ApplicationWindow {
        id: win
        width: 684; height: 510; visible: true
        C.LibraryInputReview {
            id: review
            controller: receiptBackend; workspaceInputs: h.current; workspaceRevision: h.token
            temporaryBatch: h.temporary; sourceRevision: h.sourceEpoch; sourceOpen: true; currentSource: (mode, asset) => h.live
            onTransferred: (mode, paths) => h.events = h.events.concat([{mode, paths:Array.from(paths)}])
            onRefreshRequested: ++h.refreshes
        }
    }
    TestCase {
        name: "LibraryInputReview"
        when: windowShown
        function init() {
            review.close()
            tryCompare(review, "visible", false)
            h.live = JSON.parse(JSON.stringify(h.scope))
            h.current = ["/manual", h.a, "/manual"]; h.events = []; h.refreshes = 0
            h.temporary = false; h.token = "a:1"; h.sourceEpoch = 0
            receiptBackend.calls = 0
            receiptBackend.reply = {paths: [h.a, h.b], inputStamps: ["dev:1","dev:2","dev:2"], catalogStamp: "generation"}
        }
        function open() {
            compare(review.offer(h.scope), "")
            tryCompare(review, "opened", true)
            tryCompare(review, "actionable", true)
        }
        function click(name) {
            const control = findChild(review, name)
            verify(control && control.visible && control.enabled && control.width > 0)
            mouseClick(control)
        }
        function test_appendOrder() {
            open()
            compare(review.proposal.additions, [h.b])
            compare(review.proposal.rows, [{path:h.a,added:false},{path:h.b,added:true}])
            verify(findChild(review, "libraryInputSummary").text.includes("3 个引用 / 2 条路径"))
            click("appendLibraryInputs")
            compare(h.events, [{mode:"append", paths:["/manual",h.a,"/manual",h.b]}])
            compare(receiptBackend.calls, 2)
            verify(!review.applyChoice("replace"))
        }
        function test_replaceOrKeep() {
            h.temporary = true; h.current = [h.b,h.a]; open()
            compare(review.proposal.additions, []); verify(!review.proposal.same)
            click("replaceWithLibraryInputs")
            compare(h.events, [{mode:"replace", paths:[h.a,h.b]}])
            h.current = [h.a,h.b]; open()
            verify(review.proposal.same); click("appendLibraryInputs")
            compare(h.events[1], {mode:"append", paths:[h.a,h.b]})
        }
        function test_emptyManualOrTemporary() {
            h.current = []
            compare(review.offer(h.scope), "")
            compare(h.events, [{mode:"replace",paths:[h.a,h.b]}]); verify(!review.visible)
            h.temporary = true
            open(); click("cancelLibraryInputs"); compare(h.events.length, 1)
        }
        function test_cancelHasSafeFocus() {
            win.requestActivate()
            tryCompare(win, "active", true)
            open()
            tryCompare(findChild(review, "cancelLibraryInputs"), "activeFocus", true)
            keyClick(Qt.Key_Escape)
            tryCompare(review, "visible", false)
            compare(h.events, []); compare(receiptBackend.calls, 1); compare(h.refreshes, 0)
        }
        function test_nativeMismatch_data() {
            return [{tag:"file identity", diff:{inputStamps:["dev:1","dev:2","other"]}},
                    {tag:"catalog ABA", diff:{catalogStamp:"re-added"}},
                    {tag:"path order", diff:{paths:[h.b,h.a]}},
                    {tag:"partial member", diff:{inputStamps:["dev:1","dev:2"]}},
                    {tag:"missing", diff:{error:"所选路径已不存在"}}]
        }
        function test_nativeMismatch(row) {
            open()
            receiptBackend.reply = Object.assign({}, receiptBackend.reply, row.diff)
            click("replaceWithLibraryInputs")
            verify(review.visible && review.failure && !review.actionable)
            verify(!findChild(review,"appendLibraryInputs").enabled)
            compare(h.events, []); compare(receiptBackend.calls, 2)
            click("refreshLibraryInputs"); compare(h.refreshes, 1)
            compare(h.events, [])
        }
        function test_contextMismatch_data() {
            return [{tag:"queue"}, {tag:"project"}, {tag:"selection"}, {tag:"temporary"}]
        }
        function test_contextMismatch(row) {
            open()
            if (row.tag === "queue") h.current = h.current.slice().reverse().concat("/new")
            else if (row.tag === "project") h.token = "b:2"
            else if (row.tag === "selection") ++h.sourceEpoch
            else h.temporary = true
            tryCompare(review,"stale",true)
            verify(!review.applyChoice("append"))
            verify(!findChild(review, "replaceWithLibraryInputs").enabled)
            click("cancelLibraryInputs"); compare(h.events, []); compare(receiptBackend.calls, 1)
        }
        function test_inPlaceChange_data() {
            return [{tag:"input"}, {tag:"checked path"}, {tag:"shown order"}, {tag:"filter"}]
        }
        function test_inPlaceChange(row) {
            open()
            // No assignments to the bound var or its revision.
            if (row.tag === "input") h.current.push("new")
            else if (row.tag === "checked path") h.live.selection.X = "moved"
            else if (row.tag === "shown order") h.live.shown.reverse()
            else h.live.filter.tag = "other"
            verify(!review.applyChoice("replace"))
            verify(review.visible && review.failure); compare(h.events, []); compare(receiptBackend.calls, 1)
        }
        function test_unsupportedSnapshot() {
            receiptBackend.reply = {paths:[h.a,h.a], inputStamps:["x","y","z"], catalogStamp:"g"}
            verify(review.offer(h.scope).length > 0)
            verify(!review.visible); compare(h.events, [])
        }
    }
}
