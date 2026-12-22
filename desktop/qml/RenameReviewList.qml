pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A projection only: callers submit the original ordered input and the worker's
// full plan, never this model or its currentIndex.
ListView {
    id: list
    objectName: "renamePreviewRows"
    required property bool canEdit
    signal editRequested(var row)
    clip: true
    spacing: 5
    activeFocusOnTab: true
    enabled: count > 0
    keyNavigationEnabled: false
    Accessible.name: qsTr("批量重命名预览列表")
    Accessible.description: qsTr("用上下键浏览，回车核对原路径并编辑输出名。")
    function place(index, takeFocus) {
        if (index < 0 || index >= count) return false
        currentIndex = index
        positionViewAtIndex(index, ListView.Contain)
        if (takeFocus) forceActiveFocus(Qt.TabFocusReason)
        return true
    }
    onModelChanged: {
        currentIndex = model?.length ? 0 : -1
        positionViewAtBeginning()
    }
    Keys.onPressed: event => {
        if (!count || (event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier) return
        switch (event.key) {
        case Qt.Key_Down: place(Math.min(count - 1, currentIndex + 1), true); break
        case Qt.Key_Up: place(Math.max(0, currentIndex - 1), true); break
        case Qt.Key_Home: place(0, true); break
        case Qt.Key_End: place(count - 1, true); break
        case Qt.Key_Return:
        case Qt.Key_Enter:
            if (canEdit && currentIndex >= 0) editRequested(model[currentIndex])
            break
        default: return
        }
        event.accepted = true
    }
    highlightMoveDuration: 0
    highlightResizeDuration: 0
    highlight: Rectangle {
        visible: list.activeFocus
        radius: Theme.radius; color: Theme.selection
        border.color: Theme.focusRim
    }
    ScrollBar.vertical: ScrollBar {}
    delegate: RowLayout {
        id: row
        required property int index
        required property var modelData
        width: Math.max(0, list.width - 12)
        spacing: 7
        readonly property string source: modelData.source
        // Use the basename supplied by the native worker. A backslash can
        // itself be part of a POSIX filename; do not re-parse its spelling.
        readonly property string directory: modelData.old && source.endsWith(modelData.old) ?
            source.slice(0, source.length - modelData.old.length) : source
        Accessible.role: Accessible.ListItem
        Accessible.name: [source, modelData.name, modelData.error].filter(Boolean).join(" · ")
        ColumnLayout {
            spacing: 1
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
            Label {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: row.modelData.old; textFormat: Text.PlainText
                font.weight: Font.DemiBold; color: Theme.ink
                maximumLineCount: 1; elide: Text.ElideMiddle
            }
            Label {
                objectName: "renameRowDirectory_" + row.index
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: row.directory; textFormat: Text.PlainText
                visible: !!text; color: Theme.secondary; font.pixelSize: 12
                maximumLineCount: 1; elide: Text.ElideLeft
            }
        }
        ColumnLayout {
            spacing: 1
            Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
            Label {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: row.modelData.name || "—"; textFormat: Text.PlainText
                color: Theme.ink; maximumLineCount: 1; elide: Text.ElideMiddle
            }
            Label {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                visible: !!text; color: Theme.error; font.pixelSize: 12
                text: row.modelData.error; textFormat: Text.PlainText
                maximumLineCount: 2; elide: Text.ElideRight; wrapMode: Text.WrapAnywhere
            }
        }
        GlowButton {
            objectName: "renameEdit_" + row.index
            text: row.modelData.custom ? qsTr("已改 · 编辑") : qsTr("编辑")
            compact: true; enabled: list.canEdit
            // The list is one keyboard stop, even for thousands of files.
            focusPolicy: Qt.ClickFocus
            Accessible.name: qsTr("核对路径并编辑：%1").arg(row.source)
            onClicked: list.editRequested(row.modelData)
        }
    }
}
