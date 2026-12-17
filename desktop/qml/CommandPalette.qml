pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import "visual" as Visual
import QtQuick.Layouts
import "ToolSearch.js" as ToolSearch

SurfaceDialog {
    id: pane
    anchors.centerIn: Overlay.overlay
    width: Math.min(parent.width - 48, 620)
    height: Math.min(parent.height - 52, 482)
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    header: null
    helpId: "page.commandPalette"
    property var entries: []
    property var favoriteEntries: []
    signal openingPalette()
    property string query: ""
    readonly property var matches: ToolSearch.rank(query.trim() ? entries.concat(favoriteEntries) : entries, query)
    signal chosen(var entry)

    function show(initialQuery) {
        openingPalette()
        input.text = initialQuery
        open()
    }

    onOpened: {
        input.forceActiveFocus()
        input.selectAll()
    }

    function step(delta) {
        if (!list.count)
            return
        list.currentIndex = (list.currentIndex + delta + list.count) % list.count
        list.positionViewAtIndex(list.currentIndex, ListView.Contain)
    }

    function activate() {
        if (list.currentIndex >= 0 && list.currentIndex < matches.length) {
            const entry = matches[list.currentIndex]
            close()
            chosen(entry)
        }
    }

    onMatchesChanged: list.currentIndex = matches.length ? 0 : -1

    contentItem: ColumnLayout {
        spacing: 6
        ToolHelp {
            Layout.fillWidth: true
            provider: pane.helpProvider
            guideId: pane.helpId
        }
        RowLayout {
            spacing: 8
            LineIcon { name: "search"; Layout.preferredWidth: 20; Layout.preferredHeight: 20 }
            TextField {
                id: input
                objectName: "commandInput"
                Layout.fillWidth: true
                placeholderText: "搜索工具、工作台或工作流收藏"
                Accessible.name: placeholderText
                selectByMouse: true
                background: Visual.ProductionSurface {
                    visuals: pane.visualUi
                    kind: "search"
                    dark: Theme.dark
                    radius: Theme.controlRadius
                    fillColor: Theme.surface
                    borderColor: input.activeFocus ? Theme.focusRim : Theme.border
                    focused: input.activeFocus
                    hovered: input.hovered
                    interactive: true
                }
                onTextChanged: pane.query = text
                Keys.onDownPressed: pane.step(1)
                Keys.onUpPressed: pane.step(-1)
                Keys.onReturnPressed: pane.activate()
                Keys.onEnterPressed: pane.activate()
            }
            GlowButton { glyph: "close"; quiet: true; compact: true; Accessible.name: "关闭命令面板"; onClicked: pane.close() }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
        ListView {
            id: list
            objectName: "commandResults"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 3
            model: pane.matches
            ScrollBar.vertical: ScrollBar {}
            delegate: GlowButton {
                required property var modelData
                required property int index
                width: list.width - 8
                height: 42
                quiet: true
                centered: false
                selected: list.currentIndex === index
                glyph: modelData.glyph
                text: modelData.label
                caption: modelData.category
                onClicked: { list.currentIndex = index; pane.activate() }
            }
            Label {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "没有匹配的结果"
                color: Theme.muted
            }
        }
        Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
        Label { text: "↑ ↓  选择     Enter  打开     Esc  关闭"; color: Theme.muted; font.pixelSize: 12 }
    }
}
