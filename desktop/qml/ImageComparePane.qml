import QtQuick

Item {
    id: pane
    property url source
    property int imageWidth: 1
    property int imageHeight: 1
    property real zoom: 1
    property real panX: 0
    property real panY: 0
    property bool cropMode: false
    property var crop: null
    property var dragCrop: null
    signal panRequested(real x, real y)
    signal cropRequested(var region)
    signal zoomRequested(real amount)
    clip: true

    function clamp(value, low, high) {
        return Math.min(high, Math.max(low, value))
    }

    function imagePoint(x, y) {
        return [Math.round(clamp((x - photo.x) / photo.width, 0, 1) * 10000),
                Math.round(clamp((y - photo.y) / photo.height, 0, 1) * 10000)]
    }

    Canvas {
        anchors.fill: parent
        onPaint: {
            const painter = getContext("2d")
            painter.fillStyle = "#e5e8ec"
            painter.fillRect(0, 0, width, height)
            painter.fillStyle = "#f8f9fb"
            for (let y = 0; y < height; y += 12)
                for (let x = (y % 24 === 0 ? 0 : 12); x < width; x += 24)
                    painter.fillRect(x, y, 12, 12)
        }
    }
    Image {
        id: photo
        readonly property real fit: Math.min(pane.width / Math.max(1, pane.imageWidth),
                                             pane.height / Math.max(1, pane.imageHeight))
        width: Math.max(1, pane.imageWidth * fit * pane.zoom)
        height: Math.max(1, pane.imageHeight * fit * pane.zoom)
        x: (pane.width - width) / 2 + pane.panX * Math.max(0, width - pane.width) / 2
        y: (pane.height - height) / 2 + pane.panY * Math.max(0, height - pane.height) / 2
        source: pane.source
        cache: false
        asynchronous: true
        mipmap: true
        fillMode: Image.Stretch

        Rectangle {
            readonly property var region: pane.dragCrop || pane.crop
            visible: !!region && photo.status === Image.Ready
            x: region ? region.x / 10000 * photo.width : 0
            y: region ? region.y / 10000 * photo.height : 0
            width: region ? (region.right - region.x) / 10000 * photo.width : 0
            height: region ? (region.bottom - region.y) / 10000 * photo.height : 0
            color: "#403f92f5"
            border.color: "#52b9ff"
            border.width: 2
        }
    }
    MouseArea {
        anchors.fill: parent
        enabled: photo.status === Image.Ready
        cursorShape: pane.cropMode ? Qt.CrossCursor : pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        property var origin: [0, 0]
        property point pressPoint: Qt.point(0, 0)
        property real beginPanX: 0
        property real beginPanY: 0
        onPressed: event => {
            origin = pane.imagePoint(event.x, event.y)
            pressPoint = Qt.point(event.x, event.y)
            beginPanX = pane.panX
            beginPanY = pane.panY
        }
        onPositionChanged: event => {
            if (!pressed)
                return
            if (pane.cropMode) {
                const end = pane.imagePoint(event.x, event.y)
                pane.dragCrop = {x: Math.min(origin[0], end[0]), y: Math.min(origin[1], end[1]),
                                 right: Math.max(origin[0], end[0]), bottom: Math.max(origin[1], end[1])}
            } else {
                pane.panRequested(pane.clamp(beginPanX + 2 * (event.x - pressPoint.x) /
                                             Math.max(1, photo.width - pane.width), -1, 1),
                                  pane.clamp(beginPanY + 2 * (event.y - pressPoint.y) /
                                             Math.max(1, photo.height - pane.height), -1, 1))
            }
        }
        onReleased: {
            const region = pane.dragCrop
            pane.dragCrop = null
            if (region && region.right - region.x > 12 && region.bottom - region.y > 12)
                pane.cropRequested(region)
        }
        onCanceled: pane.dragCrop = null
        onWheel: event => pane.zoomRequested(event.angleDelta.y > 0 ? 0.2 : -0.2)
    }
}
