pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls

Item {
    id: page
    property url source
    property string mode: "read"
    property string ink: "#ffc857"
    property var annotations: []
    property var hitBoxes: []
    property var draft: null
    readonly property int imageStatus: preview.item ? preview.item.status : Image.Null
    signal marked(var rect)

    function coordinate(x, y) {
        return [Math.round(10000 * Math.min(1, Math.max(0, x / width))),
                Math.round(10000 * Math.min(1, Math.max(0, y / height)))]
    }

    Rectangle { anchors.fill: parent; color: "#ffffff"; radius: 2 }
    Loader {
        id: preview
        anchors.fill: parent
        active: page.source.toString().length > 0
        sourceComponent: Image {
            source: page.source
            cache: false
            fillMode: Image.Stretch
        }
    }
    BusyIndicator { anchors.centerIn: parent; running: page.imageStatus === Image.Loading }
    Label {
        anchors.centerIn: parent
        text: "等待读取页面"
        color: "#486071"
        visible: page.imageStatus === Image.Null
    }
    Repeater {
        model: page.hitBoxes
        Rectangle {
            required property var modelData
            x: modelData[0] / 10000 * page.width
            y: modelData[1] / 10000 * page.height
            width: (modelData[2] - modelData[0]) / 10000 * page.width
            height: (modelData[3] - modelData[1]) / 10000 * page.height
            color: "#4deac43e"
            border.color: "#ccae00"
            border.width: 1
        }
    }
    component Mark: Item {
        id: mark
        required property var region
        required property string kind
        required property color ink
        property string note: ""
        x: region[0] / 10000 * page.width
        y: region[1] / 10000 * page.height
        width: (region[2] - region[0]) / 10000 * page.width
        height: (region[3] - region[1]) / 10000 * page.height

        Rectangle {
            anchors.fill: parent
            visible: mark.kind === "highlight" || mark.kind === "box" || mark.kind === "note"
            radius: mark.kind === "note" ? 3 : 0
            color: mark.kind === "note" ? mark.ink :
                   mark.kind === "box" ? "transparent" : Qt.rgba(mark.ink.r, mark.ink.g, mark.ink.b, 0.38)
            border.width: mark.kind === "box" ? 2 : 0
            border.color: mark.ink
            Text { anchors.centerIn: parent; visible: mark.kind === "note"; text: "•"; color: "#253046" }
        }
        Rectangle {
            visible: mark.kind === "underline" || mark.kind === "strike"
            y: mark.kind === "strike" ? parent.height / 2 : Math.max(0, parent.height - height)
            width: parent.width
            height: 2
            color: mark.ink
        }
        HoverHandler { id: tip }
        ToolTip.visible: !!note && tip.hovered
        ToolTip.text: note
    }
    Repeater {
        model: page.annotations
        Mark {
            required property var modelData
            region: modelData.rect
            kind: modelData.kind
            ink: modelData.ink
            note: modelData.text
        }
    }
    Mark {
        visible: !!page.draft
        region: page.draft || [0, 0, 0, 0]
        kind: page.mode
        ink: page.ink
    }
    MouseArea {
        anchors.fill: parent
        enabled: page.imageStatus === Image.Ready && page.mode !== "read"
        cursorShape: Qt.CrossCursor
        preventStealing: true
        property var start: [0, 0]
        onPressed: event => { start = page.coordinate(event.x, event.y); page.draft = null }
        onPositionChanged: event => {
            if (!pressed || page.mode === "note")
                return
            const end = page.coordinate(event.x, event.y)
            page.draft = [Math.min(start[0], end[0]), Math.min(start[1], end[1]),
                          Math.max(start[0], end[0]), Math.max(start[1], end[1])]
        }
        onReleased: {
            if (page.mode === "note") {
                const w = Math.min(1000, Math.max(90, Math.round(18 * 10000 / page.width)))
                const h = Math.min(1000, Math.max(90, Math.round(18 * 10000 / page.height)))
                const x = Math.min(start[0], 10000 - w)
                const y = Math.min(start[1], 10000 - h)
                page.marked([x, y, x + w, y + h])
            } else if (page.draft && page.draft[2] - page.draft[0] > 12 && page.draft[3] - page.draft[1] > 12) {
                page.marked(page.draft)
            }
            page.draft = null
        }
        onCanceled: page.draft = null
    }
}
