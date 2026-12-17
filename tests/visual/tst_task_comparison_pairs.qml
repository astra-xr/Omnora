import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    width: 700; height: 520

    QtObject {
        id: backend
        property var jobs: []
        property var reads: []
        property var launched: []
        property var reply: ["/previous/报告.md", "/newer/报告.md"]
        property int candidatesTotal: 2
        function compareTaskResults(oldId, newId) {
            return {beforeState:"完成", afterState:"完成", comparable:true, added:1, removed:0,
                resized:0, typeChanged:0, sizeUnknown:0, changes:[{path:"fixture.TXT", kind:"added"}]}
        }
        function taskDocumentPairs(oldId, newId) {
            return {available:true, pairs:[{relativeName:"报告.md",beforeBytes:12,afterBytes:12},
                    {relativeName:"notes/<literal>.TXT",beforeBytes:40,afterBytes:30}],
                    total:candidatesTotal, truncated:candidatesTotal > 2}
        }
        function readableTaskPair(oldId, newId, relative) {
            reads = reads.concat([{oldId, newId, relative, closed:!panel.opened && !panel.visible}])
            return oldId === "new" ? [...reply].reverse() : reply
        }
    }

    ApplicationWindow {
        id: window
        width: 684; height: 510; visible: true
        C.TaskComparison {
            id: panel
            controller: backend
            onDocumentsRequested: (paths, oldId, newId, relative) => {
                backend.launched = backend.launched.concat([{paths:Array.from(paths), oldId, newId, relative,
                    closed:!panel.opened && !panel.visible}])
            }
        }
    }

    TestCase {
        name: "TaskComparisonPairs"
        when: windowShown
        function job(taskId, directory, state = "完成") {
            return {taskId, directory, state, title:"输出记录", completedMs:1797000000000}
        }
        function init() {
            backend.jobs = [job("old", "/previous"), job("new", "/newer"), job("bad", "/", "失败")]
            backend.reads = []
            backend.launched = []
            backend.reply = ["/previous/报告.md", "/newer/报告.md"]
            backend.candidatesTotal = 2
            panel.documentPreviewAvailable = true
            C.Theme.dark = true
            panel.showComparison("new")
            tryCompare(panel, "opened", true)
        }
        function cleanup() {
            panel.close()
            tryCompare(panel, "opened", false)
        }
        function click(name) {
            const control = findChild(panel, name)
            tryVerify(() => !!control && control.visible && control.enabled)
            mouseClick(control)
        }
        function launchPair() {
            verify(panel.selectDocumentPair("报告.md"))
            click("taskComparisonReadPair")
            tryVerify(() => backend.launched.length > 0)
        }
        function test_explicitChoiceOrderAndExactResume() {
            compare(panel.firstId, "old")
            compare(panel.secondId, "new")
            compare(panel.comparison.added, 1) // Original historical diff stays available.
            const button = findChild(panel, "taskComparisonReadPair")
            const picker = findChild(panel, "taskComparisonPairPicker")
            compare(picker.currentIndex, -1)
            verify(!button.enabled && !panel.readSelectedPair())
            compare(backend.reads.length, 0)
            // Use the real picker and delegate; making a choice must not auto-open.
            mouseClick(picker, picker.width - 15, picker.height / 2)
            tryCompare(picker.popup, "opened", true)
            const options = picker.popup.contentItem
            options.forceLayout()
            tryVerify(() => !!options.itemAtIndex(0))
            mouseClick(options.itemAtIndex(0))
            tryCompare(panel, "selectedRelative", "报告.md")
            compare(backend.reads.length, 0)
            verify(button.enabled)
            verify(findChild(panel, "taskComparisonPairNote").text.includes("旧 12 B · 新 12 B"))
            click("taskComparisonReadPair")
            tryCompare(backend, "launched", [
                {paths:["/previous/报告.md", "/newer/报告.md"], oldId:"old", newId:"new", relative:"报告.md", closed:true}
            ])
            compare(backend.reads, [{oldId:"old", newId:"new", relative:"报告.md", closed:true}])
            verify(!panel.resumeDocuments("new", "old", "报告.md"))
            verify(!panel.resumeDocuments("old", "new", "notes/<literal>.TXT"))
            verify(panel.resumeDocuments("old", "new", "报告.md"))
            tryCompare(panel, "opened", true)
            compare(panel.selectedRelative, "报告.md")
            compare(panel.firstId, "old")
            compare(panel.secondId, "new")
            verify(!panel.resumeDocuments("old", "new", "报告.md"))
        }
        function test_staleIncompleteOrSamePathReplyNeverOpens() {
            const incomplete = [["/previous/报告.md"], ["/previous/same.md", "/previous/same.md"]]
            for (const reply of incomplete) {
                backend.reply = reply
                verify(panel.selectDocumentPair("报告.md"))
                click("taskComparisonReadPair")
                tryCompare(panel, "opened", true)
                verify(panel.pairNotice.includes("未打开任何文档"))
                compare(panel.selectedRelative, "报告.md")
                compare(backend.launched.length, 0)
            }
            compare(backend.reads.length, 2)
        }
        function test_routeUnavailableAndHiddenCandidates() {
            backend.candidatesTotal = 130
            // Trigger metadata to refresh in a newly opened comparison.
            panel.showComparison("new")
            verify(findChild(panel, "taskComparisonPairSummary").text.includes("仅显示前"))
            verify(!panel.selectDocumentPair("未显示的文件.TXT"))
            verify(!panel.canReadPair)
            verify(panel.selectDocumentPair("报告.md"))
            panel.documentPreviewAvailable = false
            verify(!panel.canReadPair && !panel.readSelectedPair())
            verify(panel.pairNotice.includes("已有"))
            compare(panel.selectedRelative, "报告.md")
            compare(backend.reads.length, 0)
        }
        function test_scopeSwapReleaseAndReplacedRecord() {
            click("swapComparedTasks")
            compare(panel.firstId, "new")
            compare(panel.secondId, "old")
            compare(panel.selectedRelative, "")
            launchPair()
            compare(backend.launched[0].paths, ["/newer/报告.md", "/previous/报告.md"])
            verify(panel.releaseDocuments("new", "old", "报告.md"))
            verify(!panel.resumeDocuments("new", "old", "报告.md"))
            panel.showComparison("new")
            tryCompare(panel, "opened", true)
            launchPair()
            tryVerify(() => backend.launched.length === 2)
            backend.jobs = [job("old", "/replaced"), job("new", "/newer")]
            verify(!panel.resumeDocuments("old", "new", "报告.md"))
            verify(!panel.releaseDocuments("old", "new", "报告.md"))
            verify(!panel.visible)
        }
        function test_newShowDoesNotReuseSuspendedPair() {
            launchPair()
            panel.showComparison("new")
            tryCompare(panel, "opened", true)
            compare(panel.selectedRelative, "")
            panel.close()
            tryCompare(panel, "opened", false)
            verify(!panel.resumeDocuments("old", "new", "报告.md"))
        }
        function test_narrowPlainTextAndLayout_data() { return [{tag:"dark", dark:true}, {tag:"light", dark:false}] }
        function test_narrowPlainTextAndLayout(data) {
            C.Theme.dark = data.dark
            verify(panel.selectDocumentPair("notes/<literal>.TXT"))
            const picker = findChild(panel, "taskComparisonPairPicker")
            const button = findChild(panel, "taskComparisonReadPair")
            compare(picker.contentItem.text, "notes/<literal>.TXT")
            compare(picker.contentItem.textFormat, Text.PlainText)
            verify(picker.width >= 100 && button.width > 0)
            verify(button.x + button.width <= button.parent.width + 1)
            verify(button.mapToItem(panel.contentItem, 0, button.height).y <= panel.contentItem.height)
            compare(backend.reads.length, 0)
        }
    }
}
