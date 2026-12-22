import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C
import "../../desktop/qml/AllToolsState.js" as State
import "../../desktop/qml/WorkspaceInputFilter.js" as Search

Item {
    ApplicationWindow {
        id: win; width: 684; height: 510; visible: true
        C.ManualInputPicker {
            id: picker; queue: subject.paths; revision: String(subject.generation); available: subject.available
            enter: Transition {
                NumberAnimation { property:"opacity"; from:0; to:1; duration:suite.slow ? 700 : 0 }
            }
            onReviewed: (indices, stamp, view) => subject.proposals = subject.proposals.concat([{indices,stamp,view}])
        }
    }
    QtObject {
        id: subject
        property int generation: 0
        property bool available: true
        property var paths: []
        property var proposals: []
        readonly property var lookup: ({n:0})
        readonly property var index: Search.prepare(State.inputProfile(paths, p => {
            ++lookup.n; return {file:true, suffix:"txt", bytes:54}
        }).displayRows)
        onPathsChanged: ++generation
    }
    TestCase {
        id: suite; name: "ManualInputPicker"; when: windowShown
        property bool slow: false
        readonly property var paths: ["/学号A/报告.txt","/稿/另一篇.MD","/学号B/报告.txt",
                                     "/附录/CAFÉ.txt","/meta/<b>中\u202e</b>.txt"]
        function init() {
            C.Theme.reduceMotion = true; win.width = 684; win.height = 510
            subject.available = true; subject.paths = paths.slice(); subject.proposals = []
            win.requestActivate()
        }
        function cleanup() {
            picker.close(); tryCompare(picker,"visible",false); compare(picker.session,null)
            C.Theme.dark = true; C.Theme.reduceMotion = false; slow = false
        }
        function el(id) { const a=findChild(win,id); verify(!!a,id); return a }
        function show() { verify(picker.offer(subject.index)); tryCompare(picker,"opened",true) }
        function click(value) {
            const x = typeof value === "string" ? el(value) : value
            verify(waitForPolish(win)); verify(x.visible && x.enabled,x.objectName); mouseClick(x)
        }
        function row(i) {
            const list=el("manualInputList"); list.forceLayout()
            list.positionViewAtIndex(i,ListView.Contain); tryVerify(()=>!!list.itemAtIndex(i)); return list.itemAtIndex(i)
        }
        function test_choiceAcrossFilters_data() { return [{tag:"compact-dark",w:480,h:420},{tag:"wide-light",w:1180,h:790}] }
        function test_choiceAcrossFilters(data) {
            C.Theme.dark = data.w < 600; win.width = data.w; win.height = data.h; show()
            const before=subject.lookup.n, list=el("manualInputList"), text=el("manualInputSearch")
            verify(list.height > 60); compare(picker.chosen,[]); verify(!el("manualInputReview").enabled)
            text.text="报告"; compare(list.count,2)
            compare(row(1).sourceIndex,2); compare(row(1).detail,paths[2]); click(row(1)); verify(row(1).checked)
            text.text="另一"; compare(list.count,1); verify(el("manualInputCounts").text.endsWith("筛选外已勾 1"))
            click(row(0)); compare(picker.chosen,[1,2]); compare(subject.paths,paths)
            text.text=""; click("manualInputSelectedOnly"); compare(list.count,2); compare(row(0).sourceIndex,1)
            text.text="学号A"; compare(list.count,0); verify(el("manualInputCounts").text.endsWith("筛选外已勾 2"))
            compare(subject.proposals,[]); click("manualInputReview")
            tryCompare(picker,"visible",false); compare(subject.proposals[0].indices,[1,2])
            compare(subject.proposals[0].stamp,String(subject.generation)); compare(subject.paths,paths)
            compare(subject.lookup.n,before,"viewing and reviewing must not reopen files")
        }
        function test_bulkScopesAndCancel() {
            show(); const text=el("manualInputSearch")
            click("manualInputPickShown"); verify(!picker.canReview)
            verify(el("manualInputNotice").text.includes("全部"))
            text.text="报告"; click("manualInputUnpickShown"); compare(picker.chosen,[1,3,4])
            text.text="cafe\u0301"; compare(picker.shown.length,1)
            click("manualInputUnpickShown"); compare(picker.chosen,[1,4])
            text.text=""; click("manualInputSelectedOnly"); click(row(0)); compare(picker.chosen,[4])
            compare(picker.shown.length,1); compare(row(0).sourceIndex,4)
            click("manualInputCancel"); tryCompare(picker,"visible",false)
            compare(subject.proposals,[]); compare(subject.paths,paths)
            show(); compare(picker.chosen,[]); verify(!el("manualInputSelectedOnly").checked); compare(text.text,"")
        }
        function test_staleAndIdentity() {
            show(); click(row(1)); ++subject.generation; --subject.generation
            verify(!picker.canReview); verify(el("manualInputNotice").text.includes("已变化"))
            picker.proceed(); compare(subject.proposals,[]); click("manualInputCancel")
            tryCompare(picker,"visible",false)
            show(); click(row(1)); subject.available=false; subject.available=true; verify(!picker.canReview)
            click("manualInputCancel"); tryCompare(picker,"visible",false)
            show(); click(row(2)); const original=subject.paths[2]
            subject.paths[2]="/changed/报告.txt" // deliberate in-place edit; no epoch signal
            picker.proceed(); verify(picker.expired); compare(subject.proposals,[]); subject.paths[2]=original
        }
        function test_returnToExactDraftOnly() {
            show(); const text=el("manualInputSearch")
            text.text="报告"; click(row(1)); text.text="另一"; click(row(0)); click("manualInputSelectedOnly")
            click("manualInputReview"); tryCompare(picker,"visible",false)
            const draft=subject.proposals[0]
            const resume={original:paths.slice(),indices:draft.indices,stamp:draft.stamp,view:draft.view}
            verify(picker.offer(subject.index,resume)); tryCompare(picker,"opened",true)
            compare(picker.chosen,[1,2]); compare(text.text,"另一"); verify(el("manualInputSelectedOnly").checked)
            compare(picker.shownPicked,1); click("manualInputCancel"); tryCompare(picker,"visible",false)
            verify(!picker.offer(subject.index,Object.assign({},resume,{indices:[2,1]})))
            verify(!picker.offer(subject.index,Object.assign({},resume,{original:paths.slice().reverse()})))
            ++subject.generation; verify(!picker.offer(subject.index,resume)); compare(subject.paths,paths)
            show(); compare(picker.chosen,[]); compare(text.text,""); verify(!el("manualInputSelectedOnly").checked)
        }
        function test_displayNotIdentity() {
            subject.paths=["/甲/类\u202e名.txt","/乙/类 名.txt","/丙/other.txt"]
            show(); const text=el("manualInputSearch")
            text.text="类 名"; compare(picker.shown.length,2)
            compare(row(0).detail,"/甲/类 名.txt"); compare(row(1).detail,"/乙/类 名.txt")
            verify(!row(0).text.includes("\u202e")); click(row(0)); click("manualInputReview")
            tryCompare(picker,"visible",false); compare(subject.proposals[0].indices,[0])
            compare(subject.paths[0],"/甲/类\u202e名.txt")
        }
        function test_quickEntryLargeAndCap() {
            slow = true
            const many=Array.from({length:4096},(_,i)=>"/收件/"+String(i).padStart(4,"0")+".txt")
            subject.paths=many
            verify(picker.offer(subject.index))
            const list=el("manualInputList"), text=el("manualInputSearch")
            tryVerify(()=>text.width>50 && list.height>70,250)
            verify(text.activeFocus); keyClick(Qt.Key_Return)
            verify(picker.visible && !picker.opened); verify(list.activeFocus)
            tryCompare(picker,"opened",true); verify(list.activeFocus)
            keyClick(Qt.Key_End); keyClick(Qt.Key_Space); compare(picker.chosen,[4095])
            keyClick(Qt.Key_Home); keyClick(Qt.Key_Space); compare(picker.chosen,[0,4095])
            keyClick(Qt.Key_Escape); tryCompare(picker,"visible",false); compare(subject.proposals,[])
            subject.paths=many.concat(["/more"]); verify(!picker.offer(subject.index))
            subject.paths=[many[1]]; verify(!picker.offer(subject.index))
        }
    }
}
