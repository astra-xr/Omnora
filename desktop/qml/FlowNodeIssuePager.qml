pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A snapshot page of later per-item errors. Merely displaying the history or
// refreshing its node summary never reads additional pages.
ColumnLayout {
    id: pager
    required property var controller
    required property string taskId
    required property var node
    readonly property string nodeId: node?.id || ""
    readonly property string group: node?.error_group || ""
    readonly property int pageCount: Number(node?.error_pages || 0)
    readonly property int errorCount: Number(node?.error_count || 0)
    property bool expanded: false
    property int page: -1
    property var items: []
    property string lookupError: ""
    spacing: 4
    visible: errorCount > 0 || pageCount > 0

    function resetView() { expanded = false; page = -1; items = []; lookupError = "" }
    onTaskIdChanged: resetView()
    onNodeIdChanged: resetView()
    onGroupChanged: resetView()
    onVisibleChanged: if (!visible) resetView()
    function loadPage(index) {
        if (!taskId || !nodeId || !group || index < 0 || index >= pageCount) { resetView(); return }
        const result = controller.flowNodeIssuePage(taskId, nodeId, group, index)
        expanded = true; page = index
        items = !result?.error ? Array.from(result?.items || []) : []
        lookupError = result?.error || (items.length ? "" : qsTr("未找到这一页的记录，请重新打开任务记录。"))
        lines.positionViewAtBeginning()
    }
    Label {
        Layout.fillWidth: true
        objectName: "nodeIssueCount"
        visible: pager.errorCount > 0
        text: qsTr("失败共 %1 项").arg(pager.errorCount)
        textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.warning
    }
    GlowButton {
        objectName: "nodeIssuePageToggle"
        visible: !!pager.group && pager.pageCount > 0
        text: pager.expanded ? qsTr("收起其余失败详情") : qsTr("其余失败详情")
        quiet: true; compact: true
        onClicked: if (pager.expanded) pager.resetView(); else pager.loadPage(0)
    }
    RowLayout {
        Layout.fillWidth: true
        visible: pager.expanded
        GlowButton {
            objectName: "nodeIssuePrev"; text: qsTr("上一页"); quiet: true; compact: true
            enabled: pager.page > 0; onClicked: pager.loadPage(pager.page - 1)
        }
        Label {
            Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
            text: qsTr("%1 / %2").arg(pager.page + 1).arg(pager.pageCount); color: Theme.secondary
        }
        GlowButton {
            objectName: "nodeIssueNext"; text: qsTr("下一页"); quiet: true; compact: true
            enabled: pager.page + 1 < pager.pageCount; onClicked: pager.loadPage(pager.page + 1)
        }
    }
    Label {
        visible: pager.expanded && !!pager.lookupError
        Layout.fillWidth: true; text: pager.lookupError
        wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText; color: Theme.warning
    }
    ListView {
        id: lines
        objectName: "nodeIssuePageRows"
        visible: pager.expanded && count > 0
        Layout.fillWidth: true; Layout.preferredHeight: Math.min(156, Math.max(42, contentHeight))
        model: pager.items; clip: true
        delegate: Label {
            required property string modelData
            width: lines.width - 14; text: modelData
            textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere; color: Theme.ink
        }
        ScrollBar.vertical: ScrollBar {}
    }
}
