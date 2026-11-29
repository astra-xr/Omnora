pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var studio
    spacing: 8
    RowLayout {
        visible: panel.studio.isDedupe
        Label {
            Layout.fillWidth: true
            text: panel.studio.fileCount + " 个文件 · " + panel.studio.duplicateGroups.length + " 组重复"
        }
        GlowButton {
            text: "撤销上次改选"
            enabled: panel.studio.duplicateHistory.length > 0
            onClicked: panel.studio.undoDuplicate()
        }
    }
    ListView {
        id: groups
        visible: panel.studio.isDedupe
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 6
        model: panel.studio.duplicateGroups
        ScrollBar.vertical: ScrollBar {}
        delegate: RowLayout {
            required property var modelData
            required property int index
            width: groups.width
            Label { text: "第 " + (index + 1) + " 组 · " + modelData.paths.length + " 份" }
            ComboBox {
                Layout.fillWidth: true
                model: modelData.paths
                currentIndex: Math.max(0, model.indexOf(panel.studio.duplicateSelection[modelData.key] || model[0]))
                Accessible.name: "选择保留文件"
                onActivated: panel.studio.selectDuplicate(modelData.key, currentText)
            }
        }
    }
    Label {
        visible: panel.studio.isDedupe
        text: "每组选择一份保留项，独有文件自动保留。结果导出到独立目录。"
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
    }
    Label {
        visible: panel.studio.isAsset && !!panel.studio.assetInfo
        Layout.fillWidth: true
        text: panel.studio.assetInfo ? panel.studio.assetInfo.name + " · " + panel.studio.assetInfo.kind +
             " · " + (panel.studio.assetInfo.bytes / 1024).toFixed(1) + " KiB" : ""
        textFormat: Text.PlainText
        elide: Text.ElideMiddle
    }
    Image {
        visible: panel.studio.isAsset && !!panel.studio.imageUrl
        Layout.fillWidth: true
        Layout.fillHeight: true
        fillMode: Image.PreserveAspectFit
        asynchronous: true
        source: visible ? panel.studio.imageUrl : ""
    }
    ScrollView {
        visible: panel.studio.isAsset && !!panel.studio.textResult
        Layout.fillHeight: !panel.studio.imageUrl
        Layout.preferredHeight: panel.studio.imageUrl ? 45 : 300
        Layout.fillWidth: true
        TextArea {
            text: panel.studio.textResult
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.Wrap
        }
    }
}
