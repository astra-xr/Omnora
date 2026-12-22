import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "TaskFeedback.js" as Feedback

SurfaceDialog {
    id: dialog
    helpProvider: dialog.controller
    helpId: "page.executionLog"
    required property var controller
    property string taskId: ""
    property var records: []
    property bool latestAttemptOnly: false
    property bool issuesOnly: false
    readonly property int latestAttempt: records.length ? records[0].attempt || 0 : 0
    readonly property var visibleRecords: records.filter(record =>
        (!latestAttemptOnly || latestAttempt <= 1 || record.attempt === latestAttempt) &&
        (!issuesOnly || ["失败", "部分成功", "已中断", "已取消", "待人工确认"].includes(record.state)))
    property var nodes: []
    property bool showNodes: false
    property string notice: ""
    property string diagnosticText: ""
    property string diagnosticError: ""
    property bool reviewingApplicationLog: false
    property bool reviewingTaskLog: false
    property string logTaskId: ""
    property string logRevision: ""
    readonly property bool canReviewTaskLog: !!currentJob && !!taskId && ["失败", "已中断", "部分成功"].includes(currentJob.state)
    readonly property bool sameLogTask: canReviewTaskLog && logTaskId === taskId
    onSameLogTaskChanged: if (reviewingTaskLog && !sameLogTask) invalidateTaskLog()
    property string logSummary: ""
    property int logLimit: 100
    property bool logProblemsOnly: false
    property bool logSummaryOnly: false
    property string logFormat: "json"
    readonly property bool textLog: reviewingApplicationLog && logFormat === "txt"
    property bool logCopied: false
    signal applicationLogSaved()
    property var diagnosticIds: []
    property var selectedDiagnostics: []
    readonly property var currentJob: visible ? controller.jobs.find(task => task.taskId === taskId) : null
    readonly property bool canExportDiagnostic: !!currentJob && ["失败", "已取消", "已中断", "部分成功"].includes(currentJob.state)
    readonly property string recoveryHint: {
        if (!canExportDiagnostic) return ""
        // Explain only the current task, never a previous attempt or untrusted worker text.
        const job = currentJob
        const next = job.canRetry === true
            ? "检查后可在历史列表中" + (job.canResume ? "继续此任务。" : "重试。")
            : "此记录无法直接重试，请重新选择输入并提交。"
        switch (job.errorCode) {
        case "file_not_found": return "请检查输入文件是否被移动、改名或断开连接。" + next
        case "permission_denied": return "请确认输入可读、输出位置可写，且文件未被占用。" + next
        case "insufficient_space": return "请检查输出盘和临时目录的剩余空间。" + next
        case "missing_dependency": return "请在设置中核对处理引擎是否可用。" + next
        case "file_conflict": return "请先核对已有文件，必要时重新选择输出位置。"
        case "invalid_output": return "未能核实结果完整性。请保留原件，核对输出后再决定是否重试。"
        case "cancel_timeout": return "取消等待超时，请先检查已生成的文件。" + next
        default: return job.state === "已中断" ? "请先确认已有输出，避免重复处理。" + next : next
        }
    }
    title: "执行记录"
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 680)
    height: Math.min(parent.height - 32, 470)
    modal: true

    function showTask(id, taskTitle) {
        if (reviewingTaskLog) diagnosticReview.close()
        taskId = id
        title = taskTitle + " · 执行记录"
        latestAttemptOnly = false
        issuesOnly = false
        records = controller.taskEvents(id)
        nodes = controller.flowNodes(id)
        showNodes = nodes.length > 0
        notice = ""
        open()
    }

    function showDiagnostic() {
        reviewingApplicationLog = false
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

    // Keep a snapshot of the exact IDs in display order, never the query or
    // row numbers. A changed list cannot silently widen the selection.
    function showFilteredDiagnostics(ids) {
        selectedDiagnostics = ids.slice()
        if (showSelectedDiagnostics()) return true
        selectedDiagnostics = []
        diagnosticSelector.open()
        return false
    }

    function showSelectedDiagnostics() {
        reviewingApplicationLog = false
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
        parent: dialog.Overlay.overlay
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

    function showApplicationLog() { openLog(false) }

    function showTaskLog() {
        if (!canReviewTaskLog) {
            notice = "仅失败、部分成功或中断的任务可生成排障摘要。"
            return false
        }
        notice = ""
        openLog(true)
        return !!diagnosticText
    }

    function openLog(single) {
        reviewingApplicationLog = true
        reviewingTaskLog = single
        logTaskId = single ? taskId : ""
        diagnosticIds = []
        logFormat = single ? "txt" : "json"
        logLimit = single ? 25 : 100
        logProblemsOnly = single
        logSummaryOnly = false
        refreshApplicationLog()
        if (!diagnosticReview.visible) diagnosticReview.open()
    }

    function invalidateTaskLog() {
        diagnosticText = ""
        diagnosticError = ""
        logRevision = ""
        logCopied = false
        logSummary = "此任务的记录已变化或不可用。请刷新，或返回执行记录重新选择任务。"
    }

    function reviewedTaskLog() { return {text: diagnosticText, revision: logRevision} }

    function refreshApplicationLog() {
        diagnosticError = ""
        logCopied = false
        if (reviewingTaskLog) {
            invalidateTaskLog()
            if (!sameLogTask) return
            const result = controller.taskLogPreview(logTaskId, logLimit, logProblemsOnly, textLog || logSummaryOnly, logFormat)
            if (!result.text || !result.revision) return
            diagnosticText = result.text
            logRevision = result.revision
        } else {
            diagnosticText = controller.applicationLogPreview(logLimit, logProblemsOnly, textLog || logSummaryOnly, logFormat)
        }
        if (!diagnosticText) {
            logSummary = "无法生成所选范围的日志，请重新选择后刷新。"
            return
        }
        if (textLog) {
            logSummary = reviewingTaskLog
                ? "仅当前任务。不含任务编号、文件名、路径、逐条记录或报错原文。请先核对，再复制或保存。"
                : "纯文本只含汇总和排查建议，不含逐条记录、文件名、路径或报错原文。复制前请核对下方内容。"
            return
        }
        const report = JSON.parse(diagnosticText)
        const counts = report.summary
        const scope = !report.history_available ? "历史暂不可读，本次不含任务事件。"
            : !counts.events ? (logProblemsOnly ? "暂无失败或中断事件。" : "暂无已保存的任务事件。")
            : "最近 " + counts.events + " 条匹配事件，涉及 " + counts.tasks + " 个任务；失败 "
              + counts.failed + " 次，中断 " + counts.interrupted + " 次"
              + (report.events_truncated ? "（更早的匹配记录已省略）。" : "。")
        logSummary = (reviewingTaskLog ? "仅当前任务。" : "") + scope + (logSummaryOnly ? "只附汇总，不含逐条事件。" : "明细按任务匿名编号，仅用相对时间。")
                     + "附版本及已知引擎状态。不受历史列表筛选影响，不含文件名、路径或报错原文，仅本地保存。"
    }

    function copyReviewedSummary() {
        if (!diagnosticReview.visible || !textLog || !diagnosticText) return false
        if (reviewingTaskLog && !sameLogTask) return false
        diagnosticError = reviewingTaskLog
            ? controller.copyTaskLogSummary(logTaskId, reviewedTaskLog(), logLimit, logProblemsOnly)
            : controller.copyApplicationLogSummary(diagnosticText, logLimit, logProblemsOnly)
        logCopied = diagnosticError === ""
        return logCopied
    }

    function saveReviewedDiagnostic(url) {
        if (!diagnosticReview.visible || !diagnosticText) return false
        if (reviewingApplicationLog) {
            logCopied = false
            if (reviewingTaskLog && !sameLogTask) return false
            const single = reviewingTaskLog
            diagnosticError = single
                ? controller.exportTaskLog(logTaskId, reviewedTaskLog(), url, logLimit, logProblemsOnly,
                                           textLog || logSummaryOnly, logFormat)
                : controller.exportApplicationLog(diagnosticText, url, logLimit, logProblemsOnly,
                                                  textLog || logSummaryOnly, logFormat)
            if (diagnosticError) return false
            diagnosticReview.close()
            if (single) notice = "本任务排障日志已保存到所选位置"
            else applicationLogSaved()
            return true
        }
        const batch = diagnosticIds.length > 0
        const current = batch ? controller.taskDiagnosticBatch(diagnosticIds) : controller.taskDiagnostic(taskId)
        if (current !== diagnosticText) {
            diagnosticError = "所选任务状态已变化，请重新选择并预览。"
            return false
        }
        diagnosticError = batch ? controller.exportTaskDiagnosticBatch(diagnosticIds, url)
                                : controller.exportTaskDiagnostic(taskId, url)
        if (diagnosticError) return false
        diagnosticReview.close()
        notice = "诊断已保存到所选位置"
        return true
    }

    FileDialog {
        id: saveDiagnostic
        title: dialog.reviewingTaskLog ? "保存单任务排障日志（请选择新文件名）"
               : dialog.reviewingApplicationLog ? "保存应用日志（请选择新文件名）" : "保存脱敏任务诊断"
        fileMode: FileDialog.SaveFile
        defaultSuffix: dialog.textLog ? "txt" : "json"
        nameFilters: dialog.textLog ? ["纯文本摘要 (*.txt)"] : ["JSON 诊断 (*.json)"]
        onAccepted: dialog.saveReviewedDiagnostic(selectedFile)
    }
    SurfaceDialog {
        id: diagnosticReview
        // Also reachable directly from the history list, without opening its parent.
        parent: dialog.Overlay.overlay
        objectName: "taskDiagnosticReview"
        helpProvider: dialog.controller
        helpId: dialog.reviewingTaskLog ? "page.singleTaskLog"
              : dialog.reviewingApplicationLog ? "page.applicationLog" : "page.taskDiagnostics"
        title: dialog.reviewingTaskLog ? "本任务排障 · 脱敏预览"
               : dialog.reviewingApplicationLog ? "预览脱敏应用日志" : "预览脱敏任务诊断"
        onClosed: {
            if (!dialog.reviewingTaskLog) return
            dialog.reviewingTaskLog = false
            dialog.reviewingApplicationLog = false
            dialog.logTaskId = ""
            dialog.invalidateTaskLog()
        }
        anchors.centerIn: Overlay.overlay
        width: Math.min(parent.width - 32, 680)
        height: Math.min(parent.height - 32, 480)
        modal: true
        contentItem: ColumnLayout {
            Flow {
                Layout.fillWidth: true
                visible: dialog.reviewingApplicationLog
                spacing: 8
                ComboBox {
                    objectName: "applicationLogFormat"
                    Accessible.name: "应用日志导出格式"
                    model: ["JSON", "纯文本摘要"]
                    currentIndex: dialog.textLog ? 1 : 0
                    onActivated: index => {
                        dialog.logFormat = index === 1 ? "txt" : "json"
                        dialog.refreshApplicationLog()
                    }
                }
                ComboBox {
                    id: logEventLimit
                    objectName: "applicationLogLimit"
                    ToolHelpTip {
                        target: logEventLimit
                        description: qsTr("按实际筛选命中的事件取最近 25、50 或 100 条，不是全量日志。")
                    }
                    Accessible.name: "应用日志匹配事件上限"
                    model: ["最近 25 条", "最近 50 条", "最近 100 条"]
                    currentIndex: [25, 50, 100].indexOf(dialog.logLimit)
                    onActivated: index => {
                        dialog.logLimit = [25, 50, 100][index]
                        dialog.refreshApplicationLog()
                    }
                }
                CheckBox {
                    objectName: "applicationLogProblems"
                    text: "仅失败与中断"
                    checked: dialog.logProblemsOnly
                    onToggled: {
                        dialog.logProblemsOnly = checked
                        dialog.refreshApplicationLog()
                    }
                }
                CheckBox {
                    id: logSummaryOnlyControl
                    objectName: "applicationLogSummaryOnly"
                    ToolHelpTip {
                        target: logSummaryOnlyControl
                        description: qsTr("仅输出聚合计数和排查线索，不包含逐条任务详情。")
                    }
                    text: "仅导出摘要"
                    enabled: !dialog.textLog
                    checked: dialog.textLog || dialog.logSummaryOnly
                    onToggled: {
                        dialog.logSummaryOnly = checked
                        dialog.refreshApplicationLog()
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: dialog.reviewingApplicationLog ? dialog.logSummary
                      : dialog.diagnosticIds.length ? "仅导出 " + dialog.diagnosticIds.length + " 个所选任务的编号和执行阶段。"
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
                visible: !!dialog.diagnosticError || (dialog.textLog && dialog.logCopied)
                text: dialog.diagnosticError || "已复制脱敏摘要"
                color: dialog.diagnosticError ? Theme.warning : Theme.ink
                wrapMode: Text.WrapAnywhere
            }
        }
        footer: RowLayout {
            GlowButton {
                objectName: "refreshApplicationLog"
                visible: dialog.reviewingApplicationLog
                text: "刷新预览"; quiet: true
                onClicked: dialog.refreshApplicationLog()
            }
            GlowButton {
                objectName: "copyApplicationLogSummary"
                visible: dialog.textLog
                enabled: !!dialog.diagnosticText
                text: "复制摘要"
                onClicked: dialog.copyReviewedSummary()
            }
            Item { Layout.fillWidth: true }
            GlowButton {
                objectName: "saveReviewedReport"
                text: dialog.textLog ? "保存 TXT" : "保存 JSON"
                primary: true
                enabled: !!dialog.diagnosticText
                onClicked: saveDiagnostic.open()
            }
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
            if (dialog.reviewingTaskLog && id === dialog.logTaskId) dialog.invalidateTaskLog()
            if (dialog.visible && id === dialog.taskId)
                dialog.records = dialog.controller.taskEvents(id)
        }
    }

    contentItem: ColumnLayout {
        RowLayout {
            Layout.fillWidth: true
            visible: !!dialog.taskId
            Label { text: "任务编号"; color: Theme.muted }
            TextInput {
                text: dialog.taskId
                readOnly: true; selectByMouse: true; clip: true
                Layout.fillWidth: true; color: Theme.secondary
                Accessible.name: "任务编号"
            }
        }
        Label {
            visible: !!dialog.notice
            Layout.fillWidth: true
            text: dialog.notice; color: Theme.warning
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        ErrorFeedback {
            objectName: "historyErrorFeedback"
            Layout.fillWidth: true
            controller: dialog.controller
            identity: dialog.taskId
            feedback: {
                const value = Feedback.forJob(dialog.currentJob)
                if (!value || value.suggestion || !dialog.recoveryHint) return value
                // A legacy row has no copy payload. Keep its local recovery
                // guidance, without placing the old raw message on the clipboard.
                return Object.assign({}, value, {suggestion: dialog.recoveryHint})
            }
            batch: dialog.currentJob?.batch || null
            heading: dialog.currentJob?.state || ""
            retryFailed: !!dialog.currentJob?.canRetryFailed
            retryStarted: !!dialog.currentJob?.batchRetriedAs
            onRetryRequested: dialog.notice = dialog.controller.retryTask(dialog.taskId)
        }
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
        RowLayout {
            visible: !dialog.showNodes
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: dialog.records.length ? (dialog.latestAttempt > 0
                    ? "已记录重试 " + (dialog.latestAttempt - 1) + " 次" : "旧版导入记录") : "暂无执行记录"
                elide: Text.ElideRight
            }
            CheckBox {
                objectName: "latestTaskAttempt"
                text: "仅最近一次"
                visible: dialog.latestAttempt > 1
                checked: dialog.latestAttemptOnly
                onToggled: dialog.latestAttemptOnly = checked
            }
            CheckBox {
                objectName: "taskIssueEvents"
                text: "仅异常或待确认"
                visible: dialog.records.length > 0
                checked: dialog.issuesOnly
                onToggled: dialog.issuesOnly = checked
            }
        }
        Label {
            visible: !dialog.showNodes && dialog.records.length && !dialog.visibleRecords.length
            text: "筛选范围内无异常或待确认事件"
            color: Theme.muted
        }
        ListView {
            visible: !dialog.showNodes
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 12
            model: dialog.visibleRecords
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
                    text: [modelData.feedback?.reason || modelData.message, modelData.errorCode].filter(Boolean).join(" · ")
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
                FlowNodeIssuePager {
                    objectName: "nodeIssuePager"
                    width: parent.width
                    controller: dialog.controller; taskId: dialog.taskId; node: entry.modelData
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
        Item { Layout.fillWidth: true }
        GlowButton { text: "批量导出脱敏诊断"; onClicked: dialog.showBatchSelector() }
        GlowButton {
            objectName: "previewSelectedTaskLog"
            text: "本任务排障"
            visible: dialog.canReviewTaskLog
            onClicked: dialog.showTaskLog()
        }
        GlowButton { text: "导出诊断"; visible: dialog.canExportDiagnostic; onClicked: dialog.showDiagnostic() }
        GlowButton { text: "关闭"; Layout.margins: 8; onClicked: dialog.close() }
    }
}
