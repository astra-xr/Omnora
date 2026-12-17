pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData

Rectangle {
    id: article
    objectName: "helpCenterArticle"
    required property var provider
    required property var topic
    readonly property var entry: HelpData.entry(provider, topic?.id || "")
    radius: Theme.radius
    color: Theme.surface
    border.color: Theme.border

    function focusContent() { if (topic) viewport.forceActiveFocus() }
    onTopicChanged: if (viewport?.contentItem) viewport.contentItem.contentY = 0

    ScrollView {
        id: viewport
        objectName: "helpCenterArticleScroll"
        anchors.fill: parent
        anchors.margins: 9
        clip: true
        contentWidth: availableWidth
        // Qt forbids changing this to false while the item itself is active.
        // A disappearing result leaves the active pane stable until the user tabs away.
        activeFocusOnTab: article.topic !== null || viewport.activeFocus
        function scrollBy(delta) {
            if (!contentItem) return
            contentItem.contentY = Math.max(0, Math.min(contentItem.contentHeight - contentItem.height,
                                contentItem.contentY + delta))
        }
        Keys.onPressed: event => {
            let delta = 0
            switch (event.key) {
            case Qt.Key_Up: delta = -28; break
            case Qt.Key_Down: delta = 28; break
            case Qt.Key_PageUp: delta = -height * 0.85; break
            case Qt.Key_PageDown: delta = height * 0.85; break
            case Qt.Key_Home: delta = -contentHeight; break
            case Qt.Key_End: delta = contentHeight; break
            default: return
            }
            scrollBy(delta)
            event.accepted = true
        }
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        Accessible.name: article.topic?.title || qsTr("使用说明")
        ColumnLayout {
            width: viewport.availableWidth
            visible: !!article.topic
            spacing: 8
            Label {
                objectName: "helpCenterArticleTitle"
                Layout.fillWidth: true
                text: article.topic?.title || ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font.pixelSize: 21
                font.weight: Font.DemiBold
                color: Theme.ink
            }
            Label {
                Layout.fillWidth: true
                text: article.topic ? (article.topic.kind === "page" ? qsTr("页面指南") : qsTr("工具说明"))
                    + " · " + article.topic.id : ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: 12
            }
            Label {
                Layout.fillWidth: true
                visible: article.topic?.availability === "missing" || article.topic?.availability === "unknown"
                text: article.topic?.availability === "missing" ?
                    qsTr("当前不可运行，缺少组件：%1。仍可查看说明。").arg((article.topic.missingEngines || []).join("、")) :
                    qsTr("当前目录中没有此工具的可打开入口，仍可查看说明。")
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.warning
            }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
            ToolHelp {
                objectName: "helpCenterArticleHelp"
                Layout.fillWidth: true
                provider: article.provider
                tool: article.topic?.tool || null
                guideId: article.topic?.id || ""
                guideEntry: article.entry
                expandable: false
            }
        }
    }

    Label {
        anchors.centerIn: parent
        width: Math.max(0, parent.width - 36)
        visible: !article.topic
        text: qsTr("选择左侧说明，或换个关键词。")
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        color: Theme.secondary
    }
}
