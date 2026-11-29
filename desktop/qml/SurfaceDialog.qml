import QtQuick
import QtQuick.Controls

Dialog {
    id: surface
    padding: 16
    spacing: 12
    background: Rectangle {
        radius: 13
        color: Theme.surface
        border.color: Theme.border
    }
    header: Item {
        implicitHeight: surface.title ? 53 : 0
        Label {
            anchors.left: parent.left
            anchors.leftMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            text: surface.title
            color: Theme.ink
            font.pixelSize: 17
            font.weight: Font.DemiBold
        }
        Rectangle {
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
            anchors.margins: 1
            height: 1
            color: Theme.border
        }
    }
    Overlay.modal: Rectangle { color: Theme.mask }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 160 } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 110 } }
}
