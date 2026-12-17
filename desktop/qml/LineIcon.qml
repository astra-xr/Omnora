import QtQuick

Item {
    id: glyph
    property string name: ""
    property color tint: Theme.muted
    implicitWidth: 16
    implicitHeight: 16
    visible: name !== ""
    Image {
        objectName: "lineIconImage"
        anchors.fill: parent
        sourceSize: Qt.size(Math.max(1, width * 2), Math.max(1, height * 2))
        source: glyph.name ? "data:image/svg+xml," + encodeURIComponent(
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            + '<path fill="none" stroke="' + glyph.tint.toString().slice(0, 7)
            + '" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" d="'
            + (glyph.strokes[glyph.name] || glyph.strokes.file) + '"/></svg>') : ""
    }

    readonly property var strokes: ({
        home: "M3 10l9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z",
        help: "M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0zM9.1 9a2.9 2.9 0 0 1 5.8 0c0 1.9-2.9 2.3-2.9 4m0 3h.01",
        star: "m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z",
        clock: "M21 12a9 9 0 1 0-18 0 9 9 0 0 0 18 0zM12 7v5l3 2",
        tasks: "M5 5h14v15H5zM9 3h6v4H9zM8 12l1 1 2-2m2 1h3m-8 4h8",
        grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
        image: "M3 4h18v16H3zM9 9a1 1 0 1 0 0 .01M3 17l5-4 4 3 4-5 5 5",
        file: "M6 3h8l4 4v14H6zM14 3v5h4m-9 4h6m-6 4h6",
        video: "M3 5h18v14H3zM10 9l5 3-5 3z",
        audio: "M3 10v4m4-7v10m5-13v16m5-13v10m4-7v4",
        code: "m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16",
        shield: "M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11zm-3-10 2 2 4-4",
        folder: "M3 6h7l2 2h9v11H3z",
        search: "M16 10a6 6 0 1 0-12 0 6 6 0 0 0 12 0zm-2 4 6 6",
        upload: "M5 14v5h14v-5m-7 1V4m-4 4 4-4 4 4",
        settings: "M4 7h16M4 12h16M4 17h16M8 5v4m8 1v4m-6 1v4",
        panels: "M3 5h18v14H3zm6 0v14",
        chevron: "m9 6 6 6-6 6",
        back: "m15 6-6 6 6 6",
        down: "m6 9 6 6 6-6",
        minimize: "M7 13h10",
        maximize: "M7 7h10v10H7z",
        restore: "M7 9h8v8H7zm2 0V7h8v8h-2",
        close: "m7 7 10 10m0-10L7 17",
        check: "m5 12 4 4L19 6",
        alert: "M12 3 2 21h20zm0 7v4m0 3h.01",
        moon: "M20 16A9 9 0 0 1 8 4a9 9 0 1 0 12 12z"
    })
}
