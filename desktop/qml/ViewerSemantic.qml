pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerTools.js" as Tools

// Reflowed structure, not a replica of Office page geometry. Native text
// controls keep contents selectable without rendering document markup.
Rectangle {
    id: scene
    objectName: "viewerSemantic"
    required property var section
    required property int textSize
    readonly property var blocks: visible ? Tools.visualBlocks(section) : []
    property int targetBlock: -1
    color: Theme.canvas
    radius: Theme.radius

    function jump(offset) {
        if (!visible) return false
        const row = blocks.findIndex(block => block.start <= offset && block.end > offset)
        if (row < 0) return false
        targetBlock = row
        list.positionViewAtIndex(row, ListView.Beginning)
        return true
    }

    function savePosition() {
        // Store a semantic-block anchor rather than the ListView's estimated
        // height; variable-height rows are not measured until in view.
        const index = list.indexAt(list.contentX + list.width / 2, Math.max(0, list.contentY + 18))
        return {block: index < 0 ? 0 : index, selected: targetBlock}
    }
    function restorePosition(position) {
        if (!position || !blocks.length) return
        targetBlock = position.selected >= 0 && position.selected < blocks.length ? position.selected : -1
        list.forceLayout()
        list.positionViewAtIndex(Math.min(blocks.length - 1, position.block), ListView.Beginning)
    }
    function reset() {
        targetBlock = -1
        list.positionViewAtBeginning()
    }

    ListView {
        id: list
        objectName: "viewerSemanticList"
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(832, parent.width)
        clip: true
        model: scene.blocks
        boundsBehavior: Flickable.StopAtBounds
        reuseItems: true
        header: Item { height: 16 }
        footer: Item { height: 24 }
        ScrollBar.vertical: ScrollBar {}
        delegate: Loader {
            id: item
            required property int index
            required property var modelData
            readonly property string kind: modelData.kind
            readonly property bool emphasis: kind === "heading"
            readonly property bool quote: kind === "quote"
            readonly property bool pre: kind === "pre"
            readonly property bool bullet: kind === "listItem"
            readonly property int margin: list.width > 600 ? 24 : 12
            x: margin
            width: Math.max(1, list.width - margin * 2 - 6)
            sourceComponent: kind === "tableRow" ? tableRow : paragraph

            Component {
                id: paragraph
                Rectangle {
                    height: copy.implicitHeight + copy.y * 2
                    color: item.index === scene.targetBlock ? Theme.selection :
                           item.pre || item.quote ? Theme.sidebar : "transparent"
                    radius: item.pre || item.quote ? Theme.radius : 0
                    Rectangle {
                        x: 0
                        width: 2
                        height: parent.height
                        visible: item.quote
                        color: Theme.emphasis
                    }
                    Label {
                        visible: item.bullet
                        x: 4
                        y: copy.y
                        color: Theme.emphasis
                        text: "•"
                        font.pixelSize: scene.textSize
                    }
                    TextEdit {
                        id: copy
                        objectName: item.emphasis ? "viewerSemanticHeading" : "viewerSemanticText"
                        x: item.bullet ? 17 : item.quote || item.pre ? 10 : 0
                        y: item.emphasis ? 10 : 5
                        width: Math.max(1, parent.width - x * 2)
                        text: item.modelData.text
                        textFormat: TextEdit.PlainText
                        selectByMouse: true
                        readOnly: true
                        wrapMode: TextEdit.Wrap
                        color: item.quote ? Theme.secondary : Theme.ink
                        selectionColor: Theme.primary
                        selectedTextColor: "white"
                        font.italic: item.quote
                        font.family: item.pre ? "monospace" : Qt.application.font.family
                        font.weight: item.emphasis ? Font.DemiBold : Font.Normal
                        font.pixelSize: scene.textSize + (item.emphasis ? Math.max(2, 12 - item.modelData.level * 2) : 0)
                    }
                }
            }
            Component {
                id: tableRow
                RowLayout {
                    spacing: 1
                    Repeater {
                        model: item.modelData.columns
                        delegate: Rectangle {
                            required property int index
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            Layout.fillHeight: true
                            implicitHeight: cell.implicitHeight + 10
                            color: item.index % 2 ? Theme.sidebar : Theme.surface
                            border.color: Theme.border
                            TextEdit {
                                id: cell
                                objectName: "viewerSemanticCell"
                                anchors.left: parent.left; anchors.leftMargin: 6
                                anchors.right: parent.right; anchors.rightMargin: 6
                                y: 5
                                text: item.modelData.cells[index] || ""
                                textFormat: TextEdit.PlainText
                                selectByMouse: true
                                readOnly: true
                                wrapMode: TextEdit.Wrap
                                color: Theme.ink
                                selectionColor: Theme.primary
                                selectedTextColor: "white"
                                font.pixelSize: scene.textSize
                            }
                        }
                    }
                }
            }
        }
    }
}
