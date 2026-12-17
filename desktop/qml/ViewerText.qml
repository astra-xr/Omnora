pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "ViewerTools.js" as Tools

ColumnLayout {
    id: pane
    required property var section
    required property int textSize
    property bool monospace: false
    readonly property string source: Tools.normalizedText(section?.text)
    readonly property var starts: Tools.pageStarts(source)
    property int page: 0
    property int extendTo: 0
    readonly property int offset: starts[page] || 0
    spacing: 4

    function savePosition(withSelection = false) {
        const position = {page, y: restoreScroll.running ? restoreScroll.where : scroll.contentItem.contentY}
        if (withSelection && body.selectionEnd > body.selectionStart) {
            position.begin = offset + body.selectionStart
            position.end = offset + body.selectionEnd
        }
        return position
    }
    function restorePosition(position) {
        if (!position) return
        clearHit()
        page = Math.max(0, Math.min(starts.length - 1, position.page))
        if (position.begin >= offset && position.end > position.begin && position.end <= source.length) {
            extendTo = position.end
            body.select(position.begin - offset, position.end - offset)
        }
        restoreScroll.where = position.y
        restoreScroll.restart()
    }
    function reset() {
        page = 0
        clearHit()
        scroll.contentItem.contentY = 0
    }
    function clearHit() {
        restoreScroll.stop()
        body.deselect()
        extendTo = 0
    }
    function selectHit(pos, length) {
        restoreScroll.stop()
        // A hit can span a page boundary. Show the complete literal.
        let i = 0
        while (i + 1 < starts.length && starts[i + 1] <= pos) ++i
        extendTo = 0
        page = i
        extendTo = pos + length
        const at = pos - offset
        body.select(at, extendTo - offset)
        if (!length) body.cursorPosition = at
        scrollTo(at)
    }
    function scrollTo(at) {
        const box = body.positionToRectangle(Math.max(0, Math.min(body.length, at)))
        const viewport = scroll.contentItem
        viewport.contentY = Math.max(0, Math.min(viewport.contentHeight - viewport.height,
                                                    box.y - viewport.height * 0.30))
    }
    function turn(delta) {
        clearHit()
        page = Math.max(0, Math.min(starts.length - 1, page + delta))
        scroll.contentItem.contentY = 0
    }

    // ScrollView's implicit viewport extent settles after a page/zoom
    // change. Restore at the next polish rather than clamping to the old extent.
    Timer {
        id: restoreScroll
        property real where: 0
        interval: 32
        onTriggered: {
            if (!pane.visible) return
            const view = scroll.contentItem
            view.contentY = Math.max(0, Math.min(Math.max(0, view.contentHeight - view.height), where))
        }
    }

    ScrollView {
        id: scroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        contentWidth: availableWidth
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        TextArea {
            id: body
            objectName: "viewerText"
            readOnly: true
            selectByMouse: true
            persistentSelection: true
            padding: width > 700 ? 24 : 12
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.Wrap
            font.pixelSize: pane.textSize
            font.family: pane.monospace ? "monospace" : Qt.application.font.family
            color: Theme.ink
            selectionColor: Theme.primary
            selectedTextColor: "white"
            text: pane.source.slice(pane.offset, Math.max(pane.extendTo,
                                    pane.starts[pane.page + 1] ?? pane.source.length))
            placeholderText: "此处没有可显示的文字"
            background: Rectangle { color: Theme.canvas; radius: Theme.radius }
        }
    }
    RowLayout {
        visible: pane.starts.length > 1
        Item { Layout.fillWidth: true }
        GlowButton {
            objectName: "viewerPreviousPage"; text: "上一屏"; compact: true
            enabled: pane.page > 0
            onClicked: pane.turn(-1)
        }
        Label { text: (pane.page + 1) + " / " + pane.starts.length; color: Theme.secondary }
        GlowButton {
            objectName: "viewerNextPage"; text: "下一屏"; compact: true
            enabled: pane.page + 1 < pane.starts.length
            onClicked: pane.turn(1)
        }
        Item { Layout.fillWidth: true }
    }
}
