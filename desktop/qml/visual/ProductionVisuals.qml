import QtQuick
import QtQuick.Window
import Omnora.Optics 1.0

// A single, explicitly owned scene for a window. It never captures a window,
// widget, or user document: optical components sample only this local artboard.
Item {
    id: root
    objectName: "productionVisuals"
    readonly property var ui: root
    readonly property var hostWindow: root.Window.window
    property bool dark: false
    property color accent: "#7063CF"
    property bool effectsEnabled: true
    property bool reduceMotion: false
    property bool hoverLight: true
    property string wallpaperSource: ""
    property int wallpaperStrength: 32
    property string wallpaperError: ""
    // Keep the saved URL for a future restart, but do not style a missing image.
    readonly property bool wallpaperActive: field.hasWallpaper
    readonly property string wallpaperNotice: wallpaperError || field.imageNotice
    function chooseWallpaper(source) {
        if (!field.loadWallpaper(source)) {
            wallpaperError = "无法读取图片。请选择本地 PNG 或 JPEG，最大 16 MiB、1200 万像素，单边不超过 8192。"
            return false
        }
        wallpaperError = ""
        wallpaperSource = source.toString()
        return true
    }
    readonly property bool available: effectsEnabled && visible && hostWindow !== null &&
        hostWindow.visibility !== Window.Minimized && hostWindow.visibility !== Window.Hidden
    readonly property bool opticsActive: available && field.ready
    readonly property string renderMode: opticsActive ? "cached-textured" : "solid"
    readonly property Item scene: opticsActive ? field : null
    readonly property bool original: !opticsActive
    readonly property int duration: opticsActive && !reduceMotion ? 145 : 0
    readonly property color background: dark ? "#14151A" : "#FAFAFC"
    readonly property color pane: dark ? "#1C1D24" : "#FFFFFF"
    readonly property color line: dark ? "#30313A" : "#E2E4EB"
    readonly property color ink: dark ? "#F4F4F5" : "#242630"
    readonly property color muted: dark ? "#C1C2CA" : "#525563"
    readonly property color selected: dark ? "#2D3042" : "#E9ECF8"
    readonly property var settings: ({
        level: opticsActive ? 3 : 0, glass: opticsActive, light: opticsActive,
        highlight: opticsActive && root.hoverLight, motion: root.duration > 0,
        opticalMode: 1, opacity: .34, blur: 6, refraction: 8.5,
        edgeRange: 12, thickness: .59, reflection: .47, gloss: .45, radius: 16,
        tint: root.dark ? "#B9C9E2" : "#DEE9F6",
        lightColor: Qt.tint(root.dark ? "#8AAECF" : "#A3C3DE",
                            Qt.rgba(root.accent.r, root.accent.g, root.accent.b, .20)),
        lightStrength: .30, spread: 164, decay: 1.8, dynamic: .38, pointer: .66,
        shadow: .20, softness: .63, transition: .62, duration: 145, speed: 1,
        sameWindow: true
    })

    Rectangle { anchors.fill: parent; color: root.background }
    OpticsScene {
        id: field
        objectName: "productionVisualScene"
        anchors.fill: root
        visible: root.available
        // The optical image already has an internal cache cap. Bound the
        // scene graph texture too, including on very large/high-DPI screens.
        readonly property real ratio: Math.min(1, 1120 / Math.max(1, field.width, field.height))
        textureSize: Qt.size(Math.max(1, Math.round(field.width * field.ratio)),
                             Math.max(1, Math.round(field.height * field.ratio)))
        function sync() {
            field.configure(4, root.dark, root.wallpaperSource)
            field.setWallpaperStrength(root.wallpaperStrength)
        }
        Component.onCompleted: field.sync()
        onVisibleChanged: if (field.visible) field.sync()
        Connections {
            target: root
            function onDarkChanged() { field.sync() }
            function onWallpaperSourceChanged() { field.sync() }
            function onWallpaperStrengthChanged() { field.setWallpaperStrength(root.wallpaperStrength) }
        }
    }
}
