import QtQuick
import Omnora.Optics 1.0

OpticsScene {
    id: field
    property bool dark: false
    property int mode: 1
    property url imageSource: ""
    readonly property var texture: field
    function sync() { configure(mode, dark, imageSource) }
    onVisibleChanged: if (visible) sync()
    onModeChanged: sync()
    onDarkChanged: sync()
    onImageSourceChanged: sync()
    Component.onCompleted: sync()
}
