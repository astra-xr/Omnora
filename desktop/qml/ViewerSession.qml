pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerSession.js" as Session

RowLayout {
    id: bar
    objectName: "viewerSession"
    required property var files
    required property int current
    required property bool canReopen
    required property bool windowsPaths
    property bool compact: width < 660
    signal chosen(int index)
    signal closeCurrent()
    signal reset()
    signal reopen()
    signal step(int direction)

    function closePicker() { filePicker.popup.close() }

    spacing: 5
    Label {
        visible: !bar.compact
        text: "文件 " + bar.files.length + " / " + Session.capacity
        color: Theme.secondary
    }
    GlowButton {
        visible: bar.files.length > 1
        text: "‹"; compact: true; quiet: true
        Accessible.name: "上一个文档（Ctrl+Shift+Tab）"
        onClicked: bar.step(-1)
    }
    ViewerChoice {
        id: filePicker
        objectName: "viewerSessionFiles"
        Layout.fillWidth: true
        Layout.minimumWidth: 66
        Accessible.name: "切换当前会话中的文档"
        model: Session.labels(bar.files, bar.windowsPaths)
        currentIndex: bar.current
        enabled: count > 0
        contentItem: Label {
            text: filePicker.currentIndex < 0 ? "选择文档（" + bar.files.length + "）" : filePicker.currentText
            textFormat: Text.PlainText
            elide: Text.ElideMiddle
            color: Theme.ink
            verticalAlignment: Text.AlignVCenter
        }
        onActivated: index => {
            bar.chosen(index)
            currentIndex = Qt.binding(() => bar.current)
        }
    }
    GlowButton {
        visible: bar.files.length > 1
        text: "›"; compact: true; quiet: true
        Accessible.name: "下一个文档（Ctrl+Tab）"
        onClicked: bar.step(1)
    }
    GlowButton {
        objectName: "viewerCloseFile"
        compact: true; quiet: true
        glyph: "close"
        text: bar.compact ? "" : "关闭文件"
        enabled: bar.current >= 0
        Accessible.name: "关闭当前文档（Ctrl+W）"
        onClicked: bar.closeCurrent()
    }
    GlowButton {
        objectName: "viewerReopenFile"
        compact: true
        text: bar.compact ? "恢复" : "恢复关闭"
        enabled: bar.canReopen
        Accessible.name: "恢复最近关闭的文档（Ctrl+Shift+T）"
        onClicked: bar.reopen()
    }
    GlowButton {
        objectName: "viewerNewSession"
        compact: true
        text: "新会话"
        enabled: bar.files.length > 0 || bar.canReopen
        Accessible.name: "清空查看会话，不删除文件"
        onClicked: bar.reset()
    }
}
