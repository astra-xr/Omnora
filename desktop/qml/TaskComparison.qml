pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    objectName: "taskComparison"
    required property var controller
    property string firstId: ""
    property string secondId: ""
    readonly property var eligible: controller.jobs.slice().reverse()
        .filter(job => !!job.taskId && ["完成", "失败", "已取消", "已中断"].includes(job.state))
        .map(job => ({
            id: job.taskId,
            text: job.title + " · " + job.state + " · " + job.taskId.slice(0, 8)
                + (job.completedMs ? " · " + Qt.formatDateTime(new Date(job.completedMs), "yyyy-MM-dd HH:mm") : "")
        }))
    readonly property var comparison: {
        if (!firstId || !secondId || firstId === secondId)
            return ({})
        if (!eligible.some(row => row.id === firstId) || !eligible.some(row => row.id === secondId))
            return ({error: "所选任务已不在历史记录中"})
        return controller.compareTaskResults(firstId, secondId)
    }
    title: "对比两批任务结果"
    modal: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 32, 760)
    height: Math.min(parent.height - 32, 520)

    function showComparison(taskId) {
        secondId = taskId
        const index = eligible.findIndex(row => row.id === taskId)
        firstId = index >= 0 && index + 1 < eligible.length ? eligible[index + 1].id : ""
        open()
    }

    function rowText(row) {
        if (row.kind === "size")
            return "大小变化：" + row.beforeBytes + " B → " + row.afterBytes + " B"
        if (row.kind === "added") return "新增"
        if (row.kind === "removed") return "移除"
        return "类型变化（文件 / 文件夹）"
    }

    contentItem: ColumnLayout {
        Label {
            Layout.fillWidth: true
            text: "按各自输出目录的相对路径比较历史记录，不读取或修改磁盘文件。大小相同不代表内容相同。"
            wrapMode: Text.WordWrap
            color: Theme.muted
        }
        GridLayout {
            Layout.fillWidth: true
            columns: 2
            Label { text: "旧任务" }
            ComboBox {
                Layout.fillWidth: true
                Accessible.name: "旧任务"
                model: pane.eligible
                textRole: "text"
                valueRole: "id"
                currentIndex: pane.eligible.findIndex(row => row.id === pane.firstId)
                onActivated: pane.firstId = currentValue
            }
            Label { text: "新任务" }
            ComboBox {
                Layout.fillWidth: true
                Accessible.name: "新任务"
                model: pane.eligible
                textRole: "text"
                valueRole: "id"
                currentIndex: pane.eligible.findIndex(row => row.id === pane.secondId)
                onActivated: pane.secondId = currentValue
            }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            text: {
                const result = pane.comparison
                if (result.error) return result.error
                if (!result.beforeState) return "请选择两条不同的已结束任务。"
                const states = result.beforeState + " → " + result.afterState + (result.recovered ? "（失败后成功）" : "")
                if (!result.comparable) return states + " · 产物记录不完整，仅比较任务状态。"
                return states + "\n新增 " + result.added + " · 移除 " + result.removed + " · 大小变化 " + result.resized
                    + " · 类型变化 " + result.typeChanged + " · 大小未知 " + result.sizeUnknown
            }
        }
        ListView {
            id: rows
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 5
            model: pane.comparison.changes || []
            delegate: Column {
                id: item
                required property var modelData
                width: rows.width - 12
                spacing: 2
                Label {
                    width: parent.width
                    text: item.modelData.path
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                }
                Label {
                    text: pane.rowText(item.modelData)
                    color: Theme.muted
                }
            }
            ScrollBar.vertical: ScrollBar {}
        }
    }
    footer: RowLayout {
        GlowButton {
            text: "交换旧任务与新任务"
            enabled: !!pane.firstId && !!pane.secondId && pane.firstId !== pane.secondId
            onClicked: {
                const previous = pane.firstId
                pane.firstId = pane.secondId
                pane.secondId = previous
            }
        }
        Item { Layout.fillWidth: true }
        GlowButton { text: "关闭"; onClicked: pane.close() }
    }
}
