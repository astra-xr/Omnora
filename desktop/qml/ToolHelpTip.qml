pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls

// Use the control's own hover/focus state. A short leave delay avoids
// flicker while Qt rearranges popup items or a pointer moves across a rim.
Item {
    id: tip
    property Item target: null
    property string description: ""
    property bool requested: false
    readonly property bool intent: visible && (requested || !!target?.hovered || !!target?.activeFocus)
    property bool shown: false
    width: 0
    height: 0
    visible: !!description && !!target?.visible

    onIntentChanged: {
        if (intent) { release.stop(); shown = true }
        else release.restart()
    }
    Timer { id: release; interval: 220; onTriggered: tip.shown = false }

    ToolTip {
        objectName: "toolParameterHelpTip"
        parent: tip.target || tip
        text: tip.description
        delay: tip.requested ? 0 : 440
        timeout: 8500
        visible: tip.visible && tip.shown
        focus: false
        modal: false
        x: 0
        y: -height - 5
        padding: 8
        width: Math.min(314, Overlay.overlay?.width - 16 || 314)
        background: Rectangle {
            color: Theme.surface
            border.color: Theme.border
            radius: Theme.radius
        }
        contentItem: Label {
            objectName: "toolParameterHelpText"
            text: tip.description
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: Theme.ink
        }
    }
}
