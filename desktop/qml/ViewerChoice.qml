pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls

ComboBox {
    id: choice
    implicitHeight: 32
    leftPadding: 10
    rightPadding: enabled ? 30 : 10
    background: Rectangle {
        color: Theme.canvas
        border.color: choice.activeFocus ? Theme.focusRim : Theme.border
        radius: Theme.radius
    }
    indicator: LineIcon {
        name: "down"
        visible: choice.enabled
        anchors.right: parent.right
        anchors.rightMargin: 9
        anchors.verticalCenter: parent.verticalCenter
        tint: Theme.secondary
    }
    contentItem: Label {
        text: choice.currentText
        textFormat: Text.PlainText
        color: Theme.ink
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    delegate: ItemDelegate {
        id: entry
        required property string modelData
        required property int index
        width: choice.width
        highlighted: choice.highlightedIndex === index
        background: Rectangle { color: entry.highlighted ? Theme.selection : Theme.surface }
        contentItem: Label {
            text: entry.modelData
            textFormat: Text.PlainText
            color: Theme.ink
            elide: Text.ElideMiddle
        }
    }
}
