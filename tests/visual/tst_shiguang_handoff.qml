import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

// UI state tests only. The installed-client test also runs the real file checker.
Item {
    width: 680; height: 500
    QtObject {
        id: host
        property int last: 0
        signal handoffChecked(int request, var result)
        function checkHandoff(request, path, folder) { last = request }
    }
    ApplicationWindow {
        width: 540; height: 490; visible: true
        C.MediaHandoff {
            id: review
            controller: host
            property var appended: []
            property var fallback: []
            onAppendFiles: files => appended = files
            onOrdinary: urls => fallback = urls
        }
    }
    TestCase {
        name: "ShiguangHandoff"
        when: windowShown
        readonly property var sample: ({title:"<img src=x>",source:"BV",files:["C:/中文/a.mp4"],stamp:"one"})
        function init() {
            review.appended = []
            review.fallback = []
            review.begin("C:/中文/a.omnora.json",["file:///C:/中文/a.omnora.json"])
            tryCompare(review, "opened", true)
        }
        function cleanup() {
            review.reject()
            tryCompare(review, "visible", false)
        }
        function test_ordinary() {
            host.handoffChecked(host.last,{ordinary:true})
            compare(review.fallback.length,1)
            compare(review.appended,[])
        }
        function test_staleReplyAfterCancel() {
            const request = host.last
            review.reject()
            tryCompare(review,"visible",false)
            host.handoffChecked(request,sample)
            compare(review.preview,null)
            compare(review.appended,[])
        }
        function test_changedOnConfirmation() {
            host.handoffChecked(host.last,sample)
            compare(review.appended,[])
            review.confirmFiles()
            verify(review.checking)
            host.handoffChecked(host.last,Object.assign({},sample,{stamp:"two"}))
            verify(review.problem.includes("改变"))
            compare(review.appended,[])
        }
        function test_recheckFailure() {
            host.handoffChecked(host.last,sample)
            review.confirmFiles()
            host.handoffChecked(host.last,{error:"第 1 项 · 文件不存在"})
            verify(review.problem.includes("文件不存在"))
            compare(review.appended,[])
            compare(review.fallback,[])
        }
        function test_sameOnConfirmation() {
            host.handoffChecked(host.last,sample)
            review.confirmFiles()
            compare(review.appended,[])
            host.handoffChecked(host.last,sample)
            compare(review.appended,sample.files)
            tryCompare(review,"visible",false)
        }
    }
}
