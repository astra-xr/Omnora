import QtQuick
import QtQuick.Controls
import QtTest
import "../../desktop/qml" as C

Item {
    width: 700; height: 540
    QtObject {
        id: backend
        property var jobs: []
        property string copied: ""
        property string retried: ""
        function copyText(value) { copied = value; return "" }
        function retryTask(value) { retried = value; return "" }
    }
    ApplicationWindow {
        id: win
        visible: true; width: 640; height: 490
        C.TaskFeedbackReceipt {
            id: receipt
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.max(130, win.width - 32)
            controller: backend; taskId: "first"
        }
        C.ErrorFeedback {
            id: preflight
            controller: backend; width: receipt.width
            y: receipt.y + receipt.height + 10
        }
    }
    TestCase {
        name: "GlobalErrorFeedback"
        when: windowShown
        function failed() {
            return {taskId:"first", title:"拆分 PDF", state:"失败", errorCode:"invalid_parameters",
                message:"old-message", feedback:{reason:"页码 2 超出范围；这份 PDF 只有 1 页。", suggestion:"请从 1 到 1 选择。",
                    code:"invalid_parameters", field:"pages", detail:"参数 pages；有效范围 1–1。",
                    copyText:"脱敏：页码超出有效范围（1–1）。"}}
        }
        function init() {
            C.Theme.wallpaperActive = false
            C.Theme.dark = true
            win.width = 640; backend.jobs = [failed()]
            preflight.feedback = null; backend.copied = ""; backend.retried = ""
            receipt.taskId = "first"
        }
        function cleanup() {
            findChild(receipt, "feedbackDetails").close()
            findChild(preflight, "feedbackDetails").close()
            C.Theme.wallpaperActive = false
        }
        function test_queueIdentityAndRetryRace() {
            const reason = findChild(receipt, "feedbackReason")
            tryVerify(() => reason.visible && reason.text.includes("只有 1 页"))
            backend.jobs = backend.jobs.concat([{taskId:"else",state:"失败",message:"另一项失败"}])
            compare(receipt.reason, failed().feedback.reason)
            backend.jobs = [failed(), {taskId:"else",state:"完成"}]
            compare(receipt.reason, failed().feedback.reason)
            backend.jobs = [{taskId:"first", state:"等待",message:"等待队列"}]
            tryCompare(receipt, "visible", false)
        }
        function test_reviewedCopyNeverUsesRawTextAndClosesOnNewIdentity() {
            const f = failed(); f.message = "/home/private/demo.pdf secret"
            backend.jobs = [f]
            const open = findChild(receipt, "feedbackDetailsButton")
            tryVerify(() => open.visible && open.enabled)
            mouseClick(open)
            const dialog = findChild(receipt, "feedbackDetails")
            tryCompare(dialog, "opened", true)
            mouseClick(findChild(dialog, "feedbackCopy"))
            compare(backend.copied, f.feedback.copyText)
            verify(!backend.copied.includes("private"))
            receipt.taskId = "else"
            tryCompare(dialog, "opened", false)
        }
        function test_legacyDetailCannotCopyRawMessage() {
            backend.jobs = [{taskId:"first",state:"已中断",title:"旧处理",message:"旧本机信息 /tmp/local",errorCode:"interrupted"}]
            const open = findChild(receipt, "feedbackDetailsButton")
            tryVerify(() => open.visible); mouseClick(open)
            const overlay = findChild(receipt, "feedbackDetails")
            tryCompare(overlay, "opened", true)
            const copy = findChild(overlay, "feedbackCopy")
            verify(!copy.enabled); compare(backend.copied,"")
            verify(receipt.reason.includes("旧本机信息"))
        }
        function test_aggregatesWithoutInventingFailureOrCancelCounts() {
            backend.jobs = [{taskId:"first",state:"部分成功",message:"个别输入无法读取",canRetryFailed:true,
                batch:{total:3,succeeded:2,failed:1,failures:[{index:1,name:"两份.pdf",code:"invalid_input",message:"PDF 已损坏"}]}}]
            compare(receipt.counts,"共 3 项，成功 2 项，失败 1 项")
            compare(receipt.failedRows.length,1)
            const retry = findChild(receipt,"feedbackRetryFailed")
            tryVerify(() => retry.visible && retry.enabled); mouseClick(retry)
            compare(backend.retried,"first")
            backend.jobs = [{taskId:"first",state:"已取消",message:"任务已取消",batch:{total:3,succeeded:0,failed:1,cancelled:true,uncommitted:2,failures:[]}}]
            verify(receipt.counts.includes("2 项未提交")); verify(!retry.visible)
            backend.jobs = [{taskId:"first",state:"完成",batch:{total:3,succeeded:3,failed:0,failures:[]}}]
            compare(receipt.reason,""); verify(receipt.visible); verify(!findChild(receipt,"feedbackDetailsButton").visible)
        }
        function test_preflightListsKnownBadInputsWithoutInventingATask() {
            backend.jobs = []
            preflight.feedback = {error:"2 项输入都不符合要求，尚未提交。",
                failures:[{index:0,code:"invalid_pdf",message:"无法打开 PDF"},
                          {index:1,code:"pdf_encrypted",message:"此操作不支持加密 PDF"}]}
            compare(preflight.failedRows.length, 2)
            compare(preflight.failedRows[1].index, 1)
            verify(!preflight.hasBatch); verify(!findChild(preflight,"feedbackRetryFailed").visible)
            compare(backend.jobs.length, 0)
        }

        function test_preflightWrappingAndNoAutomaticPopup_data() {
            return [{tag:"light-small",dark:false,wall:false,w:270}, {tag:"dark-small-wallpaper",dark:true,wall:true,w:270},
                    {tag:"light-wide-wallpaper",dark:false,wall:true,w:700}, {tag:"dark-wide",dark:true,wall:false,w:700}]
        }
        function test_preflightWrappingAndNoAutomaticPopup(data) {
            C.Theme.dark = data.dark; C.Theme.wallpaperActive = data.wall; win.width = data.w
            backend.jobs = []
            const phrase = "混合参数 <b>不可执行</b> invalid_parameter_".repeat(12)
            preflight.feedback = {error:phrase, code:"invalid_parameters", suggestion:"请修改并重试。"}
            const label = findChild(preflight, "feedbackReason")
            tryVerify(() => label.visible && label.width > 10)
            compare(label.text, phrase)
            compare(label.textFormat, Text.PlainText)
            verify(label.wrapMode === Text.Wrap)
            verify(label.implicitHeight > 15)
            const open = findChild(preflight,"feedbackDetailsButton")
            tryVerify(() => {
                const bottom = open.mapToItem(preflight, 0, open.height).y
                return preflight.height > open.height && bottom <= preflight.height + 1
            }, 2000, "the actions fit the real card after the layout has settled")
            verify(!findChild(preflight,"feedbackDetails").visible)
            preflight.feedback = null
            tryCompare(preflight,"visible",false)
        }
    }
}
