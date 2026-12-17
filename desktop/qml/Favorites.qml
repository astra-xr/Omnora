import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

SurfaceDialog {
    id: pane
    helpProvider: pane.controller
    helpId: "page.favorites"
    required property var controller
    required property var defaults
    property var order: []
    property string note: ""
    readonly property var suggestedOrder: {
        const uses = new Map()
        for (const job of controller.jobs)
            if (job.toolId && job.state === "完成")
                uses.set(job.toolId, (uses.get(job.toolId) || 0) + 1)
        return order.slice().sort((left, right) => (uses.get(right) || 0) - (uses.get(left) || 0))
    }
    readonly property bool hasSuggestion: suggestedOrder.some((id, index) => id !== order[index])
    title: "编辑常用工具"
    anchors.centerIn: Overlay.overlay
    width: Math.min(680, parent.width - 32)
    height: Math.min(600, parent.height - 32)
    modal: true

    function label(id) {
        const tool = controller.tools.find(item => item.id === id)
        return tool ? tool.label : id
    }

    function usageLabel(field, id) {
        let count = 0
        let latest = 0
        for (const job of controller.jobs) {
            if (id && job[field] === id && job.state === "完成") {
                count++
                latest = Math.max(latest, job.completedMs || 0)
            }
        }
        if (!count)
            return "无完成记录"
        return count + " 条完成记录 · " + (latest
            ? "最近有日期记录 " + Qt.formatDateTime(new Date(latest), "yyyy-MM-dd HH:mm")
            : "旧记录没有完成日期")
    }

    function moveRow(index, offset) {
        if (index < 0 || index >= order.length || index + offset < 0 || index + offset >= order.length || !offset)
            return
        const list = order.slice()
        const item = list.splice(index, 1)[0]
        list.splice(index + offset, 0, item)
        order = list
    }

    onOpened: {
        order = Array.from(controller.hasFavoriteOrder ? controller.favorites : defaults)
        note = ""
    }

    contentItem: ColumnLayout {
        spacing: 9
        Label { text: "首页显示前 6 项。次数仅统计当前保留的完成记录。"; Layout.fillWidth: true; color: Theme.muted; wrapMode: Text.WordWrap }
        RowLayout {
            Layout.fillWidth: true
            ComboBox {
                id: candidate
                Layout.fillWidth: true
                model: pane.controller.tools.filter(tool => !pane.order.includes(tool.id))
                textRole: "label"
                valueRole: "id"
            }
            GlowButton {
                text: "添加"
                enabled: candidate.currentIndex >= 0 && pane.order.length < 12
                onClicked: pane.order = pane.order.concat([candidate.currentValue])
            }
        }
        ListView {
            id: entries
            objectName: "favoriteEntries"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 4
            model: pane.order
            delegate: RowLayout {
                id: row
                property alias dragHandle: reorderHandle
                required property string modelData
                required property int index
                width: entries.width - 10
                height: 34
                Item {
                    id: reorderHandle
                    Layout.preferredWidth: 30
                    Layout.fillHeight: true
                    Accessible.name: "拖动调整顺序"
                    LineIcon { anchors.centerIn: parent; name: "tasks"; tint: reorderPointer.pressed ? Theme.emphasis : Theme.muted }
                    MouseArea {
                        id: reorderPointer
                        objectName: "favoriteReorderPointer"
                        anchors.fill: parent
                        preventStealing: true
                        cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        property real pressedAt: 0
                        onPressed: mouse => { pressedAt = mapToItem(entries, mouse.x, mouse.y).y }
                        onReleased: mouse => {
                            const releasedAt = mapToItem(entries, mouse.x, mouse.y).y
                            const offset = Math.round((releasedAt - pressedAt) / (row.height + entries.spacing))
                            const next = Math.max(0, Math.min(pane.order.length - 1, row.index + offset))
                            pane.moveRow(row.index, next - row.index)
                        }
                    }
                }
                Label {
                    text: pane.label(row.modelData)
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
                Label {
                    text: pane.usageLabel("toolId", row.modelData)
                    Layout.preferredWidth: Math.min(185, row.width * .31)
                    color: Theme.muted
                    font.pixelSize: 11
                    elide: Text.ElideRight
                    Accessible.name: text
                    HoverHandler { id: usageHover }
                    ToolTip.visible: usageHover.hovered
                    ToolTip.text: text
                }
                GlowButton { text: "上移"; compact: true; enabled: index > 0; onClicked: pane.moveRow(index, -1) }
                GlowButton { text: "下移"; compact: true; enabled: index + 1 < pane.order.length; onClicked: pane.moveRow(index, 1) }
                GlowButton { text: "移除"; compact: true; onClicked: pane.order = pane.order.filter((_, i) => i !== index) }
            }
            ScrollBar.vertical: ScrollBar {}
        }
        Label { text: pane.note; visible: text !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap }
    }
    footer: RowLayout {
        GlowButton { text: "恢复默认"; Layout.margins: 8; onClicked: pane.order = pane.defaults.slice() }
        GlowButton { text: "按使用频率排序"; quiet: true; enabled: pane.hasSuggestion; onClicked: pane.order = pane.suggestedOrder }
        Item { Layout.fillWidth: true }
        GlowButton { text: "取消"; Layout.margins: 8; onClicked: pane.close() }
        GlowButton {
            objectName: "saveFavorites"
            text: "保存"
            primary: true
            Layout.margins: 8
            onClicked: {
                if (pane.controller.setFavorites(pane.order)) pane.close()
                else pane.note = "无法保存常用工具，请检查选项"
            }
        }
    }
}
