pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerTools.js" as Tools

Rectangle {
    id: outline
    objectName: "viewerOutline"
    required property var entries
    required property int activePart
    property int activeHeading: -1
    signal chosen(int part, int offset)

    readonly property var catalog: visible ? Tools.indexOutline(entries) : []
    readonly property var results: Tools.filterOutline(catalog, filter.text)
    readonly property bool filtering: results !== catalog
    property int previewIndex: -1
    implicitWidth: 190
    color: Theme.canvas
    border.color: Theme.border
    radius: Theme.radius

    // The keyboard cursor is provisional. Only an explicit pick can change
    // the reader; a filtered row number is never a document position.
    function followReader() {
        previewIndex = -1
        const current = results.findIndex(row => row.part === activePart && row.offset === activeHeading)
        items.currentIndex = current >= 0 || !results.length ? current : 0
        if (items.currentIndex >= 0) items.positionViewAtIndex(items.currentIndex, ListView.Contain)
    }

    function pick(index) {
        previewIndex = -1
        const row = results[index]
        if (visible && enabled && row) chosen(row.part, row.offset)
    }

    function navigate(event) {
        if (event.modifiers !== Qt.NoModifier || filter.inputMethodComposing) return
        if (event.key === Qt.Key_Escape && filter.text) {
            filter.clear()
        } else if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
            const delta = event.key === Qt.Key_Down ? 1 : -1
            if (results.length) {
                items.currentIndex = Math.max(0, Math.min(results.length - 1, items.currentIndex + delta))
                items.positionViewAtIndex(items.currentIndex, ListView.Contain)
                previewIndex = items.currentIndex
            }
        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            pick(items.currentIndex)
        } else return
        event.accepted = true
    }

    onEntriesChanged: filter.clear()
    onVisibleChanged: if (!visible) filter.clear()
    onActivePartChanged: followReader()
    onActiveHeadingChanged: followReader()

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 6
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 3
            Label {
                Layout.fillWidth: true
                text: qsTr("文档目录")
                color: Theme.ink
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Label {
                objectName: "viewerOutlineCount"
                text: outline.results.length + "/" + outline.catalog.length
                color: outline.filtering ? Theme.emphasis : Theme.secondary
                Accessible.name: qsTr("匹配 %1 项，共 %2 项").arg(outline.results.length).arg(outline.catalog.length)
            }
        }
        TextField {
            id: filter
            objectName: "viewerOutlineFilter"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: 32
            maximumLength: 256
            selectByMouse: true
            leftPadding: 8
            rightPadding: clearButton.visible ? clearButton.width + 3 : 8
            color: Theme.ink
            placeholderTextColor: Theme.muted
            selectionColor: Theme.primary
            selectedTextColor: "white"
            placeholderText: qsTr("筛选标题")
            Accessible.name: qsTr("筛选目录标题")
            Accessible.description: qsTr("空格分词，↑↓ 选择，回车定位，Esc 清除")
            background: Rectangle {
                color: Theme.surface
                border.color: filter.activeFocus ? Theme.focusRim : Theme.border
                radius: Theme.radius
            }
            onActiveFocusChanged: if (!activeFocus) outline.previewIndex = -1
            Keys.onPressed: event => outline.navigate(event)
            onAccepted: outline.pick(items.currentIndex)
            GlowButton {
                id: clearButton
                objectName: "viewerOutlineClear"
                anchors.right: parent.right
                anchors.rightMargin: 2
                anchors.verticalCenter: parent.verticalCenter
                glyph: "close"; compact: true; quiet: true
                visible: filter.text.length > 0
                Accessible.name: qsTr("清除目录筛选")
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                onClicked: { filter.clear(); filter.forceActiveFocus() }
            }
        }
        ListView {
            id: items
            objectName: "viewerOutlineList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 1
            model: outline.results
            onModelChanged: outline.followReader()
            onMovementStarted: outline.previewIndex = -1
            reuseItems: true
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: count > 0
            keyNavigationEnabled: false
            onActiveFocusChanged: if (!activeFocus) outline.previewIndex = -1
            Keys.onPressed: event => outline.navigate(event)
            ScrollBar.vertical: ScrollBar {}
            Label {
                objectName: "viewerOutlineEmpty"
                visible: !items.count
                width: items.width
                topPadding: 10
                text: outline.catalog.length ? qsTr("没有匹配的标题") : qsTr("暂无目录")
                horizontalAlignment: Text.AlignHCenter
                color: Theme.secondary
                wrapMode: Text.Wrap
            }
            delegate: ItemDelegate {
                id: row
                required property int index
                required property var modelData
                readonly property bool cursor: ListView.isCurrentItem && (filter.activeFocus || items.activeFocus)
                width: Math.max(0, items.width - 9)
                leftPadding: 7 + (outline.filtering ? 0 : modelData.level * 8)
                rightPadding: 4
                implicitHeight: outline.filtering ? 48 : 31
                text: modelData.title
                hoverEnabled: true
                focusPolicy: Qt.NoFocus
                onHoveredChanged: {
                    if (hovered) outline.previewIndex = index
                    else if (outline.previewIndex === index) outline.previewIndex = -1
                }
                highlighted: outline.activeHeading === modelData.offset && outline.activePart === modelData.part
                Accessible.name: text
                Accessible.description: context.text
                background: Rectangle {
                    color: row.highlighted ? Theme.selection : row.hovered ? Theme.hover : "transparent"
                    radius: Theme.radius
                    border.width: row.cursor ? 1 : 0
                    border.color: Theme.focusRim
                }
                contentItem: Column {
                    spacing: 2
                    topPadding: Math.max(0, (height - title.height - (context.visible ? context.height + spacing : 0)) / 2)
                    Label {
                        id: title
                        width: parent.width
                        text: row.text
                        textFormat: Text.PlainText
                        color: row.highlighted ? Theme.emphasis : Theme.ink
                        font.weight: row.modelData.level ? Font.Normal : Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Label {
                        id: context
                        width: parent.width
                        visible: outline.filtering
                        text: qsTr("第 %1 项").arg(row.modelData.number) +
                              (row.modelData.path ? " · " + row.modelData.path : "")
                        textFormat: Text.PlainText
                        font.pixelSize: 11
                        color: Theme.secondary
                        elide: Text.ElideRight
                    }
                }
                ToolTip {
                    objectName: "viewerOutlineTip"
                    x: row.width + 10
                    y: 0
                    delay: 540
                    timeout: 7000
                    visible: outline.previewIndex === row.index && row.index >= 0 &&
                             (row.hovered || row.cursor) && row.visible &&
                             (title.truncated || (context.visible && context.truncated))
                    width: Math.min(320, Overlay.overlay?.width - 20 || 320)
                    background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
                    contentItem: Label {
                        text: row.text + (context.visible ? "\n" + context.text : "")
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        maximumLineCount: Math.max(6, Math.floor((Overlay.overlay?.height || 480) / 22) - 1)
                        elide: Text.ElideRight
                        color: Theme.ink
                    }
                }
                onClicked: {
                    items.forceActiveFocus(Qt.MouseFocusReason)
                    outline.pick(index)
                }
            }
        }
    }
}
