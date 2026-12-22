import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    id: harness
    width: 620; height: 460
    property string library: "A"
    property string reply: ""
    property var calls: []
    property var notices: []
    QtObject {
        id: backend
        function libraryCatalogRevision() { return "catalog A" }
        function removeReviewedLibraryMember(lib, asset, path, tags, revision) {
            harness.calls = harness.calls.concat([{lib: lib, asset: asset, path: path, tags: Array.from(tags)}])
            return harness.reply
        }
    }
    ApplicationWindow {
        id: app
        width: 550; height: 380; visible: true
        C.LibraryMemberRemoval { id: review
            controller: backend; libraryId: harness.library
            onRefreshRequested: result => harness.notices = harness.notices.concat([result])
        }
    }
    TestCase {
        name: "LibraryMemberRemoval"; when: windowShown
        function init() {
            review.close(); tryCompare(review, "visible", false)
            harness.library = "A"; harness.calls = []; harness.notices = []; harness.reply = ""
        }
        function openReview() {
            verify(review.offer("A","书架",{assetId:"id",path:"/讲义/周一/a.txt",tags:["甲","乙"]}))
            tryCompare(review,"opened",true)
            compare(findChild(review,"libraryRemovalPath").text,"/讲义/周一/a.txt")
            verify(findChild(review,"libraryRemovalLabels").text.indexOf("甲 · 乙") >= 0)
            verify(!review.offer("A","书架",{assetId:"another",path:"/错/a.txt",tags:[]}))
        }
        function test_cancelOrSwitchNeverMoves() {
            openReview(); mouseClick(findChild(review,"cancelLibraryRemoval"))
            tryCompare(review,"visible",false); compare(harness.calls, [])
            openReview(); harness.library = "B"
            tryCompare(review,"visible",false); compare(harness.calls, []); compare(harness.notices,[])
        }
        function test_emptyOrStaleSelectionCannotOpen() {
            verify(!review.offer("B","别库",{assetId:"id",path:"/a.txt"}))
            verify(!review.offer("A","书架",{assetId:"id",path:""}))
            verify(!review.offer("A","书架",null))
            compare(harness.calls, [])
        }
        function test_escapeFocusIsNonDestructive() {
            app.requestActivate(); tryCompare(app,"active",true)
            openReview(); tryCompare(findChild(review,"cancelLibraryRemoval"),"activeFocus",true)
            keyClick(Qt.Key_Escape); tryCompare(review,"visible",false)
            compare(harness.calls,[]); compare(harness.notices,[])
        }
        function test_conflictLeadsToFreshReviewNotBlindSecondClick() {
            openReview(); harness.reply = "标签已变化"
            mouseClick(findChild(review,"confirmLibraryRemoval"))
            compare(harness.notices,["标签已变化"]); compare(harness.calls.length,1)
            compare(findChild(review,"libraryRemovalFailure").text,"标签已变化")
            verify(review.visible && !review.actionable); verify(!review.confirm())
            compare(harness.calls.length,1)
        }
        function test_onlyConfirmedSnapshotIsRemoved() {
            openReview(); mouseClick(findChild(review,"confirmLibraryRemoval"))
            tryCompare(review,"visible",false)
            compare(harness.calls,[{lib:"A",asset:"id",path:"/讲义/周一/a.txt",tags:["甲","乙"]}])
            compare(harness.notices.length,1); verify(!review.confirm()); compare(harness.calls.length,1)
        }
    }
}
