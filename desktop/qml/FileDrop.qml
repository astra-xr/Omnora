pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visual" as Visual
import QtQuick.Layouts

Visual.ProductionSurface {
    id: pane
    property var visualUi: Window.window?.visualUi || null
    required property var controller
    required property int count
    property bool prominent: false
    property bool allowClipboard: false
    signal clipboardRequested()
    signal filesRequested()
    signal folderRequested()
    signal imported(var urls)
    implicitHeight: prominent ? 208 : 104
    visuals: pane.visualUi
    kind: "panel"
    dark: Theme.dark
    radius: pane.visualUi?.effectsEnabled ? Theme.panelRadius : 13
    fillColor: target.containsDrag ? Theme.selection : Theme.surface
    borderColor: target.containsDrag ? Theme.emphasis : Theme.border
    active: target.containsDrag
    Behavior on fillColor {
        enabled: !Theme.reduceMotion && !pane.visualUi?.effectsEnabled
        ColorAnimation { duration: 120 }
    }

    DropArea {
        id: target
        anchors.fill: parent
        onEntered: event => { event.accepted = event.hasUrls && event.urls.some(url => !!pane.controller.localPath(url)) }
        onDropped: event => {
            if (event.hasUrls) {
                pane.imported(event.urls)
                event.acceptProposedAction()
            }
        }
    }
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.max(0, parent.width - 26)
        spacing: pane.prominent ? 12 : 5
        LineIcon {
            visible: pane.prominent
            name: "upload"
            tint: target.containsDrag ? Theme.emphasis : Theme.muted
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 27
            Layout.preferredHeight: 27
        }
        Label {
            Layout.fillWidth: true
            text: target.containsDrag ? "松开以添加文件" : pane.count > 0 ? "已添加 " + pane.count + " 项"
                                                                        : "拖入文件，开始处理"
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: pane.prominent ? 20 : 15
            font.weight: Font.DemiBold
        }
        Item {
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: actions.implicitWidth + 6
            implicitHeight: actions.implicitHeight + 6
            Visual.GlassSurface { anchors.fill: parent; group: actions }
            RowLayout {
                id: actions
                anchors.centerIn: parent
                GlowButton { grouped: true; text: "选择文件"; primary: pane.prominent; compact: !pane.prominent; onClicked: pane.filesRequested() }
                GlowButton { grouped: true; text: "选择文件夹"; quiet: true; compact: !pane.prominent; onClicked: pane.folderRequested() }
                GlowButton {
                    grouped: true
                    objectName: "pasteClipboardButton"
                    text: "粘贴图片或文字"
                    visible: pane.allowClipboard
                    quiet: true
                    compact: true
                    onClicked: pane.clipboardRequested()
                }
            }
        }
    }
}
