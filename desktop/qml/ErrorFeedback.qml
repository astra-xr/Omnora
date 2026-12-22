pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "visual" as Visual
import "TaskFeedback.js" as Feedback

// A local, read-only view of one failure. The controller owns translation and
// redaction. In particular, never copy worker stderr, parameters or a file list.
Visual.ProductionSurface {
    id: panel
    property var controller
    property var feedback: null
    property var batch: null
    property string heading: ""
    property string fixLabel: ""
    property bool retryFailed: false
    property bool retryStarted: false
    property string identity: ""
    signal fixRequested()
    signal retryRequested()
    readonly property string reason: String(feedback?.reason || feedback?.error || "")
    readonly property string advice: String(feedback?.suggestion || "")
    readonly property string detail: String(feedback?.detail || "")
    readonly property string code: String(feedback?.code || "")
    readonly property string safeCopy: String(feedback?.copyText || "")
    readonly property bool hasBatch: Number(batch?.total) > 0
    readonly property var failedRows: hasBatch ? Array.from(batch.failures || []) : Array.from(feedback?.failures || [])
    readonly property string counts: Feedback.counts(batch)
    // The batch contract embeds the success/failure totals in the canonical
    // reason too. Show them once; use the separate line for success-only rows.
    readonly property bool showCounts: !!counts && !reason.includes(qsTr("成功 %1 项，失败 %2 项").arg(batch?.succeeded).arg(batch?.failed))
    property string copyStatus: ""

    visible: !!reason || hasBatch
    visuals: Window.window?.visualUi || null
    kind: "panel"; dark: Theme.dark; radius: Theme.panelRadius
    fillColor: Theme.surface; borderColor: Theme.border
    implicitHeight: body.implicitHeight + 16
    onIdentityChanged: { if (detailDialog?.visible) detailDialog.close(); copyStatus = "" }
    onReasonChanged: copyStatus = ""
    onSafeCopyChanged: copyStatus = ""
    onVisibleChanged: if (!visible) { if (detailDialog?.visible) detailDialog.close(); copyStatus = "" }

    function copyReviewed() {
        if (!safeCopy || !controller) return
        const error = controller.copyText(safeCopy)
        copyStatus = error || qsTr("已复制脱敏信息")
    }

    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
        spacing: 4
        ScrollView {
            id: summaryScroll
            Layout.fillWidth: true
            // Keep the rest of the workspace usable on small screens. Long
            // strings wrap and remain scrollable (never replaced by ellipsis).
            Layout.preferredHeight: Math.min(summary.implicitHeight, 84)
            padding: 0
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            clip: true
            Column {
                id: summary
                width: summaryScroll.availableWidth
                spacing: 2
                Label {
                    id: reasonLabel
                    objectName: "feedbackReason"
                    width: parent.width
                    text: [panel.heading, panel.reason].filter(Boolean).join(" · ")
                    visible: !!text
                    textFormat: Text.PlainText; wrapMode: Text.Wrap
                    font.weight: Font.DemiBold; color: Theme.ink
                    Accessible.role: Accessible.AlertMessage
                }
                Label {
                    objectName: "feedbackCounts"
                    visible: panel.showCounts
                    text: panel.counts; width: parent.width
                    textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.secondary
                }
                Label {
                    width: parent.width
                    visible: panel.retryStarted
                    text: qsTr("失败项已作为新任务提交；本次成功输出仍然保留。")
                    textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.secondary
                }
                Label {
                    objectName: "feedbackAdvice"
                    visible: !!text
                    text: panel.advice; width: parent.width
                    textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.secondary
                }
            }
        }
        Flow {
            id: actions
            Layout.fillWidth: true
            spacing: 4
            GlowButton {
                objectName: "feedbackDetailsButton"
                text: qsTr("技术详情"); quiet: true; compact: true
                visible: !!panel.reason || panel.failedRows.length > 0
                onClicked: { panel.copyStatus = ""; detailDialog.open() }
            }
            GlowButton {
                objectName: "feedbackFix"
                text: panel.fixLabel; quiet: true; compact: true; visible: !!text
                onClicked: panel.fixRequested()
            }
            GlowButton {
                objectName: "feedbackRetryFailed"
                text: qsTr("仅重试失败项"); quiet: true; compact: true
                visible: panel.retryFailed && Number(panel.batch?.failed) > 0
                onClicked: panel.retryRequested()
            }
        }
    }

    // Opened only at the user's request; failures themselves never open a popup.
    SurfaceDialog {
        id: detailDialog
        objectName: "feedbackDetails"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.max(1, Math.min(620, (parent?.width || 620) - 24))
        height: Math.max(1, Math.min(480, (parent?.height || 480) - 24))
        title: qsTr("处理详情")
        modal: true
        contentItem: ListView {
            id: entries
            clip: true; spacing: 9
            model: detailDialog.visible ? panel.failedRows : []
            header: Column {
                width: entries.width - 12
                spacing: 7
                Repeater {
                    model: detailDialog.visible ? [panel.heading, panel.reason, panel.advice, panel.showCounts ? panel.counts : "",
                        panel.code ? qsTr("错误码：") + panel.code : "", panel.detail].filter(Boolean) : []
                    delegate: Label {
                        required property string modelData
                        width: entries.width - 12
                        text: modelData
                        textFormat: Text.PlainText; wrapMode: Text.Wrap
                        color: Theme.ink
                    }
                }
                Label {
                    visible: entries.count > 0
                    text: qsTr("失败文件"); color: Theme.ink; font.bold: true
                }
            }
            delegate: Label {
                required property var modelData
                width: entries.width - 12
                // Keep the item number even for identical basenames.
                text: (Number.isInteger(modelData.index) ? qsTr("第 %1 项").arg(modelData.index + 1) + " · " : "")
                    + [modelData.name, modelData.message, modelData.code].filter(Boolean).join(" · ")
                textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.ink
            }
            ScrollBar.vertical: ScrollBar {}
        }
        footer: RowLayout {
            Label {
                Layout.fillWidth: true; Layout.leftMargin: 8
                text: panel.copyStatus
                wrapMode: Text.Wrap; color: Theme.secondary; textFormat: Text.PlainText
            }
            GlowButton {
                objectName: "feedbackCopy"
                text: qsTr("复制脱敏信息"); compact: true
                enabled: !!panel.safeCopy
                ToolTip.visible: hovered || visualFocus
                ToolTip.text: qsTr("仅复制已脱敏的错误说明，不复制文件名、路径、参数或文件内容。")
                onClicked: panel.copyReviewed()
            }
            GlowButton { text: qsTr("关闭"); compact: true; Layout.margins: 8; onClicked: detailDialog.close() }
        }
    }
}
