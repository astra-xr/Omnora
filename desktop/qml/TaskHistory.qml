import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

SurfaceDialog {
    id: dialog
    required property var controller
    property string taskId: ""
    property var records: []
    property var nodes: []
    property bool showNodes: false
    property string notice: ""
    property string diagnosticText: ""
    property string diagnosticError: ""
    property var diagnosticIds: []
    property var selectedDiagnostics: []
    readonly property bool canExportDiagnostic: controller.jobs.some(task => task.taskId === taskId &&
        ["失败", "已取消", "已中断"].includes(task.state))
    title: "执行记录"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 680)
    height: Math.min(parent.height - 32, 470)
    modal: true

    function showTask(id, taskTitle) {
        taskId = id
        title = taskTitle + " · 执行记录"
        records = controller.taskEvents(id)
        nodes = controller.flowNodes(id)
        showNodes = nodes.length > 0
        notice = ""
        open()
    }

    function showDiagnostic() {
        diagnosticIds = []
        diagnosticText = controller.taskDiagnostic(taskId)
        if (!diagnosticText) {
            notice = "当前任务没有可导出的诊断"
            return false
        }
        diagnosticError = ""
        diagnosticReview.open()
        return true
    }

    function showBatchSelector() {
        selectedDiagnostics = []
        diagnosticError = ""
        diagnosticSelector.open()
    }

    function showSelectedDiagnostics() {
        diagnosticIds = selectedDiagnostics.slice()
        diagnosticText = controller.taskDiagnosticBatch(diagnosticIds)
        if (!diagnosticText) {
            diagnosticError = "请选择 1–50 个仍在历史中的任务"
            return false
        }
        diagnosticError = ""
        diagnosticSelector.close()
        diagnosticReview.open()
        return true
    }

    SurfaceDialog {
        id: diagnosticSelector
        objectName: "taskDiagnosticBatchSelector"
        title: "选择要导出诊断的任务"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 660)
        height: Math.min(parent.height - 32, 500)
        modal: true
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                text: "只导出已勾选任务的编号和执行阶段。文件名、路径、参数和报错原文不会导出。"
                wrapMode: Text.Wrap
            }
            ListView {
                id: diagnosticJobs
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: Array.from(dialog.controller.jobs).reverse()
                delegate: CheckBox {
                    required property var modelData
                    width: diagnosticJobs.width
                    text: modelData.title + " · " + modelData.state + " · " + modelData.taskId.slice(0, 8)
                    checked: dialog.selectedDiagnostics.includes(modelData.taskId)
                    enabled: checked || dialog.selectedDiagnostics.length < 50
                    onToggled: dialog.selectedDiagnostics = checked
                        ? dialog.selectedDiagnostics.concat(modelData.taskId)
                        : dialog.selectedDiagnostics.filter(id => id !== modelData.taskId)
                }
                ScrollBar.vertical: ScrollBar {}
            }
            Label { visible: !!dialog.diagnosticError; text: dialog.diagnosticError; color: Theme.warning }
        }
        footer: RowLayout {
            Label { text: "已选 " + dialog.selectedDiagnostics.length + " / 50 项" }
            Item { Layout.fillWidth: true }
            GlowButton { text: "关闭"; onClicked: diagnosticSelector.close() }
            GlowButton {
                text: "预览脱敏诊断"; primary: true
                enabled: dialog.selectedDiagnostics.length > 0
                onClicked: dialog.showSelectedDiagnostics()
            }
        }
    }

    FileDialog {
        id: saveDiagnostic
        title: "保存脱敏任务诊断"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["JSON 诊断 (*.json)"]
        onAccepted: {
            if (dialog.diagnosticIds.length &&
                dialog.controller.taskDiagnosticBatch(dialog.diagnosticIds) !== dialog.diagnosticText) {
                dialog.diagnosticError = "所选任务状态已变化，请重新选择并预览。"
                return
            }
            dialog.diagnosticError = dialog.diagnosticIds.length
                ? dialog.controller.exportTaskDiagnosticBatch(dialog.diagnosticIds, selectedFile)
                : dialog.controller.exportTaskDiagnostic(dialog.taskId, selectedFile)
            if (!dialog.diagnosticError) {
                diagnosticReview.close()
                dialog.notice = "诊断已保存到所选位置"
            }
        }
    }
    SurfaceDialog {
        id: diagnosticReview
        objectName: "taskDiagnosticReview"
        title: "预览脱敏任务诊断"
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 680)
        height: Math.min(parent.height - 32, 480)
        modal: true
        contentItem: ColumnLayout {
            Label {
                text: dialog.diagnosticIds.length ? "仅导出 " + dialog.diagnosticIds.length + " 个所选任务的编号和执行阶段。"
                                                 : "导出应用版本、相关引擎状态、错误码和执行阶段。"
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                TextArea {
                    text: dialog.diagnosticText
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.WrapAnywhere
                }
            }
            Label {
                Layout.fillWidth: true
                visible: !!dialog.diagnosticError
                text: dialog.diagnosticError
                color: Theme.warning
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            GlowButton { text: "保存 JSON"; primary: true; onClicked: saveDiagnostic.open() }
            GlowButton { text: "关闭"; onClicked: diagnosticReview.close() }
        }
    }
    Timer {
        running: dialog.visible
        repeat: true
        interval: 2200
        onTriggered: {
            const snapshot = dialog.controller.flowNodes(dialog.taskId)
            if (JSON.stringify(snapshot) !== JSON.stringify(dialog.nodes))
                dialog.nodes = snapshot
        }
    }

    Connections {
        target: dialog.controller
        function onTaskEventsChanged(id) {
            if (dialog.visible && id === dialog.taskId)
                dialog.records = dialog.controller.taskEvents(id)
        }
    }

    contentItem: ColumnLayout {
        RowLayout {
            visible: dialog.nodes.length > 0
            GlowButton { text: "节点执行"; primary: dialog.showNodes; onClicked: dialog.showNodes = true }
            GlowButton { text: "任务事件"; primary: !dialog.showNodes; onClicked: dialog.showNodes = false }
            GlowButton {
                text: "工作流报告"
                visible: dialog.nodes.length > 0 && dialog.controller.hasFlowReport(dialog.taskId)
                onClicked: dialog.notice = dialog.controller.openFlowReport(dialog.taskId)
                                           ? "" : "报告暂不可用"
            }
        }
        Label {
            visible: !dialog.showNodes
            Layout.fillWidth: true
            text: dialog.records.length ? (dialog.records[0].attempt > 0
                    ? "已记录重试 " + (dialog.records[0].attempt - 1) + " 次" : "旧版导入记录") : "暂无执行记录"
        }
        ListView {
            visible: !dialog.showNodes
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 12
            model: dialog.records
            delegate: Column {
                required property var modelData
                width: ListView.view.width - 12
                spacing: 3
                Label {
                    width: parent.width
                    font.bold: true
                    text: (modelData.attempt > 0 ? "第 " + modelData.attempt + " 次 · " : "") + modelData.state
                }
                Label {
                    width: parent.width
                    text: modelData.timestamp > 0 ? Qt.formatDateTime(new Date(modelData.timestamp), "yyyy-MM-dd hh:mm:ss")
                                                  : "旧版记录 · 时间未知"
                }
                Label {
                    width: parent.width
                    visible: text.length > 0
                    text: [modelData.message, modelData.errorCode].filter(Boolean).join(" · ")
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        ListView {
            id: nodeList
            visible: dialog.showNodes
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 12
            model: dialog.nodes
            delegate: Column {
                id: entry
                required property var modelData
                width: nodeList.width - 12
                spacing: 4
                Label {
                    font.bold: true
                    text: entry.modelData.label + " (" + entry.modelData.id + ") · " +
                          ({done:"完成", failed:"失败", running:"执行中", waiting:"等待",
                            skipped:"跳过", blocked:"等待上游", cancelled:"已取消", interrupted:"中断",
                            approval_required:"待人工确认"})[entry.modelData.state]
                }
                Label {
                    text: (entry.modelData.elapsed_ms !== undefined ? entry.modelData.elapsed_ms + " ms" : "等待计时") +
                          (entry.modelData.total !== undefined ? " · " + entry.modelData.completed + "/" + entry.modelData.total : "") +
                          (entry.modelData.reused ? " · 复用 " + entry.modelData.reused + " 项" : "")
                    color: Theme.secondary
                }
                Label {
                    width: parent.width; text: (entry.modelData.errors || []).join("\n")
                    wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText
                    visible: !!text; color: Theme.warning
                }
                Label {
                    width: parent.width
                    visible: entry.modelData.state === "approval_required"
                    text: entry.modelData.review_prompt || "请先检查下方产物。"
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                }
                GlowButton {
                    text: "批准并继续"
                    visible: entry.modelData.state === "approval_required"
                    onClicked: {
                        dialog.notice = dialog.controller.approveFlow(dialog.taskId, entry.modelData.id,
                                                                        entry.modelData.review_token)
                        if (!dialog.notice) dialog.close()
                    }
                }
                Repeater {
                    model: entry.modelData.files || []
                    delegate: GlowButton {
                        required property string modelData
                        text: modelData.split("/").pop()
                        ToolTip.text: modelData
                        ToolTip.visible: hovered
                        onClicked: dialog.notice = dialog.controller.revealFlowOutput(dialog.taskId, modelData)
                                                   ? "" : "产物目录已移动或无法访问"
                    }
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
    }

    footer: RowLayout {
        Label { text: dialog.notice; visible: !!text; color: Theme.warning; Layout.leftMargin: 8 }
        Item { Layout.fillWidth: true }
        GlowButton { text: "批量导出脱敏诊断"; onClicked: dialog.showBatchSelector() }
        GlowButton { text: "导出诊断"; visible: dialog.canExportDiagnostic; onClicked: dialog.showDiagnostic() }
        GlowButton { text: "关闭"; Layout.margins: 8; onClicked: dialog.close() }
    }
}
