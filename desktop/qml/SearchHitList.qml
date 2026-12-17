pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ListView {
    id: hits
    required property bool inspectionBusy
    property bool selectable: false
    property var selectedRows: []
    signal selectionChangedByUser(int index, bool checked)
    signal hitChosen(var hit)
    signal originChosen(var hit)
    clip: true
    spacing: 9
    ScrollBar.vertical: ScrollBar {}
    delegate: RowLayout {
        id: hit
        required property var modelData
        required property int index
        width: hits.width - 12
        CheckBox {
            visible: hits.selectable
            checked: hits.selectedRows.includes(hit.index)
            Accessible.name: "复习第 " + (hit.index + 1) + " 条 · " + hit.modelData.name
            onToggled: hits.selectionChangedByUser(hit.index, checked)
        }
        ColumnLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: hit.modelData.name + (hit.modelData.page > 0 ? " · 第 " + hit.modelData.page + " 页" :
                    hit.modelData.start_ms !== undefined ? " · " + new Date(hit.modelData.start_ms).toISOString().slice(11, 23) : "")
                textFormat: Text.PlainText
                font.bold: true
                elide: Text.ElideRight
            }
            Label {
                Layout.fillWidth: true
                text: hit.modelData.path
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                color: Theme.secondary
                ToolTip.visible: truncated && pathHover.hovered
                ToolTip.text: hit.modelData.path
                HoverHandler { id: pathHover }
            }
            Label {
                Layout.fillWidth: true
                visible: !!hit.modelData.originName
                text: visible ? "来源 · " + hit.modelData.originName : ""
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                color: Theme.secondary
            }
            Label {
                Layout.fillWidth: true
                visible: hit.modelData.size_text !== undefined
                text: visible ? hit.modelData.size_text + " 字节 · " +
                    Qt.formatDateTime(new Date(hit.modelData.modified_ms), "yyyy-MM-dd HH:mm") : ""
                textFormat: Text.PlainText
                color: Theme.secondary
                elide: Text.ElideRight
            }
            Label {
                Layout.fillWidth: true
                visible: !!hit.modelData.excerpt
                text: hit.modelData.excerpt || ""
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 3
                elide: Text.ElideRight
            }
        }
        GlowButton {
            text: hit.modelData.originKind ? "查看产物" : hit.modelData.page > 0 ? "跳到这一页" : "预览原文"
            compact: true
            enabled: !hits.inspectionBusy
            onClicked: hits.hitChosen(hit.modelData)
        }
        GlowButton {
            visible: !!hit.modelData.originKind
            text: hit.modelData.originKind === "transcript" ? "定位原音" :
                hit.modelData.originKind === "pdf" ? "打开原件该页" : "预览原图"
            compact: true
            enabled: !hits.inspectionBusy
            onClicked: hits.originChosen(hit.modelData)
        }
    }
}
