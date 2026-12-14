pragma ComponentBehavior: Bound
import QtQuick

// The backing item never grabs input. Grouped controls share one moving lens.
Item {
    id: glass
    property var ui: Window.window?.visualUi || null
    property string kind: "control"
    property bool dark: ui?.dark ?? false
    property bool painted: true
    property bool convex: false
    property bool pressed: false
    property bool subtle: false
    property Item group: null
    // Observe the stationary layout. Moving the lens over text or an icon must
    // never change the hit area or take a click away from the real button.
    HoverHandler {
        id: pointer
        parent: glass.group ?? glass
        enabled: !!glass.group && glass.visible
        margin: 3 // include the inset between the controls and the glass rim
        blocking: false
    }
    readonly property Item target: {
        if (!group || !visible) return null
        let current = null, focused = null, nearest = null
        let best = Infinity
        const pos = pointer.point.position
        for (const button of group.children) {
            if (!button.grouped || !button.visible || button.width <= 0 || button.height <= 0) continue
            if (button.enabled && button.down) return button
            if (button.enabled && button.visualFocus) focused = button
            if (button.enabled && (button.selected || button.primary)) current = button
            if (!pointer.hovered) continue
            // Split each gap at its midpoint, including the small vertical
            // margins of differently sized buttons in a horizontal layout.
            const dx = Math.max(button.x - pos.x, pos.x - button.x - button.width, 0)
            const dy = Math.max(button.y - pos.y, pos.y - button.y - button.height, 0)
            const distance = dx * dx + dy * dy
            if (distance < best) {
                best = distance
                nearest = button.enabled ? button : null
            }
        }
        return nearest ?? focused ?? current
    }
    readonly property bool enhanced: !!ui?.opticsActive && Window.window === ui.hostWindow
    readonly property real radius: ui ? Math.min(width, height, 40) / 2 : 8
    readonly property color ink: optics.item?.foreground ?? (dark ? "#f5f7fc" : "#202736")
    readonly property bool animate: visible && !!ui?.duration && !!target

    Rectangle {
        anchors.fill: parent
        visible: glass.painted && !glass.enhanced
        radius: glass.radius
        border.color: glass.dark ? "#70ffffff" : "#60405066"
        color: glass.dark ? (glass.convex ? "#475365" : "#283240")
                          : (glass.convex ? "#d6e2f1" : "#f5f8fc")
    }
    Loader {
        id: optics
        opacity: glass.subtle && !glass.convex ? (glass.dark ? .36 : .68) : 1
        anchors.fill: parent
        active: glass.visible && glass.painted && glass.enhanced && width > 0 && height > 0
        sourceComponent: LabMaterial {
            scene: glass.ui?.scene ?? null
            dark: glass.dark
            settings: Object.assign({}, glass.ui?.settings, {clearRibbon: true, convexSelection: glass.convex})
            selected: glass.convex
            pressed: glass.pressed
        }
    }
    Loader {
        active: !!glass.target && glass.visible
        sourceComponent: ElasticLens {
            objectName: "glassSelection"
            animate: glass.animate
            bounds: Qt.size(glass.width, glass.height)
            destination: glass.target ? Qt.rect(
                glass.target.x + glass.group.x - glass.x,
                glass.target.y + glass.group.y - glass.y,
                glass.target.width, glass.target.height) : Qt.rect(0, 0, 0, 0)
            LabMaterial {
                anchors.fill: parent
                scene: glass.ui?.scene ?? null
                dark: glass.dark
                settings: Object.assign({}, glass.ui?.settings, {convexSelection: true})
                selected: true
                pressed: glass.target?.down ?? false
            }
        }
    }
}
