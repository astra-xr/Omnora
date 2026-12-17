pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerSession.js" as Session

Rectangle {
    id: empty
    required property var choices
    required property bool waiting
    property bool windowsPaths: Qt.platform.os === "windows"
    required property string summary
    readonly property bool multiple: choices.length > 1
    signal chosen(string path)
    signal cancelled()
    color: Theme.canvas
    border.color: Theme.border
    radius: Theme.radius
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.max(0, parent.width - 32)
        height: Math.max(0, Math.min(implicitHeight, parent.height - 18))
        spacing: 10
        BusyIndicator { Layout.alignment: Qt.AlignHCenter; visible: empty.waiting; running: visible }
        LineIcon {
            visible: !empty.waiting && !empty.multiple
            Layout.preferredWidth: 36; Layout.preferredHeight: 36
            Layout.alignment: Qt.AlignHCenter
            name: "upload"; tint: Theme.emphasis
        }
        Label {
            Layout.fillWidth: true
            text: empty.waiting ? "正在读取…" : empty.multiple ?
                  "请选择要查看的文件（共 " + empty.choices.length + " 项）" : "拖入文档，或按 Ctrl+O 打开"
            horizontalAlignment: Text.AlignHCenter
            color: Theme.ink; font.pixelSize: 18; font.weight: Font.DemiBold
        }
        Label {
            Layout.fillWidth: true
            visible: !empty.waiting && !empty.multiple
            text: empty.summary
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: Theme.secondary
        }
        GlowButton {
            visible: empty.waiting
            objectName: "viewerCancel"
            Layout.alignment: Qt.AlignHCenter
            text: "取消读取"
            onClicked: empty.cancelled()
        }
        ListView {
            id: files
            objectName: "viewerFiles"
            visible: !empty.waiting && empty.multiple
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitHeight: Math.min(350, count * 56)
            spacing: 4
            clip: true
            model: visible ? empty.choices : []
            ScrollBar.vertical: ScrollBar {}
            delegate: GlowButton {
                required property string modelData
                width: files.width - 15
                text: Session.basename(modelData, empty.windowsPaths); glyph: "file"
                caption: modelData
                centered: false; quiet: true
                onClicked: empty.chosen(modelData)
            }
        }
    }
}
