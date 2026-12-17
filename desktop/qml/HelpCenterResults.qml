pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: results
    required property var rows
    required property int selected
    signal chosen(int index)
    signal readRequested()

    radius: Theme.radius
    color: Theme.canvas
    border.color: Theme.border

    function reveal(index) {
        if (index >= 0 && index < list.count) list.positionViewAtIndex(index, ListView.Contain)
    }

    ListView {
        id: list
        objectName: "helpCenterResults"
        anchors.fill: parent
        anchors.margins: 5
        clip: true
        reuseItems: true
        spacing: 2
        activeFocusOnTab: true
        keyNavigationEnabled: false
        currentIndex: results.selected
        model: results.rows
        Accessible.name: qsTr("匹配的使用说明")
        section.property: "group"
        section.criteria: ViewSection.FullString
        section.delegate: Label {
            required property string section
            width: list.width
            height: 27
            leftPadding: 8
            verticalAlignment: Text.AlignVCenter
            text: section
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.weight: Font.DemiBold
            font.pixelSize: 12
            color: Theme.muted
        }
        ScrollBar.vertical: ScrollBar {}
        Keys.onDownPressed: results.chosen(Math.min(count - 1, currentIndex + 1))
        Keys.onUpPressed: results.chosen(Math.max(0, currentIndex - 1))
        Keys.onReturnPressed: if (currentIndex >= 0) results.readRequested()
        Keys.onEnterPressed: if (currentIndex >= 0) results.readRequested()
        delegate: ItemDelegate {
            id: row
            objectName: "helpCenterResultRow"
            required property var modelData
            required property int index
            width: Math.max(0, list.width - 9)
            leftPadding: 8
            rightPadding: 7
            topPadding: 5
            bottomPadding: 5
            activeFocusOnTab: false
            highlighted: row.index === results.selected
            Accessible.name: modelData.title
            Accessible.description: modelData.kind === "page" ? qsTr("页面指南") : qsTr("工具说明")
            onClicked: {
                list.forceActiveFocus()
                results.chosen(index)
            }
            contentItem: ColumnLayout {
                spacing: 2
                Label {
                    Layout.fillWidth: true
                    text: row.modelData.title
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.weight: row.highlighted ? Font.DemiBold : Font.Normal
                    color: Theme.ink
                }
                Label {
                    Layout.fillWidth: true
                    text: row.modelData.kind === "page" ? qsTr("页面指南") :
                        row.modelData.availability === "missing" ? qsTr("工具 · 缺少组件") :
                        row.modelData.availability === "unknown" ? qsTr("工具 · 暂不可打开") : qsTr("工具说明")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.pixelSize: 11
                    color: row.modelData.availability === "missing" ? Theme.warning : Theme.muted
                }
            }
            background: Rectangle {
                color: row.highlighted ? Theme.selection : row.hovered ? Theme.hover : "transparent"
                radius: Theme.radius
                border.width: row.highlighted && list.activeFocus ? 1 : 0
                border.color: Theme.focusRim
            }
        }
    }

    Label {
        visible: !list.count
        anchors.centerIn: parent
        text: qsTr("没有匹配项")
        color: Theme.muted
    }
}
