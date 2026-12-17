pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerMarks.js" as Marks

SurfaceDialog {
    id: card
    objectName: "viewerMarksDialog"
    title: "会话标记"
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    closePolicy: Popup.CloseOnEscape
    width: Math.min(parent.width - 30, 650)
    height: Math.min(parent.height - 36, 495)
    spacing: 8

    required property var rows
    required property bool canAdd
    required property bool waiting
    required property bool pdfCard
    required property string where
    property int editingId: 0
    signal added(string label)
    signal jumped(int id)
    signal renamed(int id, string label)
    signal removed(int id)

    function stopEditing() {
        editingId = 0
        titleField.clear()
    }
    function store() {
        if (waiting) return
        if (editingId) {
            renamed(editingId, titleField.text)
            stopEditing()
        } else if (canAdd && rows.length < Marks.limit) {
            added(titleField.text)
            titleField.clear()
        }
    }

    onClosed: stopEditing()

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: "仅在本次会话有效；只记录位置，不保存正文或查找词。跳转时重新核对预览。"
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            color: Theme.secondary
        }
        Label {
            objectName: "viewerMarkCurrent"
            Layout.fillWidth: true
            visible: !!text
            text: card.waiting ? "正在读取，请稍候。" :
                  card.pdfCard ? "PDF 请在原阅读器添加书签。" :
                  card.where ? "当前位置：" + card.where : "当前没有可标记的位置。"
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: Theme.emphasis
        }
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: titleField
                objectName: "viewerMarkLabel"
                Layout.fillWidth: true
                maximumLength: Marks.labelLimit
                placeholderText: card.editingId ? "修改标记名称" : "名称可留空"
                Accessible.name: "标记名称，最多 64 字符"
                enabled: !card.waiting && (!!card.editingId || (card.canAdd && card.rows.length < Marks.limit))
                onAccepted: card.store()
            }
            GlowButton {
                objectName: "viewerAddMark"
                text: card.editingId ? "保存名称" : "添加标记"
                compact: true
                enabled: titleField.enabled
                onClicked: card.store()
            }
            GlowButton {
                visible: !!card.editingId
                text: "取消改名"
                compact: true
                onClicked: card.stopEditing()
            }
        }
        Label {
            Layout.fillWidth: true
            text: card.rows.length + " / " + Marks.limit + " 条" +
                  (card.rows.length >= Marks.limit ? " · 已达上限，可先删除不用的标记" : "")
            textFormat: Text.PlainText
            color: Theme.secondary
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Label {
                anchors.centerIn: parent
                visible: !card.rows.length
                text: "还没有标记"
                color: Theme.muted
            }
            ListView {
                id: list
                objectName: "viewerMarkList"
                anchors.fill: parent
                model: card.rows
                spacing: 5
                clip: true
                reuseItems: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: entry
                    required property var modelData
                    width: Math.max(0, list.width - 10)
                    height: row.implicitHeight + 12
                    radius: Theme.radius
                    color: Theme.canvas
                    border.color: Theme.border
                    RowLayout {
                        id: row
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 4
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Label {
                                objectName: "viewerMarkTitle"
                                Layout.fillWidth: true
                                text: entry.modelData.title
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                font.weight: Font.DemiBold
                                color: Theme.ink
                            }
                            Label {
                                objectName: "viewerMarkDestination"
                                Layout.fillWidth: true
                                text: entry.modelData.subtitle +
                                      (entry.modelData.stale ? " · 位置待核对" : "")
                                Accessible.name: text
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: entry.modelData.stale ? Theme.warning : Theme.secondary
                                font.pixelSize: 11
                            }
                        }
                        GlowButton {
                            objectName: "viewerMarkJump"
                            text: "跳转"
                            compact: true
                            enabled: !card.waiting && entry.modelData.open
                            Accessible.description: enabled ? "先重新读取目标文档" : "先重新打开标记对应的文件"
                            onClicked: card.jumped(entry.modelData.id)
                        }
                        GlowButton {
                            objectName: "viewerMarkRename"
                            text: "改名"
                            compact: true
                            enabled: !card.waiting
                            onClicked: {
                                card.editingId = entry.modelData.id
                                titleField.text = entry.modelData.title
                                titleField.forceActiveFocus()
                                titleField.selectAll()
                            }
                        }
                        GlowButton {
                            objectName: "viewerMarkDelete"
                            glyph: "close"
                            compact: true; quiet: true
                            Accessible.name: "删除这条会话标记，不删除文件"
                            enabled: !card.waiting
                            onClicked: {
                                if (card.editingId === entry.modelData.id) card.stopEditing()
                                card.removed(entry.modelData.id)
                            }
                        }
                    }
                }
            }
        }
        GlowButton {
            objectName: "viewerMarksClose"
            Layout.alignment: Qt.AlignRight
            text: "关闭"
            compact: true
            onClicked: card.close()
        }
    }
}
