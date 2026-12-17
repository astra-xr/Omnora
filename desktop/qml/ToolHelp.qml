pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData

ColumnLayout {
    id: help
    objectName: "toolHelp"
    property var provider: null
    property var tool: null
    property string guideId: tool?.id || ""
    property var guideEntry: HelpData.entry(provider, guideId)
    readonly property string guideSummary: guideEntry?.summary || tool?.description || ""
    property bool showSummary: true
    property bool expandable: true
    property bool expanded: !expandable
    readonly property bool hasGuide: Boolean(guideEntry?.steps?.length || guideEntry?.scenarios?.length
        || guideEntry?.limits?.length || guideEntry?.cautions?.length || guideEntry?.formats?.length)
    visible: showSummary && !!guideSummary || hasGuide
    spacing: 5
    onGuideIdChanged: if (expandable) expanded = false

    Label {
        objectName: "toolHelpSummary"
        visible: help.showSummary && !!text
        Layout.fillWidth: true
        text: help.guideSummary
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.secondary
    }
    GlowButton {
        objectName: "toolHelpToggle"
        visible: help.expandable && help.hasGuide
        text: help.expanded ? qsTr("收起使用说明") : qsTr("展开使用说明")
        glyph: help.expanded ? "down" : "chevron"
        quiet: true
        compact: true
        centered: false
        Layout.fillWidth: true
        Accessible.description: help.expanded ? qsTr("隐藏操作步骤和参数解释") : qsTr("显示操作步骤和参数解释")
        onClicked: help.expanded = !help.expanded
    }
    Loader {
        objectName: "toolHelpDetails"
        Layout.fillWidth: true
        active: help.expanded && help.hasGuide
        visible: active
        sourceComponent: ColumnLayout {
            spacing: 9
            Repeater {
                model: HelpData.groups(help.provider, help.tool, help.guideEntry)
                delegate: ColumnLayout {
                    id: group
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 4
                    Label {
                        Layout.fillWidth: true
                        text: group.modelData.title
                        textFormat: Text.PlainText
                        color: group.modelData.style === "warning" ? Theme.warning : Theme.ink
                        font.weight: Font.DemiBold
                    }
                    Repeater {
                        model: group.modelData.rows
                        delegate: Label {
                            required property string modelData
                            required property int index
                            Layout.fillWidth: true
                            leftPadding: group.modelData.style === "plain" ? 0 : 5
                            text: (group.modelData.style === "numbered" ? (index + 1) + ". " :
                                   group.modelData.style === "plain" ? "" : "• ") + modelData
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            color: Theme.secondary
                        }
                    }
                }
            }
        }
    }
}
