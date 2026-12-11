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

    readonly property var entries: {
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

    ListView {
        id: list
        anchors.fill: parent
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
                    visible: !pane.compact && task.canRetry === true
                    text: task.graph && task.state === "失败" && task.canResume ? "重试失败项" : task.canResume ? "继续" : "重试"
                    onClicked: pane.controller.retry(modelData.index)
                }
                GlowButton {
                    quiet: true; compact: true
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
                    Accessible.name: "执行记录"
                    onClicked: pane.recordsRequested(task)
                }
                GlowButton {
                    quiet: true; compact: true
                    visible: !!task.directory || (!pane.compact && (running || waiting))
                    text: task.directory ? "结果" : "取消"
                    onClicked: task.directory ? pane.resultRequested(modelData.index, task.directory)
                                              : pane.controller.cancel(modelData.index)
                }
            }
        }
    }
    Label {
        anchors.centerIn: parent
        visible: !list.count
        text: pane.scope === "automation" ? "暂无自动化运行记录" : pane.scope === "active" ? "暂无进行中的任务" : "暂无任务"
        color: Theme.muted
    }
}
