pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: pane
    required property var controller
    required property int count
    property bool prominent: false
    property bool allowClipboard: false
    signal clipboardRequested()
    signal filesRequested()
    signal folderRequested()
    signal imported(var urls)
    implicitHeight: prominent ? 208 : 104
    radius: 13
    color: target.containsDrag ? Theme.selection : Theme.surface
    border.color: target.containsDrag ? Theme.emphasis : Theme.border
    Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 120 } }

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
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            GlowButton { text: "选择文件"; primary: pane.prominent; compact: !pane.prominent; onClicked: pane.filesRequested() }
            GlowButton { text: "选择文件夹"; quiet: true; compact: !pane.prominent; onClicked: pane.folderRequested() }
            GlowButton {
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
