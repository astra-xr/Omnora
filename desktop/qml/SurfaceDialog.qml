import QtQuick
import QtQuick.Controls
import "visual" as Visual

Dialog {
    id: surface
    property var visualUi: background?.Window.window?.visualUi || null
    padding: 16
    spacing: 12
    background: Visual.ProductionSurface {
        visuals: surface.visualUi
        kind: "popover"
        dark: Theme.dark
        radius: surface.visualUi?.effectsEnabled ? Theme.popupRadius : 13
        fillColor: Theme.surface
        borderColor: Theme.border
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
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.reduceMotion ? 0 : 125 } }
    exit: Transition {}
}
