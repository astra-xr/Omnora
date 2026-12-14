import QtQuick
import Omnora.Optics 1.0

Item {
    id: root
    property Item scene
    property var settings: ({})
    property bool dark: false
    property bool solid: false
    property bool pressed: false
    property bool selected: false
    property bool externalHover: false
    property real pointerX: -1
    property real pointerY: -1
    readonly property color foreground: lens.foreground
    readonly property color ink: foreground
    readonly property int quality: settings && settings.level !== undefined ? settings.level : 2
    readonly property string renderLabel: solid || quality === 0 ? "实体" : quality === 1 ? "静态光照"
        : !settings.glass ? "环境光" : !settings.opticalMode ? "缓存模糊"
        : settings.opticalMode === 1 ? "边缘折射 · 凸透" : "边缘折射 · 弯月"
    readonly property string degradationLabel: lens.degraded ? "缓存不可用，回退实体" : ""
    function refresh() { lens.configure(scene || null, settings || ({}), dark, solid, selected) }
    onSceneChanged: refresh()
    onSettingsChanged: refresh()
    onDarkChanged: refresh()
    onSolidChanged: refresh()
    onSelectedChanged: refresh()
    Component.onCompleted: { refresh(); lens.track() }
    HoverHandler { id: hover; blocking: false; enabled: !root.externalHover && root.quality > 1 && !root.solid && root.settings.highlight !== false }
    OpticsLens {
        id: lens
        anchors.fill: parent
        anchors.margins: -10
        readonly property real localX: root.pointerX >= 0 ? root.pointerX : hover.hovered ? hover.point.position.x : -1
        readonly property real localY: root.pointerY >= 0 ? root.pointerY : hover.hovered ? hover.point.position.y : -1
        property real pressAmount: root.pressed ? 1 : 0
        Behavior on pressAmount {
            enabled: root.quality >= 2 && root.settings.motion !== false && root.visible
            NumberAnimation { duration: Math.min(180, (root.settings.duration || 160) * .6 / Math.max(.3, root.settings.speed || 1)); easing.type: Easing.OutCubic }
        }
        function track() { illuminate(localX, localY, pressAmount) }
        onLocalXChanged: track()
        onLocalYChanged: track()
        onPressAmountChanged: track()
    }
}
