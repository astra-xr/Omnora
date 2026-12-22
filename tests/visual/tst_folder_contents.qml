import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/FolderContentsPlan.js" as Plan

Item {
    ApplicationWindow {
        id: win
        visible: true; width: 684; height: 510
        C.FolderContentsReview {
            id: pane; inputs: session.queue; revision: String(session.generation)
            service: scanner
            // Extend the real enter transition in the dedicated focus test,
            // so it can interact with the visible modal before it has opened.
            enter: Transition {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: suite.slowEntry ? 700 : 0 }
            }
            onReplacementRequested: (paths, stamp, added) => {
                if (stamp === String(session.generation)) {
                    const previous = session.queue.slice(); session.queue = paths
                    pane.rememberUndo(previous, paths); ++session.replaced
                }
            }
            onRestorationRequested: (paths, stamp) => {
                if (stamp === String(session.generation)) session.queue = paths
            }
        }
    }
    QtObject {
        id: session
        property int generation: 0
        property int replaced: 0
        property var queue: []
        onQueueChanged: ++generation
    }
    // Controllable completion order, used only to exercise the actual modal.
    // The native scanner is separately tested with real directories.
    QtObject {
        id: scanner
        property var requests: []
        property int cancelled: 0
        signal finished(string requestId, var result)
        function scan(folder, recursive, requestId) {
            requests = requests.concat([{folder, recursive, requestId}])
        }
        function cancel() { ++cancelled }
        function send(files, at, error) {
            const n = at === undefined ? requests.length - 1 : at
            finished(requests[n].requestId, {ok:!error, error:error || "", files, skippedHidden:1,
                        skippedLinks:0, skippedOther:0, skippedFolders:requests[n].recursive ? 0 : 1})
        }
    }
    TestCase {
        id: suite
        name: "FolderContents"; when: windowShown
        property bool slowEntry: false
        readonly property var original: ["/before", "/案", "/after", "/案/既有.txt"]
        readonly property var direct: ["a.md","b.txt","既有.txt"]
        readonly property var nested: ["a.md","b.txt","sub/b.txt","既有.txt"]
        function init() {
            win.width = 684; win.height = 510; session.queue = original.slice()
            ++session.generation; session.replaced = 0; scanner.requests = []; scanner.cancelled = 0
            C.Theme.reduceMotion = true
        }
        function cleanup() {
            pane.close(); tryCompare(pane, "visible", false)
            slowEntry = false; C.Theme.reduceMotion = false
        }
        function obj(id) { const x = findChild(win,id); verify(!!x,id); return x }
        function open() {
            win.requestActivate(); verify(pane.show(1)); tryCompare(pane, "opened", true)
            compare(scanner.requests[scanner.requests.length - 1].recursive, false)
        }
        function click(id) {
            const x = typeof id === "string" ? obj(id) : id
            verify(waitForPolish(win))
            verify(x.visible && x.enabled && x.width > 0 && x.height > 0)
            const pt = x.mapToItem(win.contentItem,x.width/2,x.height/2)
            verify(pt.x >= 0 && pt.y >= 0 && pt.x < win.width && pt.y < win.height, x.objectName)
            mouseClick(x)
        }
        function test_viewAndApply_data() { return [{tag:"small",w:480,h:420},{tag:"large",w:1180,h:790}] }
        function test_viewAndApply(data) {
            win.width=data.w; win.height=data.h; open(); scanner.send(direct)
            click("folderContentsRecursive"); verify(scanner.requests[1].recursive); scanner.send(nested)
            compare(pane.chosen,3); compare(pane.plan.existing,1)
            const list = obj("folderContentsList"), search=obj("folderContentsSearch")
            compare(list.count,4); verify(list.height > 45)
            click("folderContentsNoneShown")
            search.text="b.txt"; compare(list.count,2); click("folderContentsAllShown")
            search.text="既有"; compare(list.count,1); compare(pane.chosen,2)
            list.forceLayout(); tryVerify(()=>list.itemAtIndex(0) !== null)
            compare(list.itemAtIndex(0).enabled,false)
            click("folderContentsConfirm")
            compare(session.queue,original); compare(session.replaced,0); compare(pane.phase,"confirming")
            scanner.send(nested); tryCompare(pane,"opened",false)
            compare(session.queue,["/before","/案/b.txt","/案/sub/b.txt","/after","/案/既有.txt"])
            compare(session.replaced,1)
        }
        function test_manualSelectionThenScopeAndReopen() {
            open(); scanner.send(direct)
            const list=obj("folderContentsList")
            list.forceLayout(); tryVerify(()=>list.itemAtIndex(0)!==null)
            click(list.itemAtIndex(0)); compare(pane.chosen,1)
            click("folderContentsRecursive"); scanner.send(nested)
            compare(pane.chosen,1); compare(pane.selected,[false,true,false,false])
            click("folderContentsCancel"); tryCompare(pane,"visible",false); compare(session.queue,original)
            open(); scanner.send(direct)
            compare(pane.chosen,2); verify(!pane.recursive && !pane.manualPick)
        }
        function test_recheckAndRefresh() {
            open(); scanner.send(direct)
            click("folderContentsConfirm"); scanner.send(["a.md","c.txt","既有.txt"])
            compare(pane.phase,"changed"); verify(!pane.canConfirm); compare(session.queue,original)
            click("folderContentsRefresh"); scanner.send(["a.md","c.txt","既有.txt"])
            compare(pane.phase,"ready"); compare(pane.chosen,1)
            verify(!pane.selected[1]); verify(pane.message.indexOf("未勾选")>=0)
            click("folderContentsConfirm"); scanner.send(["a.md","c.txt","既有.txt"])
            compare(session.queue,["/before","/案/a.md","/after","/案/既有.txt"])
        }
        function test_staleClosedAndOutOfOrder() {
            open(); const old=scanner.requests.length-1
            click("folderContentsRecursive"); scanner.send(nested); scanner.send(direct,old)
            verify(pane.recursive); compare(pane.chosen,3)
            click("folderContentsConfirm"); const pending=scanner.requests.length-1
            click("folderContentsCancel"); tryCompare(pane,"visible",false); verify(scanner.cancelled>0)
            open(); scanner.send(nested,pending)
            compare(pane.phase,"initial"); compare(pane.chosen,0); compare(session.replaced,0)
            scanner.send(direct); click("folderContentsConfirm"); ++session.generation; scanner.send(direct)
            compare(pane.phase,"stale"); verify(!pane.canConfirm); compare(session.queue,original)
        }
        function test_errorsAndLimit() {
            open(); scanner.send([],undefined,"目录不可读")
            compare(pane.phase,"error"); verify(!pane.canConfirm); compare(session.queue,original)
            click("folderContentsRefresh"); scanner.send(["既有.txt"])
            compare(pane.chosen,0); verify(!pane.canConfirm)
            click("folderContentsCancel"); tryCompare(pane,"visible",false)
            const many=["/before", "/案"]
            for(let i=2;i<4096;++i) many.push("/其它/"+i)
            session.queue=many; ++session.generation; open(); scanner.send(["a","b"])
            verify(!pane.canConfirm); verify(obj("folderContentsNotice").text.indexOf("4096")>=0)
            obj("folderContentsSearch").text="b"; click("folderContentsNoneShown")
            verify(pane.canConfirm); click("folderContentsConfirm"); scanner.send(["a","b"])
            compare(session.queue.length,4096); compare(session.queue[1],"/案/a")
        }
        function test_undoAndExpiry() {
            open(); scanner.send(direct); click("folderContentsConfirm"); scanner.send(direct)
            tryCompare(pane, "visible", false); verify(pane.canUndo)
            verify(pane.undoSelection()); compare(session.queue,original); verify(!pane.canUndo); verify(!pane.undoSelection())
            open(); scanner.send(direct); click("folderContentsConfirm"); scanner.send(direct)
            tryCompare(pane, "visible", false); verify(pane.canUndo)
            const applied=session.queue.slice()
            session.queue=session.queue.concat(["/新增.txt"]); verify(!pane.canUndo)
            session.queue=applied; verify(!pane.canUndo); verify(!pane.undoSelection())
            session.queue=original.slice(); open(); scanner.send(direct); click("folderContentsConfirm"); scanner.send(direct)
            tryCompare(pane, "visible", false); verify(pane.canUndo)
            ++session.generation; verify(!pane.canUndo); verify(!pane.undoSelection())
        }
        function test_enterTransitionDoesNotStealListFocus() {
            const files = []
            for (let i = 0; i < 1000; ++i) files.push(String(i).padStart(4, "0") + ".txt")
            win.requestActivate(); slowEntry = true
            verify(pane.show(1)); scanner.send(files)
            const search = obj("folderContentsSearch"), list = obj("folderContentsList")
            tryVerify(() => search.width > 50 && list.height > 75, 250)
            const initialFocus = search.activeFocus
            mouseClick(search); keyClick(Qt.Key_Return)
            verify(pane.visible && !pane.opened, "must enter the list during the entrance transition")
            verify(list.activeFocus, "Enter should move focus to the file list")
            tryCompare(pane, "opened", true)
            verify(list.activeFocus, "animation must not move focus from the list to the search field")
            verify(initialFocus, "the user can type immediately when the dialog is opened")
            keyClick(Qt.Key_End); keyClick(Qt.Key_Space)
            compare(list.currentIndex, 999); verify(!pane.selected[999]); compare(pane.chosen, 999)
            keyClick(Qt.Key_Home); keyClick(Qt.Key_Space)
            compare(list.currentIndex, 0); verify(!pane.selected[0]); compare(pane.chosen, 998)
        }
        function test_keyboardAndPathIdentity() {
            open(); scanner.send(direct)
            const list=obj("folderContentsList")
            list.place(0); tryCompare(list,"activeFocus",true); keyClick(Qt.Key_Down); keyClick(Qt.Key_Space)
            compare(pane.selected,[true,false,false]); keyClick(Qt.Key_Escape)
            tryCompare(pane,"visible",false); compare(session.replaced,0)
            const res={ok:true,files:["part/a","同名.txt"],skippedHidden:0,skippedLinks:0,skippedFolders:0,skippedOther:0}
            const unc=["\\\\srv\\share\\","//srv/share/part/a","//srv/share/Part/a"]
            const prepared=Plan.prepare(unc,0,res,true)
            compare(prepared.existing,1); compare(prepared.rows[1].path,"//srv/share/同名.txt")
            compare(Plan.join("C:\\", "f.txt", true),"C:/f.txt")
            compare(Plan.join("/", "a\\b", false),"/a\\b")
        }
    }
}
