pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "TaskFeedback.js" as Feedback

Item {
    id: pane
    required property var controller
    property bool compact: false
    property string scope: "all"
    signal continueRequested(int index, string tool)
    signal toolRequested(string id)
    signal recordsRequested(var task)
    signal resultRequested(int index, string directory)

    signal draftRequested(string taskId)
    signal diagnosticsRequested(var ids)
    readonly property var draftIds: controller.draftTaskIds || []
    // A search is a projection of the rows already visible to this client.
    // Never query worker requests, stored events, paths or hidden input names.
    property alias query: search.text
    property alias stateFilter: states.currentIndex
    readonly property bool filtered: !compact && (!!query.trim() || stateFilter > 0)
    readonly property bool narrowed: filtered || scope !== "all"
    readonly property var scopedEntries: {
        const jobs = controller.jobs
        const list = jobs.map((task, index) => ({task, index})).reverse().filter(entry => {
            if (scope === "network") return !!entry.task.mediaKey
            if (scope === "automation")
                return entry.task.automated || entry.task.graph || entry.task.title === "工作流" ||
                       ["folder.batch", "workflow.run"].includes(entry.task.toolId)
            if (scope === "active")
                return ["等待", "运行中", "待人工确认"].includes(entry.task.state)
            return true
        })
        return compact ? list.slice(0, 3) : list
    }

    readonly property var entries: {
        if (!filtered) return scopedEntries
        const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
        const filter = states.currentValue
        return scopedEntries.filter(({task}) => {
            if (filter === "failure" && !["失败", "已中断", "部分成功"].includes(task.state)) return false
            if (filter === "cancelled" && task.state !== "已取消") return false
            if (filter === "approval" && task.state !== "待人工确认") return false
            if (filter === "paused" && !(task.state === "等待" && task.paused)) return false
            if (filter === "retry" && task.canRetry !== true && task.canRetryFailed !== true) return false
            if (filter === "complete" && task.state !== "完成") return false
            if (filter === "draft" && !draftIds.includes(task.taskId)) return false
            if (!tokens.length) return true
            const fields = [task.title, task.inputName, task.taskId, task.toolId, task.errorCode]
                .filter(Boolean).map(value => String(value).toLowerCase())
            return tokens.every(word => fields.some(field => field.includes(word)))
        })
    }

    property string keyboardKey: ""
    readonly property real compactContentHeight: list.contentHeight
    property string retryNotice: ""
    function resetProjectionCursor() { keyboardKey = ""; retryNotice = "" }
    onQueryChanged: resetProjectionCursor()
    onStateFilterChanged: resetProjectionCursor()
    onScopeChanged: resetProjectionCursor()
    onCompactChanged: resetProjectionCursor()

    TaskRowsModel {
        id: rows
        entries: pane.entries
        onMembershipChanged: {
            const i = snapshot.keys.indexOf(pane.keyboardKey)
            if (i < 0) pane.keyboardKey = ""
            else if (search.activeFocus) list.positionViewAtIndex(i, ListView.Contain)
        }
    }

    function stepRecords(delta) {
        const keys = rows.snapshot.keys
        if (!keys.length) return
        const from = keys.indexOf(keyboardKey)
        const to = from < 0 ? (delta > 0 ? 0 : keys.length - 1)
                            : Math.max(0, Math.min(keys.length - 1, from + delta))
        keyboardKey = keys[to]
        list.positionViewAtIndex(to, ListView.Contain)
    }

    function openKeyboardRecord() {
        const entry = rows.snapshot.byKey.get(keyboardKey)
        // Never infer an action from the current index when a selected task disappears.
        // Enter only inspects records, even if the task is retryable or needs approval.
        if (entry?.task?.taskId) recordsRequested(entry.task)
    }

    function requestRetry(taskId) {
        retryNotice = controller.retryTask(taskId)
    }

    function clearFilters() {
        search.clear()
        states.currentIndex = 0
    }

    function previewMatches() {
        if (compact || !narrowed || !entries.length || entries.length > 50) return false
        diagnosticsRequested(entries.map(entry => entry.task.taskId))
        return true
    }

    RowLayout {
        id: filters
        visible: !pane.compact
        anchors { top: parent.top; left: parent.left; right: parent.right }
        spacing: 8
        TextField {
            id: search
            objectName: "taskHistorySearch"
            Layout.fillWidth: true
            Layout.minimumWidth: 72
            maximumLength: 200
            selectByMouse: true
            placeholderText: "任务名、首个文件名、编号或错误码"
            Accessible.name: "搜索任务，空格分隔的词需同时匹配"
            ToolTip.visible: hovered && !text
            ToolTip.text: "可用任务名、首个文件名、任务编号、工具 ID 或错误码；空格分隔多个条件。"
            Accessible.description: "按上下方向键选择匹配任务，按回车只打开执行记录。"
            Keys.enabled: !search.inputMethodComposing
            Keys.onDownPressed: pane.stepRecords(1)
            Keys.onUpPressed: pane.stepRecords(-1)
            Keys.onReturnPressed: pane.openKeyboardRecord()
            Keys.onEnterPressed: pane.openKeyboardRecord()
            Keys.onEscapePressed: pane.clearFilters()
        }
        ComboBox {
            id: states
            objectName: "taskHistoryState"
            Accessible.name: "按任务状态筛选"
            Layout.preferredWidth: 128
            textRole: "label"; valueRole: "key"
            model: [
                {label: "所有状态", key: "any"},
                {label: "失败或中断", key: "failure"},
                {label: "已取消", key: "cancelled"},
                {label: "待人工确认", key: "approval"},
                {label: "已暂停排队", key: "paused"},
                {label: "可重试或继续", key: "retry"},
                {label: "已完成", key: "complete"},
                {label: "可复用参数", key: "draft"}
            ]
        }
        Label {
            text: pane.entries.length + " / " + pane.scopedEntries.length
            color: Theme.muted; font.pixelSize: 12
            Accessible.name: "匹配 " + pane.entries.length + " 项，当前范围共 " + pane.scopedEntries.length + " 项"
        }
        GlowButton {
            objectName: "resetTaskHistoryFilters"
            text: "重置"; quiet: true; compact: true
            enabled: pane.filtered
            onClicked: pane.clearFilters()
        }
    }

    Label {
        id: feedback
        objectName: "historyActionNotice"
        anchors { top: filters.bottom; left: parent.left; right: parent.right; topMargin: 4 }
        visible: !pane.compact && !!pane.retryNotice
        text: pane.retryNotice
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.warning
        Accessible.role: Accessible.AlertMessage
    }

    ListView {
        id: list
        objectName: "taskHistoryRows"
        anchors {
            top: pane.compact ? parent.top : feedback.visible ? feedback.bottom : filters.bottom
            bottom: parent.bottom; left: parent.left; right: parent.right
            topMargin: pane.compact ? 0 : 7
        }
        clip: true
        // The search field owns keyboard row selection. ListView's automatic
        // current item would steal button focus on insertion, even with stable delegates.
        currentIndex: -1
        keyNavigationEnabled: false
        model: rows
        spacing: 1
        ScrollBar.vertical: ScrollBar {}
        delegate: Rectangle {
            id: row
            required property string rowKey
            readonly property var entry: rows.snapshot.byKey.get(rowKey)
            readonly property var task: entry?.task || ({title: "", state: "", progress: 0})
            readonly property string taskId: task.taskId || ""
            readonly property bool stacked: !pane.compact && list.width < 550
            readonly property bool keyboardFocus: search.activeFocus && pane.keyboardKey === rowKey
            readonly property bool running: task.state === "运行中"
            readonly property bool waiting: task.state === "等待"
            readonly property bool complete: task.state === "完成"
            readonly property var issue: Feedback.forJob(task)
            readonly property string outcome: {
                const reason = issue?.reason || "", b = task.batch
                const counts = !b || reason.includes("成功 " + b.succeeded + " 项，失败 " + b.failed + " 项") ? "" : Feedback.counts(b)
                return [reason, counts].filter(Boolean).join(" · ")
            }
            readonly property color stateColor: complete ? Theme.success : running ? Theme.emphasis
                                                : waiting ? Theme.muted : task.canRetry ? Theme.warning : Theme.error
            // Read only the timestamp, and only after a matching durable event (not progress).
            property double when: 0
            property bool timeDirty: true
            property bool timeReady: false
            function readTime() {
                if (!timeReady || !timeDirty || !visible || !taskId) return
                when = pane.controller.latestTaskEventTime(taskId)
                timeDirty = false
            }
            Component.onCompleted: { timeReady = true; readTime() }
            onTaskIdChanged: { timeDirty = true; when = 0; readTime() }
            onVisibleChanged: readTime()
            Connections {
                target: pane.controller
                function onTaskEventsChanged(id) {
                    if (id !== row.taskId) return
                    row.timeDirty = true
                    row.readTime()
                }
            }
            width: list.width
            height: (stacked ? 77 : 45) + (rowFeedback.visible ? rowFeedback.implicitHeight + 4 : 0)
            radius: 6
            enabled: !!entry
            color: keyboardFocus || pointer.hovered ? Theme.hover : "transparent"
            border.width: keyboardFocus ? 2 : 0
            border.color: Theme.focusRim
            HoverHandler { id: pointer }
            GridLayout {
                anchors { left: parent.left; top: parent.top; right: parent.right; leftMargin: 8; rightMargin: 8 }
                height: row.stacked ? 77 : 45
                columns: row.stacked ? 1 : 2
                columnSpacing: 8; rowSpacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    LineIcon {
                        name: complete ? "check" : running || waiting ? "clock" : "alert"
                        tint: stateColor
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Label {
                            objectName: "taskRowTitle"
                            text: task.inputName ? task.inputName + (task.inputCount > 1 ? " +" + (task.inputCount - 1) : "") : task.title
                            textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                        }
                        Label {
                            visible: !row.outcome && (!!task.inputName || (!!task.message && !pane.compact))
                            text: task.inputName && (pane.compact || !task.message) ? task.title
                                : task.inputName ? task.title + " · " + task.message : task.message || ""
                            textFormat: Text.PlainText
                            color: Theme.muted
                            font.pixelSize: 11
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                    }
                    Label { text: task.pauseRequested ? "安全暂停中" : task.paused ? "已暂停" : task.state; color: stateColor; font.pixelSize: 11 }
                    Label {
                        visible: !!when
                        text: when ? Qt.formatDateTime(new Date(when), "MM-dd HH:mm") : ""
                        color: Theme.muted
                        font.pixelSize: 11
                    }
                    ProgressBar {
                        visible: running
                        value: Math.max(0, task.progress)
                        indeterminate: running && task.progress < 0
                        Layout.preferredWidth: 66
                    }
                }
                RowLayout {
                    Layout.alignment: row.stacked ? Qt.AlignLeft : Qt.AlignRight
                    spacing: 8
                    GlowButton {
                        objectName: "continueMedia"
                        visible: pane.scope === "network" && row.complete && !!row.task.outputs?.length
                        text: "继续处理"; compact: true
                        onClicked: mediaActions.open()
                        Menu {
                            id: mediaActions
                            MenuItem { text: "视频转码"; onTriggered: pane.continueRequested(row.entry.index, "video.convert") }
                            MenuItem { text: "提取音频"; onTriggered: pane.continueRequested(row.entry.index, "audio.convert") }
                            MenuItem { text: "视频压缩"; onTriggered: pane.continueRequested(row.entry.index, "video.target_size") }
                        }
                    }
                    GlowButton {
                        visible: pane.compact && !!task.toolId && pane.controller.tools.some(tool => tool.id === task.toolId)
                        text: "重开工具"; quiet: true; compact: true
                        onClicked: pane.toolRequested(task.toolId)
                    }
                    GlowButton {
                        quiet: true; compact: true
                        objectName: "openTaskDraft"
                        visible: !pane.compact && (complete || task.state === "失败") && pane.draftIds.includes(task.taskId)
                        text: complete ? "再做一份" : "调整后再试"
                        Accessible.description: complete ? "取回本次启动内的工具参数，不会直接运行。"
                            : "保留失败记录，先换输入或修改参数；手动执行才生成新任务。"
                        ToolTip.visible: hovered || visualFocus
                        ToolTip.text: Accessible.description
                        onClicked: pane.draftRequested(task.taskId)
                    }
                    GlowButton {
                        quiet: true; compact: true
                        objectName: "retryTask"
                        visible: !pane.compact && (task.canRetry === true || task.canRetryFailed === true) && !!row.taskId
                        text: task.canRetryFailed ? qsTr("仅重试失败项") : task.graph && task.state === "失败" && task.canResume ? "重试失败项" : task.canResume ? "继续" : "重试"
                        Accessible.description: "使用这项任务的原参数，读取原路径当前的文件，不使用工作区的临时选区。"
                        ToolTip.visible: hovered || visualFocus
                        ToolTip.text: Accessible.description
                        onClicked: pane.requestRetry(row.taskId)
                    }
                    GlowButton {
                        quiet: true; compact: true
                        objectName: "pauseQueuedTask"
                        visible: !pane.compact && waiting
                        text: task.paused ? "继续排队" : "暂停排队"
                        onClicked: pane.controller.pauseQueued(row.entry.index, !task.paused)
                    }
                    GlowButton {
                        objectName: "pauseRunningFolderTask"
                        quiet: true; compact: true
                        visible: !pane.compact && running && task.toolId === "folder.batch"
                        enabled: !task.pauseRequested
                        text: "处理完当前文件后暂停"
                        onClicked: pane.controller.pauseRunningBatch(row.entry.index)
                    }
                    GlowButton {
                        quiet: true; compact: true
                        text: task.state === "待人工确认" ? "审阅" : "记录"
                        objectName: "showTaskRecords"
                        Accessible.name: "执行记录"
                        onClicked: pane.recordsRequested(task)
                    }
                    GlowButton {
                        quiet: true; compact: true
                        objectName: "taskResultOrCancel"
                        visible: !!task.directory || (!pane.compact && (running || waiting))
                        text: task.directory ? "结果" : "取消"
                        onClicked: task.directory ? pane.resultRequested(row.entry.index, task.directory)
                                                  : pane.controller.cancel(row.entry.index)
                    }
                }
            }
            Label {
                id: rowFeedback
                objectName: "taskFailureReason"
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 9; rightMargin: 9; bottomMargin: 3 }
                visible: !!row.outcome
                text: row.outcome
                textFormat: Text.PlainText; wrapMode: Text.Wrap
                color: row.issue ? Theme.warning : Theme.secondary
                font.pixelSize: 12
            }
        }
    }
    Label {
        anchors.centerIn: list
        visible: !list.count
        text: !pane.compact && states.currentValue === "draft" && !pane.query.trim() && pane.scope === "all"
              ? "当前项目暂无可复用任务，仅保留本次启动内符合条件的最近 20 项。"
              : pane.filtered ? "当前范围没有匹配的任务，试试重置筛选" :
              pane.scope === "automation" ? "暂无自动化运行记录" : pane.scope === "active" ? "暂无进行中的任务" : "暂无任务"
        color: Theme.muted
    }
}
