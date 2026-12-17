pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerTools.js" as Tools

// Only visible rows and a horizontal window of columns get visual delegates.
// Coordinates start at A1; the first row is data, never assumed to be a header.
ColumnLayout {
    id: table
    required property var section
    required property int textSize
    readonly property var rows: section?.rows || []
    readonly property int columns: rows.reduce((n, row) => Math.max(n, row.length), 0)
    readonly property int cellWidth: Math.max(110, textSize * 9)
    readonly property int cellHeight: textSize + 17
    readonly property int gutter: 52
    readonly property int first: Math.max(0, Math.floor(grid.contentX / cellWidth))
    readonly property int count: Math.max(0, Math.min(columns - first, Math.ceil(grid.width / cellWidth) + 1))
    property int activeRow: 0
    property int activeColumn: 0
    readonly property string coordinate: columns ? Tools.columnLabel(activeColumn) + (activeRow + 1) : ""
    spacing: 6

    function savePosition() {
        return {row: activeRow, column: activeColumn, x: grid.contentX, y: grid.contentY - grid.originY}
    }
    function restorePosition(position) {
        if (!position || !columns) return
        choose(position.row, position.column)
        grid.contentX = Math.max(0, Math.min(grid.contentWidth - grid.width, position.x))
        grid.contentY = grid.originY + Math.max(0, Math.min(grid.contentHeight - grid.height, position.y))
    }
    function reset() {
        activeRow = activeColumn = 0
        grid.contentX = grid.contentY = 0
    }
    function choose(row, column) {
        if (!columns) return
        activeRow = Math.max(0, Math.min(rows.length - 1, row))
        activeColumn = Math.max(0, Math.min(columns - 1, column))
        const x = activeColumn * cellWidth, y = activeRow * cellHeight
        grid.contentX = Math.max(0, Math.min(x, Math.max(grid.contentX, x + cellWidth + gutter + 12 - grid.width)))
        grid.contentY = Math.max(0, Math.min(y, Math.max(grid.contentY, y + cellHeight + 12 - grid.height)))
        detail.cursorPosition = 0
    }
    onTextSizeChanged: if (visible && columns) Qt.callLater(choose, activeRow, activeColumn)
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 0
        visible: table.columns > 0
        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 28
            clip: true
            Repeater {
                model: table.count
                delegate: Label {
                    required property int index
                    readonly property int column: table.first + index
                    x: table.gutter + column * table.cellWidth - grid.contentX
                    width: table.cellWidth - 1; height: 27
                    text: Tools.columnLabel(column)
                    color: column === table.activeColumn ? Theme.emphasis : Theme.muted
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    background: Rectangle { color: Theme.hover }
                }
            }
            Rectangle { color: Theme.sidebar; width: table.gutter; height: parent.height }
        }
        ListView {
            id: grid
            objectName: "viewerGrid"
            Layout.fillHeight: true
            Layout.fillWidth: true
            clip: true
            model: table.rows
            contentWidth: Math.max(width, table.gutter + table.columns * table.cellWidth + 12)
            flickableDirection: Flickable.AutoFlickIfNeeded
            boundsBehavior: Flickable.StopAtBounds
            reuseItems: true
            footer: Item { height: 12 }
            ScrollBar.horizontal: ScrollBar {}
            ScrollBar.vertical: ScrollBar {}
            Keys.onLeftPressed: table.choose(table.activeRow, table.activeColumn - 1)
            Keys.onRightPressed: table.choose(table.activeRow, table.activeColumn + 1)
            Keys.onUpPressed: table.choose(table.activeRow - 1, table.activeColumn)
            Keys.onDownPressed: table.choose(table.activeRow + 1, table.activeColumn)
            delegate: Item {
                id: line
                required property var modelData
                required property int index
                width: grid.contentWidth
                height: table.cellHeight
                Repeater {
                    model: table.count
                    delegate: Label {
                        id: cell
                        required property int index
                        readonly property int column: table.first + index
                        readonly property bool current: line?.index === table.activeRow && column === table.activeColumn
                        x: table.gutter + column * table.cellWidth
                        width: table.cellWidth - 1
                        height: table.cellHeight - 1
                        leftPadding: 8; rightPadding: 8
                        textFormat: Text.PlainText
                        verticalAlignment: Text.AlignVCenter
                        font.pixelSize: table.textSize
                        text: (line?.modelData?.[column] || "").slice(0, 512).replace(/[\n\r]/g, "↵")
                        elide: Text.ElideRight
                        color: Theme.ink
                        background: Rectangle {
                            color: cell.current ? Theme.selection : cellHover.hovered ? Theme.hover : Theme.canvas
                            border.width: cell.current ? 1 : 0
                            border.color: Theme.focusRim
                        }
                        HoverHandler { id: cellHover }
                        TapHandler {
                            onTapped: {
                                grid.forceActiveFocus()
                                table.choose(line.index, cell.column)
                            }
                        }
                    }
                }
                Label {
                    x: grid.contentX
                    width: table.gutter - 1; height: table.cellHeight - 1
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    text: line.index + 1
                    color: line?.index === table.activeRow ? Theme.emphasis : Theme.muted
                    background: Rectangle { color: Theme.sidebar }
                }
            }
        }
    }
    Label {
        visible: !table.columns
        text: "暂无可预览的单元格"
        color: Theme.secondary
        Layout.alignment: Qt.AlignCenter
    }
    RowLayout {
        visible: table.columns > 0
        Layout.fillWidth: true
        Label {
            text: table.coordinate
            horizontalAlignment: Text.AlignHCenter
            font.weight: Font.DemiBold
            color: Theme.emphasis
            Layout.preferredWidth: table.gutter
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: table.textSize * 2 + 24
            contentWidth: availableWidth
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            TextArea {
                id: detail
                objectName: "viewerCell"
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                font.pixelSize: table.textSize
                color: Theme.ink
                text: table.rows[table.activeRow]?.[table.activeColumn] || ""
                placeholderText: "空单元格"
                background: Rectangle { color: Theme.canvas; radius: Theme.radius }
            }
        }
    }
}
