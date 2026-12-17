pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: pane
    required property var controller
    property bool compact: false
    property string scope: "all"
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
            if (filter === "failure" && !["失败", "已中断"].includes(task.state)) return false
            if (filter === "cancelled" && task.state !== "已取消") return false
            if (filter === "approval" && task.state !== "待人工确认") return false
            if (filter === "paused" && !(task.state === "等待" && task.paused)) return false
            if (filter === "retry" && task.canRetry !== true) return false
            if (filter === "complete" && task.state !== "完成") return false
            if (filter === "draft" && !draftIds.includes(task.taskId)) return false
            if (!tokens.length) return true
            const fields = [task.title, task.inputName, task.taskId, task.toolId, task.errorCode]
                .filter(Boolean).map(value => String(value).toLowerCase())
            return tokens.every(word => fields.some(field => field.includes(word)))
        })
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
                {label: "可再做一份", key: "draft"}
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

    ListView {
        id: list
        objectName: "taskHistoryRows"
        anchors { top: parent.top; bottom: parent.bottom; left: parent.left; right: parent.right }
        anchors.topMargin: pane.compact ? 0 : filters.height + 7
        clip: true
        model: pane.entries
        spacing: 1
        ScrollBar.vertical: ScrollBar {}
        delegate: Rectangle {
            required property var modelData
            readonly property var task: modelData.task
            readonly property bool running: task.state === "运行中"
            readonly property bool waiting: task.state === "等待"
            readonly property bool complete: task.state === "完成"
            readonly property color stateColor: complete ? Theme.success : running ? Theme.emphasis
                                                : waiting ? Theme.muted : task.canRetry ? Theme.warning : Theme.error
            readonly property var events: pane.controller.taskEvents(task.taskId)
            readonly property var when: events.length ? events[0].timestamp : undefined
            width: list.width
            height: 45
            radius: 6
            color: pointer.hovered ? Theme.hover : "transparent"
            HoverHandler { id: pointer }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 8
                anchors.rightMargin: 8
                spacing: 8
                LineIcon {
                    name: complete ? "check" : running || waiting ? "clock" : "alert"
                    tint: stateColor
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Label {
                        text: task.inputName ? task.inputName + (task.inputCount > 1 ? " +" + (task.inputCount - 1) : "") : task.title
                        textFormat: Text.PlainText; Layout.fillWidth: true; elide: Text.ElideRight
                    }
                    Label {
                        visible: !!task.inputName || (!!task.message && !pane.compact)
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
                GlowButton {
                    visible: pane.compact && !!task.toolId && pane.controller.tools.some(tool => tool.id === task.toolId)
                    text: "重开工具"; quiet: true; compact: true
                    onClicked: pane.toolRequested(task.toolId)
                }
                GlowButton {
                    quiet: true; compact: true
                    objectName: "openTaskDraft"
                    visible: !pane.compact && complete && pane.draftIds.includes(task.taskId)
                    text: "再做一份"
                    ToolTip.visible: hovered
                    ToolTip.text: "取回本次启动内的工具参数，换一批文件或重新选择原件。不会直接运行。"
                    onClicked: pane.draftRequested(task.taskId)
                }
                GlowButton {
                    quiet: true; compact: true
                    objectName: "retryTask"
                    visible: !pane.compact && task.canRetry === true
                    text: task.graph && task.state === "失败" && task.canResume ? "重试失败项" : task.canResume ? "继续" : "重试"
                    onClicked: pane.controller.retry(modelData.index)
                }
                GlowButton {
                    quiet: true; compact: true
                    objectName: "pauseQueuedTask"
                    visible: !pane.compact && waiting
                    text: task.paused ? "继续排队" : "暂停排队"
                    onClicked: pane.controller.pauseQueued(modelData.index, !task.paused)
                }
                GlowButton {
                    quiet: true; compact: true
                    visible: !pane.compact && running && task.toolId === "folder.batch"
                    enabled: !task.pauseRequested
                    text: "处理完当前文件后暂停"
                    onClicked: pane.controller.pauseRunningBatch(modelData.index)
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
                    onClicked: task.directory ? pane.resultRequested(modelData.index, task.directory)
                                              : pane.controller.cancel(modelData.index)
                }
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
