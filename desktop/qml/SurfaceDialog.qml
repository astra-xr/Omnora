import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ToolHelpData.js" as HelpData
import "visual" as Visual

Dialog {
    id: surface
    property var visualUi: background?.Window.window?.visualUi || null
    property var helpProvider: null
    property string helpId: ""
    property var helpTool: null
    readonly property var helpEntry: HelpData.entry(helpProvider, helpId)
    readonly property string helpSummary: helpEntry?.summary || ""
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
        RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 16
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Label {
                    Layout.fillWidth: true
                    text: surface.title
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    color: Theme.ink
                    font.pixelSize: 17
                    font.weight: Font.DemiBold
                }
                Label {
                    objectName: "workbenchHelpSummary"
                    Layout.fillWidth: true
                    visible: !!text
                    text: surface.helpSummary
                    textFormat: Text.PlainText
                    color: Theme.secondary
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
            }
            Loader {
                active: !!surface.helpEntry?.steps?.length
                visible: active
                sourceComponent: ToolHelpButton {
                    provider: surface.helpProvider
                    guideId: surface.helpId
                    guideEntry: surface.helpEntry
                    tool: surface.helpTool
                    toolTitle: surface.title
                }
            }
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
